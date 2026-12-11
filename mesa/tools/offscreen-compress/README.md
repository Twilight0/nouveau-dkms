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
`--no-blend` disables color blending, which turns each layer into a
write-only replace and isolates the read side of the ROP path.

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
./vk-offscreen --size 1920x1080 --layers 16 --duration 3 --no-blend
```

The first run uses NVK image compression when the kernel advertises
`NOUVEAU_GETPARAM_NVK_COMPRESSION`; the second forces the uncompressed path.

## What it measures (GM108, 940M)

The compressed image is real: the image BO is created with
`tile_flags=0xd800` and a 2 MiB alignment. It does not improve throughput
because this test is limited by the ROP/L2 fabric, not by DRAM behind it:

| Size | 16-layer rate | Logical ROP traffic |
|---|---:|---:|
| 512x512 | 7472 layers/s | 15.7 GB/s |
| 1024x1024 | 1640 layers/s | 13.8 GB/s |
| 1920x1080 | 851 layers/s | 14.1 GB/s |
| 2560x1440 | 484 layers/s | 14.3 GB/s |

Blend versus `--no-blend` at 1920x1080/16 layers is `838` versus `846`
passes/s, so the destination read is not the limiter. Compression on/off at
the same size is `836-852` versus `855-857`, i.e. neutral inside run noise.
The logical ROP traffic saturates near the 16 GB/s DDR3 ceiling; the
hardware compression saves DRAM behind the L2, not the ROP-to-L2 fabric.
For bulk copies/fills that do not need the ROP, `vk-bandwidth` reaches
14.8 GB/s through the copy engine.

