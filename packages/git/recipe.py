import runpy


def build(b, git, curl, mbedtls, cacert, zlib):
    common = runpy.run_path(b.local("../../lib/ports_common.py"))
    libraries = common["libcurl"](b, "git", curl, mbedtls, zlib, b.local("../curl/tls.h"))
    root = common["prefix"]("git")
    b.run(["make", "git", "git-remote-http", f"prefix={root}", f"gitexecdir={root}/libexec",
           "CC=ok-cc", "AR=ok-ar", "CFLAGS=" + " ".join(b.flags),
           f"CPPFLAGS=-I{zlib}", f"LDFLAGS=-static -Wl,--gc-sections -L{zlib}",
           "CURL_CONFIG=false", f"CURL_CFLAGS=-I{curl}/include", "CURL_LDFLAGS=" + " ".join(map(str, libraries)),
           "NO_REGEX=1", "NO_OPENSSL=1", "NO_EXPAT=1", "NO_GETTEXT=1", "NO_PERL=1", "NO_PYTHON=1", "NO_TCLTK=1",
           "NO_STRLCPY=", "HAVE_SYNC_FILE_RANGE=", "uname_S=Linux", "uname_R=musl",
           "HOST_CPU=" + b.linux_target.split("-")[0]], git)
    files = {"bin/git": git / "git", "libexec/git-remote-http": git / "git-remote-http",
             "libexec/git-remote-https": "git-remote-http",
             "share/git-core/templates/description": git / "templates/description", "share/cacert.pem": cacert}
    for helper in ("upload-pack", "receive-pack", "upload-archive"):
        files["libexec/git-" + helper] = "../bin/git"
    # Git is GPL-2.0 only, so the package takes that side of Mbed TLS's dual licence.
    notices = common["notices"]
    files |= {"share/licenses/git/sha1dc.txt": git / "sha1dc/LICENSE.txt",
              "share/licenses/git/reftable.txt": git / "reftable/LICENSE",
              "share/licenses/git/NOTICES": b.local("NOTICES"), "share/licenses/git/LGPL-2.1": b.local("LGPL-2.1"),
              "share/licenses/cacert/NOTICE": b.local("../curl/cacert.NOTICE")}
    return {**files, **notices("git", git, "COPYING"), **notices("curl", curl, "COPYING"),
            **notices("mbedtls", mbedtls, "LICENSE"), **notices("zlib", zlib, "LICENSE")}
