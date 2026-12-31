"""Image builder side of the stage contract. No SDK or package checkout required."""
import hashlib
import json
from pathlib import Path
import re
import stat


def read_stage(directory, manifest_sha256, *, name, version, architecture, mode, sdk_sha256,
               sources, inspect_elf, expected_applets=None, store_exports=None):
    """Check a private, stationary stage against trusted release inputs and return its inventory."""
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("duplicate stage manifest key")
        return result

    def regular(path):
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError(f"expected a single regular file: {path}")
        return info

    def check_pins(pins):
        if not isinstance(pins, dict) or not pins:
            raise ValueError("missing stage inputs")
        for key, value in pins.items():
            if (not re.fullmatch(r"[A-Za-z0-9._+/-]+", key) or
                    {"", ".", ".."}.intersection(key.split("/")) or
                    not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value)):
                raise ValueError(f"invalid stage input: {key}")

    root = Path(directory)
    if root.is_symlink() or {p.name for p in root.iterdir()} != {"manifest.json", "stage"}:
        raise ValueError("unexpected stage directory contents")
    path = root / "manifest.json"
    regular(path)
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != manifest_sha256:
        raise ValueError("stage manifest hash mismatch")
    manifest = json.loads(raw, object_pairs_hook=unique)
    expected = dict(name=name, version=version, architecture=architecture, mode=mode,
                    sdk_sha256=sdk_sha256, sources=sources)
    if (not isinstance(manifest, dict) or set(manifest) != {*expected, "schema_version", "inputs", "files"}
            or type(manifest["schema_version"]) is not int or manifest["schema_version"] != 1
            or mode not in ("debug", "release") or any(manifest[k] != v for k, v in expected.items())):
        raise ValueError("stage identity, sources or profile mismatch")
    check_pins(sources)
    check_pins({"sdk": sdk_sha256})
    check_pins(manifest["inputs"])
    files = manifest["files"]
    program = "stage/bin/" + name
    if not isinstance(files, dict) or program not in files:
        raise ValueError("missing stage program")

    # Walk the actual tree without ever opening a path supplied by the manifest.
    seen = set()

    def visit(folder):
        if not stat.S_ISDIR(folder.lstat().st_mode):
            raise ValueError(f"invalid stage directory: {folder}")
        children = list(folder.iterdir())
        if not children:
            raise ValueError(f"empty stage directory: {folder}")
        for child in children:
            if not re.fullmatch(r"[A-Za-z0-9._+@-]+", child.name):
                raise ValueError(f"invalid stage path: {child}")
            if stat.S_ISDIR(child.lstat().st_mode):
                visit(child)
                continue
            info = regular(child)
            key = child.relative_to(root).as_posix()
            permissions = stat.S_IMODE(info.st_mode)
            entry = files.get(key)
            if (not isinstance(entry, dict) or type(entry.get("size")) is not int
                    or type(entry.get("mode")) is not int or permissions not in (0o644, 0o755)
                    or (key.startswith("stage/bin/") and (key != program or permissions != 0o755))):
                raise ValueError(f"unexpected stage file or mode: {key}")
            data = child.read_bytes()
            if entry != dict(size=len(data), mode=permissions, sha256=hashlib.sha256(data).hexdigest()):
                raise ValueError(f"stage file mismatch: {key}")
            if key == program:
                inspect_elf(data, architecture)
            seen.add(key)

    visit(root / "stage")
    if seen != set(files):
        raise ValueError("missing or non-canonical stage files")
    if name == "busybox":
        applets = "stage/share/busybox/applets"
        if applets not in seen or not expected_applets or store_exports is None:
            raise ValueError("BusyBox requires reviewed applets and store exports")
        commands = (root / applets).read_text().splitlines()
        if (commands != sorted(set(expected_applets)) or len(commands) != len(expected_applets)
                or any(not re.fullmatch(r"\[\[?|[a-z0-9][a-z0-9_.+-]*", cmd) for cmd in commands)
                or "busybox" in commands or set(store_exports).intersection(["busybox", *commands])):
            raise ValueError("unexpected or conflicting BusyBox applets")
        manifest["applets"] = commands
    return manifest
