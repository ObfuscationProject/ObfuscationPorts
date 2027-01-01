# NetSurf 3.11

Use the static application SDK and SysToolchain for the selected architecture
as described in the [ports manual](../../README.md). The framebuffer frontend
is a direct client of the kernel's version 3 window service. It needs neither
a Wayland server nor a native GUI toolkit.

```sh
nice -n 10 python3 scripts/ports.py check
nice -n 10 python3 scripts/ports.py build netsurf --arch x86_64 --archives "$ARCHIVES" --out "$OUT"
"$OUT/bin/netsurf" --version
```

The release profiles are x86_64, aarch64, arm32, i386, rv64, rv32,
mips64, ppc, loongarch64 and mips. Use the compiler pinned by each SDK.
PowerPC also needs the matching Clang frontend in `OK_APP_PPC_CLANG`.
The MIPS SDKs warn about mixed abicalls settings in startup and musl
objects. Both pass the qemu-user version and drawing checks.

Supply all eight inputs in `app.json`.
The host toolbar converter uses the pinned libpng and host zlib. The target
uses private pkg-config files and the pinned zlib 1.3.1 for both libpng and
libcurl. The curl recipe supplies its Mbed TLS configuration and CA pins.

The JPEG build generates its configuration from the pinned templates and
compiles only portable C common and decoder sources, including the precision
variants required by the dispatcher. It uses neither CMake nor SIMD.
The host helper `../wayland/freetype.py` selects FreeType source files only.

`window.h` holds the program's part of the kernel's `ok/uapi/window.h` and
keeps its licence, MPL-2.0. The port keeps its own copy because older SDKs
carry the header under other terms. Every build compiles assertions for record
sizes, member offsets, member sizes and numeric values against the target
application SDK. Use the full kernel SDK to check the reset event as well.
The program SDK omits that definition.

```sh
nice -n 10 python3 packages/netsurf/check_window.py --full "$KERNEL_SDK/include"
```

## Installation and use

Install from a signed store in the desktop terminal.

```sh
admin pkg install netsurf
pkg verify netsurf
```

Choose NetSurf from the launcher or run `netsurf` from the terminal.
Clear the address field with Ctrl+U. Type the scheme and address and press
Enter. The bundled Mozilla roots are in the active package's
`share/cacert.pem`. Certificate errors stop navigation. The test fixture
can select a different trust bundle with `--ca_bundle=/etc/test.pem`.

The compositor supplies the frame and buttons. The service handles moving
and resizing. A private drawing buffer feeds two mapped XRGB buffers.
The client reports damage, waits for a release before reusing a buffer
and accepts coalesced configure events.
The surface accepts sizes from 300 × 200 up to 2,097,152 pixels with a
maximum edge of 8192. The fixed US keyboard mapping supports text, Shift,
Ctrl, navigation and editing keys. Held printable and navigation keys repeat after a delay.
Mouse buttons and vertical wheel events go through the framebuffer toolkit. The desktop's Noto Sans and Noto
Sans Mono CJK SC subsets supply Latin and Chinese glyphs.

Use Ctrl+C and Ctrl+X for the entire address or a selection in a form,
Ctrl+C for selected page text and Ctrl+V to paste into the focused field.
The address editor uses UTF-8 byte offsets and
rejects multiline pastes. Clipboard ioctls accept UTF-8 plain text
up to 16 KiB. Paste checks the item number and length again after the copy.

With the session pinyin engine running, focus
the address or a text field, press Ctrl+Space and type `nihao`. Press
Space to commit the first candidate. Ctrl+Space switches back to direct
input. The preedit is drawn on the presented image at the reported caret.
Only committed text reaches the editor. No surrounding text is shared,
and password controls do not enroll with the engine.

The profile uses `$HOME/.netsurf/Cookies` and `$HOME/.netsurf/Cache` with a
private umask. Defaults allow 128 cookies and up to 4096 bytes of combined
fields per cookie. The in-memory cache target is 12 MiB. The disk cache
allows 4 MiB of payload and metadata entries, excluding filesystem overhead
and control files. An object over one fifth of that budget stays out of the
disk cache. Small entries use individual files to avoid large block files.

JPEG, PNG, GIF, BMP and ICO are available. SVG is disabled. The
framebuffer build excludes JavaScript by default. To try the bundled
Duktape 2.7.0 interpreter, change `NETSURF_USE_DUKTAPE` to `YES` in
`Makefile.config` and rebuild with host Flex and Bison. The runtime option
`enable_javascript` also defaults to false. This variant is experimental.

## Big-endian colours

The plotters exchange native integer words with the frontend and the window
service. The toolbar converter runs on the build host and writes the bytes
for the target order. To check the plotters without a desktop, point
`PORT` at the retained `port-*` directory of a MIPS64 release build.
Run from the ports checkout with a writable scratch directory in `TMPDIR`.

```sh
export PATH="$OK_APP_SDK/bin:$PATH" OK_APP_DRIVER="$PORT/driver.json"
nice -n 10 ok-cc -I"$PORT/static/include" -Os -static -Wl,--gc-sections \
  packages/netsurf/check/colours.c -L"$PORT/static/lib" -L"$PORT" \
  -lnsfb -lutf8proc -lm -o "$TMPDIR/colours"
qemu-mips64 -cpu MIPS64R2-generic "$TMPDIR/colours"
```

The test checks a mixed fill colour and red, green and blue bitmap pixels
in the built libnsfb's RAM surface. Use `qemu-ppc -cpu e500v2_v22` for
PowerPC or `qemu-mips` for MIPS after compiling with the corresponding SDK.

## Desktop test

See `tests/browser/README.md` in ObfuscationOS for the x86_64 and AArch64
guest setup. Use a disposable desktop with the test public key and a
signed seed containing only NetSurf. The test runs its own loopback HTTP
and HTTPS servers and does not need Internet access. It checks the PNG
strip and both JPEG patterns in the framebuffer and checks for the
UTF-8 query after a pinyin commit, cut and paste. Review the screenshots
for the truncated JPEG, preedit, password masking, selection, scrolling,
certificate refusal and resize. The fixture's private CA belongs only in
the test guest.

## Licence and architecture boundary

The upstream NetSurf program and local browser changes are GPL-2.0-only.
The build scripts are host tools. The launcher is an ordinary package asset.
It needs no native GUI objects. Fonts are read from the system and are not redistributed here.

| Component | Terms and installed texts under `share/licenses` |
| --- | --- |
| NetSurf and local changes | GPL-2.0-only, `netsurf/COPYING` and `netsurf/NOTICE` |
| libnslog, libwapcaplet, libparserutils, libcss, libhubbub, libdom, libnsbmp, libnsgif, libnsutils, libnspsl, libnsfb | MIT, each library's `COPYING` |
| libutf8proc | MIT and Unicode data terms in `libutf8proc/LICENSE.md` |
| Public suffix data and Mozilla roots | MPL-2.0, `netsurf/MPL-2.0` and `cacert/NOTICE` |
| Window interface declarations, `window.h` | MPL-2.0, `netsurf/MPL-2.0` |
| FreeType | GPL version 2 selected, `freetype/docs/GPLv2.TXT` and the MIT-style `freetype/fthash.txt` |
| libpng and zlib | libpng licence v2 and zlib licence, respective `LICENSE` files |
| curl and Mbed TLS | curl licence in `curl/COPYING`, GPL version 2 under the GPL-2.0-or-later choice in `mbedtls/LICENSE` |
| libjpeg-turbo 3.1.0 libjpeg API | IJG, `libjpeg-turbo/README.ijg` and `libjpeg-turbo/LICENSE.md` |
| libgcc | GPL-3.0-or-later with GCC Runtime Library Exception 3.1, `gcc/COPYING3` and `gcc/COPYING.RUNTIME` |
| musl | MIT and contributor terms in `musl/COPYRIGHT` |

This software is based in part on the work of the Independent JPEG Group.

The SDK searches libgcc automatically. Section 1 of the GCC Runtime
Library Exception permits the resulting combination under the program's
terms for an eligible compilation process. Keep the compiler and build
records. The recipe rejects extracted members of libokgui, libokgui-runtime,
libimage, libharfbuzz and libapp-atomic and checks the private FreeType link.
The OS file `ports/python/runtime.c` used for the atomic supplement carries
no runtime exception.

On MIPS64 the SDK adds `libobfuscation-mips64-softfp.a`. The source in
`libgcc/soft-fp/addtf3.c` and its peers grants unlimited permission to link
the compiled files and distribute the combinations, in addition to LGPL
2.1 or later. The MIPS definitions in `libgcc/config/mips/sfp-machine.h`
carry the GCC runtime exception. See `gcc-soft-fp/` in that package.
The SDK's MIPS64 libgcc has only ELF32 objects, so the N64 target uses
curl's portable popcount fallback to avoid the GPL-3.0 GUI runtime.
Other targets use curl's normal selection.

The full source tarball, all pinned dependencies, local patches, configuration
and build scripts are needed for source redistribution. Preserve those inputs
alongside any binary release.
