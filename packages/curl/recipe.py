import runpy


def build(b, curl, mbedtls, cacert, zlib):
    common = runpy.run_path(b.local("../../lib/ports_common.py"))
    common["libcurl"](b, "curl", curl, mbedtls, zlib, b.local("tls.h"))
    b.run(["make", "-C", "src", "curl"], curl)
    notices = common["notices"]
    return {"bin/curl": curl / "src/curl", "share/cacert.pem": cacert, "share/licenses/cacert/NOTICE": b.local("cacert.NOTICE"),
            **notices("curl", curl, "COPYING"), **notices("mbedtls", mbedtls, "LICENSE"), **notices("zlib", zlib, "LICENSE")}
