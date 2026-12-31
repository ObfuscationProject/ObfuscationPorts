# PACE 1.3.11 profiles

The package builds a static `paced` and exposes `pace-get` through the same
executable. Both use the `obfuscation` backend. Patch 0003 selects it for
automatic dispatch, rejects an explicit `epoll` request and opens
`/dev/events` through the hosted SDK's `<eq/eq.h>`. Socket operations that
cannot use queue transfers use one-shot queue watches. Keep the Linux
preprocessor selectors undefined even though musl uses the system's Linux
call ABI.

## Profile matrix

The [package list](../packages/pace/app.json) includes only profiles with
guest evidence. In the pinned PACE archive, `docs/reference/platform-support.md`
lists full Linux CI for x86_64, aarch64 and i386. Its emulated Armv7 and
RISC-V 64 jobs cover core, HTTP/1 and WebSocket. The PowerPC job uses
ppc64le, a different ABI from our 32-bit big-endian ppc.

| Profile | Pointer bits | Byte order | OpenSSL target | Package and remaining requirements |
| --- | ---: | --- | --- | --- |
| x86_64 | 64 | Little | obfuscation64 | Existing package. Guest installation and native loopback verified. |
| aarch64 | 64 | Little | obfuscation64 | Debug package and guest checks passed. The compiler runtime supplies outlined atomics. |
| i386 | 32 | Little | obfuscation32 | Debug package and guest checks passed with the i686 instruction set and the SDK's C++ type override. |
| arm32 | 32 | Little | obfuscation32 | Debug package and guest checks passed with Armv7-A, soft float and full-size enums. |
| rv64 | 64 | Little | obfuscation64 | Needs the RV64GC LP64D PIC libgcc build and Linux linker adapter. |
| rv32 | 32 | Little | obfuscation32 | Needs the RV32GC ILP32D PIC libgcc build, Linux linker adapter and SDK 64-bit atomic helpers. |
| loongarch64 | 64 | Little | obfuscation64 | Needs the LP64D PIC libgcc build and Linux linker adapter. Keep the SDK's `-mno-explicit-relocs` for TLS relocations. |
| mips | 32 | Big | obfuscation32 | Needs o32 PIC libgcc, Linux assembler and linker, a matching unwinder and 64-bit atomic helpers. |
| mips64 | 64 | Big | obfuscation64 | Needs n64 PIC libgcc, Linux assembler and linker, the binary128 supplement, popcount helpers and a matching unwinder. |
| ppc | 32 | Big | obfuscation32 | Needs e500v2 secure-PLT PIC libgcc, Clang for C, the SDK startup shim, unwinder and 64-bit atomic helpers. |

For the last six profiles, target g++ accepted the patched signal handler,
native poller, QUIC stream code, gateway services and WebSocket sources
with `-fsyntax-only` and profile-specific hosted headers. The full build
stops at shared musl, before the package can be linked. The
hosted SDK exporter requires shared musl even for static C++ packages.
The installed bare-metal toolchains lack the admitted position-independent
(PIC) libgcc builds. Recreating them takes a configured GCC build tree for
RISC-V and LoongArch, or generated GCC and libgcc headers for MIPS and
PowerPC. The GCC source tarball alone lacks these files.

Supply those runtime builds with matching compiler and manifest pins.
For the five profiles needing Linux Binutils, use the matching Binutils
2.42 adapter at export and set `OK_APP_CXX_BINUTILS` to it when building.
MIPS packaging also needs LLVM strip. Repeat the build and guest checks
before adding a profile. A missing runtime leaves the package link and
execution unverified.

### Width, assembly and atomics

* The SDK's ELF class selects OpenSSL's limb width. All ten profiles have
  equal pointer and `long` widths. The [OpenSSL configuration](../packages/pace/obfuscation.conf)
  uses `BN_LLONG` on ILP32 and `SIXTY_FOUR_BIT_LONG` on LP64. OpenSSL runs
  with `no-asm` and `no-async`. The recipe uses portable BLAKE3. Its x86 CPU
  detection is architecture-guarded. PACE's HTTP/1 scan and WebSocket mask
  have scalar paths when the relevant SIMD instructions are unavailable.
* The signal handler requires always-lock-free `uint32_t`, `uintptr_t` and
  `size_t` atomics. All ten target compiler probes passed. Ordinary
  64-bit counters can call `__atomic_fetch_add_8` on rv32, mips and ppc.
  Their locked helpers belong outside signal handlers. The hosted SDK
  supplies them through `libapp-atomic.a` or MIPS `cxx/support.o`.
* On i386, the compiler uses `unsigned long` and `long` for `size_t` and
  `ptrdiff_t`. Musl uses `unsigned int` and `int`. The widths match but C++
  overloads and mangled names differ. Rebuild every C++ object with the
  hosted SDK's C++-only `bits/alltypes.h`, including libstdc++ itself.
  Keep the C headers unchanged.
* On every ILP32 profile retain patch 0005. It caps 64-bit QUIC send
  credit before converting to `size_t`, so 4 GiB cannot wrap to zero.
  The queue uses 64-bit IDs and converts addresses through `uintptr_t`.
* The gateway hash decodes little-endian lanes explicitly. Protocol fields
  use network order. Qualify big-endian profiles with known address octets,
  ports, QUIC varints and fragmented WebSocket data. Check MIPS error
  translation through `eq_errno` as well.

## Guest qualification

Use a hosted C++ SDK exported with the same kernel SDK, compiler and mode
as the distribution image. Follow the distribution's `docs/APP_SDK.md`
and `docs/PACKAGES.md`. Supply the package manager build and its manifest
pin when configuring the distribution kernel. That configuration enables
maintained ext4 timestamps required by `stat` during installation and TLS
file loading. Boot the journalled maintenance image with virtio entropy.

From the ports checkout, set the SDK variables as in the [README](../README.md)
and set `ARCH`, `ARCHIVES`, `OUT`, `KERNEL` and `DISK` to the profile and
absolute paths for one build.

```sh
python3 scripts/ports.py build pace --arch "$ARCH" --archives "$ARCHIVES" --out "$OUT"
cd packages/pace
name=pace-1.3.11.oap
"$OK_APP_SDK/bin/oksdk" lint --arch "$ARCH"
"$OK_APP_SDK/bin/oksdk" check-package --arch "$ARCH" \
    --record "$OUT/records/$name.json" "$OUT/repo/$name"
python3 -IB package.py test --arch "$ARCH" --out "$OUT" --kernel "$KERNEL" --rootfs "$DISK"
```

The package test installs an ephemeral signed repository, checks
`paced --features` and validates the sample site. Run `pace-get` without
arguments in the installed guest for the HTTP loopback test. Expect
`Hello from /PACE` and exit status zero.

For queue qualification use the distribution's `tests/pace` fixtures and
the pinned upstream tests. Link against the development files decoded
from `share/pace/sdk.tar.xz.b64` with the same SDK's `ok-c++`. Use
`@pace.flags`, the development include directory, `-static`,
`-Wl,--gc-sections`, `-Wl,-u,getentropy` and the development archives.
The distribution's `tools/build_pace.py` lists the fixture sources and
defines. Stage the resulting tests and localhost certificates only on a
disposable guest disk. Keep the test private key out of the package.

For i386, check `readelf -lW pace-tests`. When `PT_TLS` has zero file
size, ld can place its file offset and virtual address at different
residues modulo 8. The kernel rejects that test ELF with `EINVAL`.
For the 1.3.11 fixture, retain the HTTP date cache with
`-Wl,-u,_ZZN4pace4http10date_field7currentEvE5cache` on the test link.
This supplies initialized thread-local data. The packaged executable
already includes it.

Run `queue-model` separately. It checks coroutine retirement and 64-bit IDs
with a simulated device. The 16 cases in the distribution's
`scripts/test_store_package.py` function `pace` exercise the real guest
backend, fairness, timers, cross-thread wakeups, one-shot delivery, address
byte order, TCP rearming and cancellation, UDP, WebSocket, verified local
TLS and 100 TCP echoes. Require exactly one passing case per filter.
