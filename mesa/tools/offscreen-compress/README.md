# vk-offscreen

Minimal Vulkan throughput test for a dedicated, non-shared color image.

`vkmark` presents through a swapchain, which NVK treats as shared with the
display; `nvk_image_can_compress()` therefore returns false and the compressed
PTE path is never exercised. This tool renders into an offscreen
`VK_IMAGE_TILING_OPTIMAL` color attachment with blending enabled and no
present, so the image is eligible for NVK compression.

Each "frame" is one render pass that draws `--layers` full-screen blended
triangles into the same attachment. A readback at the end prints the first
pixel, which should be a roughly uniform blend of the fragment color.

## Build

```bash
make
```

The build uses the Vulkan headers vendored by the Mesa tree
(`../../build/mesa-26.3.1/include`) and falls back to system headers.

## Run

Use the staged NVK ICD so the system Mesa is not touched:

```bash
export VK_DRIVER_FILES=$PWD/../../../scratch/nvk-staged-icd.json
export DISPLAY=:0
unset WAYLAND_DISPLAY

./vk-offscreen --size 1920x1080 --layers 16 --duration 3
NVK_DEBUG=no_compression ./vk-offscreen --size 1920x1080 --layers 16 --duration 3
```

The first run uses NVK image compression when the kernel advertises
`NOUVEAU_GETPARAM_NVK_COMPRESSION`; the second forces the uncompressed path.
