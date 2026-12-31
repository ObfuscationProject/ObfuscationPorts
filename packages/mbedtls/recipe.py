import runpy
import tarfile


def build(b, mbedtls, cacert):
    common = runpy.run_path(b.local("../../lib/ports_common.py"))
    net, proto = b.sdk_root / "apps/net", b.sdk_root / "lib/netproto"
    config = b.local("store_config.h")
    flags = [f"-I{config.parent}", f'-DMBEDTLS_USER_CONFIG_FILE="{config.name}"']
    libraries = common["mbedtls"](b, mbedtls, flags)
    library = mbedtls / "library"
    flags += [f"-I{mbedtls}/include", f"-I{net}", f"-I{proto}/include"]
    b.run(["ok-ar", "rcsD", libraries[-1], b.compile(b.local("store_entropy.c"), flags)], library)
    for path in libraries:
        b.run(["ok-strip", "--strip-debug", "--enable-deterministic-archives", path], library)
    sources = [b.local("https-fetch.c"), net / "net.c", *(proto / "src" / name for name in ("text.c", "dns.c", "http.c"))]
    fetch = b.program("https-fetch", [*(b.compile(path, flags) for path in sources), *libraries])

    # Some PSA header names exceed the package format's component limit.
    headers = b.out / "headers.tar"
    with tarfile.open(headers, "w") as output:
        for path in [*sorted((mbedtls / "include").glob("*/*.h")), config]:
            name = path.name if path == config else path.relative_to(mbedtls / "include").as_posix()
            info = tarfile.TarInfo(name)
            info.size = path.stat().st_size
            with path.open("rb") as stream:
                output.addfile(info, stream)
    files = {f"lib/{path.name}": path for path in libraries}
    files |= {"bin/https-fetch": fetch, "include/headers.tar": headers, "share/cacert.pem": cacert,
              "share/licenses/cacert/NOTICE": b.local("cacert.NOTICE"),
              "share/licenses/https-fetch/LICENSE": b.local("LICENSE")}
    for directory in [mbedtls, *sorted((mbedtls / "3rdparty").glob("*"))]:
        for path in sorted(directory.glob("*")):
            if path.is_file() and path.name.startswith(("LICENSE", "NOTICE", "COPYING")):
                name = "mbedtls" if directory == mbedtls else directory.name
                files[f"share/licenses/{name}/{path.name}"] = path
    return files
