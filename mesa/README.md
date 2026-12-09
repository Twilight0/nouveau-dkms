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
make fetch       # download and verify mesa-26.3.1.tar.xz
make check       # extract + apply patches/series with --fuzz=0
make build       # meson setup + ninja
```

The build tree lands in `build/mesa-26.3.1`, the build dir in
`build/build-26.3.1`. Packaging:

```bash
makepkg -si      # builds mesa-aliveos, replacing the distro Mesa
```

## Adding a patch

1. Create the change against the pinned tree (`build/mesa-26.3.1`).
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

## Caveats

- Mesa has no stable ABI for drivers. Install as a package that
  `provides`/`conflicts` the distro Mesa; do not mix a patched `libgallium` with
  distro Vulkan/GL libraries.
- Patches must not touch generated files.
- Upstream review happens on GitLab; this repository only carries local
  patches. Do not open GitHub pull requests against the upstream mirror.
- The pinned tarball is the canonical release from
  `https://archive.mesa3d.org/`, not a git snapshot.
