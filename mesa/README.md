# mesa-aliveos

Out-of-tree Mesa source tree with a modular patch queue, in the same spirit as
`nouveau-dkms`: a pinned upstream tarball plus `patches/series` as the source
of truth. It exists to carry Mesa changes for older NVIDIA hardware (nvc0 GL,
NVK, Zink) without waiting for upstream.

## Layout

```
Makefile               fetch, extract, apply, build
PKGBUILD               Arch package (replaces mesa/vulkan-intel/vulkan-nouveau)
patches/series         ordered patch list (source of truth)
patches/NNNN-*.patch   individual patches, applied with -p1 --fuzz=0
upstream/              pinned tarball (gitignored)
build/                 extracted tree and build dir (gitignored)
```

## Quick start

```bash
make fetch       # download and verify mesa-26.3.2.tar.xz
make check       # extract + apply patches/series with --fuzz=0
make build       # meson setup + ninja
```

The build tree lands in `build/mesa-26.3.2`, the build dir in
`build/build-26.3.2`. Packaging:

```bash
makepkg -si      # builds mesa-aliveos, replacing the distro Mesa
```

## Adding a patch

1. Create the change against the pinned tree (`build/mesa-26.3.2`).
2. Export it as a unified diff with `-p1` paths:

```bash
git diff --no-index --no-prefix old/ new/ > /dev/null   # or use git format-patch
```

The expected format is the usual:

```
--- a/src/gallium/drivers/nouveau/nvc0/nvc0_screen.c
+++ b/src/gallium/drivers/nouveau/nvc0/nvc0_screen.c
```

3. Save it as `patches/NNNN-subsystem-short-description.patch`, where `NNNN`
   is the next free number.
4. Append the file name to `patches/series` (comments and blank lines are
   ignored).
5. Run `make check`; every patch must apply with `--fuzz=0`.

## Updating Mesa

1. Bump `VERSION` in the `Makefile` and `pkgver`/`sha256sums` in `PKGBUILD`.
2. `make distclean && make check`.
3. Rebase patches one by one; drop or refresh the ones that no longer apply.
4. `make build` and run the smoke tests.

Keep the queue small and every patch upstreamable. Mesa moves quickly; a large
series will rot within a release.

## Build configuration

Defined in `MESON_FLAGS` in the `Makefile` and mirrored in `PKGBUILD`:

- Gallium: `nouveau`, `iris`, `zink`, `llvmpipe`
- Vulkan: `nouveau` (NVK), `intel` (ANV)
- Platforms: X11 + Wayland

`iris`/`intel` are included so a hybrid laptop keeps iGPU acceleration when the
package replaces the distro Mesa. Adjust the lists if you only target the dGPU.

## Image compression on Maxwell 1: NVK and nvc0 GL

Both userspace paths use the nvc0 compressed PTE kinds. NVK/NIL already knows
them (`nvc0_choose_pte_kind`: `C32_2C=0xd8`, `C64_2C=0xe6`, `C128_2C=0xf4`,
plus depth/stencil kinds), but `nvk_image_can_compress()` was gated to
Turing+.

`0001-nvk-enable-maxwell-compression.patch` adds the Maxwell gate. It reads the
kernel's local `NOUVEAU_GETPARAM_NVK_COMPRESSION` (0x1000) capability and only
enables compression when the kernel advertises it. Set
`NVK_DEBUG=no_compression` to force the uncompressed path for A/B testing.

`0004-nvk-keep-small-images-uncompressed.patch` keeps images below 2 MiB
uncompressed. NVK aligns those to 64 KiB, but the compressed page on GM10x is
128 KiB; the UVMM map would fall back to 4 KiB and a compressed PTE faults.
Large images still compress. This fixes the Zink-on-NVK `VK_ERROR_DEVICE_LOST`
seen in `glmark2` with compression enabled.

Zink on NVK is functional but not yet a replacement for native nvc0 GL:

```bash
MESA_LOADER_DRIVER_OVERRIDE=zink GALLIUM_DRIVER=zink \
VK_DRIVER_FILES=$PWD/scratch/nvk-staged-icd.json \
glmark2 --off-screen -s 1920x1080 ...
```

gives `glmark2` 222 on GM108 versus 393 for native nvc0 GL and 1622 for the
proprietary driver.

The mature nvc0 Gallium path already compressed 32bpp color at 2x/4x/8x MSAA
but left MS0 uncompressed because the only previously used kind (0xdb) was
blurry. `0003-nvc0-compress-32bpp-color.patch` enables the `C32_2C` kind
(0xd8) at MS0. The kind maps to the same uncompressed storage type (0xfe) in
both the gf100/gk104 and gm200/gp100 MMU tables, so it is valid for Fermi
through Pascal; Turing and later go through
`tu102_choose_tiled_storage_type()` instead. Scanout, shared and
display-target surfaces stay tiled but uncompressed, because the display
engine does not advertise a compressed scanout modifier; MSAA attachments are
exempt because they cannot be scanout. Set `NVC0_NO_COMPRESSION=1` to force the
uncompressed path.

The kernel side is shared where the paths overlap:

- `nvkm_uvmm_mthd_raw_map()` no longer forces `no_comp = true`; a compressible
  PTE kind now allocates tags from the framebuffer pool.
- `nouveau_bo_alloc()` selects a comp-capable page for UVMM buffers instead of
  the smallest 4K page. A compressed kind mapped through a 4K page fails with
  `-EINVAL` in `gf100_vmm_valid()`.
- `0034-drm-nouveau-uvmm-page-shift.patch` ports `select_page_shift()` so the
  128K comp-capable page is selected for UVMM maps.
- `NOUVEAU_GETPARAM_NVK_COMPRESSION` is a local getparam extension, not part of
  the upstream UAPI, so an unpatched kernel leaves NVK compression off.
- `0036` rejects a compressed kind when the selected page is not comp-capable
  (`-EINVAL` before the GPUVA is registered); `0037` clears compression for a
  BO smaller than the comp page. `0038` adds
  `NOUVEAU_GETPARAM_NVK_COMP_PAGE_SHIFT` (`0x1001`) so a userspace client can
  align an image to the real comp page instead of using a fixed threshold.
- `0041`/`0042` remove extra per-submit allocations in the kernel EXEC and
  VM_BIND paths without changing the UAPI.

## Wayland presentation on a muxless dGPU

`0005-nvk-wayland-feedback-queue.patch` moves the
`zwp_linux_dmabuf_feedback_v1` proxy to the WSI display event queue. It
otherwise inherits the default queue, so the private-queue roundtrip never
processes `main_device` or tranche events; NVK falls back to a slow cross-GPU
presentation path.

`0006-nvk-wayland-cross-gpu-explicit-sync.patch` keeps explicit sync off when
the compositor's display device differs from the client. On this muxless
laptop KWin runs on the Intel iGPU and advertises an NVIDIA sampling tranche,
so `same_gpu` stays true and the swapchain is allocated without a buffer blit;
the cross-GPU explicit-sync release timeline then stalls at `9-20 FPS`.
Falling back to implicit sync for that topology runs at the panel rate:
`41-73 FPS` for the 1280x720 cube, typically `50-55` on a 60 Hz eDP panel.

That is the real Wayland ceiling for a dGPU-rendered, iGPU-scanned-out window.
The earlier `1690 FPS` figure is the client's unthrottled render rate, not the
presented rate. XCB/Xwayland remains the stable high-throughput fallback at
about `310 FPS`. The Wayland `fifo` path is compositor-throttled; use
`immediate` for comparisons.

### Build and test without replacing the system Mesa

NVK needs a Rust toolchain (`rustc`/Cargo), `bindgen`, `cbindgen`, and the CLC
dependencies (`spirv-llvm-translator`, `spirv-tools`) at build time:

```bash
meson setup mesa/build/build-26.3.2 mesa/build/mesa-26.3.2 \
  --prefix=/usr --buildtype=release \
  -Dplatforms=x11,wayland \
  -Dgallium-drivers=nouveau,iris \
  -Dvulkan-drivers=nouveau,intel
ninja -C mesa/build/build-26.3.2
DESTDIR=$PWD/scratch/mesa-install ninja -C mesa/build/build-26.3.2 install
```

Then run the A/B with the staged NVK ICD:

```bash
export LD_LIBRARY_PATH=$PWD/scratch/mesa-install/usr/lib
export VK_DRIVER_FILES=$PWD/scratch/mesa-install/usr/share/vulkan/icd.d/nouveau_icd.x86_64.json
export DRI_PRIME=1

vkmark -b texture -s 1920x1080 --present-mode immediate
NVK_DEBUG=no_compression vkmark -b texture -s 1920x1080 --present-mode immediate
```

`mesa/tools/ab-compression.sh` automates two runs per mode with `vkmark` and
prints the mean delta.

## Caveats

- Mesa has no stable ABI for drivers. Install as a package that
  `provides`/`conflicts` the distro Mesa; do not mix a patched `libgallium` with
  distro Vulkan/GL libraries.
- Patches must not touch generated files.
- Upstream review happens on GitLab; this repository only carries local
  patches. Do not open GitHub pull requests against the upstream mirror.
- The pinned tarball is the canonical release from
  `https://archive.mesa3d.org/`, not a git snapshot.
