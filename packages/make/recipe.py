import runpy


def build(b, make):
    common = runpy.run_path(b.local("../../lib/ports_common.py"))
    common["configure"](b, make, "--disable-nls", "--disable-load", "--without-guile", "--disable-posix-spawn")
    b.run(["make", "-C", "lib"], make)
    b.run(["make", "make"], make)
    return {"bin/make": make / "make", **common["notices"]("make", make, "COPYING", "AUTHORS")}
