# Consuming the Wayland library stage in ObfuscationOS

These changes belong in the system repository. The [stage contract](image-stages.md#library-stages)
covers the producer and reader. The stage is a target build input. Keep the
hosted test paths separate because they require host objects.

## Inputs and admission

* Pass the stage directory and a reviewed release record to the target
  commands and their xmake and image build callers. Bind the manifest digest,
  application SDK pin, architecture, mode, name, version and six archive pins
  in that record. Match the SDK to the system's musl, compiler and ABI profile.
  Use `read_stage(..., kind="library")` before compiling and keep the admitted
  tree private throughout the build. Check the reviewed file list.
* Let `L` denote the admitted directory's `stage/`. Add `-IL/include` and the
  system's own generated header directory to the application flags. Include
  both roots in the compiler's prefix maps. Use explicit archive paths under
  `L/lib`. Keep musl, compiler runtime supplements, arm32 enum flags, link
  checks and kernel SDK validation in the system.
* In the target input records and corresponding admission checks, replace the
  moved descriptors, patches, notices, library source lists and Bison identity
  with the stage manifest pin and the reader's source hash. Keep the local
  application and test hashes, SDK identities, startup and session inputs.
  Record consumed archive digests from the inventory separately from locally
  produced libraries. Recheck the stage pin in `build_inputs`, `bridge_inputs`
  and their consumers. Bind the pin in build cache keys too.
* In `release_records.product` check the same pin for both Wayland builders
  through their input records. Keep the existing set of top-level product
  inputs. Read the six source records for `release_records.pins` from the
  reviewed Ports descriptor and check them against the stage. Update
  `build_release.licences` to take moved NOTICES from the reviewed inputs
  while retaining the source archive and XML copyright checks.
* For the compositor and Wayland desktop keep a separately admitted host
  scanner matching Wayland 1.26.0. If the descriptors leave the system,
  change `command_scanner`, `scanner_inputs` and `admit_scanner` to use the
  reviewed Wayland archive and patch pins from Ports, or admit an independently
  pinned scanner build. Keep `protocols/pins.json` checks. Generate only
  `ok-shell-v1`, `input-method-unstable-v2` and `virtual-keyboard-unstable-v1`
  locally. Keep host compilation support for the system tests. Never run a
  target binary to generate sources.

## tools/build_compositor.py

In `command_build` bypass `prepare_sources`, Bison and the library/config
parts of `generate` and `build_stack`. Keep the display/input backend,
startup tracing, program and ELF checks. For each extension below compile
`L/generated/STEM-protocol.c`. Use local generated C for the three system
protocols above. Both Wayland archives contain the core protocol object.

| Program | Staged extension stems | Local protocols | Archives in link order, omitting lib and .a |
| --- | --- | --- | --- |
| compositor | xdg-shell, xdg-decoration-unstable-v1, text-input-unstable-v3 | All three | wayland-server, pixman-1, xkbcommon, freetype |
| wlprobe | xdg-shell, xdg-decoration-unstable-v1 | None | wayland-client, xkbcommon |
| wlgrow | xdg-shell | None | wayland-client |
| wlshell | xdg-shell, xdg-decoration-unstable-v1 | ok-shell-v1 | wayland-client |
| text_client | xdg-shell, text-input-unstable-v3 | input-method-unstable-v2, virtual-keyboard-unstable-v1 | wayland-client |

Replace `stage_xkb` with verified copies from `L/share/X11/xkb` to the same
relative paths in the compositor output. Keep the exact 27-file check in
`admit` and hash the copied bytes. The seat compiles its keymap at runtime.
Keep the image builder's licence selection separate from the compositor's
program and keymap inventory.

## tools/build_desktop.py

For the Wayland backend remove Wayland, wayland-protocols and FreeType from
target `prepare` and `source_hashes(False)`. Keep the HarfBuzz build.
In `generate` request only the system client headers and private code.
In `build_all` use the staged headers, including FreeType's configuration.
Build `okgui-window` with the local protocol sources plus staged xdg-shell
and text-input-unstable-v3. Link libokgui, staged libwayland-client, local
libharfbuzz, staged libfreetype and any architecture runtime in that order.
In `stage_share` take FreeType's LICENSE.TXT and FTL.TXT from
`L/share/licenses/freetype`. Retain the distribution's FreeType credit.

The staged client follows the compositor's archive member order. The desktop
puts the core protocol object last. On arm32 apply the compositor's
`-fno-short-enums` and `-Wl,--no-enum-size-warning` to the Wayland desktop
as well. The existing desktop sets them only for native builds. Keep the
native SDK bootstrap independent of this stage. It still needs a source
build of FreeType before the application SDK exists.

## Wayland bridge

* In the `--bridge` branch skip scanner admission, private XML, the seat
  backend and the local library build. Keep the window/input SDK checks,
  bridge sources, flags, session role and package policy. Compile the three
  staged extensions listed for the compositor, link wayland-server, pixman-1
  and xkbcommon with section garbage collection. The staged release archives
  use per-function and per-data sections like the compositor. The bridge's
  own library build omits these flags, so its linked size and digest may change.
* Use the same verified XKB copies. In `bridge_licences` copy only the
  `BRIDGE_LICENCES` files and NOTICES for those five owners from
  `L/share/licenses`, including the combined wayland-protocols/NOTICES.
  Add the system licence, musl COPYRIGHT and NOTICES, and the mips64 soft-fp
  files locally. Preserve `bridge_files`, `bridge_package` and OAP checks.
* Adapt `package_seed.recipe`, `producer` and `source_inventory` to bind
  the reviewed stage record. Map the six archive filenames to port names,
  retain musl separately and use the four staged `*.xml.txt` hashes in place
  of reading XML from unpacked trees. Preserve the six-source provenance
  including FreeType even though the bridge links only three archives.
  Include the stage root in the producer's path checks. Keep source release
  review, signing and package tests in the system. In the fixture path pass
  the expected stage pin to `wl.bridge_inputs` in
  `build_packages.bridge_repository` before checking the producer and signing.
