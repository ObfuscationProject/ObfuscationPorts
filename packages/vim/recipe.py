"""Console Vim with a selected runtime and private recovery files."""
import gzip
import os
from pathlib import Path
import runpy

PATCH = "patches/0001-console-policy.patch"
STORE_PATCH = "patches/0002-store-examples.patch"
CONFIGURE = (
    "--with-modified-by=ObfuscationOS", "--with-features=normal", "--with-tlib=ncursesw", "--enable-multibyte",
    "--disable-gui", "--without-x", "--without-wayland", "--disable-xsmp",
    "--disable-luainterp", "--disable-perlinterp", "--disable-pythoninterp", "--disable-python3interp",
    "--disable-netbeans", "--disable-channel", "--disable-terminal", "--disable-gpm", "--disable-sysmouse",
    "--disable-nls", "--disable-smack", "--disable-selinux", "--disable-xattr", "--disable-acl",
    "--disable-libsodium", "--disable-canberra", "--disable-pixman",
)


def runtime_files(b, source):
    runtime = source / "runtime"
    names = b.local("runtime.txt").read_text().splitlines()
    files = {name: runtime / name for name in names}
    # Preserve upstream tag order and omit references to manuals we do not ship.
    manuals = {Path(name).name.encode() for name in names if name.startswith("doc/")}
    tags = b.out / "tags"
    tags.write_bytes(b"".join(line for line in (runtime / "doc/tags").read_bytes().splitlines(True)
                              if line.split(b"\t")[1] in manuals))
    files.update({"doc/tags": tags, "vimrc": b.local("vimrc")})
    if len(files) != len(names) + 2 or not all(path.stat().st_size for path in files.values()):
        raise ValueError("duplicate or empty Vim runtime file")
    return {"share/vim/" + name: path for name, path in files.items()}


def build(b, vim, ncurses, *, image=False):
    common = runpy.run_path(b.local("../../lib/ports_common.py"))
    # Disable clipboard providers and keep swap and viminfo private.
    common["patch"](b, vim, PATCH)
    if not image:
        # The package validator treats drive examples and scope patterns as host paths.
        common["patch"](b, vim, STORE_PATCH)
    prefix = "/usr" if image else common["prefix"]("vim")
    runtime = prefix + "/share/vim"
    target, files = common["ncurses"](b, ncurses, prefix + "/share/terminfo")
    src = vim / "src"
    # Vim embeds compiler and linker commands in :version.
    cc = os.path.relpath(common["compiler"](b, "cc", []), src)
    curses = os.path.relpath(target, src)
    b.run(["env", f"CC={cc}", "BUILD_CC=gcc", "AR=ok-ar", "RANLIB=ok-ranlib", "STRIP=ok-strip",
           "PKG_CONFIG=false", "CFLAGS=" + " ".join([*b.flags, "-Os"]), f"CPPFLAGS=-I{curses}/include",
           f"LDFLAGS=-static -Wl,--gc-sections -L{curses}/lib",
           "vim_cv_uname_output=Linux", "vim_cv_uname_r_output=linux", f"vim_cv_uname_m_output={b.arch}",
           "vim_cv_timer_create_works=no", "vim_cv_stat_ignores_slash=no",
           "./configure", "--build=x86_64-pc-linux-gnu", f"--host={b.linux_target}", "--prefix=/usr",
           *CONFIGURE], src)
    b.run(["make", "vim", "COMPILEDBY=ObfuscationOS", f"VIMRCLOC={runtime}", f"VIMRUNTIMEDIR={runtime}"], src)
    files.update(runtime_files(b, vim))
    files.update({"share/licenses/vim/LICENSE": vim / "LICENSE",
                  "share/licenses/vim/" + Path(PATCH).name: b.local(PATCH)})
    if image:
        b.run(["ok-strip", src / "vim"], src)
        files = {"usr/" + name: path for name, path in files.items()}
    else:
        # Include the full diff without reintroducing the drive examples as plain text.
        notice = b.out / (Path(STORE_PATCH).name + ".gz")
        notice.write_bytes(gzip.compress(b.local(STORE_PATCH).read_bytes(), mtime=0))
        files["share/licenses/vim/" + notice.name] = notice
    return {**files, "bin/vim": src / "vim"}


def stage(b, vim, ncurses):
    return build(b, vim, ncurses, image=True)
