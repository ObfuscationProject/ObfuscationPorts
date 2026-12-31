import runpy


def build(b, tmux, ncurses, libevent):
    common = runpy.run_path(b.local("../../lib/ports_common.py"))
    common["configure"](b, libevent, "--disable-shared", "--disable-openssl", "--disable-samples",
                        "--disable-libevent-regress", "--disable-gcc-warnings")
    b.run(["make", "include/event2/event-config.h"], libevent)
    b.run(["make", "libevent_core.la"], libevent)
    files = common["terminal"](
        b, "tmux", tmux, ncurses, "--enable-static", "--disable-utf8proc", "--disable-systemd",
        variables=(f"LIBEVENT_CORE_CFLAGS=-I{libevent}/include",
                   f"LIBEVENT_CORE_LIBS={libevent}/.libs/libevent_core.a",
                   "LIBNCURSESW_CFLAGS=@CURSES@", "LIBNCURSESW_LIBS=-lncursesw"))
    return {**files, **common["notices"]("tmux", tmux, "COPYING"), **common["notices"]("libevent", libevent, "LICENSE"),
            "share/licenses/tmux/NOTICES": b.local("NOTICES")}
