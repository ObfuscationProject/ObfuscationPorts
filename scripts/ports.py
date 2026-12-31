#!/usr/bin/env python3
"""Check, fetch and build the packages of this repository with an ObfuscationOS application SDK."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ROOT / "packages"


def names() -> list[str]:
    return sorted(path.parent.name for path in PACKAGES.glob("*/app.json"))


def load(name: str) -> dict:
    return json.loads((PACKAGES / name / "app.json").read_bytes())


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check(selected: list[str]) -> list[dict]:
    """Every archive of the selected packages. One file name stands for one set of bytes."""
    found: dict[str, dict] = {}
    for name in selected:
        package = load(name)
        if package.get("library") and package.get("image"):
            raise ValueError(f"{name}: choose one stage kind")
        if package["name"] != name or not (PACKAGES / name / "recipe.py").is_file():
            raise ValueError(f"{name}: the directory needs a recipe and the package's own name")
        for archive in package["archives"]:
            if not archive["url"].startswith("https://"):
                raise ValueError(f"{name}: {archive['name']} needs an https address")
            if Path(archive["archive"]).name != archive["archive"]:
                raise ValueError(f"{name}: invalid archive name")
            other = found.setdefault(archive["archive"], archive)
            if other != archive:
                raise ValueError(f"{name}: {archive['archive']} is pinned differently elsewhere")
    # Check the whole catalogue even when building just one package.
    applets = (PACKAGES / "busybox/applets.txt").read_text().splitlines()
    exports = {cmd for package in names() for cmd in load(package)["exports"]}
    conflicts = exports.intersection(["busybox", *applets])
    if conflicts:
        raise ValueError("BusyBox would shadow store commands: " + ", ".join(sorted(conflicts)))
    return list(found.values())


def fetch(pins: list[dict], directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for pin in pins:
        target = directory / pin["archive"]
        if target.is_file():
            if digest(target) != pin["sha256"]:
                raise ValueError(f"{target} does not match its pin")
            continue
        request = urllib.request.Request(pin["url"], headers={"User-Agent": "ObfuscationPorts"})
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as output:
            part = Path(output.name)
            try:
                with urllib.request.urlopen(request, timeout=60) as stream:
                    while block := stream.read(1 << 20):
                        output.write(block)
                output.close()
                if digest(part) != pin["sha256"]:
                    raise ValueError(f"{pin['url']} does not match its pin")
                part.chmod(0o644)
                part.replace(target)
            finally:
                part.unlink(missing_ok=True)
        print("fetched", pin["archive"], flush=True)


def build(selected: list[str], arch: str, archives: Path, out: Path) -> None:
    sdk = os.environ.get("OK_APP_SDK")
    if not sdk:
        raise ValueError("set OK_APP_SDK to an authenticated application SDK")
    for name in selected:
        subprocess.run([Path(sdk) / "bin/oksdk", "package", "--arch", arch, "--archives", archives.resolve(),
                        "--out", out.resolve()], cwd=PACKAGES / name, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("list", "check", "fetch", "build", "stage"))
    parser.add_argument("names", nargs="*", metavar="PACKAGE", help="default: all packages supporting the action")
    parser.add_argument("--archives", type=Path, default=ROOT / "archives")
    parser.add_argument("--arch", default="x86_64")
    parser.add_argument("--out", type=Path, help="default: build/ARCH")
    args = parser.parse_args()
    unknown = set(args.names) - set(names())
    if unknown:
        parser.error("no such package: " + ", ".join(sorted(unknown)))
    selected = args.names or names()
    if args.action == "list":
        print("\n".join(selected))
        return
    if args.action in ("stage", "build"):
        def supports(package):
            if args.action == "stage":
                return package.get("image") or package.get("library")
            return package["exports"]

        selected = [name for name in selected if supports(load(name))]
        for name in args.names:
            if name not in selected:
                parser.error(f"{name} does not support {args.action}")
    pins = check(selected)
    if args.action == "fetch":
        fetch(pins, args.archives)
    elif args.action == "stage":
        out = args.out or ROOT / "build" / args.arch
        for name in selected:
            subprocess.run([sys.executable, "-IB", ROOT / "scripts/build_stage.py", args.arch,
                            args.archives.resolve(), out.resolve()], cwd=PACKAGES / name, check=True)
    elif args.action == "build":
        build(selected, args.arch, args.archives, args.out or ROOT / "build" / args.arch)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        sys.exit(f"ports: {error}")
