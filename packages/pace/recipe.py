"""PACE gateway and client on the native ObfuscationOS event queue."""
import base64
from concurrent.futures import ThreadPoolExecutor
import io
import runpy
import shutil
import tarfile

PATCHES = ("0001-musl", "0002-sockets", "0002b-peer-credentials", "0003-event-queue",
           "0004-trust", "0005-stream-credit", "0006-http-get", "0007-multicall")
JOBS = 3

# Mirrors xmake/targets.lua. The HTTP/1 library also owns gateway services.
MODULES = {
    "runtime": "base64 cancellation file_watch io_context io_context_cancellation io_context_io io_context_timers "
               "poller poller_iocp poller_obfuscation poller_uring remote runtime signal sync version",
    "net": "address local net original_destination proxy_protocol relay udp udp_route",
    "http": "authorization body datagram field_compression path_pattern router",
    "dns": "cache configuration connect custom resolver tcp_pipeline wire",
    "http1": "app forward_proxy http1 url ../gateway/app ../gateway/edge ../gateway/observe "
             "../gateway/services ../gateway/upstream",
    "http_client": "client upgrade",
    "websocket": "websocket",
    "crypto": "certificates ciphers ed25519 hashes hpke key_exchange mldsa modp provider",
    "tls": "certificate_compression client_hello config ech fingerprint handshake handshake12 record "
           "server_hello session ticket tls",
    "http2": "hpack http2 native",
    "proxy": "auth chain client connect_ip connect_udp dns gss gss_posix gss_windows protocol quic server "
             "server_request socks4 stream ../http2/url ../http3/url",
    "dns_encrypted": "dot doh doq",
    "quic": "native_engine core/ack_frequency core/ecn core/endpoint core/frame_handlers core/handshake "
            "core/migration core/multipath core/packets core/pmtud core/qlog core/recovery core/streams "
            "transport/handles transport/paths transport/qlog_destinations transport/socket transport/streams "
            "transport/workers native/congestion native/frames native/load_balancer native/parameters "
            "native/protection native/wire",
    "http3": "http3 native qpack",
}
FEATURES = "HTTP1 HTTP_CLIENT WEBSOCKET DNS CRYPTO TLS HTTP2 PROXY DNS_ENCRYPTED DOH DOQ QUIC HTTP3"
PLATFORM = ["-D__OBFUSCATIONOS__=1", "-D__unix__=1", "-U__linux__", "-U__linux", "-Ulinux", "-D_GNU_SOURCE"]
DEFINES = ["-DPACE_HAS_" + name for name in FEATURES.split()]


def build_openssl(b, source, sdk, common, flags, ssl):
    from static_elf import ELF_PROFILES

    # These targets use the width of the target ABI's unsigned long for BIGNUM limbs.
    elf_class, _, _ = ELF_PROFILES[b.arch]
    target = {1: "obfuscation32", 2: "obfuscation64"}[elf_class]
    # Configure embeds CC in buildinf.h. Use a relative driver and musl's POSIX strerror_r.
    driver = common["compiler"](b, "obfuscation-cc", [*flags, "-U_GNU_SOURCE", "-D_BSD_SOURCE", "-D_XOPEN_SOURCE=700"])
    driver.rename(source / driver.name)
    b.run(["perl", "Configure", "--config=" + str(b.local("obfuscation.conf")), target,
           "no-shared", "no-engine", "no-dso", "no-module", "no-tests", "no-apps", "no-asm", "no-async",
           "threads", "--with-rand-seed=getrandom", "--prefix=/usr", f"--openssldir={ssl}",
           "CC=./obfuscation-cc", "AR=ok-ar", "RANLIB=ok-ranlib"], source)
    # Both the object headers and the archive index must be deterministic.
    b.run(["make", f"-j{JOBS}", "ARFLAGS=qcD", "RANLIB=ok-ranlib -D", "build_libs"], source)
    for name in ("libssl.a", "libcrypto.a"):
        shutil.copyfile(source / name, sdk / "lib" / name)
    headers = sdk / "include/openssl"
    headers.mkdir()
    for path in (source / "include/openssl").glob("*.h"):
        shutil.copyfile(path, headers / path.name)


def public_headers(sdk, pace):
    public = sdk / "include/pace"
    public.mkdir()
    for name in [*MODULES, "gateway", "version", "pace"]:
        header = pace / "include/pace" / (name + ".hpp")
        if header.is_file():
            shutil.copyfile(header, public / header.name)
        if header.with_suffix("").is_dir():
            shutil.copytree(header.with_suffix(""), public / name)
    (sdk / "pace.flags").write_text("\n".join(["-std=c++20", *PLATFORM, *DEFINES]) + "\n")


def development_files(b, sdk):
    from release_paths import check_paths

    # Headers exceed the store entry limit. Base64 avoids drive path lookalikes in compressed data.
    archive = b.out / "sdk.tar.xz"
    with tarfile.open(archive, "w:xz", format=tarfile.GNU_FORMAT) as tar:
        for path in sorted(sdk.rglob("*")):
            if path.is_file():
                info = tarfile.TarInfo(path.relative_to(sdk).as_posix())
                data = path.read_bytes()
                check_paths(info.name, data, [b.out, b.sdk_root])
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
    encoded = b.out / "sdk.tar.xz.b64"
    encoded.write_bytes(base64.b64encode(archive.read_bytes()))
    return encoded


def build(b, pace, openssl, zlib, tomlplusplus, cacert, doctest):
    b.local("package.py")
    common = runpy.run_path(b.local("../../lib/ports_common.py"))
    # Select native socket and queue operations, pin trust, clamp QUIC credit and share the client ELF.
    common["patch"](b, pace, *(f"patches/{name}.patch" for name in PATCHES), fuzz=0)
    ssl = common["prefix"]("pace") + "/ssl"
    sdk = b.out / "sdk"
    include, lib = sdk / "include", sdk / "lib"
    include.mkdir(parents=True)
    lib.mkdir()
    # Keep assertion source names in the same virtual tree for the executable and development archives.
    flags = ["-Os", "-ffunction-sections", "-fdata-sections", *PLATFORM, "-U__unix",
             "-UOK_GUI_NATIVE", "-UOK_GUI_SERVER_FRAME", f"-ffile-prefix-map={b.out}=/build/0/.codex-tmp/reference"]
    build_openssl(b, openssl, sdk, common, flags, ssl)
    public_headers(sdk, pace)

    def compile_one(source, name, extra):
        obj = b.out / (name + ".o")
        compiler = ["ok-c++", "-std=c++20"] if source.suffix == ".cpp" else ["ok-cc", "-std=gnu11"]
        b.run([*compiler, *flags, "-I", include, *extra, "-c", source, "-o", obj], b.out)
        return obj

    def archive(name, objects):
        b.run(["ok-ar", "rcsD", lib / f"lib{name}.a", *objects], b.out)

    for name in ("zlib.h", "zconf.h"):
        shutil.copyfile(zlib / name, include / name)
    names = "adler32 compress crc32 deflate gzclose gzlib gzread gzwrite infback inffast inflate inftrees trees uncompr zutil"
    archive("z", [compile_one(zlib / (n + ".c"), n, ["-DHAVE_UNISTD_H"]) for n in names.split()])

    vendor = pace / "src/crypto/vendor"
    portable = ["-DBLAKE3_NO_" + cpu for cpu in ("SSE2", "SSE41", "AVX2", "AVX512")]
    portable.append("-DBLAKE3_USE_NEON=0")
    sources = [vendor / "blake3" / (n + ".c") for n in ("blake3", "blake3_dispatch", "blake3_portable")]
    sources.append(vendor / "bearssl/modpow.c")
    crypto = [compile_one(path, path.stem, portable) for path in sources]
    private = {"crypto": [f'-DPACE_CA_BUNDLE="{ssl}/cert.pem"'],
               "tls": ["-DPACE_TLS_ZLIB", "-DPACE_TLS_CERTIFICATE_CODECS=1"],
               "dns_encrypted": ["-DPACE_DOH_HTTP2"]}
    src = pace / "src"
    with ThreadPoolExecutor(JOBS) as pool:
        modules = {}
        for module, names in MODULES.items():
            extra = [*DEFINES, *private.get(module, []), "-I", src]
            modules[module] = []
            for name in names.split():
                path = (src / module / (name + ".cpp")).resolve()
                stem = "_".join(path.relative_to(src).with_suffix("").parts)
                modules[module].append(pool.submit(compile_one, path, stem, extra))
        for module, tasks in modules.items():
            objects = crypto if module == "crypto" else []
            archive("pace_" + module, [*objects, *(task.result() for task in tasks)])

    app = pace / "apps/paced"
    extra = [*DEFINES, "-I", tomlplusplus / "include", "-DPACED_INCLUDE_CLIENT"]
    objects = [compile_one(app / (n + ".cpp"), n, extra) for n in ("main", "observe")]
    objects.append(compile_one(pace / "examples/tutorial_http_client.cpp", "get", [*DEFINES, "-Dmain=pace_get"]))
    program = b.out / "paced"
    # OpenSSL's weak reference alone does not pull getentropy out of static libc.
    b.run(["ok-c++", "-static", "-Wl,--gc-sections", *objects, "-Wl,-u,getentropy", *sorted(lib.glob("*.a")),
           "-o", program], b.out)
    notices = common["notices"]
    licenses = b.sdk_root / "sysroot/usr/share/licenses"
    return {"bin/paced": program, "bin/pace-get": "paced", "ssl/cert.pem": cacert,
            "share/pace/static.toml": app / "static.toml", "share/pace/public/index.html": app / "public/index.html",
            "share/pace/sdk.tar.xz.b64": development_files(b, sdk),
            "share/licenses/pace/LICENSE.txt": vendor / "bearssl/LICENSE.txt",
            "share/licenses/pace/LICENSE-CC0": vendor / "blake3/LICENSE-CC0",
            "share/licenses/pace/content_hash.hpp": src / "gateway/content_hash.hpp",
            "share/licenses/cacert/NOTICE": b.local("cacert.NOTICE"),
            **notices("pace", pace, "LICENSE"), **notices("openssl", openssl, "LICENSE.txt"),
            **notices("tomlplusplus", tomlplusplus, "LICENSE"), **notices("doctest", doctest, "LICENSE.txt"),
            **notices("zlib", zlib, "LICENSE"), **notices("ObfuscationOS", licenses / "ObfuscationOS", "LICENSE"),
            **notices("libstdcxx", licenses / "libstdcxx", "COPYING3", "COPYING.RUNTIME")}
