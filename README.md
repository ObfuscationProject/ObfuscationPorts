# ObfuscationPorts

Third-party programs for the ObfuscationOS package store. Each package builds
with an application SDK alone, without a checkout of the system or the kernel.

| Path | Contents |
| --- | --- |
| `packages/NAME/app.json` | Version, licence, commands and upstream archives with their addresses and SHA-256 pins |
| `packages/NAME/recipe.py` | The build steps. The SDK calls `build` with a builder and the unpacked sources |
| `packages/NAME/*` | Patches, configuration and notices that only this package needs |
| `scripts/ports.py` | Checks, fetches and builds the packages |

## Build

You need Linux on x86_64, Python 3.11 or newer, `cc`, `gcc`, GNU make, an
application SDK and the SysToolchain release the SDK names. Check the SDK
against a pin from a source you trust before you use it. Recipes run as
ordinary programs on your machine.

[Mesa](packages/mesa/README.md) also needs host Meson (1.5 or newer), Ninja,
Mako, PyYAML, packaging, Bison, Flex, pkg-config and patch. It needs an SDK
with hosted C++. It is offered on x86_64 only.

[NetSurf 3.11](packages/netsurf/README.md) needs pkg-config, Perl and
the zlib development files on the host. It opens `/dev/windows` directly. See the package manual for the
profile list, runtime licence checks and desktop tests.

```sh
export OK_APP_SDK=/opt/sdk/x86_64/app-sdk OK_APP_TOOLCHAIN=/opt/tc/x86_64-elf
export OK_APP_MODE=release OK_APP_SHA256="$MANIFEST_PIN" OK_APP_TARGET_RELEASE="$SYSTEM_VERSION"
python3 scripts/ports.py fetch
python3 scripts/ports.py build nano lua
```

The packages are in `build/ARCH/repo`, their build records in
`build/ARCH/records`. The builds do not use the network. For another
architecture pass `--arch` and set `OK_APP_PROFILES` as the SDK's
`docs/APP_SDK.md` describes.

With `patch` installed, `python3 scripts/ports.py stage vim busybox` builds
[image stages](docs/image-stages.md) under `build/ARCH/stages`. Vim also
builds as a store package. BusyBox is image-only and skipped by `build`.
With Bison and the Expat development files, `python3 scripts/ports.py stage wayland`
builds a [library stage](docs/image-stages.md#library-stages) for static linking.

Python needs host zlib development files. Its recipe builds the matching
host interpreter for the generators and bytecode compiler. A package-local
`package.py` uses the SDK to stage the exported `python` link to `python3`
and the empty `lib/python3.15/lib-dynload` directory.

TinyCC 0.9.27 supports i386, x86_64, arm32 and aarch64. It has no native
backend for rv32, rv64, loongarch64, mips, mips64 or ppc. In particular,
rv64 needs both a RISC-V code generator and ELF relocation support.
Building all packages skips TinyCC there. Requesting it explicitly fails.

[PACE 1.3.11](docs/pace.md) is offered on i386, x86_64, aarch64 and arm32.
Use a hosted C++ SDK, its matching g++, Perl and `patch`. On i386 use the
SDK's C++ override of `bits/alltypes.h` for every C++ object. The recipe
chooses `obfuscation32` or `obfuscation64` from the SDK's target ELF class.
The [profile matrix](docs/pace.md#profile-matrix) lists the hosted runtime
and toolchain requirements for the six profiles awaiting guest checks.

PACE uses the native ObfuscationOS event queue through `<eq/eq.h>`.
Running `pace-get` without arguments exercises HTTP over loopback and
requires `/dev/events`. The package includes `paced`, its `pace-get` alias,
Mozilla roots, a sample site and C++ development files. From the installed
files directory, unpack them with
`base64 -d share/pace/sdk.tar.xz.b64 | tar -xJ`.
See [guest qualification](docs/pace.md#guest-qualification) for the
installation and event queue checks.

Building all packages skips packages declaring `"cxx": true` when the
selected SDK has no hosted C++ runtime. Naming one explicitly fails.

## Rules

- Change upstream sources only through patches or configuration kept beside the
  recipe, and say in the recipe why.
- Every upstream source and every bundled library brings its licence into
  `share/licenses/NAME`.
- The same inputs give the same bytes. Do not record times, host paths or the
  order of directory entries.
- All ten architectures stay in the matrix: i386, x86_64, aarch64, arm32, rv64,
  rv32, loongarch64, mips, mips64 and ppc. Say so here when upstream has no
  backend for one of them.
- Signing keys never belong in this repository or on a build machine. The
  distribution reviews, signs and publishes the packages.

The recipes and scripts of this repository are under the GNU General Public
License, version 3 (`LICENSE`), except where marked otherwise. Each
program keeps its own licence. The NetSurf patches are GPL-2.0-only,
its window interface declarations MPL-2.0.

## Offline release sets

Use [release_set.py](scripts/release_set.py) in a Git checkout at the reviewed
commit. It builds the recipes from a fresh export of HEAD. Changes in the
working directory never enter the recipe tree. Supply one authenticated
application SDK, its manifest SHA-256, the matching cross tools, a populated
offline archive directory and a fresh output directory for each profile.

```sh
python3 scripts/release_set.py release --arch x86_64 --mode release \
  --sdk "$SDK" --sdk-sha256 "$SDK_PIN" --toolchain "$TC" \
  --archives "$ARCHIVES" --out "$D/set"
```

For PowerPC also pass `--ppc-clang`. Use `--keep-going` to try independent
members after a failure. Any failure returns nonzero and leaves no set.
The [format and membership](docs/image-stages.md#release-sets) include
the upstream pins and the hash of the exact recipe export. Review and
authenticate the printed manifest pin independently. The distribution
prepares and signs the offline repository on its own side.
