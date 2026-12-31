"""Build the generators on the host and a static CPython with built-in zlib for the target."""
import json
from pathlib import Path
import shutil
import sys
import zipfile

ZIP_TIME = (2024, 2, 17, 0, 0, 0)
MISSING_MODULES = ("_ctypes", "_ssl", "_hashlib", "_tkinter", "readline", "_curses", "_curses_panel", "_dbm", "_gdbm",
                   "_sqlite3", "_bz2", "_lzma", "_zstd", "_uuid", "_decimal")
CONFIGURE_CACHE = {
    "ac_cv_file__dev_ptmx": "yes",
    "ac_cv_file__dev_ptc": "no",
    "ac_cv_buggy_getaddrinfo": "no",
    # musl reports only the touched part of the main stack. Use RLIMIT_STACK.
    "ac_cv_unreliable_pthread_getattr_np": "yes",
}
LIBRARY_LEFT_OUT = ("test", "idlelib", "tkinter", "turtledemo", "turtle.py", "ensurepip", "venv", "lib-dynload",
                    "pydoc_data", "__phello__", "__hello__.py", "ctypes", "curses", "sqlite3", "dbm", "site-packages",
                    "profiling/sampling")
OPTIONS = ("--without-ensurepip", "--disable-test-modules", "--with-pkg-config=no")


def build_host(b, source):
    host = b.out / "host"
    host.mkdir()
    b.run([source / "configure", *OPTIONS], host)
    b.run(["make", "python", "sharedmods"], host)
    version = source.name.removeprefix("Python-")
    check = "import platform, sys, zlib; sys.exit(platform.python_version() != sys.argv[1])"
    b.run([host / "python", "-I", "-c", check, version], host)
    return host / "python"


def library(b, source, target, host):
    # zipimport reads unchecked bytecode first. Keep the source for tracebacks and inspect.
    compiled = b.out / "library"
    lib = source / "Lib"

    def omit(directory, names):
        relative = Path(directory).relative_to(lib)
        return [name for name in names if name == "__pycache__" or (relative / name).as_posix() in LIBRARY_LEFT_OUT]

    shutil.copytree(lib, compiled, ignore=omit)

    # sysconfig records the compiler driver and archiver by absolute path.
    # Keep their canonical source-tree names independent of SDK installation paths.
    sdk = json.loads((b.sdk_root / "manifest.json").read_bytes())
    tools = b.sdk_root / "bin"
    hidden = {host.parent: "/usr/src/python-host", b.out: "/usr/src/python",
              tools / "ok-cc": "/usr/src/python/driver/cc",
              tools / "ok-ar": "/usr/src/toolchain/bin/" + sdk["toolchain"]["triple"] + "-ar",
              b.sdk_root: "/usr/src/sdk", sys.executable: "/usr/bin/python3"}
    generated = target / (target / "pybuilddir.txt").read_text().strip()
    configs = sorted(generated.glob("_sysconfig*"))
    if not any(path.suffix == ".py" for path in configs):
        raise ValueError("missing target sysconfig data")
    for path in configs:
        text = path.read_text()
        for prefix, replacement in hidden.items():
            text = text.replace(str(prefix), replacement)
        (compiled / path.name).write_text(text)

    b.run([host, "-I", "-m", "compileall", "-q", "-b", "--invalidation-mode", "unchecked-hash",
           "-s", compiled, "-p", "/lib/python315.zip", compiled], target)
    output = b.out / "python315.zip"
    with zipfile.ZipFile(output, "w") as archive:
        for path in sorted(p for p in compiled.rglob("*") if p.is_file()):
            info = zipfile.ZipInfo(path.relative_to(compiled).as_posix(), ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, path.read_bytes(), compresslevel=9)
    return output


def build(b, python, zlib):
    b.local("package.py")
    b.env["PYTHONDONTWRITEBYTECODE"] = "1"
    # Even with pkg-config disabled, configure records its search directory.
    b.env.pop("PKG_CONFIG_LIBDIR", None)
    host = build_host(b, python)
    flags = "-g -O2" if b.mode == "debug" else "-O2"
    tools = b.sdk_root / "bin"
    variables = {"CC": tools / "ok-cc", "AR": tools / "ok-ar", "RANLIB": tools / "ok-ranlib", "CFLAGS": flags}
    b.run(["env", *(f"{k}={v}" for k, v in variables.items()), "./configure", "--static"], zlib)
    b.run(["make", "libz.a"], zlib)

    target = b.out / "build"
    target.mkdir()
    libs = ""
    if b.arch in ("mips", "ppc", "rv32"):
        # Place the SDK's atomic helpers before libc, including in sysconfig's LIBS.
        b.run(["ok-ar", "x", b.sdk_root / "sysroot/usr/lib/libapp-atomic.a", "runtime.o"], b.out)
        libs = b.out / "runtime.o"
    # CPython records the unused C++ compiler in sysconfig. Avoid a host PATH lookup.
    cxx = "/usr/bin/clang++" if b.arch == "ppc" else "/usr/bin/g++"
    variables.update(CXX=cxx, READELF=tools / "ok-readelf", STRIP=tools / "ok-strip",
                     LDFLAGS="-static", LINKFORSHARED=" ",
                     MODULE_BUILDTYPE="static", ZLIB_CFLAGS=f"-I{zlib}", ZLIB_LIBS=f"-L{zlib} -lz",
                     LIBS=libs, **CONFIGURE_CACHE)
    b.run(["env", *(f"{k}={v}" for k, v in variables.items()), python / "configure",
           f"--host={b.linux_target}", "--build=x86_64-pc-linux-gnu", f"--with-build-python={host}",
           "--prefix=/usr", "--disable-shared", *OPTIONS, "--disable-ipv6",
           *(f"py_cv_module_{name}=n/a" for name in MISSING_MODULES)], target)
    # Bare-metal GCC can emit mimalloc's two hooks in legacy sections that
    # musl startup ignores. Give the SDK linker its init and fini arrays.
    b.run(["make", "Objects/obmalloc.o"], target)
    b.run(["ok-objcopy", "--rename-section", ".ctors=.init_array", "--rename-section", ".dtors=.fini_array",
           "Objects/obmalloc.o"], target)
    b.run([host, "-I", b.local("freeze_ntpath.py"), python], target)
    # getpath embeds VPATH as a string literal, outside the compiler's prefix maps.
    vpath = f"Modules/getpath.o: private VPATH := /usr/src/python/source/{python.name}"
    b.run(["make", "--eval=" + vpath, "python", "pybuilddir.txt"], target)
    return {"bin/python": "python3", "bin/python3": target / "python",
            "lib/python315.zip": library(b, python, target, host),
            "share/licenses/python/LICENSE": python / "LICENSE",
            "share/licenses/python/THIRD-PARTY.rst": python / "Doc/license.rst",
            "share/licenses/zlib/LICENSE": zlib / "LICENSE"}
