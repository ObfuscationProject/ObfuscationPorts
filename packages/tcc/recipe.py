"""Native TinyCC with a relocatable static musl sysroot."""
import json
import runpy

RUNTIME = {
    "i386": ("libtcc1.c", "alloca86.S", "alloca86-bt.S"),
    "x86_64": ("libtcc1.c", "alloca86_64.S", "alloca86_64-bt.S", "va_list.c"),
    "arm32": ("libtcc1.c", "armeabi.c", "alloca-arm.S", "armflush.c"),
    "aarch64": ("lib-arm64.c",),
}
MUSL = ("crt1.o", "crti.o", "crtn.o", "libc.a", "libm.a", "libpthread.a", "librt.a", "libdl.a")


def build(b, tcc):
    if b.arch not in RUNTIME:
        raise ValueError(f"TinyCC 0.9.27 has no native backend for {b.arch}")
    common = runpy.run_path(b.local("../../lib/ports_common.py"))
    # Link static Linux images at the profile base, including for -run (W^X).
    common["patch"](b, tcc, "patches/0001-static-linux.patch", "patches/0002-static-relocations.patch",
                    "patches/0003-arm-runtime.patch")
    sdk = json.loads((b.sdk_root / "manifest.json").read_bytes())
    usr = b.sdk_root / "sysroot/usr"
    # A single -B must relocate the compiler and the musl development files.
    config = {"TCC_VERSION": (tcc / "VERSION").read_text().strip(), "CONFIG_TCCDIR": common["prefix"]("tcc") + "/lib",
              "CONFIG_TCC_SYSINCLUDEPATHS": "{B}/include:{B}/../include",
              "CONFIG_TCC_LIBPATHS": "{B}", "CONFIG_TCC_CRTPREFIX": "{B}"}
    (tcc / "config.h").write_text("".join(f'#define {key} "{value}"\n' for key, value in config.items()))
    flags = ["-DONE_SOURCE=1", "-DTCC_MUSL", f"-I{b.local('run.h').parent}", "-DSTORE_BASE=" + sdk["driver"]["user_base"]]
    if b.arch == "arm32":
        # Auto-detection in 0.9.27 assumes the hard-float calling convention.
        flags.extend(("-DTCC_TARGET_ARM", "-DTCC_ARM_EABI", "-DTCC_ARM_VFP"))
    program = b.program("tcc", [b.compile(tcc / "tcc.c", flags)])
    runtime = [b.compile(tcc / "lib" / name, []) for name in RUNTIME[b.arch]]
    files = {"bin/tcc": program, "lib/libtcc1.a": b.library("libtcc1.a", runtime)}
    if b.arch == "arm32":
        # musl needs EABI arithmetic helpers beyond libtcc1.
        files["lib/libgcc.a"] = b.out / "libgcc.a"
        b.run(["ok-strip", "-g", "-x", "-D", "-o", files["lib/libgcc.a"], usr / "lib/libgcc.a"], b.out)
    for path in sorted((tcc / "include").glob("*.h")):
        files["lib/include/" + path.name] = path
    for name in sdk["files"]:
        if name.startswith("sysroot/usr/include/"):
            relative = name.removeprefix("sysroot/usr/")
            # The SDK also ships C++ and graphical application headers.
            if not relative.startswith(("include/appkit/", "include/gui/", "include/image/", "include/ok/", "include/c++/")):
                files[relative] = usr / relative
    if "include/stdio.h" not in files:
        raise ValueError("TinyCC requires the musl development headers")
    files.update({"lib/" + name: usr / "lib" / name for name in MUSL})
    gcc = usr / "share/licenses/gcc"
    return {**files, **common["notices"]("tcc", tcc, "COPYING"),
            "share/licenses/tcc/NOTICES": b.local("NOTICES"), "share/licenses/tcc/GPL-2": b.local("GPL-2"),
            "share/licenses/tcc/GPL-3": gcc / "COPYING3", "share/licenses/tcc/COPYING.RUNTIME": gcc / "COPYING.RUNTIME"}
