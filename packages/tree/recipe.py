def build(b, tree):
    b.run(["make", "CC=ok-cc", "CFLAGS=" + " ".join(b.flags), "LDFLAGS=-static -Wl,--gc-sections"], tree)
    return {"bin/tree": tree / "tree", "share/licenses/tree/LICENSE": tree / "LICENSE"}
