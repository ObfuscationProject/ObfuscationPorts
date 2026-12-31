import runpy


def build(b, nano, ncurses):
    common = runpy.run_path(b.local("../../lib/ports_common.py"))
    target, files = common["ncurses"](b, ncurses, common["prefix"]("nano") + "/share/terminfo")
    # Extraction order must not trigger regeneration of the release makefiles.
    b.run(["env", "CC=ok-cc", "BUILD_CC=gcc", "AR=ok-ar", "RANLIB=ok-ranlib", "STRIP=ok-strip",
           "CFLAGS=" + " ".join(b.flags), "PKG_CONFIG=false", f"CPPFLAGS=-I{target}/include",
           f"LDFLAGS=-static -L{target}/lib", "ac_cv_prog_NCURSESW_CONFIG=false", "ac_cv_prog_NCURSES_CONFIG=false",
           "./configure", "--build=x86_64-pc-linux-gnu", f"--host={b.linux_target}", "--prefix=/usr",
           "--disable-maintainer-mode", "--disable-nls", "--disable-libmagic"], nano)
    b.run(["make", "-C", "lib"], nano)
    # Use terminfo on every console. The guest does not supply Linux VT ioctls.
    b.run(["make", "-C", "src", f"CPPFLAGS=-I{target}/include -U__linux__", f"LIBS={target}/lib/libncursesw.a"], nano)
    return {**files, "bin/nano": nano / "src/nano", **common["notices"]("nano", nano, "COPYING", "AUTHORS")}
