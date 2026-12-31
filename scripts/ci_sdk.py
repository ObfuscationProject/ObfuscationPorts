#!/usr/bin/env python3
"""Restore the SDK and toolchain pinned in sdk.json and print the environment that oksdk reads."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[1]


def admit(path: Path, expected: str) -> Path:
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError(f"{path.name} does not match its pin")
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arch", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    pins = json.loads((ROOT / "sdk.json").read_bytes())
    row = pins["profiles"][args.arch]
    args.out.mkdir(parents=True)
    out = args.out.resolve()

    subprocess.run(["gh", "run", "download", str(pins["run"]), "--repo", pins["repository"],
                    "--name", f"app-sdk-{args.arch}-{pins['mode']}", "--dir", out], check=True, stdout=sys.stderr)
    name = f"systoolchain-{pins['toolchain']}-linux-x86_64-{row['triple']}.tar.xz"
    subprocess.run(["gh", "release", "download", "v" + pins["toolchain"], "--repo", "ObfuscationProject/SysToolchain",
                    "--pattern", name, "--dir", out], check=True, stdout=sys.stderr)
    for archive, expected in ((out / "app-sdk.tar", row["sdk_sha256"]), (out / name, row["toolchain_sha256"])):
        with tarfile.open(admit(archive, expected)) as stream:
            stream.extractall(out, filter="tar")

    sdk = out / "app-sdk"
    # The archive's digest is the trust anchor, so the manifest inside it needs no pin of its own.
    manifest = (sdk / "manifest.json").read_bytes()
    toolchain, = (path.parents[1] for path in out.glob(f"**/bin/{row['triple']}-gcc") if not path.is_relative_to(sdk))
    for key, value in (("OK_APP_SDK", sdk), ("OK_APP_MODE", pins["mode"]), ("OK_APP_TOOLCHAIN", toolchain),
                       ("OK_APP_SHA256", hashlib.sha256(manifest).hexdigest()),
                       ("OK_APP_TARGET_RELEASE", json.loads(manifest)["target_release"])):
        print(f"{key}={value}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        sys.exit(f"ci_sdk: {error}")
