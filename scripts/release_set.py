#!/usr/bin/env python3
"""Build a complete, unsigned set from a committed recipe tree and offline archives."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
STAGES = ("busybox", "vim", "wayland")
STORE = ("tree", "lua", "tcc", "curl", "git", "htop", "less", "make", "mbedtls", "nano", "neovim", "sqlite", "tmux")
SETS = {"release": STORE, "release-small": STORE[:3]}
ARCHES = ("i386", "x86_64", "aarch64", "arm32", "rv64", "rv32", "loongarch64", "mips", "mips64", "ppc")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def profile(args):
    raw = (args.sdk / "manifest.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != args.sdk_sha256:
        raise ValueError("application SDK manifest hash mismatch")
    sdk = json.loads(raw)
    if sdk["arch"] != args.arch or sdk["mode"] != args.mode:
        raise ValueError("wrong application SDK profile")
    env = {k: v for k, v in os.environ.items() if not k.startswith("OK_APP_")}
    env.update(OK_APP_SDK=str(args.sdk.resolve()), OK_APP_TOOLCHAIN=str(args.toolchain.resolve()),
               OK_APP_MODE=args.mode, OK_APP_SHA256=args.sdk_sha256, OK_APP_TARGET_RELEASE=sdk["target_release"])
    if args.ppc_clang:
        env["OK_APP_PPC_CLANG"] = str(args.ppc_clang.resolve())
    return env


def collect(root, work, name, spec, manifest, suffix):
    project = root / "packages" / name
    sources = {item["archive"]: item["sha256"] for item in spec["archives"]}
    for filename, pin in sources.items():
        if manifest["sources"].setdefault(filename, pin) != pin:
            raise ValueError(f"inconsistent archive pin for {filename}")
    if name in STAGES:
        path = work / "stages" / name / "manifest.json"
        stage = json.loads(path.read_bytes())
        if (stage["name"] != name or stage["version"] != spec["version"] or stage["sources"] != sources
                or any(stage[key] != manifest[key] for key in ("architecture", "mode", "sdk_sha256"))):
            raise ValueError(f"wrong stage inputs for {name}")
        manifest["stages"][name] = digest(path)
        return
    filename = f"{name}-{spec['version']}{suffix}"
    record = json.loads((work / "records" / (filename + ".json")).read_bytes())
    target = record["app_sdk"]
    recipe = digest(project / "recipe.py")
    if (target["sha256"] != manifest["sdk_sha256"] or target["arch"] != manifest["architecture"]
            or target["mode"] != manifest["mode"] or record["project"]["archives"] != spec["archives"]
            or record["project"]["app_json_sha256"] != digest(project / "app.json")
            or record["project"]["recipe_sha256"] != recipe or record["sha256"] != digest(work / "repo" / filename)):
        raise ValueError(f"wrong SDK package result for {filename}")
    manifest["packages"][filename] = {"sha256": record["sha256"], "recipe_sha256": recipe}


def build(args):
    env = profile(args)
    out = args.out.absolute()
    if out.exists() or out.is_symlink() or out.resolve().is_relative_to(args.sdk.resolve()):
        raise ValueError("choose a fresh output directory outside the SDK")
    git = ["git", "-C", ROOT]
    revision = subprocess.check_output([*git, "rev-parse", "--verify", "HEAD^{commit}"], text=True).strip()
    source = subprocess.check_output([*git, "archive", "--format=tar", "--prefix=ObfuscationPorts/", revision])
    manifest = dict(schema_version=1, name=args.name, architecture=args.arch, mode=args.mode,
                    commit=revision, source_sha256=hashlib.sha256(source).hexdigest(), sdk_sha256=args.sdk_sha256,
                    stages={}, packages={}, not_offered=[], sources={})
    suffix = subprocess.check_output([sys.executable, "-B", args.sdk / "tools/app_sdk.py", "--interface", "1",
                                      "--arch", args.arch, "pkg", "extension"], env=env, text=True).strip()
    if not re.fullmatch(r"\.[a-z0-9]+", suffix):
        raise ValueError("unexpected SDK package extension")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as directory:
        work = Path(directory)
        # Build exactly the Git export that release engineering will put in corresponding source.
        with tarfile.open(fileobj=io.BytesIO(source)) as archive:
            archive.extractall(work, filter="data")
        root = work / "ObfuscationPorts"
        failed = []
        for name in (*SETS[args.name], *STAGES):
            spec = json.loads((root / "packages" / name / "app.json").read_bytes())
            if args.arch not in spec.get("architectures", ARCHES):
                print(f"Skipping {name} on {args.arch} (unsupported architecture)", flush=True)
                manifest["not_offered"].append(name)
                continue
            action = "stage" if name in STAGES else "build"
            try:
                subprocess.run([sys.executable, "-IB", root / "scripts/ports.py", action, name, "--arch", args.arch,
                                "--out", work, "--archives", args.archives.resolve()], cwd=root, env=env, check=True)
                collect(root, work, name, spec, manifest, suffix)
            except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
                if not args.keep_going:
                    raise
                print(f"{name}: {error}", file=sys.stderr)
                failed.append(name)
        if failed:
            raise ValueError("failed set members: " + ", ".join(failed))
        ready = work / "ready"
        ready.mkdir()
        (work / "stages").rename(ready / "stages")
        (ready / "repo").mkdir()
        for filename in manifest["packages"]:
            shutil.copyfile(work / "repo" / filename, ready / "repo" / filename)
        (ready / "manifest.json").write_bytes((json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode())
        ready.rename(out)
    print(out / "manifest.json", digest(out / "manifest.json"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=SETS)
    parser.add_argument("--arch", required=True, choices=ARCHES)
    parser.add_argument("--mode", required=True, choices=("debug", "release"))
    for name in ("sdk", "toolchain", "archives", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--sdk-sha256", required=True)
    parser.add_argument("--ppc-clang", type=Path)
    parser.add_argument("--keep-going", action="store_true")
    build(parser.parse_args())


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError, tarfile.TarError) as error:
        sys.exit(f"release set: {error}")
