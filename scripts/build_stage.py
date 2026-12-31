"""Run one stage recipe in its package directory, with the pinned SDK's builder."""
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import tarfile
import tempfile


def write_stage(directory, files, manifest):
    inventory = {}
    for name, source in files.items():
        if (not re.fullmatch(r"[A-Za-z0-9._+@/-]+", name) or {"", ".", ".."}.intersection(name.split("/")) or
                source.is_symlink() or not source.is_file()):
            raise ValueError(f"invalid stage file: {name}")
        target = directory / "stage" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        # Preserve the executable bit on scripts shipped with the upstream suite.
        executable = name.startswith("bin/") or source.stat().st_mode & 0o111
        mode = 0o755 if executable and manifest.get("kind") != "library" else 0o644
        target.chmod(mode)
        inventory["stage/" + name] = dict(size=target.stat().st_size, mode=mode,
                                           sha256=hashlib.sha256(target.read_bytes()).hexdigest())
    raw = (json.dumps(dict(manifest, files=inventory), sort_keys=True, indent=2) + "\n").encode()
    (directory / "manifest.json").write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def build(arch, archives, out):
    env = os.environ
    if env.get("OK_APP_PROFILES"):
        profiles = Path(env["OK_APP_PROFILES"])
        row = json.loads(profiles.read_bytes())[arch]
        root = (profiles.parent / row["sdk"]).resolve()
        tools = (profiles.parent / row["toolchain"]).resolve()
        clang = profiles.parent / row["ppc_clang"] if row.get("ppc_clang") else None
        pin, mode = row["sha256"], row.get("mode") or env["OK_APP_MODE"]
    else:
        root = Path(env["OK_APP_SDK"]).resolve()
        tools = Path(env["OK_APP_TOOLCHAIN"]).resolve()
        clang = Path(env["OK_APP_PPC_CLANG"]) if env.get("OK_APP_PPC_CLANG") else None
        pin, mode = env["OK_APP_SHA256"], env["OK_APP_MODE"]

    # SDK package builds require exports and discard the stage after packing.
    sys.path.insert(0, str(root / "tools"))
    import app_build
    import app_sdk
    import musl_cc
    import sdk_port

    app_build.clean_environment()
    sdk = app_sdk.admit(root, pin, arch, mode, app_sdk.INTERFACE,
                        env.get("OK_APP_KERNEL_SHA256"), env.get("OK_APP_TARGET_RELEASE"))
    project = json.loads(Path("app.json").read_bytes())
    name = project["name"]
    target = out / "stages" / name
    if out.is_relative_to(root) or target.exists() or target.is_symlink():
        raise ValueError(f"choose a fresh stage outside the SDK: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        work = Path(tmp)
        driver = app_build.profile(root, sdk, tools, clang, work)
        b = sdk_port.Builder(root, sdk, driver, work)
        b.local("app.json")
        recipe = runpy.run_path(b.local("recipe.py"))
        sources = {p["name"]: sdk_port.unpack(p, archives, work) for p in project["archives"]}
        files = recipe["stage"](b, **sources)
        manifest = dict(schema_version=1, name=name, version=project["version"], architecture=arch,
                        mode=mode, sdk_sha256=pin, sources={p["archive"]: p["sha256"] for p in project["archives"]},
                        inputs={Path(k).resolve().relative_to(Path.cwd().parents[1]).as_posix(): v
                                for k, v in b.inputs.items()})
        if project.get("library"):
            manifest["kind"] = "library"
        else:
            program = files["bin/" + name]
            musl_cc.mark_linux(program, driver)
            app_build.check(program, arch, c_only=True)
        ready = work / "image"
        digest = write_stage(ready, files, manifest)
        if project.get("library"):
            sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
            from image_stage import read_stage
            read_stage(ready, digest, kind="library", name=name, version=project["version"],
                       architecture=arch, mode=mode, sdk_sha256=pin, sources=manifest["sources"])
        ready.rename(target)
        print(target / "manifest.json", digest)


if __name__ == "__main__":
    try:
        build(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError, tarfile.TarError) as error:
        sys.exit(f"stage: {error}")
