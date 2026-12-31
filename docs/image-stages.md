# Image and library stages

Use the same pinned SDK, toolchain, mode and archive directory as for a store
build. The host also needs `patch`. For example, after setting the variables
in the README, run

```sh
python3 scripts/ports.py fetch vim busybox
python3 scripts/ports.py stage vim busybox --arch x86_64 --out build/x86_64
```

Each successful build publishes a fresh `OUT/stages/NAME` and prints the
SHA-256 of its manifest. Choose another output directory for a rebuild.
Compilation uses the SDK's recipe builder and unpacker. It verifies the SDK,
toolchain, pinned archives and, for images, the stripped static executable. No target runs.
For arm32 comparisons, compile all application and ncurses objects with the
SDK's `-fno-short-enums`. The bare-metal compiler defaults to short enums.

Set `"image": true` in `app.json` and define `stage(b, **sources)` in
`recipe.py`. Return a mapping from payload paths to local files. Use
`b.local` for recipe inputs. Nonempty `exports` also enable `build` and
require a store recipe. With no package arguments, `stage` selects all image and library
recipes and `build` selects all store recipes. `list`, `check` and `fetch`
cover all three.

## Format 1

The directory contains exactly `manifest.json` and `stage/`. The latter
contains regular files and their parent directories. No links, special
files or empty directories are allowed. The manifest is UTF-8 JSON with
unique keys, written with sorted keys, two-space indentation and a final
newline. The digest covers the exact bytes of this file.

| Field | Value |
| --- | --- |
| `schema_version` | Integer 1 |
| `kind` | Absent for images. Exactly `"library"` for library stages |
| `name`, `version` | Package identity from the descriptor |
| `architecture`, `mode` | SDK profile, e.g. `x86_64` and `release` |
| `sdk_sha256` | Pin of the SDK's `manifest.json` |
| `sources` | Upstream archive filenames mapped to SHA-256 |
| `inputs` | Repository-relative paths of the descriptor, recipe and local inputs mapped to SHA-256 |
| `files` | Every file under `stage/`, keyed by path including `stage/`, mapped to an object with `size`, `mode` and `sha256` |

All hashes are lowercase hexadecimal. Sizes are byte counts. Modes are JSON
integers, 420 for 0644 and 493 for 0755. Directory permissions and timestamps
are outside the format. Path components use letters, digits and `._+@-` in
ASCII, with no `.` or `..` components. In an image the only binary under `stage/bin` is
the executable named for the package.

## Admission in the image builder

Copy `lib/image_stage.py` into the image tools. Authenticate the manifest
pin through the distribution's signed release metadata. Review the file
inventory, archive and local input pins before signing. A digest printed by
the producer alone cannot establish trust. Use a private directory that
cannot change during admission and copying. For example, given a reviewed
release record and the image builder's existing ELF inspector, call

```python
from image_stage import read_stage
from static_elf import inspect_static_elf

manifest = read_stage(
    directory, record["manifest_sha256"], name=record["name"], version=record["version"],
    architecture=arch, mode=mode, sdk_sha256=record["sdk_sha256"],
    sources=record["sources"], inspect_elf=inspect_static_elf,
    expected_applets=record.get("applets"), store_exports=store_exports,
)
```

The reader verifies the complete tree and returns the manifest. For BusyBox
it requires the reviewed list of applets and all store command names. It
adds the verified `applets` list to the result. Copy only admitted files,
check the destination bytes against `manifest["files"][path]["sha256"]`
and apply the recorded mode. Keep image selection, additional inventory
policy, link creation, guest tests and signing in the distribution.

* Vim provides `stage/bin/vim` and `stage/usr/share/{vim,terminfo,licenses}`.
  The selected runtime follows `runtime.txt`, plus `vimrc` and help tags for
  the selected manuals. The OS decides whether to link `view` and `vimdiff`.
  `vi` belongs to BusyBox. The store package exports only `vim`, uses its
  active store prefix and carries the runtime under `share/vim`. Its extra
  patch changes drive examples, a wiki reference and equivalent syntax
  patterns that the SDK's host path check rejects. The complete patch ships
  compressed with the notices. The system runtime retains the upstream text.
* BusyBox provides `stage/bin/busybox`, `stage/share/licenses/busybox/{LICENSE,NOTICES}`
  and `stage/share/busybox/{applets,.config,testsuite/}`. The image builder
  installs applet links, handles rescue precedence, maps notices to
  `/usr/share/licenses` and chooses whether to install the test files.
  Review changes to `applets.txt` alongside the configuration. The generated
  links must match it exactly and no applet may shadow a store export.

## Library stages

Set `"library": true` instead of `"image": true` and use the same `stage`
function. All files are 0644, under `stage/{include,lib,generated,share}/`.
There must be at least one archive. Every file under `lib/` must have a
`.a` suffix and the regular ar signature. Thin archives can refer to files
outside the stage and are rejected. Standalone ELF files are rejected too.
The reader checks the archive signature and the pinned bytes. The distribution
reviews the exact inventory, target ABI and archive members before signing.

Use the same trusted record and private directory as for images. The caller
selects the expected kind explicitly. Omitting `kind` still requires an
image with an ELF inspector. A library build checks the tree before publishing.

```python
manifest = read_stage(
    directory, record["manifest_sha256"], kind="library", name="wayland", version="1.26.0",
    architecture=arch, mode=mode, sdk_sha256=record["sdk_sha256"], sources=record["sources"],
)
```

### Wayland

Install Bison and the Expat development files on the build host. The recipe
builds its own scanner with `cc -lexpat` from the patched Wayland source.
Bison generates the libxkbcommon parser. Neither host tools nor their paths
belong in the stage. Use the same Bison version for comparisons (tested with
3.8.2). With the SDK variables set, run

```sh
python3 scripts/ports.py fetch wayland
python3 scripts/ports.py stage wayland --arch x86_64 --out build/x86_64
```

Use `OUT/stages/wayland/stage` as a build input. Only selected data and
notices go into the image or bridge package.

| Path | Contents |
| --- | --- |
| `include/` | Public headers, including client and server protocols, Pixman and Wayland versions, and the configured FreeType headers. Use one `-I` for this directory |
| `lib/` | `libwayland-server.a`, `libwayland-client.a`, `libpixman-1.a`, `libxkbcommon.a`, `libfreetype.a` |
| `generated/` | `*-protocol.c` for `wayland`, `xdg-shell`, `xdg-decoration-unstable-v1` and `text-input-unstable-v3`. Both Wayland archives already include the core object. Compile only the extensions used by each program |
| `share/X11/xkb/` | The 27 keycodes, types, compatibility and symbol files used to compile the US keymap at runtime |
| `share/licenses/` | Licences and notices by archive owner, including the combined protocol notice and individual `*.xml.txt` copyrights |

The system retains its scanner for system-owned XML, hosted builds, kernel
interfaces, session policy, tests and release decisions. See the
[consumer notes](wayland.md) for the target build changes.

Run the focused checks with `python3 -B -m unittest discover -s tests`.

## Release sets

Both named sets contain BusyBox and Vim image stages and the Wayland
library stage. `release` adds the distribution store selection of curl,
Git, htop, less, Lua, GNU Make, Mbed TLS, nano, Neovim, SQLite, TinyCC,
tmux and tree. `release-small` rehearses the same process with Lua, tree
and TinyCC. The only profile exception is TinyCC on the six architectures
without its backend. The producer reports that omission and records it in
`not_offered`. Missing inputs and failed builds are errors on every profile.

A set directory has exactly `manifest.json`, `stages/` and `repo/`.
The manifest uses the same JSON encoding and digest conventions as stages.
In schema version 1 the fields are

* `schema_version`, `name`, `architecture`, `mode` and `sdk_sha256` (the
  application SDK manifest).
* `commit` (the full recipe commit ID) and `source_sha256` (SHA-256 of
  `git archive --format=tar --prefix=ObfuscationPorts/ COMMIT`). Keep that
  commit available to the distribution, including this build procedure,
  all patches, notices and shared helpers.
* `sources` maps each input archive filename to its digest. The SDK binds
  its own components separately.
* `stages` maps each name to the digest of `stages/NAME/manifest.json`.
  Each stage inventory transitively binds its entire payload.
* `packages` maps the exact SDK package filename in `repo/` to its
  `sha256` and `recipe_sha256`. `not_offered` lists unsupported names.

The SDK checks private build paths before the producer exports the OAPs.
Keep the set immutable. It contains neither producer work directories nor
an index, signing material or distribution track policy. A review should
compare the Git export, descriptors, stage policies and store exports with
the OS release inputs before approving the set digest.
