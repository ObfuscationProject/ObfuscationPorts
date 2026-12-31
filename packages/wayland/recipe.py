"""Static libraries and public protocols for the Wayland desktop."""
import json
from pathlib import Path
import re
import runpy
import xml.etree.ElementTree as ET

BIG_ENDIAN = {"mips", "mips64", "ppc"}
LP64 = {"x86_64", "aarch64", "rv64", "loongarch64", "mips64"}

WAYLAND_UTIL = ["src/wayland-util.c"]
WAYLAND_PRIVATE = ["src/connection.c", "src/wayland-os.c"]
WAYLAND_SERVER = ["src/wayland-server.c", "src/wayland-shm.c", "src/event-loop.c"]
WAYLAND_CLIENT = ["src/wayland-client.c"]
PIXMAN = ["pixman.c", "pixman-access.c", "pixman-access-accessors.c", "pixman-arm.c", "pixman-bits-image.c",
          "pixman-combine32.c", "pixman-combine-float.c", "pixman-conical-gradient.c", "pixman-edge.c",
          "pixman-edge-accessors.c", "pixman-fast-path.c", "pixman-filter.c", "pixman-glyph.c", "pixman-general.c",
          "pixman-gradient-walker.c", "pixman-image.c", "pixman-implementation.c", "pixman-linear-gradient.c",
          "pixman-matrix.c", "pixman-mips.c", "pixman-noop.c", "pixman-ppc.c", "pixman-radial-gradient.c",
          "pixman-region16.c", "pixman-region32.c", "pixman-region64f.c", "pixman-riscv.c", "pixman-solid-fill.c",
          "pixman-timer.c", "pixman-trap.c", "pixman-utils.c", "pixman-x86.c"]
# libxkbcommon's libxkbcommon_sources (meson.build), the generated parser added at build.
XKBCOMMON = ["src/compose/parser.c", "src/compose/paths.c", "src/compose/state.c", "src/compose/table.c",
             "src/xkbcomp/action.c", "src/xkbcomp/ast-build.c", "src/xkbcomp/compat.c", "src/xkbcomp/expr.c",
             "src/xkbcomp/include.c", "src/xkbcomp/keycodes.c", "src/xkbcomp/keymap.c", "src/xkbcomp/keymap-dump.c",
             "src/xkbcomp/keywords.c", "src/xkbcomp/rules.c", "src/xkbcomp/scanner.c", "src/xkbcomp/symbols.c",
             "src/xkbcomp/types.c", "src/xkbcomp/vmod.c", "src/xkbcomp/xkbcomp.c", "src/atom.c", "src/context.c",
             "src/context-priv.c", "src/keysym.c", "src/keysym-utf.c", "src/keymap.c", "src/keymap-priv.c",
             "src/state.c", "src/text.c", "src/utf8.c", "src/utils.c"]
XKBCOMMON_CFLAGS = ["-std=c11", "-O2", "-fvisibility=hidden", "-Wno-unused-parameter", "-Wno-missing-field-initializers"]
# The boot archive has room for only the transitive includes of the US keymap.
SYMBOLS = {"pc": ("pc105",), "us": ("basic",), "inet": ("evdev",),
           "keypad": ("x11", "operators"), "srvr_ctrl": ("fkey2vt",)}
STAGED_XKB = ["compat/accessx", "compat/basic", "compat/caps", "compat/complete", "compat/iso9995", "compat/ledcaps",
              "compat/lednum", "compat/ledscroll", "compat/level5", "compat/misc", "compat/mousekeys",
              "compat/xfree86", "keycodes/aliases", "keycodes/evdev", *("symbols/" + name for name in SYMBOLS),
              "types/basic", "types/complete", "types/extra", "types/iso9995",
              "types/level5", "types/mousekeys", "types/numpad", "types/pc"]

WAYLAND_CFLAGS = ["-std=c99", "-D_POSIX_C_SOURCE=200809L", "-O2", "-fvisibility=hidden", "-Wno-unused-parameter"]
PIXMAN_CFLAGS = ["-std=gnu99", "-DHAVE_CONFIG_H", "-O2", "-fno-strict-aliasing", "-Wno-unused-parameter"]


def wayland_config(version: str) -> str:
    # Values for musl and glibc alike. wl_shm grows pools with mremap
    # (MREMAP_MAYMOVE), which the kernel's Linux personality implements.
    return "\n".join([
        '#define PACKAGE "wayland"', f'#define PACKAGE_VERSION "{version}"',
        "#define HAVE_ACCEPT4 1", "#define HAVE_MKOSTEMP 1", "#define HAVE_POSIX_FALLOCATE 1",
        "#define HAVE_MEMFD_CREATE 1", "#define HAVE_MREMAP 1", "#define HAVE_STRNDUP 1", "#define HAVE_XUCRED_CR_PID 0",
        "#define HAVE_BROKEN_MSG_CMSG_CLOEXEC 0", ""])


def pixman_config(arch: str) -> str:
    big = arch in BIG_ENDIAN
    long_size = 8 if arch in LP64 else 4
    # No TOOLCHAIN_SUPPORTS_ATTRIBUTE_CONSTRUCTOR: the freestanding *-elf GCCs
    # put constructors in .ctors, which musl never runs; pixman then chooses
    # its implementation lazily (pixman-private.h, get_implementation).
    lines = ['#define PACKAGE "pixman"', "#define HAVE_PTHREADS 1", "#define TLS __thread",
             "#define HAVE_BUILTIN_CLZ 1", f"#define SIZEOF_LONG {long_size}"]
    if big:
        lines.append("#define WORDS_BIGENDIAN 1")
    return "\n".join(lines + [""])


def xkbcommon_config(version: str) -> str:
    # musl and glibc alike; paths are the distribution's (the compositor
    # names its include path explicitly). No HAVE_MMAP: keymap files are read
    # with stdio, as the kernel refuses fstat of boot-archive files.
    return "\n".join([
        "#define _GNU_SOURCE 1", "#define EXIT_INVALID_USAGE 2", f'#define LIBXKBCOMMON_VERSION "{version}"',
        '#define LIBXKBCOMMON_TOOL_PATH "/usr/libexec/xkbcommon"', '#define DFLT_XKB_CONFIG_ROOT "/usr/share/X11/xkb"',
        '#define DFLT_XKB_CONFIG_EXTRA_PATH "/etc/xkb"', '#define XLOCALEDIR "/usr/share/X11/locale"',
        '#define DEFAULT_XKB_RULES "evdev"', '#define DEFAULT_XKB_MODEL "pc105"', '#define DEFAULT_XKB_LAYOUT "us"',
        "#define DEFAULT_XKB_VARIANT NULL", "#define DEFAULT_XKB_OPTIONS NULL", "#define HAVE_UNISTD_H 1",
        "#define HAVE___BUILTIN_EXPECT 1", "#define HAVE_EACCESS 1", "#define HAVE_EUIDACCESS 1",
        "#define HAVE_MKOSTEMP 1", "#define HAVE_POSIX_FALLOCATE 1", "#define HAVE_STRNDUP 1", "#define HAVE_ASPRINTF 1",
        "#define HAVE_VASPRINTF 1", "#define HAVE_SECURE_GETENV 1", ""])


def symbol_subset(source: Path) -> bytes:
    # In the pinned files only top-level sections close at column zero.
    data = source.read_bytes()
    sections = [b"// ObfuscationOS retains only the sections used by the US keymap.\n"]
    if source.name == "inet":
        sections.append(data.split(b"\n\n", 1)[0] + b"\n")
    for name in SYMBOLS[source.name]:
        pattern = rb'^[a-z0-9_ ]+\nxkb_symbols "' + name.encode() + rb'" \{.*?^\};\n'
        matches = re.findall(pattern, data, re.M | re.S)
        if len(matches) != 1:
            raise ValueError(f"expected one xkb section {source.name}({name})")
        sections.append(matches[0])
    return b"\n".join(sections)


def substitute(template: Path, values: dict[str, str]) -> str:
    text = template.read_text()
    for key, value in values.items():
        text = text.replace(f"@{key}@", value)
    if "@" in "".join(line for line in text.splitlines() if line.startswith("#define")):
        raise ValueError(f"unsubstituted value in {template.name}")
    return text


def protocols(b, wayland, upstream, generated):
    scanner = b.out / "wayland-scanner"
    src = wayland / "src"
    b.run(["cc", "-std=c99", "-D_POSIX_C_SOURCE=200809L", "-Werror=implicit-function-declaration", "-O2",
           "-DHAVE_LIBXML=0", "-include", wayland / "config.h", f"-I{generated}", f"-I{src}",
           src / "scanner.c", src / "wayland-util.c", "-lexpat", "-o", scanner], b.out)
    files = {}
    notices = []
    for xml in (wayland / "protocol/wayland.xml", upstream / "stable/xdg-shell/xdg-shell.xml",
                upstream / "unstable/xdg-decoration/xdg-decoration-unstable-v1.xml",
                upstream / "unstable/text-input/text-input-unstable-v3.xml"):
        core = xml.stem == "wayland"
        for side in ("server", "client"):
            header = generated / f"{xml.stem}-{side}-protocol.h"
            b.run([scanner, "-s", side + "-header", xml, header], b.out)
            files["include/" + header.name] = header
        code = generated / f"{xml.stem}-protocol.c"
        b.run([scanner, "-s", "public-code" if core else "private-code", xml, code], b.out)
        files["generated/" + code.name] = code

        # The bridge embeds a combined notice. Its producer also pins each XML notice separately.
        blocks = ET.parse(xml).findall("copyright")
        if not blocks or any(not block.text for block in blocks):
            raise ValueError(f"missing protocol copyright: {xml}")
        notice = generated / (xml.name + ".txt")
        text = "\n".join(block.text.strip() for block in blocks) + "\n"
        notice.write_text(text)
        owner = "wayland" if core else "wayland-protocols"
        files[f"share/licenses/{owner}/{notice.name}"] = notice
        notices.extend([xml.name + "\n", text])
    combined = generated / "NOTICES"
    combined.write_text("".join(notices))
    files["share/licenses/wayland-protocols/NOTICES"] = combined
    return files


def libraries(b, trees, gen, ft):
    wayland, pixman, xkb = trees["wayland"], trees["pixman"] / "pixman", trees["libxkbcommon"]
    flags = ["-g"] if b.mode == "debug" else ["-ffunction-sections", "-fdata-sections"]
    # Keep assertion strings on the same virtual paths as the system compiler.
    flags.append(f"-ffile-prefix-map={wayland.parent}=/usr/src/build/work/src")

    def objects(sources, options, includes):
        result = []
        stems = [s.stem for s in sources]
        for source in sources:
            # Distinguish libxkbcommon's parsers, keymaps and state machines.
            stem = source.stem if stems.count(source.stem) == 1 else f"{source.parent.name}-{source.stem}"
            obj = b.out / (stem + ".o")
            if obj.exists():
                raise ValueError(f"duplicate object: {obj}")
            b.run(["ok-cc", *flags, *options, *(f"-I{p}" for p in includes), "-c", source, "-o", obj], b.out)
            result.append(obj)
        return result

    files = {}

    def archive(name, members):
        # Keep debug info and member order. The SDK's b.library strips the archive.
        target = b.out / name
        b.run(["ok-ar", "rcsD", target, *members], b.out)
        files["lib/" + name] = target

    winc = [gen, wayland / "src", wayland]
    common = objects([gen / "wayland-protocol.c", *(wayland / s for s in WAYLAND_PRIVATE + WAYLAND_UTIL)],
                     WAYLAND_CFLAGS, winc)
    for side, sources in (("server", WAYLAND_SERVER), ("client", WAYLAND_CLIENT)):
        archive(f"libwayland-{side}.a", objects([wayland / s for s in sources], WAYLAND_CFLAGS, winc) + common)
    archive("libpixman-1.a", objects([pixman / s for s in PIXMAN], PIXMAN_CFLAGS, [gen / "pixman", pixman]))
    archive("libxkbcommon.a", objects([xkb / s for s in XKBCOMMON] + [gen / "xkbcommon/parser.c"],
                                     XKBCOMMON_CFLAGS + ["-include", gen / "xkbcommon/config.h"],
                                     [gen / "xkbcommon", xkb, xkb / "include", xkb / "src", xkb / "src/xkbcomp"]))
    archive("libfreetype.a", objects([trees["freetype"] / s for s in ft["SOURCES"]], ft["CFLAGS"],
                                    [gen, trees["freetype"] / "include"]))
    return files


def configure(b, trees, gen, ft):
    versions = {pin["name"]: pin["version"] for pin in json.loads(b.local("app.json").read_bytes())["archives"]}
    files = {}
    (gen / "pixman").mkdir(parents=True)
    for name, directory, dest in (("wayland", "src", gen), ("pixman", "pixman", gen / "pixman")):
        version = versions[name]
        prefix = name.upper() + "_VERSION"
        values = {prefix + "_" + k: v for k, v in zip(("MAJOR", "MINOR", "MICRO"), version.split("."), strict=True)}
        header = dest / f"{name}-version.h"
        header.write_text(substitute(trees[name] / directory / (header.name + ".in"), {**values, prefix: version}))
        files["include/" + header.name] = header
    (trees["wayland"] / "config.h").write_text(wayland_config(versions["wayland"]))
    (gen / "pixman/pixman-config.h").write_text(pixman_config(b.arch))
    (gen / "xkbcommon").mkdir()
    (gen / "xkbcommon/config.h").write_text(xkbcommon_config(versions["libxkbcommon"]))
    b.run(["bison", f"--defines={gen}/xkbcommon/parser.h", "-o", gen / "xkbcommon/parser.c",
           "-p", "_xkbcommon_", trees["libxkbcommon"] / "src/xkbcomp/parser.y"], b.out)
    ft["config"](trees["freetype"], gen)
    return files


def public_headers(trees, gen):
    files = {}
    for name in ("wayland-util.h", "wayland-server.h", "wayland-server-core.h", "wayland-client.h",
                 "wayland-client-core.h"):
        files["include/" + name] = trees["wayland"] / "src" / name
    files["include/pixman.h"] = trees["pixman"] / "pixman/pixman.h"
    for name in ("xkbcommon", "xkbcommon-compat", "xkbcommon-compose", "xkbcommon-keysyms", "xkbcommon-names"):
        path = f"include/xkbcommon/{name}.h"
        files[path] = trees["libxkbcommon"] / path
    include = trees["freetype"] / "include"
    for pattern in ("ft2build.h", "freetype/*.h", "freetype/config/*.h"):
        for path in sorted(include.glob(pattern)):
            relative = path.relative_to(include)
            override = gen / relative
            files["include/" + relative.as_posix()] = override if override.is_file() else path
    return files


def stage(b, **trees):
    common = runpy.run_path(b.local("../../lib/ports_common.py"))
    ft = runpy.run_path(b.local("freetype.py"))
    # Dispatch without libffi and avoid spending two descriptors on each event source.
    common["patch"](b, trees["wayland"], "patches/0001-connection-invoke-without-libffi.patch",
                    "patches/0002-event-loop-no-duplicate-descriptor.patch")
    # Boot archive directories can be opened even when stat is unsupported.
    common["patch"](b, trees["libxkbcommon"], "patches/0001-include-path-without-stat.patch")

    gen = b.out / "generated"
    files = configure(b, trees, gen, ft)
    files.update(protocols(b, trees["wayland"], trees["wayland-protocols"], gen))
    files.update(libraries(b, trees, gen, ft))
    files.update(public_headers(trees, gen))

    for relative in STAGED_XKB:
        path = trees["xkeyboard-config"] / relative
        if relative.startswith("symbols/"):
            subset = gen / path.name
            subset.write_bytes(symbol_subset(path))
            path = subset
        files["share/X11/xkb/" + relative] = path

    for name, tree in trees.items():
        if name != "wayland-protocols":
            files[f"share/licenses/{name}/NOTICES"] = b.local("notices/" + name)
        license_file = {"libxkbcommon": "LICENSE", "freetype": "LICENSE.TXT"}.get(name, "COPYING")
        files.update(common["notices"](name, tree, license_file))
    files["share/licenses/freetype/FTL.TXT"] = trees["freetype"] / "docs/FTL.TXT"
    return files
