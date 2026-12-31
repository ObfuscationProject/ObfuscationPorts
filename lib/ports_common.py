"""Build steps that several recipes share. Load it with `b.local`, so that the build record names it."""
import shlex

TERMINALS = ("vt100", "xterm", "xterm-256color")
MULTIPLEXED = ("screen", "screen-256color", "tmux", "tmux-256color")


def prefix(name):
    """Where the store keeps the active version of a package."""
    return f"/var/pkg/store/{name}/cur/files"


def compiler(b, name, flags):
    """ok-cc with fixed extra flags, for makefiles that take one word as the compiler."""
    path = b.out / name
    path.write_text("#!/bin/sh\nexec " + shlex.join(["ok-cc", *map(str, flags)]) + ' "$@"\n')
    path.chmod(0o755)
    return path


def configure(b, source, *options, cc="ok-cc", cppflags="", ldflags="", variables=()):
    # The config.sub of older releases predates LoongArch.
    if b.linux_target.startswith("loongarch64") and source.name.startswith(("tmux-", "libevent-")):
        variables = (*variables, "ac_cv_host=loongarch64-unknown-linux-musl")
    b.run(["env", f"CC={cc}", "AR=ok-ar", "RANLIB=ok-ranlib", "NM=ok-nm", "STRIP=ok-strip", "PKG_CONFIG=false",
           "CFLAGS=" + " ".join(b.flags), f"CPPFLAGS={cppflags}", f"LDFLAGS=-static -Wl,--gc-sections {ldflags}",
           *variables, "./configure", "--build=x86_64-pc-linux-gnu", f"--host={b.linux_target}", "--prefix=/usr",
           *options], source)


def patch(b, source, *names, fuzz=None):
    options = [] if fuzz is None else [f"--fuzz={fuzz}"]
    for name in names:
        b.run(["patch", "-p1", "--forward", "--batch", "--no-backup-if-mismatch", *options,
               "-d", source, "-i", b.local(name)], b.out)


def notices(name, source, *files):
    return {f"share/licenses/{name}/{file}": source / file for file in files}


def ncurses(b, source, terminfo, terminals=TERMINALS):
    """Static ncursesw that looks for its descriptions in `terminfo`, and those descriptions."""
    host, target, info = (b.out / name for name in ("host", "target", "terminfo"))
    for directory in (host, target, info):
        directory.mkdir()
    options = ["--without-shared", "--without-debug", "--without-ada", "--without-cxx",
               "--without-cxx-binding", "--without-tests", "--without-manpages", "--enable-widec"]
    # Only the build machine runs tic. Both builds use the same terminal descriptions.
    b.run([source / "configure", *options], host)
    b.run(["make", "-C", "include"], host)
    b.run(["make", "-C", "progs", "tic"], host)
    b.run([host / "progs/tic", "-o", info, "-e", ",".join(terminals), source / "misc/terminfo.src"], host)
    b.run([host / "progs/tic", "-x", "-o", info, b.sdk_root / "apps/gui/terminal/wlterm.terminfo"], host)

    b.run(["env", "CC=ok-cc", "BUILD_CC=gcc", "AR=ok-ar", "RANLIB=ok-ranlib", "STRIP=ok-strip",
           "CFLAGS=" + " ".join(b.flags), "PKG_CONFIG=false", source / "configure", "--build=x86_64-pc-linux-gnu",
           f"--host={b.linux_target}", "--prefix=/usr", *options, "--with-build-cc=gcc", "--without-progs",
           "--without-dlsym", "--without-gpm", "--without-sysmouse", "--disable-home-terminfo",
           f"--with-default-terminfo-dir={terminfo}", f"--with-terminfo-dirs={terminfo}"], target)
    b.run(["make", "-C", "include"], target)
    b.run(["make", "-C", "ncurses"], target)
    if not (target / "lib/libncursesw.a").is_file():
        raise ValueError("missing static ncursesw")
    files = notices("ncurses", source, "COPYING")
    for name in (*terminals, "wlterm-256color"):
        entry = info / name[0] / name
        if entry.read_bytes()[:2] not in (b"\x1a\x01", b"\x1e\x02"):
            raise ValueError(f"invalid terminfo entry for {name}")
        files[f"share/terminfo/{name[0]}/{name}"] = entry
    return target, files


def terminal(b, name, source, curses, *options, includes=(), variables=(), make=()):
    """An autoconf program on static ncursesw."""
    target, files = ncurses(b, curses, prefix(name) + "/share/terminfo", TERMINALS + MULTIPLEXED)
    if name != "less":
        (target / "include/ncurses.h").symlink_to("curses.h")
    flags = " ".join(f"-I{path}" for path in (target / "include", *includes))
    configure(b, source, *options, cppflags=flags, ldflags=f"-L{target}/lib",
              variables=[item.replace("@CURSES@", flags) for item in variables])
    b.run(["make", *make, name], source)
    return {**files, "bin/" + name: source / name}


def mbedtls(b, source, flags):
    """Static Mbed TLS with the caller's configuration."""
    b.run(["make", "static", f"CC={compiler(b, 'mbedtls-cc', flags)}", "AR=ok-ar", "ARFLAGS=rcsD",
           "CFLAGS=" + " ".join(b.flags)], source / "library")
    return [source / "library" / name for name in ("libmbedtls.a", "libmbedx509.a", "libmbedcrypto.a")]


def libcurl(b, name, source, tls, zlib, config):
    """Static libcurl for the package `name`, which must bring share/cacert.pem. Returns the link inputs."""
    flags = [f"-I{config.parent}", f'-DMBEDTLS_USER_CONFIG_FILE="{config.name}"']
    libraries = mbedtls(b, tls, flags)
    b.run(["env", "CC=ok-cc", "AR=ok-ar", "RANLIB=ok-ranlib", "CFLAGS=" + " ".join(b.flags),
           "./configure", "--static"], zlib)
    b.run(["make", "libz.a"], zlib)
    configure(b, source, "--disable-shared", "--enable-static", "--with-mbedtls", "--with-zlib",
              "--without-libpsl", "--without-libidn2", "--without-libssh2", "--without-nghttp2",
              "--without-brotli", "--without-zstd", "--disable-ldap", "--disable-ldaps", "--disable-docs",
              "--disable-manual", "--disable-threaded-resolver", "--without-ca-path",
              f"--with-ca-bundle={prefix(name)}/share/cacert.pem", cc=compiler(b, "curl-cc", flags),
              cppflags=f"-I{tls}/include -I{zlib}", ldflags=f"-L{tls}/library -L{zlib}")
    b.run(["make", "-C", "lib", "libcurl.la"], source)
    return [source / "lib/.libs/libcurl.a", *libraries, zlib / "libz.a"]
