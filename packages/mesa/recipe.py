"""Static Gallium with a built-in GBM backend."""
import hashlib
import json
import os
import re
import runpy
import shutil
import subprocess
import tarfile
from pathlib import Path

LIBRARIES = ["EGL", "GLESv1_CM", "GLESv2", "GL", "gbm"]


def hosted_cxx(b):
    if json.loads((b.sdk_root / "manifest.json").read_bytes())["cxx"]:
        return [], [], []
    # The stand-in supplies headers and a static runtime. GCC's own startup
    # objects bracket .ctors and register exception frames on x86_64.
    if b.arch != "x86_64" or not os.getenv("OK_MESA_LIBSTDCXX"):
        raise ValueError("Mesa needs a hosted C++ SDK or OK_MESA_LIBSTDCXX on x86_64")
    root = Path(os.environ["OK_MESA_LIBSTDCXX"]).resolve()
    meta = json.loads((root / "manifest.json").read_bytes())
    if (meta["architecture"] != b.arch or meta["host"] != b.linux_target or
            meta["version"] != "14.2.0" or meta["library_dir"] != "stage/usr/lib"):
        raise ValueError("wrong hosted libstdc++ target")
    # Pin the actual headers and archive, independent of the producer's local paths.
    pins = {key: value for key, value in meta["files"].items()
            if key.startswith("stage/usr/include/") or key.endswith("/libstdc++.a")}
    digest = hashlib.sha256(json.dumps(pins, sort_keys=True).encode()).hexdigest()
    if digest != "f63da9925c6396d50c5023e5b948af723f1506baf10038ca4025487ae0947464":
        raise ValueError("unexpected hosted libstdc++ manifest")
    for name, value in pins.items():
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != value:
            raise ValueError(f"hosted libstdc++ checksum mismatch: {name}")
    inc = root / "stage/usr/include/c++" / meta["version"]
    flags = [f"-I{inc}", f"-I{inc / meta['host']}", "-fexceptions", "-frtti",
             f"-ffile-prefix-map={root}=/usr/src/libstdcxx"]

    def startup(name):
        path = subprocess.check_output(["ok-cc", "-print-file-name=" + name], env=b.env, text=True).strip()
        if not Path(path).is_absolute() or not Path(path).is_file():
            raise ValueError(f"missing GCC startup object: {name}")
        return Path(path)

    return flags, [startup("crtbegin.o")], [root / meta["library_dir"] / "libstdc++.a", startup("crtend.o")]


def configure(b, mesa, libdrm, flags):
    out = b.out
    inc = b.local("include/linux/types.h").parents[1]
    b.local("include/asm/ioctl.h")
    common = [f"-I{inc}", "-ffunction-sections", "-fdata-sections"]
    cross = out / "cross.ini"
    cross.write_text(f"""[binaries]
c = 'ok-cc'
cpp = 'ok-c++'
ar = 'ok-ar'
nm = 'ok-nm'
strip = 'ok-strip'
pkg-config = 'pkg-config'

[host_machine]
system = 'linux'
cpu_family = '{b.arch}'
cpu = '{b.arch}'
endian = 'little'

[properties]
needs_exe_wrapper = true
pkg_config_libdir = '{out}/drm/meson-uninstalled'

[built-in options]
c_args = {common!r}
cpp_args = {common + flags!r}
default_library = 'static'
b_pie = false
""")
    setup = ["meson", "setup", "--cross-file", cross, "--wrap-mode=nofallback", "--prefix=/usr",
             "-Dauto_features=disabled", "-Dbuildtype=minsize", "-Ddebug=false", "-Db_ndebug=true"]
    b.run([*setup, "drm", libdrm, "-Dtests=false"], out)
    b.run(["ninja", "-j5", "-C", "drm", "libdrm.a"], out)
    b.run([*setup, "build", mesa, "-Dplatforms=", "-Dgallium-drivers=virgl,softpipe",
           "-Dvulkan-drivers=", "-Degl=enabled", "-Dgbm=enabled", "-Dglx=disabled",
           "-Dgles1=enabled", "-Dgles2=enabled", "-Dopengl=true", "-Dzlib=disabled", "-Dvideo-codecs="], out)


def compile_mesa(b):
    b.run(["ninja", "-C", "build", "-j5", "src/gallium/targets/dri/libgallium.a",
           *(f"src/lib{lib}.a" for lib in LIBRARIES)], b.out)


def unpack(b, archive):
    # The full release exceeds the SDK tar limit. Keep the directory layout
    # for Meson include_directories, skipping unrelated drivers and links.
    root = archive.name.removesuffix(".tar.xz")
    dest = b.out / "source"
    total = 0
    with tarfile.open(archive, "r|xz") as stream:
        for index, member in enumerate(stream):
            path = Path(member.name)
            if index >= 20000 or not path.parts or path.parts[0] != root or ".." in path.parts:
                raise ValueError(f"invalid Mesa member: {path}")
            if member.issym():
                continue
            if member.isdir():
                (dest / path).mkdir(parents=True, exist_ok=True)
                continue
            rel = path.relative_to(root).as_posix()
            if rel.startswith(("src/intel/", "src/amd/", "src/nouveau/", "src/freedreno/",
                               "src/panfrost/", "src/gallium/drivers/")) and not rel.startswith(
                                   ("src/gallium/drivers/softpipe/", "src/gallium/drivers/virgl/")):
                continue
            total += member.size
            if not member.isfile() or total > 256 * 1024 * 1024:
                raise ValueError(f"invalid Mesa file: {path}")
            target = dest / path
            target.parent.mkdir(parents=True, exist_ok=True)
            with stream.extractfile(member) as src, target.open("xb") as output:
                shutil.copyfileobj(src, output)
            target.chmod(member.mode & 0o755)
            os.utime(target, (int(b.env["SOURCE_DATE_EPOCH"]),) * 2)
    return dest / root


def build(b, mesa, libdrm):
    common = runpy.run_path(b.local("../../lib/ports_common.py"))
    b.env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONHASHSEED="0")
    if b.arch not in ("x86_64", "aarch64"):
        raise ValueError("Mesa currently targets x86_64 and aarch64")
    flags, begin, end = hosted_cxx(b)
    mesa = unpack(b, mesa)
    # libdrm normally rejects even an open DRM fd if its sysfs entry is absent.
    common["patch"](b, libdrm, "patches/drm-nodes.patch")
    # Build archives from Mesa's targets, wire GBM directly to its only backend
    # and use musl's built-in pthreads without the ELF compiler's missing -pthread.
    common["patch"](b, mesa, "patches/static.patch", "patches/builtin-gbm.patch", "patches/musl-threads.patch")
    # Weak references leave recursive mutex setup unresolved in a static musl link.
    common["patch"](b, mesa, "patches/static-mutex.patch")
    # The shader cache on disk is keyed by the build ID, which a static program does not find.
    common["patch"](b, mesa, "patches/virgl-without-build-id.patch")
    configure(b, mesa, libdrm, flags)
    compile_mesa(b)
    return package(b, mesa, libdrm, begin, end)


def libraries(b, mesa, libdrm):
    src = b.out / "build/src"
    files = {f"lib/lib{name}.a": src / f"lib{name}.a" for name in LIBRARIES}
    files["lib/libgallium.a"] = src / "gallium/targets/dri/libgallium.a"
    files["lib/libdrm.a"] = b.out / "drm/libdrm.a"
    files["include/gbm.h"] = mesa / "src/gbm/main/gbm.h"
    for directory in ("EGL", "GLES", "GLES2", "GLES3", "KHR"):
        for header in sorted((mesa / "include" / directory).glob("*.h")):
            files[f"include/{directory}/{header.name}"] = header
    for header in ("gl.h", "glext.h", "glcorearb.h"):
        files["include/GL/" + header] = mesa / "include/GL" / header
    for header in ("xf86drm.h", "xf86drmMode.h", "libsync.h"):
        files["include/" + header] = libdrm / header
    for header in ("drm.h", "drm_mode.h", "drm_fourcc.h", "virtgpu_drm.h"):
        files["include/libdrm/" + header] = libdrm / "include/drm" / header
    for header in ("include/linux/types.h", "include/asm/ioctl.h"):
        files[header] = b.local(header)
    return files


def check(b, mesa, files, begin, end):
    obj = b.compile(b.local("check/triangle.c"), [f"-I{mesa}/include", f"-I{mesa}/src/gbm/main"])
    program = b.out / "mesa-check"
    libs = [files[f"lib/lib{name}.a"] for name in ("EGL", "GLESv2", "gbm", "gallium", "drm")]
    # The ELF toolchain emits .ctors. The SDK script does not KEEP them
    # under --gc-sections, so use the hosted driver's normal static link.
    b.run(["ok-c++", "-static", *begin, obj, "-Wl,--start-group", *libs, "-Wl,--end-group", *end,
           "-o", program], b.out)
    return program


def package(b, mesa, libdrm, begin, end):
    files = libraries(b, mesa, libdrm)
    program = check(b, mesa, files, begin, end)
    # The uncompressed archives alone exceed the store's 32 MiB payload limit.
    bundle = b.out / "mesa-static.tar.xz"
    with tarfile.open(bundle, "w:xz", preset=3, format=tarfile.USTAR_FORMAT) as stream:
        for name, path in sorted(files.items()):
            # The SDK checks the outer payload, so also check inside the compressed kit.
            if path.suffix == ".a":
                data = path.read_bytes()
                if any(os.fsencode(root) in data for root in (b.out, b.sdk_root, Path.cwd(), "/home/", "/media/")):
                    raise ValueError(f"build path in {name}")
            entry = tarfile.TarInfo(name)
            entry.size = path.stat().st_size
            with path.open("rb") as source:
                stream.addfile(entry, source)
    return {"bin/mesa-check": program, "share/mesa/mesa-static.tar.xz": bundle,
            **notices(b, mesa, libdrm)}


def notices(b, mesa, libdrm):
    files = {"share/licenses/mesa/" + name: mesa / "licenses" / name
             for name in ("MIT", "Apache-2.0", "SGI-B-2.0", "BSL-1.0")}
    files["share/licenses/mesa/license.rst"] = mesa / "docs/license.rst"
    files["share/licenses/mesa/BLAKE3"] = mesa / "src/util/blake3/README"
    for name in ("COPYING3", "COPYING.RUNTIME"):
        files["share/licenses/gcc/" + name] = b.sdk_root / "sysroot/usr/share/licenses/gcc" / name

    # Both projects put copyright holders and variant terms in the files
    # themselves. Collect distinct notices from the compiled sources and headers.
    for project, source, build_dir in (("libdrm", libdrm, "drm"), ("mesa", mesa, "build")):
        cwd = b.out / build_dir
        deps = subprocess.check_output(["ninja", "-t", "deps"], cwd=cwd, env=b.env, text=True)
        prefix = os.path.relpath(source, cwd) + "/"
        inputs = {line.strip() for line in deps.splitlines() if line.strip().startswith(prefix)}
        blocks = set()
        for path in inputs:
            with (cwd / path).open("rb") as stream:
                for block in re.findall(rb"/\*.*?\*/", stream.read(8192), re.S):
                    if b"copyright" in block.lower() or b"permission is hereby" in block.lower():
                        blocks.add(block)
        if not blocks:
            raise ValueError(f"missing {project} notices")
        notice = b.out / (project + ".notices")
        notice.write_bytes(b"\n\n".join(sorted(blocks)) + b"\n")
        files[f"share/licenses/{project}/NOTICES"] = notice
    return files
