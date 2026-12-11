# GM108 clock behaviour: nouveau vs NVIDIA 580.196.07

Hardware: Lenovo GeForce 940M, GM108 (`10de:1347`), 2 GB DDR3.
Nouveau: `nouveau-dkms` 3.1.1 branch, kernel 7.3.8.
NVIDIA: 580.196.07.

## VBIOS pstate table

`/sys/kernel/debug/dri/*/pstate` on nouveau:

```text
07: core 405 MHz          memory 810 MHz   AC DC *
0a: core 270-1176 MHz     memory 1600 MHz
0f: core 270-1176 MHz     memory 2002 MHz
```

The governor selects `0f`, the highest-memory state. Its core range reaches
`1176 MHz`, matching the NVIDIA P0 core clock.

## Observable NVIDIA behaviour

`nvidia-smi` sampling during all `vkmark` and `glmark2` scenes:

```text
3D load:  1176 MHz core / 900 MHz memory, P0, 97-99% GPU, no throttle
idle:     823 MHz / 800 MHz (P5) -> 250-405 MHz / 405 MHz (P8)
temp:     45-55 C
```

Every 3D scene stays at the same P0 point; there is no workload-specific
clock choice at this thermal headroom. `glmark2 texture` reaches 100% memory
utilization and still stays at 900 MHz memory.

## mmiotrace

Load-time trace: 113 CLK/REFPLL writes in one init burst, 1 PFB write, 8 PMU
writes.

Workload trace (all scenes plus idle gaps): 468 CLK/REFPLL writes in 11
bursts over ~30 s, no PFB or PMU writes. Each burst reprograms the clock tree:
source muxes (`0x137100`, `0x137168`, `0x13717c`), SYS/REF PLLs
(`0x137040`/`0x137044`, `0x1370e0`/`0x1370e4`), GPC PLL
(`0x137004`/`0x137010`/`0x137014`/`0x13701c`), and dividers
(`0x137148`, `0x13715c`, `0x1371d8`).

Decoding the GPC integer coefficients against the known 1176 MHz endpoint
(`0x12208`, P=1 N=34 M=8) gives a ladder:

```text
0x21408  345.9 MHz
0x21808  415.1 MHz
0x11408  691.8 MHz
0x11808  830.1 MHz   (matches the observed P5 823 MHz)
0x11c08  968.5 MHz
0x12208  1176.0 MHz
```

The proprietary driver steps through these points during its periodic
clock-tree updates and lands on 1176 MHz. The GPC PLL integer ladder is
approximately `f = 405 MHz * N / (8 * P)`; the 1063 MHz end point is `N=42`
and the 1176 MHz end point uses the boost cstep.

The VBIOS vpstate table separates a **base** clock from a **boost** clock:

```text
base  entry 1: 2143 MHz internal (1071.5 MHz core)
boost entry 0: 2352 MHz internal (1176 MHz core)
```

Upstream nouveau defaults to `NvBoost=NONE`, which makes
`nvkm_cstate_valid()` reject every cstep above the base clock. The governor
therefore selects cstep 46 (2143 MHz); the integer GPC PLL programs `N=42`,
or 2126.25 MHz internal, which is 1063.1 MHz core. The `1063 MHz` reading is
the real base-clock cstep, not a fractional-decode artifact.

With the VBIOS boost clock enabled (`NvBoost=1`, or the dynamic governor's
default after `0039`/`0006`), the governor can select cstep 54 (2352 MHz).
The same integer PLL lands on `N=46` (2328.75 MHz internal, 1164.4 MHz core,
about 1% low); the GPCPLL SDM field can represent the remaining fraction when
`EN_SDM` is set, and `read_pll()` now decodes it.

The voltage picture follows the same split. Cstep 46 uses vmap id 56, whose
speedo curve lands near `1.08 V`; this is the `1.075 V` seen in hwmon under
load. The top cstep 54 uses vmap id 64, whose nominal vmap value exceeds this
board's `1.2 V` limit. `nvkm_cstate_valid()` now accepts a cstep when the
board can supply its *minimum* vmap voltage, and `nvkm_volt_set_id()` clamps
the requested value to the board maximum, so cstep 54 runs at 1.2 V rather
than being rejected. No board-specific overvolt is applied.

Verified on the GM108 with a 60 s `vkmark` run: `gpu_clock` holds
`gpc:1176000`, `gpu_clock_measured` reports `gpc:1164375`, `gpu_pstate` is
`0f`, `in0_input` is 1200 mV and the temperature settles at 48-50 C. The
1280x720 result is 309-317 FPS and 1920x1080 is 128-130 FPS, essentially
unchanged from the 1063 MHz base cstep: this scene is memory/WSI-bound, so
the value is correct clock selection and telemetry, not a benchmark gain.

## Performance breakdown

`vkmark` cube, NVK GM108, 5 s per resolution:

| Resolution | FPS | GR busy | FB busy |
|---|---:|---:|---:|
| 640x360 | 1010 | 57% | 2% |
| 1280x720 | 318 | 82% | 4% |
| 1920x1080 | 130 | 77% | 3% |

NVIDIA at 1280x720: `423 FPS`, `97-99%` GPU utilization.

At 1280x720 the GPU is only 82% busy, so roughly 18% is CPU/WSI/submit
overhead. Normalizing NVK to the NVIDIA utilization (318 * 98/82 = 380 FPS)
leaves about 10% per-GPU-cycle efficiency, i.e. NAK/compiler. At 640x360 the
CPU/WSI path caps near 1000 FPS (57% GR).

The kernel submit path is not the bottleneck: the ftrace profile showed
`nouveau_exec_ioctl_exec` at 26.3 us, about 1.7% of one CPU at 641 exec/s.
The userspace syncobj churn is much larger: 16.8k create + 16.8k destroy +
11.2k handle-to-fd + 33.9k array-find in 8 s.

### Wayland vs XCB

NVK was rebuilt with `platforms=x11,wayland`; `VK_KHR_wayland_surface` is
present and `vulkaninfo` lists the 940M NVK device for it. The first Wayland
run collapsed to `19/20/10 FPS`: the `zwp_linux_dmabuf_feedback_v1` proxy was
on the default event queue, so the WSI private-queue roundtrip never processed
`main_device` or tranche events and `same_gpu` defaulted to true, selecting a
slow cross-GPU presentation path.

Mesa `0005-nvk-wayland-feedback-queue.patch` moves the feedback proxy to
`display->queue`. The feedback then reports the compositor's Intel display
device and an NVIDIA sampling tranche, so `same_gpu` stays true and no buffer
blit is used. Explicit sync is still cross-GPU (KWin runs on the Intel iGPU)
and its release timeline stalls at `9-20 FPS`.

Mesa `0006-nvk-wayland-cross-gpu-explicit-sync.patch` keeps explicit sync off
when the compositor's display device differs from the client. The same
`vkmark` cube at 1280x720 with immediate present then runs at `41-73 FPS`,
typically `50-55` on the 60 Hz eDP panel. That is the presented rate; the
earlier `~1690 FPS` figure was the client's unthrottled render rate, not the
display rate. Forcing linear buffers or the explicit-sync cross-GPU path is
slower. XCB/Xwayland remains the stable high-throughput fallback at about
`310 FPS`.

## Conclusions

- The VBIOS exposes a base clock (2143 MHz internal, 1071.5 MHz core) and a
  boost clock (2352 MHz internal, 1176 MHz core). Upstream `NvBoost=NONE`
  caps the governor at the base cstep, which is why nouveau reports 1063 MHz.
- Enabling the VBIOS boost clock (the dynamic governor now does this by
  default) reaches the 1176 MHz cstep. The integer GPC PLL quantises it to
  1164 MHz; the SDM decode is implemented for hardware that enables the
  fractional divider.
- The 1063 MHz reading was the real base-clock cstep, not a telemetry
  artifact. The voltage seen under load (`1.075 V`) also belongs to the base
  cstep; the boost cstep runs at the board maximum after clamping.
- There is no core-first or synthetic pstate to add; `0a` would only lower
  memory.
- Wayland presentation on this muxless laptop is limited to the compositor's
  presented rate (~60 FPS): the dGPU renders, the Intel iGPU scans out, and
  KWin composites the shared buffer. Cross-GPU explicit sync previously
  stalled at `9-20 FPS`; `0006` falls back to implicit sync for that topology
  and restores `41-73 FPS` (typically `50-55`). XCB at about `310 FPS` remains
  the high-throughput fallback. The first performance targets beyond that are
  NAK/compiler and the game's CPU path.
- The proprietary multi-step clock ladder is a transition mechanism, not a
  performance feature; there is no reason to replicate it.

## Reproduction

- Telemetry: `/sys/class/drm/card*/device/{gpu_clock,gpu_clock_measured,gpu_pstate}`.
- Resolution sweep: `vkmark -b cube -s <res> --present-mode immediate`.
- `gpu_busy_detail` sampled alongside the run.
- Mmiotrace: `scratch/mmiotrace-nvidia-session.sh` (local helper), raw trace
  in `scratch/bench/mmiotrace-nvidia-session-20261211-103939/`.
