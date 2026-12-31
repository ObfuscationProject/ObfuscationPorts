# Mesa 26.3.3 for ObfuscationOS

The store command is `mesa-check`. The build input for another program is
`share/mesa/mesa-static.tar.xz` in the same package. It contains public
headers and seven ordinary static archives. Gallium alone exceeds the
32 MiB limit on an uncompressed store payload.

| Library | Contents |
| --- | --- |
| `libEGL.a` | Surfaceless by default, GBM with an explicit device, and the built-in EGL device platform |
| `libgbm.a` | GBM with its DRI backend linked directly |
| `libGLESv1_CM.a`, `libGLESv2.a`, `libGL.a` | Choose one dispatch library per executable. Desktop GL uses Mesa's existing bridge and EGL |
| `libgallium.a` | Mesa state tracker, GLSL, NIR, virgl and softpipe |
| `libdrm.a` | Core libdrm 2.4.134 |

There is no dependency on LLVM, GLVND, X11, Wayland, udev, Vulkan, a shader
disk cache or external compression libraries. The desktop GL archive has
no GLX API. Context versions depend on the renderer.

## Build offline

Use the SDK environment in the repository README. Put Meson, Ninja,
pkg-config, patch, Bison, Flex and a Python with Mako, PyYAML and packaging
on the host PATH. The recipe builds no host tools and disables Meson
subproject downloads. The tested host used Meson 1.13.1, Ninja 1.13.2,
Python 3.12, Mako 1.4.3, PyYAML 6.0.5, packaging 26.4, Bison 3.8.2 and
Flex 2.6.4. Use the same tools when comparing package hashes.

Use a hosted C++ SDK. For an x86_64 export with `"cxx": null`, set
`OK_MESA_LIBSTDCXX` to the qualified GCC 14.2.0 x86_64-debug build
directory containing `manifest.json` and `stage/usr`. The temporary
`hosted_cxx` adapter checks its header and library pins, selects the
hosted headers ahead of musl and obtains the startup objects from GCC.
With a hosted SDK it defers to `ok-c++` automatically. No OS checkout
is read by the build. The aarch64 configuration needs its own hosted
SDK and matching toolchain and has not been built.

Point `ARCHIVES` at the two pinned tarballs. Use a fresh output directory
per build. For the x86_64 Linux host check, run

```sh
export OK_APP_ARCH=x86_64 PYTHONDONTWRITEBYTECODE=1
python3 scripts/ports.py check mesa
python3 scripts/ports.py build mesa --archives "$ARCHIVES" --out "$OUT"
"$OUT/bin/mesa-check"
```

The SDK retains the kit at `$OUT/port-*/mesa-static.tar.xz` as well as
inside the store package. Only the archive bytes and package are portable.
The driver, command log and producer record contain local build paths.

## Link a consumer

Use the kit from the same SDK profile. For another recipe, pin the kit as
a build input and carry its notices from `share/licenses` into the consumer.
Alternatively build the same pinned sources privately in the recipe. Do
not resolve dependencies against whichever package happens to be active
on the build machine. With a hosted SDK and a kit unpacked into `$KIT`,
a GLES 2 program can be built with

```sh
ok-cc -I"$KIT/include" -I"$KIT/include/libdrm" -c program.c -o program.o
ok-c++ -static program.o -L"$KIT/lib" -Wl,--start-group \
    -lEGL -lGLESv2 -lgbm -lgallium -ldrm -Wl,--end-group -o program
```

For the temporary x86_64 setup, use the same link with
`$(ok-cc -print-file-name=crtbegin.o)` before `program.o`, then
`$OK_MESA_LIBSTDCXX/stage/usr/lib/libstdc++.a` and
`$(ok-cc -print-file-name=crtend.o)` after the group. See `check` in
`recipe.py`. Keep constructor and exception sections in this link.
Use this adapter only for Mesa and C consumers. The temporary SDK's
static linker script leaves priority constructors outside `.ctors`.
An independent `std::cout` probe failed at startup because of this.
Mesa and the check have no such priority constructors.

The small `linux/types.h` and `asm/ioctl.h` adapters provide the scalar
types and musl ioctl encodings expected by the vendored DRM headers.

## Offscreen check

Run `/usr/pkg/bin/mesa-check` in the guest. It opens
`/dev/dri/renderD128` read/write and hands the GBM device to
`eglGetPlatformDisplay`. A missing node selects surfaceless softpipe.
Access and GBM initialization errors fail the check. Both paths use an
ES 2 context without a default surface, draw into an RGBA texture, read
it back and check interior and background pixels. The check returns zero
on success and prints one line such as `GL_RENDERER=softpipe PASS`.
Look for virgl in the renderer on a 3D-enabled guest. A softpipe pass
only proves software rendering, including when Mesa falls back internally.

Checked on 2026-12-31 in a debug guest with the unmodified Linux virtio-gpu
driver in a driver domain and QEMU's `virtio-gpu-gl-pci`. The host rendered
with its own Mesa in software: `GL_RENDERER=virgl (LLVMPIPE ...) PASS`.

Without sysfs, core libdrm would discard DRM nodes during enumeration
and EGL could not match the GBM fd to an EGLDevice. The port uses one
libdrm faux bus identity for the character devices at 226:0 and 226:128
when subsystem discovery fails. It still checks the nodes in `/dev/dri`.
Mesa uses the DRM version ioctl to select `virtio_gpu`. This is a
single-GPU assumption. Revisit it before adding another GPU or hotplug.

## Shared libraries

The SDK's `docs/STORE.md` describes private libraries. The store publishes
only `bin/` commands through `/usr/pkg/bin`. A program can name another
package's active directory, but the store provides no library dependency,
ABI check or removal protection. The current application SDK accepts
static executables and rejects shared links. The OS qualification notes
`SHARED_MUSL_LOADER.md` and `HOSTED_LIBSTDCXX.md` describe an optional
musl interpreter, a static C++ runtime and limitations on PIC libgcc.

For a shared port, first qualify the interpreter in the target image and
add SDK support for producing and checking dynamic executables and DSOs,
including a PIC C++ runtime for Gallium. Keep one provider package per
compatible ABI, for example `mesa-abi1`. Use its existing
`/var/pkg/store/mesa-abi1/cur/files/lib` as the consumer's RUNPATH,
with sibling lookup for transitive dependencies and the matching GBM
backend under `lib/gbm`. The store would need a declared dependency on
that provider, checked at installation and removal. Keep incompatible
ABIs in separate packages. This needs no global library directory or
loader search-path change. No such store changes are part of this port.

## Venus follow-up

Mesa's `docs/drivers/venus.rst`, `meson.build` and
`src/virtio/vulkan/meson.build` describe the separate Vulkan path.

- Pin `venus-protocol` 1.1.3 for this Mesa release and enable
  `-Dvulkan-drivers=virtio`. Supply a Vulkan loader, the
  `libvulkan_virtio.so` ICD and its JSON manifest with a discoverable
  path. That normally needs the shared-library support above.
- Check the guest's 3D features, capset query fix, resource blobs,
  host-visible memory and context initialization via virtio-gpu GETPARAM.
  Verify the Venus capset, blob mapping, command submission and
  synchronization on the actual render node.
- Enable Venus in virglrenderer and the virtual GPU, for example QEMU's
  `virtio-gpu-gl,hostmem=4G,blob=true,venus=true`. The Linux host needs
  a suitable Vulkan 1.1 or newer driver with `VK_KHR_external_memory_fd`
  and working host-visible mappings. Virgl support alone is insufficient.
  Start with an offscreen Vulkan readback before adding a window system.
