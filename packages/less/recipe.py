import runpy


def build(b, less, ncurses):
    common = runpy.run_path(b.local("../../lib/ports_common.py"))
    return {**common["terminal"](b, "less", less, ncurses), **common["notices"]("less", less, "LICENSE")}
