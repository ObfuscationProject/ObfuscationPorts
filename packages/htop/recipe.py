import runpy


def build(b, htop, ncurses):
    common = runpy.run_path(b.local("../../lib/ports_common.py"))
    capability = b.local("include/linux/capability.h")
    files = common["terminal"](
        b, "htop", htop, ncurses, "--enable-static", "--disable-sensors", "--disable-capabilities",
        "--disable-delayacct", "--disable-hwloc", "--with-proc=/proc", f"--sysconfdir={common['prefix']('htop')}/etc",
        includes=(capability.parents[1],), variables=("CURSES_CFLAGS=@CURSES@", "CURSES_LIBS=-lncursesw"),
        # The freestanding GCC linker has no -rdynamic.
        make=("AM_LDFLAGS=",))
    # procfs has process records but no /proc/PID/task/PID/stat, so the settings leave threads out.
    return {**files, "etc/htoprc": b.local("htoprc"), **common["notices"]("htop", htop, "COPYING", "AUTHORS")}
