"""Static BusyBox userland and its upstream shell tests."""
import re
import runpy
import subprocess

PATCHES = (
    "0003-runtest-link-only-the-applets-under-test",
    "0006-ash-cell-boundaries",
    "0007-ash-history",
    "0008-ash-sigchld-restart",
)
OWNED = {"CONFIG_EXTRA_CFLAGS", "CONFIG_EXTRA_LDFLAGS", "CONFIG_EXTRA_LDLIBS",
         "CONFIG_DEBUG", "CONFIG_CROSS_COMPILER_PREFIX", "CONFIG_SYSROOT"}


def config_lines(text):
    lines = []
    names = set()
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key = line.partition("=")[0]
        if not re.fullmatch(r'CONFIG_[A-Z0-9_]+=(y|[0-9]+|"[^"\\]*")', line):
            raise ValueError(f"invalid BusyBox setting: {line}")
        if key in names or key in OWNED:
            raise ValueError(f"duplicate or recipe-owned setting: {key}")
        names.add(key)
        lines.append(line)
    return lines


def merge_config(text, requested):
    wanted = {line.partition("=")[0]: line for line in requested}
    result = []
    for line in text.splitlines():
        match = re.fullmatch(r"(CONFIG_\w+)=.*|# (CONFIG_\w+) is not set", line)
        if match:
            key = match[1] or match[2]
            if key in wanted:
                line = wanted.pop(key)
            elif line.endswith("=y"):
                line = f"# {key} is not set"
        result.append(line)
    return "\n".join([*result, *wanted.values()]) + "\n"


def resolve_config(path, requested, oldconfig):
    # allnoconfig resets changeable symbols. Reapply requests after each pass
    # and turn off other booleans until only Kconfig's forced selections remain.
    previous = None
    for _ in range(12):
        path.write_text(merge_config(path.read_text(), requested))
        oldconfig()
        resolved = path.read_text()
        if resolved == previous:
            missing = set(requested).difference(resolved.splitlines())
            if missing:
                raise ValueError("unmet BusyBox settings: " + ", ".join(sorted(missing)))
            return
        previous = resolved
    raise ValueError("BusyBox configuration did not converge")


def check_applets(links, expected):
    names = []
    for path in links.splitlines():
        match = re.fullmatch(r"/(?:usr/)?s?bin/(\[\[?|[a-z0-9][a-z0-9_.+-]*)", path)
        if not match or match[1] == "busybox":
            raise ValueError(f"invalid BusyBox applet path: {path}")
        names.append(match[1])
    if not names or len(names) != len(set(names)) or sorted(names) != expected.splitlines():
        raise ValueError("BusyBox links differ from applets.txt")


def stage(b, busybox):
    common = runpy.run_path(b.local("../../lib/ports_common.py"))
    # Limit test links and preserve ash cell boundaries, history locking and interrupted writes.
    common["patch"](b, busybox, *(f"patches/{name}.patch" for name in PATCHES))
    requested = config_lines(b.local("busybox.config").read_text())
    if b.mode == "debug":
        requested.append("CONFIG_DEBUG=y")
    # Clang otherwise caches the const global pointers across their initialization.
    flags = "-DBB_GLOBAL_CONST=" if b.arch == "ppc" else ""
    requested.append(f'CONFIG_EXTRA_CFLAGS="{flags}"')
    build = b.out / "build"
    build.mkdir()
    b.env["KCONFIG_NOTIMESTAMP"] = "1"
    make = ["make", "-C", busybox, f"O={build}", "HOSTCC=gcc"]
    b.run([*make, "allnoconfig"], b.out)

    def oldconfig():
        subprocess.run([*make, "oldconfig"], input=b"\n" * 8192, check=True, cwd=b.out, env=b.env)

    config = build / ".config"
    resolve_config(config, requested, oldconfig)
    b.run([*make, f"ARCH={b.linux_target.split('-')[0]}", "CC=ok-cc", "CROSS_COMPILE=ok-", "busybox", "busybox.links"], b.out)
    applets = b.local("applets.txt")
    check_applets((build / "busybox.links").read_text(), applets.read_text())
    tests = {f"share/busybox/{path.relative_to(busybox)}": path
             for path in (busybox / "testsuite").rglob("*") if path.is_file()}
    return {"bin/busybox": build / "busybox", "share/busybox/applets": applets,
            "share/busybox/.config": config, "share/licenses/busybox/NOTICES": b.local("NOTICES"),
            **common["notices"]("busybox", busybox, "LICENSE"), **tests}
