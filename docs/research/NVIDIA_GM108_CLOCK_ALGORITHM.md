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
clock-tree updates and lands on 1176 MHz. The fractional registers are not
decoded by nouveau's `gk104_clk_read()`, which is why `gpu_clock_measured`
reports `1063 MHz` instead of 1176 MHz.

The selected cstate is not capped at 1124 MHz. The top cstep uses vmap id
`64`, and the speedo-dependent vmap formula lands on that entry's `1.075 V`
minimum on this board, so `nvkm_cstate_valid()` accepts it. Under load hwmon
`in0_input` reads `1.075 V`, matching the programmed voltage, and the GPC
PLL carries the 1176 MHz coefficients. The 1063 reading is the coarse
readback, not a second cap.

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
`display->queue`. With the feedback processed, the same `vkmark` cube at
1280x720 with immediate present:

The remaining `9-15 FPS` collapses correlate with the
`wp_linux_drm_syncobj` explicit-sync path, but the implicit-fence fallback is
not consistently fast: repeated runs range from `5` to `1700 FPS` depending on
the compositor's `same_gpu`/tranche state. Forcing linear buffers or the
cross-GPU path made it slower. Mesa `0006` therefore adds a diagnostic
`MESA_VK_WSI_DEBUG=no_explicit_sync` control instead of changing the default
policy. XCB/Xwayland remains the stable fallback at about `310 FPS`.

## Conclusions

- The governor already selects the correct top VBIOS state (`0f`): 1176 MHz
  core and 1001 MHz memory. NVIDIA's P0 uses the same core clock and a lower
  memory clock (900 MHz).
- The actual clock is 1176 MHz at the 1.075 V vmap minimum; the measured
  `1063 MHz` is a telemetry artifact, not a real clock deficit.
- There is no core-first or synthetic pstate to add; `0a` would only lower
  memory.
- Wayland presentation is compositor-state dependent (`5-1700 FPS` at
  1280x720 immediate); explicit sync is implicated, but there is no safe
  automatic policy yet. `0006` keeps the opt-out diagnostic. XCB at about
  `310 FPS` is the stable fallback. The first performance targets remain
  NAK/compiler and the compositor cross-GPU path.
- The proprietary multi-step clock ladder is a transition mechanism, not a
  performance feature; there is no reason to replicate it.

## Reproduction

- Telemetry: `/sys/class/drm/card*/device/{gpu_clock,gpu_clock_measured,gpu_pstate}`.
- Resolution sweep: `vkmark -b cube -s <res> --present-mode immediate`.
- `gpu_busy_detail` sampled alongside the run.
- Mmiotrace: `scratch/mmiotrace-nvidia-session.sh` (local helper), raw trace
  in `scratch/bench/mmiotrace-nvidia-session-20261211-103939/`.
