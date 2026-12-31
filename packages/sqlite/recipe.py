def build(b, sqlite):
    flags = ["-DSQLITE_OMIT_LOAD_EXTENSION", "-DSQLITE_THREADSAFE=1", "-D_GNU_SOURCE"]
    library = b.library("libsqlite3.a", [b.compile(sqlite / "sqlite3.c", flags)])
    shell = b.program("sqlite3", [b.compile(sqlite / "shell.c", flags), library])
    original = (sqlite / "sqlite3.h").read_bytes()
    # Keep the URI examples in the installed header clear of host home paths.
    header = b.out / "sqlite3.h"
    header.write_bytes(original.replace(b"/home/fred/data.db", b"/var/db/data.db"))
    text, end, _ = original.partition(b"*/")
    if not end or b"disclaims copyright" not in text:
        raise ValueError("missing SQLite public domain notice")
    notice = b.out / "NOTICE"
    notice.write_bytes(text + end + b"\n")
    return {"bin/sqlite3": shell, "lib/libsqlite3.a": library, "include/sqlite3.h": header,
            "include/sqlite3ext.h": sqlite / "sqlite3ext.h", "share/licenses/sqlite/NOTICE": notice}
