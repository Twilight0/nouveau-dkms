# Changelog

All notable changes to the **Nouveau Fermi Reclocking** project will be documented in this file.

---

## [Unreleased] — Fermi/Maxwell 1 dynamic reclocking (2026-12-09)

### In-Kernel Dynamic Clock Governor (universal `0006`, replaces the Fermi-only userspace daemon)
- **Policy moved into the driver** (`nouveau_drm.c`, `nouveau_drv.h`, folded into the universal PPWR telemetry patch):
  - The kernel now scales pstates from the hardware PPWR busy counters (`GR`/`CE`), with an idle hold-down, thermal hysteresis and a runtime-resume self-heal. This replaces `nouveau-dynclockd.py`, which was the only out-of-kernel governor (Fermi).
  - Scope is explicit: **Fermi (`NV_C0`) and Maxwell 1 (`GM10x`, chipset `0x110..0x11f`)**. Kepler (`NV_E0`) is left for its generation module; Maxwell 2 (`GM100`, chipset `>= 0x120`) and newer load signed ACR/PMU images and are deliberately excluded.
  - Pstates are selected generically from the VBIOS table by `(memory, core)` order (lowest / highest / one-step floor), not hardcoded IDs; the Fermi `0x10` overclock state is never a default target.
  - High-refresh display floor: when a CRTC runs `> 135 MHz` pixel clock or `>= 100 Hz`, idle holds the first state above the lowest (Fermi laptops drive the panel themselves; muxless parts have no CRTCs).
  - Tunable at runtime: `config=NvDynClkGovUpBusy=`, `NvDynClkGovIdleMs=`, `NvDynClkGovPollMs=` (default 250 ms), `NvDynClkGovTempC=`; disabled with `NvDynClkGov=false`.
  - A runtime-resume wake is treated as client activity: the governor requests the top state immediately and holds a 2 s boost window, so the first frames after idle are not clock-starved (~0.1 s instead of the previous ~2–3 s ramp).
- **PPWR engine masks derived from bound engines (2026-12-10)**:
  - The hard-coded `0x70` VDEC mask selected the legacy `PVLD`/`PPDEC`/`PPPP` decoders on Maxwell 1, where nvkm binds none of them. Their idle signals read active, so the `INCR_IF_NOT_ALL` counter incremented every cycle and `gpu_busy_detail` reported a false `vdec:100` even at idle.
  - The hard-coded `0x180000` CE mask assumed CE0+CE1. GM108 enables CE0+CE2 (`ce = 0x5`) and Tegra GK20A/GM20B enable CE2 only, so their copy-engine activity was not sampled; GF100/GF104/GF110 do have CE0+CE1.
  - `nouveau_hw_busy_masks()` now selects GR (`0x1`), FB (`BFB_PART0_REQ`, `0x80`), the legacy video decoders only when `msvld`/`mspdec`/`msppp` are bound, and one `PCOPY` bit per bound CE instance. Slots with no bound engine are stopped (mask `0`, mode `0`), because mode 2 with an empty mask would otherwise count every cycle. The new read-only `gpu_busy_signals` sysfs node exposes the raw `0x10a500` idle map and the armed masks.
- **Resume-safe pstate restore** (same patch):
  - `nvkm_pstate_work()` returns early when `pm_runtime_get_if_in_use() == 0`, which is true for the whole `->runtime_resume()` callback. The debugfs `pstate` node kept showing the requested state as selected while the hardware stayed at the boot clock (`405 MHz` core / `810 MHz` memory instead of `0f`).
  - A delayed work takes a usage reference and re-issues `nvkm_clk_pwrsrc()` 100 ms after runtime/S3 resume, and restarts the governor; both are cancelled on suspend/unload.

### Maxwell 1 (`GM107`/`GM108`) Generation Module (`0030`)
- **GM108 PTherm fallback (`0030`)**:
  - `g84_temp_get()` only reports a temperature when fuse strap `0x1a8` reads `1`. On GM108 (`10de:1347` / Lenovo `17aa:504d`) the strap reads `0` although the PTherm sensor is present: BAR0 `0x20400` reports 42–43 °C at idle.
  - `gm107_temp_get()` keeps the fuse path, then falls back to a sanity-checked `0x20400` read (`0`, `0xffffffff`, `0 °C` and `>150 °C` rejected, so a chip without a sensor still returns `-ENODEV`). This un-hides hwmon `temp1_input` and gives nvkm a real `clk->temp` instead of the `90 °C` default.
  - Verified: governor reports `state=0f measured_core=1063 measured_mem=2002` under load.

### Maxwell 1 BLCG / SLCG (`0031`/`0032`)
- **RM-derived clock-gating tables (`GM107`/`GM108`)**:
  - Extracted the 580.196.07 RM `{reg,value}` BLCG tables from `nvidia.ko` `.data` (the file is not stripped; `nv-kernel.o_binary` is embedded) and verified them against the GM108 mmiotrace capture. The GM107 set differs from the GK104 pack: several values move from `0x...42` to `0x...44`, `0x407000` is `0x4041`, `0x419cd4`/`0x419cdc`/`0x419f90` are `0x00000002`, and `0x419acc`/`0x419ccc` are not written.
  - `nvkm/engine/gr/gm107.c` now carries `gm107_clkgate_pack` and assigns `.clkgate_pack`; `nvkm/subdev/therm/gm107.c` adds `gm107_clkgate_enable()`/`fini()`, which only moves `ENG_CLK` to AUTO on GR/CE0/CE1 and leaves the `ENG_MANT`/`ENG_FILTER` byte and the `0x20288`/`0x2028c` idle filter alone, matching the trace (`0x22002254` -> `0x22002245`).
  - `0032` adds the RM's separate `{mask,reg+4,value}` half. The shared `nvkm_therm_clkgate_init` tuple grew a `mask` field (0 means a full write), and `gm107_clkgate_init()` does `nvkm_mask()` for nonzero masks. The GR pack now carries the GPC/ROP/main mask entries (`0x41871c`, `0x418bc0`, `0x41986c`, `0x41be2c`, `0x408a84`.., `0x4041f4`, ...).
  - `0032` also wires the FB/LTC/CE packs: `gm107_fb` gets `0x100d10..`/`0x17e030..`/`0x17e3e0`/`0x17e3c8` with masks (`0x100d14`, `0x17e050`, `0x17e35c`, `0x13c824`, `0x13cbe4`), and `gm107_clkgate_enable()` applies `0x08e000`/`0x0884e8`/`0x10aa70` because the CE engine has no clkgate hook.
  - Gated by the existing `NvPmEnableGating` option (default false).
  - GM108 A/B (`vkmark` cube, 10 s, 1280x720): gating off `300 FPS` / `48 C`; gating on `325`, `306`, `300 FPS` / `44`, `45`, `49 C`. Clocks and pstate are unchanged (`1063125/1001000`, `0f`). No regression, no measurable power win; the board has no `power1_input`, so temperature is the only proxy. The driver default stays `false`.

### NVK Maxwell 1 compression (`0033`)
- **NVK/NIL image compression on GM107/GM108**:
  - NVK/NIL already carries the nvc0 compressed PTE kinds (`C32_2C`, `C64_2C`, `C128_2C`, and the depth/stencil kinds), but `nvk_image_can_compress()` was gated to Turing+.
  - Kernel `0033` adds the local `NOUVEAU_GETPARAM_NVK_COMPRESSION` (0x1000) capability, removes the UVMM `.no_comp = true` hardcode, and makes `nouveau_bo_alloc()` select a comp-capable page for UVMM buffers. A compressible kind mapped through a 4K page previously failed with `-EINVAL` in `gf100_vmm_valid()`.
  - Mesa `0001-nvk-enable-maxwell-compression.patch` reads the capability and enables NVK compression on Maxwell A+. Mesa `0003-nvc0-compress-32bpp-color.patch` enables 32bpp MS0 nvc0 GL compression (kind `0xd8`, scanout/shared excluded, `NVC0_NO_COMPRESSION` opt-out) on Fermi through Pascal; NVK requires Kepler A+, so Fermi is GL-only.
  - `0034` ports the upstream UVMM `select_page_shift()` logic: the 1.4.0 code mapped every UVMM op with `PAGE_SHIFT` (4K), but compressed GM107/GM108 buffers use a 128K comp-capable page. The compressed kind was therefore mapped through a 4K page (or the bind failed), and NVK render-target writes faulted with `reason 02 [PTE]`. The `nouveau_uvma` now stores the selected shift and passes it through `nvif_vmm_raw_get/put/map/unmap`.
  - Mesa `0004-nvk-keep-small-images-uncompressed.patch` keeps images below 2 MiB uncompressed. Their 64 KiB alignment cannot satisfy the 128K comp page on GM10x, and the UVMM 4 KiB fallback faults the compressed PTE. This fixes Zink-on-NVK `VK_ERROR_DEVICE_LOST` with compression enabled. Zink+NVK `glmark2` now scores `222` (native nvc0 `393`; proprietary `1622`).
  - Kernel `0036-drm-nouveau-uvmm-comp-page.patch` rejects a compressed UVMM kind when `select_page_shift()` lands on a non-comp-capable page, so the bind fails with `-EINVAL` before the GPUVA is registered. `0037-drm-nouveau-bo-small-comp.patch` skips a compressed page larger than the BO in `nouveau_bo_alloc()` and maps the uncompressed kind through a fitting page, protecting the legacy VMM/nvc0 GL path.
  - A/B with `NVK_DEBUG=no_compression` and `vkmark` (two runs per mode; see `mesa/tools/ab-compression.sh`).

### Mesa 26.3.2 pin

- Moved the queue from the 26.3.1 to the 26.3.2 stable tarball. `0001..0005` apply with `--fuzz=0` (`0004` at a 19-line offset). Patched 26.3.2 measures `364-365 FPS` on XCB and `1695-1699 FPS` on native Wayland for the `vkmark` cube at 1280x720 immediate, versus `363` and `1664-1695` on patched 26.3.1.

### Wayland presentation (Mesa `0005`/`0006`)
- **NVK dma-buf feedback queue**:
  - `0005-nvk-wayland-feedback-queue.patch` sets the `zwp_linux_dmabuf_feedback_v1` proxy to `display->queue` before adding the listener. It otherwise inherits the default queue, so the private-queue roundtrip never processes `main_device` or tranche events; `same_gpu` defaults to true and NVK takes a slow cross-GPU presentation path (`10-20 FPS` for `vkmark` cube at 1280x720).
  - `0006-nvk-wayland-cross-gpu-explicit-sync.patch` records the compositor's display device from the first `SCANOUT` tranche, then `main_device`, then the first sampling tranche, and disables explicit sync when it differs from the client. On this muxless laptop KWin runs on the Intel iGPU and advertises an NVIDIA sampling tranche, so `same_gpu` stays true and no buffer blit is used, but the cross-GPU explicit-sync release timeline stalls. Implicit sync restores the panel rate: `41-73 FPS` for the 1280x720 cube, typically `50-55` on the 60 Hz eDP panel.
  - The earlier `1690 FPS` figure is the client's unthrottled render rate, not the presented rate. The real Wayland ceiling is the compositor's scanout/composite rate; XCB/Xwayland still gives about `310 FPS` and remains the high-throughput fallback.

### ZCULL info (`0035`)
- **ZCULL geometry for non-GSP GF100..GM2xx**:
  - `DRM_IOCTL_NOUVEAU_GET_ZCULL_INFO` exposes `nvkm_gr_zcull_info` to userspace. The geometry is derived from the GR topology (`width/subregion align = tpc_total * 16`, `pixel_squares_by_aliquots = 4 * 256`; `gf100/gf117_gr_init_zcull()` programs `NUM_ACTIVE_BANKS=4`) and the RM region constants (16 subregions, 5120 aliquots, 128 B/aliquot, 224/1344-byte headers).
  - `0035` backports the RM query to the r535/r570 GSP paths; `NvZcullInfo` gates the non-GSP fallback (default on Maxwell 1, opt-in elsewhere).
  - GM108 validation: `chipset=118 tpc=3 size=0 enable=1`, ioctl returns 0; NVK `vkmark` cube/effect2d/shading/texture run clean at 1920x1080. Performance A/B and Fermi/Kepler validation remain.

### Kernel telemetry, compression alignment and submit overhead (`0038`–`0042`)
- **Compressed-page shift to userspace (`0038`)**:
  - `NOUVEAU_GETPARAM_NVK_COMP_PAGE_SHIFT` (`0x1001`) returns the largest comp-capable VRAM page shift (`17` = 128K on GM10x) or `0` when the GPU has no comp page. This lets NVK/NIL align an image VA/size to the real page instead of using the fixed 2 MiB threshold in Mesa `0004`. The UVMM validation from `0036` remains the kernel safety net.
- **Unprivileged clock telemetry (`0039`)**:
  - `gpu_clock` reports the cstate the governor actually applied as `gpc:<kHz> mem:<kHz>`; `gpu_clock_measured` reports the GPC PLL readback; `gpu_pstate` reports the current VBIOS state ID (`%02x`) under `/sys/class/drm/card*/device/`. Profiling NVK no longer needs root or the debugfs `pstate` node. Reads while runtime-suspended report zero clocks.
  - The core conversion is generic: the GPC domain divider (`mdiv`, 2000 on GF100/GK104/GM10x and 1000 on GK20A) is used for both the cstate target and the PLL readback instead of a chipset check. The GPCPLL SDM field (`CFG2[7:0]`, signed and active only while `DVFS1[28]` is set) is decoded as `N + (sdm + 16) / 32`.
  - **Clock-cap correction:** the VBIOS vpstate table has a base clock (2143 MHz internal, 1071.5 MHz core) and a boost clock (2352 MHz internal, 1176 MHz core). Upstream `NvBoost=NONE` rejects csteps above `base_khz`, so the governor selected cstep 46 and the integer GPC PLL programmed `N=42` (2126.25 MHz internal, 1063.1 MHz core). The 1063 MHz reading was therefore the real base-clock cstep, not a fractional-decode artifact. The dynamic governor now selects `NVKM_CLK_BOOST_BIOS` unless the user sets `NvBoost`, and `nvkm_cstate_valid()` accepts a cstep when the board can supply its minimum vmap voltage (the requested voltage is clamped to the board maximum). This reaches cstep 54 (2352 MHz internal, 1176 MHz core); the integer PLL quantises it to 1164.4 MHz core, and the SDM decode covers hardware that enables the fractional divider. GM108 verified: a 60 s `vkmark` run holds `gpc:1176000` target / `gpc:1164375` PLL, `0f`, 1.2 V and 48-50 C; 1280x720 FPS is 309-317 and 1920x1080 is 128-130, so this scene remains memory/WSI-bound. `gpu_pstate` maps the internal list index to the VBIOS state ID, so it matches the debugfs node (`0f`, not `02`).
- **First-submit governor kick (`0040`)**:
  - `DRM_NOUVEAU_EXEC` calls `nouveau_dynclk_kick()` before the first push. If the governor is parked at the low state, it samples immediately and holds the top state for `400 ms`, so short benchmarks/jobs no longer start on the boot clock and wait for the next 250 ms poll.
- **EXEC/VM_BIND ucopy ownership (`0041`)**:
  - The `DRM_NOUVEAU_EXEC` push array and the `in_sync`/`out_sync` arrays were copied twice (from userspace, then `kmemdup()`-ed into the job). The job now takes ownership of the `vmemdup_user()` buffers (`kvfree()` on teardown), removing three allocations and copies per submit; VM_BIND removes two more.
- **VM_BIND op batching (`0042`)**:
  - `struct bind_job_op` entries are allocated as one `kcalloc()` array per bind job instead of one `kzalloc()` per op, and freed once. No change to the on-wire/GPUVA behavior.
- **GM108 video engines, no patch**:
  - NVIDIA documents GM108 as the Maxwell 1 exception without NVENC or NVDEC hardware. The upstream `nv118_chipset` omission is correct; no `.nvdec`/`.nvenc` entries were added. Video decode stays on the iGPU.

---

## [3.1.1] - 2026-12-08 (through v3.1.1-rc1)

### Fixes
- **Restore `0x02000000` (`READINC`) in `gt215_pmu_recv()` (`0011`)**:
  - Reverted an unintentional change in `patches/0011-drm-nouveau-fermi-pdaemon-fuc3-bootstrap.patch` (`nvkm/subdev/pmu/gt215.c`) that wrote `0x01000000` (`WRITEINC`) instead of `0x02000000` (`READINC`) to `0x10a1c0` before reading 4-word `MEMX` reply packets from `0x10a1c4`.
  - Verified against NVIDIA proprietary `NVE4` (`GK104` `10de:11b6`) hardware `mmiotrace`, where every PMU DMEM read uses `0x0200xxxx` and `0x10a580` is unused; fixes `pmu: MEMX 584d454d 584d454d 584d454d 584d454d` / `pmu reply timeout` (`-110`) regressions on Kepler (`GK104` GDDR5) and other non-Fermi GPUs using `PROC_MEMX`.
  - Added `test_0011_gt215_pmu_recv_readinc_preserved` to `testing/test_fermi_golden.py`.

---

## [3.1.0] - 2026-12-08

### Universal & General Nouveau Fixes (`0001`–`0009`)
- **Modern Per-Process DRM Telemetry (`0006`, `0007`)**:
  - Wired `drm_show_fdinfo` into `nouveau_driver_fops` (`nouveau_drm.c`), exposing `drm-total-vram`, `drm-shared-vram`, `drm-active-vram`, `drm-resident-vram`, and `drm-total-gtt` in `/proc/<pid>/fdinfo/*` for `nvtop` / `nouveau-ctrl`.
  - Moved the `PPWR` busy telemetry to universal slot `0006` with an explicit `device->pmu != NULL` guard (`GF117` has `.pmu = NULL`) and kept `0x10a504..0x10a54c` busyness counters conflict-free across non-Fermi PMU paths.
- **Idle Channel Before ENGOBJ Destruction (`0008-drm-nouveau-abi16-idle-channel-before-engobj-del.patch`)**:
  - Synchronizes `nouveau_sched_wait_idle(obj->chan->sched)` and `nouveau_channel_idle(obj->chan->chan)` in `nouveau_abi16_ioctl_del()` before `nvif_object_dtor(&obj->engobj)` to prevent Chromium/Electron `HUB`/`CTXCTL` `PAGE_NOT_PRESENT` faults at channel teardown.
- **Thermal Fan PWM Readback Mask (`0009-drm-nouveau-therm-mask-pwm-update-bit.patch`)**:
  - Masks bit 31 (`& 0x7fffffff`) on `0x00e118` PWM duty reads in `nv50_fan_pwm_get()` and `gf119_fan_pwm_get()` so pending PWM updates no longer overflow duty calculations to `0%`.
- **HDMI Graphics Content Type & Plane Blend Mode (`0003-drm-nouveau-display-120hz-and-backlight.patch`)**:
  - Sets `infoframe.avi.itc = true` and `HDMI_CONTENT_TYPE_GRAPHICS` in `nv50_hdmi_enable()` so HDMI TVs/monitors avoid overscan/cinema post-processing.
  - Registers `DRM_MODE_BLEND_PREMULTI` on `PRIMARY` and `CURSOR` planes in `dispnv50/wndw.c` (`rc12`) to eliminate `[PLANE:*] pixel format with alpha exposed but blend mode not setup` boot warnings.
- **Linux 6.18+ Workqueue Compat Shim (`0004-drm-nouveau-compat-shims.patch`, `rc12`)**:
  - Maps `system_unbound_wq` to `system_dfl_wq` on Linux `6.18+`, eliminating the `nv50_disp_atomic_commit_work` deprecated workqueue warning.
- **PCIe `CorrErr` W1C Clear (`0005-drm-nouveau-hardware-quirk-subsystem.patch`, `rc12`)**:
  - Clears `PCI_EXP_DEVSTA_CED` after `nvkm_pcie_set_link()` speed switches so `lspci` / AER logs no longer keep stale `CorrErr+` flags latched.
- **`PPWR` 31-Bit Wrap & S3 Resume Hardening (`0006-drm-nouveau-pmu-busy-telemetry-and-governor.patch`, `rc12`)**:
  - Hardens `nouveau_hw_busy_sample()` with a `5 s` `ktime_get_mono_fast_ns()` staleness re-prime and counter-reset anomaly guard against 31-bit counter wraps and S3 resume resets.

### Fermi Core, Shader, Display & Thermal Stabilization (`0010`, `0011`, `0019`)
- **PTHERM DI/DT Slowdown Bracket & Mux Hardening (`0010`)**:
  - Wraps Fermi `GPC` (`0x137100`) and `SYS` (`0x137100`) mux switches in `PTHERM` FSRM slowdown (`0x020004 & ~0x1ff`, `0x020160/80/a0`) with deterministic `PTIMER` settle waits computed from VBIOS `0x020130`/`0x020144` (replacing `0x0201e0` polling races), saves/restores boot `PTHERM` state, adds `prog_1` mux timeout retries + `mux_stuck` abort guards, and enables `hubk07`, `hubk06`, and `hubk01` (skipping crystal-bound `LTC2CLK` on chips such as `GF119`) using BIT `'P'` v4.0 flags, largest-`M` `GPC` PLL solver, `±2%` ceiling, `GPC` main divider, and NVIDIA mux ordering.
  - Fixes `read_div` for `doff == 7` (`0x1370e0` `SYS2CLK` PLL ref divider and `XBAR2CLK` sub-select `7`), drops `ENB_LCKDET` (`0x10`) in `prog_2`/`pll_keep`, adds Domain 7 `DISPCLK` (`0x00e9e0`) with active pixel-clock floor (`nvkm_disp_max_pclk_khz()`, `rc12`), and wires `GF108` `HUB2CLK ← XBAR2CLK` (`0x137180 = 0x07000002`, verified with clock counter `0x1373b0`).
- **Topology-Aware XBAR / MCLK Order, Voltage Timing & Cold-Chip VID (`0010`)**:
  - Orders memory before `XBAR` on rise and `XBAR` before memory on fall via `fermi_prog_mask` on `GF100..GF116` + `GF119` (while keeping `XBAR` outside memory on `GF108`/`GF117`), holds voltage if a mux/memory transition fails, adds a `195 us` VRM settle delay on `NV_C0` VID changes, and enforces BIT `'P'` v4.0 cold-chip voltage floors with `5 °C` thermal hysteresis (`nvkm_clk_vc_poll`).
  - Guards `nvkm_pstate_prog` against `pstate < 0` on AC/battery transitions (`rc2`) and matches `v7.3` clock API changes (`rc4`).
- **AC/DC PCIe Gen1/Gen2 & Battery P-State Cap (`0010`)**:
  - Keeps `07` and above at **Gen2 (`5.0 GT/s`)** on AC while holding `03` at **Gen1 (`2.5 GT/s`)**, enforces **P-State `07` max** + **Gen1** on battery (`clk->pwrsrc <= 0`), and orders PCIe link speed switches LIFO around clock rises/falls.
- **PMU Timeouts & Optimus Head Fix (`0011`, `0019`)**:
  - **`0011`**: Replaces polling with `wait_event_timeout(..., msecs_to_jiffies(1000))` on non-Fermi `gt215_pmu_send()` while keeping the bounded `100 ms` Fermi `gt215_pmu_recv()` loop and waiting for IMEM/DMEM scrubbers on PDAEMON reset (`rc4`).
  - **`0019`**: Replaces spurious `WARN_ON(1)` in `gf119_head_state()` on uninitialized Optimus muxless heads with `nvkm_debug()`.

### Fermi DDR3 `fexec` Memory Reclocking (`0014`–`0018`)
- **Standalone `fuc3`/`fuc4` Resident Interpreter (`0016`, `0018`, `rc3`–`rc8`)**:
  - Assembled standalone `envyas` `fexec` firmware supporting unshifted `GF119` (`fuc4`) I/O alongside `GF100..GF116` (`fuc3`), moved `WAIT_VBLANK` inside `fexec`, added `SCRATCH3` DMEM-offset diagnostics and bounded `MMIO_CTRL` waits, cleared `SCRATCH3` on error, programmed `GF119` `0x132020` `REFPLL`, and gated `0x100b0c` to `chipset < 0xd0`.
- **NVIDIA `390.157` Ground-Truth DDR3 Alignment (`0018`, `rc9`)**:
  - Implements two-step cold-bypass transition (boot bypass -> low MPLL -> high MPLL) with a `450 MHz` pre-warm threshold, `PRE_PHY` (`0x10f468..0x10f444` + `0x001548 = 0x80000102`), explicit `IDDQ` bit-1 clear on `0x132000`/`0x132020`/`0x10fe20`, `GF108` `0x137310` bypass divider, `MR1` (`0x10f304`) ODT/`DLLoff` programming, `0x11x620/628/630 & ~0x22222222` FBPA line bit-1 clearing above `750 MHz`, and odd JEDEC `WR` encodings (`9->5`, `11->6`, `13->7`) in `nvkm/subdev/fb/sddr3.c`.
  - Fixed redundant double VBlank wait / `0x6100c0` head read regression and snapshotted live FBPA registers from the first active partition.
- **Refactored C `fexec` Script Builder (`FEXEC_CORE_BEGIN..END`) & Golden Test Suite (`rc7`, `rc10`, `rc11`)**:
  - Extracted the pure-C DDR3 script generator (`gf100_ddr3_build_script`, `fexec_emit_refpll_core`, `gf100_ddr3_phy_unpack_raw`) in `patches/0018` so userspace tests compile the exact kernel C emitter directly with `gcc -Werror`.
  - **Phase 2 (`GF119`) & Universal Mid-Band DDR3 Fixes (`0018`, `rc11`)**:
    - Fixed critical `GF119` (`0xd9`) `0x137360` REFPLL mux regression (`rc10` set bit 1 = 1 = bypass to `405 MHz` while programming `0x132020/24` REFPLL at `567 MHz`, causing underclock/GNOME crash at `800 MHz`; now `uses_refpll = (chipset != 0xc1)` keeps bit 1 = 0 so `GF119` routes MPLL through `0x132020/24`).
    - Landed complete `GF119` NVD0 sequence in `0018`: `0x62c000` display ISO pause, skip forbidden `0x10f604` & `0x100b0c`, set `0x10f60c[28] = 1` on upper range, keep `0x10f830[2:1] = 0`, keep `0x1373f8[2] = 1`, `GF119` `0x10f808` formula, `0x100750`/`0x100710` range handshake, and `gf119_head_state` + `0x612004` timing support.
    - Enabled all `64/129` mid-band (`451..750 MHz`) DDR3 VBIOSes: bidirectional `0x11x620`/`628`/`630` (`& ~0x22222222` `>750 MHz`, `| 0x22222222` `451..750 MHz`), `0x10f874[26]` and `0x132018[28]` at `<=750 MHz`, pre-retune `0x132018[14]` clear when leaving `from_high`, and `0x10f830` `500 MHz` threshold on `<0xd0`.
    - Added numeric-delay `0x10f668` programming (`0x80000000 | r09_f0<<20 | r03_0f<<16 | r09_0f`) and `boot_f658` refresh when `135 MHz` and low-band `324/405 MHz` `ramcfg` differ (`en_668`).
  - Added `testing/test_fermi_golden.py` and `testing/test_fermi_fexec_c.c`: bit-for-bit Quadro 600 golden block checks, compiled real-C emitter parity across `390` transitions, and full 3-way DDR3 simulation across `1221` Fermi VBIOSes (`129` multi-pstate DDR3 boards).
  - Added `gf100_ram_has_active_head()` dynamic display-pause guard (`rc12`) for unquirked Optimus laptops, scoped `0x67` (`1030 mV`) `0f` voltage floor in `0013` strictly to Dell XPS L702X, returned `config=NvFermiMemReclock=true` to opt-in in `nouveau.conf` (`rc12`), and moved `GF119` (`chipset >= 0xd0`) `phy_tgt` emission before `0x100750`/`0x100710` `FBIO` calibration and `fexec_unblock()` (`rc13`).
  - RMW-preserved `0x62c000[7:0]` (`NVD0` Display ISO Pause/Unpause) and matched `_nv015937rm` `GF119` active-display `0x100c00`/`0x61c140` arbiter handling (`t24 << 22`, written post-`FBIO` calibration) (`rc14`).
  - Fixed `rc14` `0x100c00` clobbering on active-display `GF119` (`0018`, `rc15`): write **only** `0x61c140` (never `0x100c00`) when `gf119_disp` is active, matching `_nv015937rm` (`0x2f993c` vs `0x2f9a63`) verified via full Ghidra analysis of `390.157`.
  - Guarded `nvkm_pstate_work()` and `gf100_clk_prog*()` (`0010`, `rc15`) against Optimus runtime-suspend (`D3cold`) races (`pm_runtime_get_if_in_use()` + early `0xffffffff` bailout on `0x137100` / `0x137250+idx*4`).
  - Fixed `GF106` / pre-`0xd0` `0x10f668[31]` numeric DQS delay loss across `DDR3` upclock/downclock round trips (`0018`, final `3.1.0`): stopped clearing `0x10f668[31]` on `chipset < 0xd0`, latched the boot-time `0x10f668` state via `fexec_boot_668`, only emitted `DLL-OFF` `0x10f668` writes on change, and removed the forced `0x00090000` bits in `0x100c00` on `< 0xd0` (matching NVIDIA `390.157` `0x04000124` on `GF106M`), backed by the live-boot `Dell XPS L702X` `324 -> 900 -> 324` round-trip regression test (`test_gf106m_l702x_roundtrip_324_900_324_live_boot`) in `testing/test_fermi_golden.py`.

### Tooling & Documentation
- Added `-d|--desktop`, `--vt N`, `--modprobe-args`/`--`, and `-h|--help` to `tools/reload_nouveau.sh`.
- Added [`AGENTS.md`](../AGENTS.md) quick-navigation index and [`docs/MEMORY_RECLOCK_TRIAGE.md`](MEMORY_RECLOCK_TRIAGE.md) hex register triage manual.
- Fixed `README.md` module options (removed invalid standalone `NvFermiVblankSync=1` modprobe option) and synced `docs/MODULE_OPTIONS.md`, `docs/TODO.md`, and research audits (`FENCE_SYNC_NULL_DEREF_OOPS.md`, `NOUVEAU_FIX_AUDIT_AND_FERMI_FINDINGS.md`).

---

## [3.0.0] - 2026-11-29

### Major Features
- **Generic VBIOS-Driven DDR3 `fexec` Reclocking (`0018-drm-nouveau-fermi-generic-vbios-ddr3-fexec.patch`)**:
  - Replaced hardcoded per-board memory scripts with a generic resident `PDAEMON` `fexec` command interpreter (`fexec_interp.inc`) fed dynamically at runtime from each board's own VBIOS tables (`nvbios_rammapEm()`, `nvbios_timingEe()`, `nvkm_sddr3_calc()`, `gt215_pll_calc()`), covering Fermi `GF100..GF116` and `GF108` (`chipset < 0xd0`).
  - Pre-warms the resident Falcon interpreter at boot (`324 MHz bypass -> MPLL`) and syncs `gf100_ram_wait_vblank()` at `vdisplay - 10` (`~440-550 us` fast-path transitions).
- **Hardware `PPWR` Engine Busyness & VRAM `sysfs` Telemetry (`0019-drm-nouveau-pmu-hw-busy-sysfs.patch`)**:
  - Configures `PPWR` (`0x10a504..0x10a54c`) hardware cycle counters (`Ref`, `GR`, `FB`, `VDEC`, `CE`) on `card_type >= NV_C0 && device->pmu` and exposes unprivileged `0444` sysfs nodes under `/sys/class/drm/card*/device/`: `gpu_busy_percent`, `gpu_busy_detail`, `mem_info_vram_total`, and `mem_info_vram_used`.
  - Runtime-PM safe on Optimus laptops and auto-rearms after S3 suspend/resume; pairs directly with `nouveau-utils` `2.4.0+`.

### Removed / Cleaned Up
- Removed experimental `0006-drm-nouveau-disp-vbios-handoff-blank-quirk.patch` (`NvFermiVbiosHandoffBlank`), keeping display handoff clean without driver-side blanking workarounds.
- Added `docs/MODULE_OPTIONS.md` and `docs/research/WEDGED_RUNLIST_HANG.md`; updated `0016` channel recovery and `0010` core/shader pstates.

---

## [2.4.2] - 2026-11-25

### Bug Fixes
- **EDID Override Fallback for Displays Missing EDID EEPROM (`nouveau_connector_detect`, `0017-drm-nouveau-disp-detect-edid-override-fallback.patch`)**:
  - When DDC/analog detection finds no monitor, check `drm_edid_override_connector_update(connector) > 0` and bind the connector's digital encoder (`DCB_OUTPUT_TMDS` / `DP` / `LVDS`) as `connector_status_connected`.
  - Allows displays with missing or broken EDID EEPROMs (e.g., `drm.edid_firmware=...` or debugfs `edid_override`) to light up without also needing `video=<conn>:e`, while remaining a complete no-op when no EDID override is configured.

---

## [2.4.2] - 2026-11-25

### Bug Fixes
- **EDID Override Fallback for Displays Missing EDID EEPROM (`nouveau_connector_detect`, `0017-drm-nouveau-disp-detect-edid-override-fallback.patch`)**:
  - When DDC/analog detection finds no monitor, check `drm_edid_override_connector_update(connector) > 0` and bind the connector's digital encoder (`DCB_OUTPUT_TMDS` / `DP` / `LVDS`) as `connector_status_connected`.
  - Allows displays with missing or broken EDID EEPROMs (e.g., `drm.edid_firmware=...` or debugfs `edid_override`) to light up without also needing `video=<conn>:e`, while remaining a complete no-op when no EDID override is configured.

---

## [2.4.1] - 2026-11-25

### Bug Fixes & Hardening
- **FIFO Runlist Recovery Hardening (`nvkm_runl_rc`, `0016-drm-nouveau-fifo-kill-channels-on-rc-failure.patch`)**:
  - Track engine reset failures (`nvkm_engine_reset()`) and check the return value of `runl->func->wait(runl)` (`nv50_runl_wait()`) during runlist recovery (`nvkm_runl_rc()`).
  - If engine reset or runlist wait fails (`-ETIMEDOUT`), kill all remaining channels on the wedged runlist via `nvkm_chan_error(chan, false)` + `nvkm_chan_remove_locked(chan)` so pending `dma_fence` objects are immediately error-signaled (`-ENODEV`). This prevents `nv50_disp_atomic_commit_work` and `ttm_bo_delayed_delete` from deadlocking permanently in `D` state and freezing the Wayland/X11 compositor after a GPU fault.
- **CI & Tooling**:
  - Added `nvkm/engine/fifo/runl.c` to `UPSTREAM_FILES` in `testing/test-kernel-matrix.sh`.
  - Added a 3-attempt `zypper refresh -f` + `install` retry loop for `openSUSE Tumbleweed` in `.github/workflows/ci-kernel-matrix.yml` to survive transient `repo-oss` mirror syncs.
  - Added `tools/reload_nouveau.sh` helper for unloading/reloading `nouveau` from a text TTY.

---

## [2.4.0] - 2026-11-24

### Features & Hardware Support
- **Board-Gated DDR3 Falcon Executor & GF106 `0f` Clamp (`gf100_ram_new_`, `gf100_ram_calc_ddr3`)**:
  - Gated the resident Falcon DDR3 memory reclocking executor script to its exact board (`Dell XPS L702X GT 555M`, `10de:0dcd`, subsystem `1028:04b7`). Unsupported DDR3 boards now log `"no executor script for this board"` once and keep their boot memory clock while still applying core, shader, and voltage pstate transitions (resolving `-EINVAL` errors such as issue #46 on GF108 GT 730).
  - Scoped the `0f` pstate `VID 0x67` voltage clamp to GF106 (`NVC3`) so other boards (e.g., Quadro 600) preserve their VBIOS voltage targets.
- **Perf Table v0x40 DDR3 Memory Pair Discovery (`gf100_ram_init`)**:
  - Added `perfS[0x05]` (`nv_clk_src_mem`) parsing for perf table version `0x40` (skipping unused `0xff` entries), allowing GF108 boards (such as Quadro 600 `324000/800000 kHz` and GT 730 `405000/500000 kHz`) to discover their own VBIOS memory clock pairs instead of falling back to GF106M `324/900`.
- **GF108 Quadro 600 DDR3 Reclocking (`324 <-> 800 MHz`)**:
  - Added board-verified Falcon memx script (`fexec_code_gf108.inc`, generated by `tools/gen-fexec-gf108.py` from NVIDIA 390.157 PMU captures) supporting `324 <-> 800 MHz` transitions on Quadro 600 (`10de:0df8`, subsystem `103c:0835`), with bounded waits and FB_PAUSE/engine-gating recovery on error.
  - Fixed GF108 MPLL memory clock readback in `clk/gf100.c` to use `0x137320/0x137330` and avoid reading non-existent `0x132020/0x132024` registers (preventing PRIVRING faults).
  - Added `NvFermiMemProbe` and `NvFermiMemDryRun` debug options (both default `false`).

---

## [2.3.4] - 2026-11-22

### Bug Fixes
- **Fermi 120 Hz VBlank Reclock Synchronization (`gf100_ram_wait_vblank`)**:
  - Widened the pre-VBlank tight-poll approach zone from 40 to 160 active lines (`~1.17 ms` at 120 Hz) and increased the tight-poll loop cap to 2500 iterations so `usleep_range(80, 150)` cannot oversleep past VBlank onset and trigger mid-frame transitions (`vpos 319 -> 393`).
  - Handled wakeups that land directly at the start of VBlank (`vpos < 0 && vpos <= -(vblank_lines - 6)`) instead of skipping to the next frame.
  - Adjusted the trigger threshold from `vdisplay - 2` to `vdisplay - 10` (`~73 us` before VBlank onset at 120 Hz) so the `~530 us` `324 -> 900 MHz` transition and `0x001548` PHY commit latch complete inside 120 Hz's `466.3 us` VBlank window (`vpos 1069 -> -1`) without spilling into active scanout or causing frame stutter.

---

## [2.3.3] - 2026-11-04

### Features & Packaging
- **Early Module Loading Configuration for Plymouth and Initramfs-less Systems**:
  - Added `/usr/lib/modules-load.d/nouveau.conf` to automatically request synchronous loading of `nouveau` during early boot.
  - Ensures early Kernel Mode Setting (KMS) and frame buffer initialization are completed before Plymouth splash screens attempt display setup on systems without an initramfs, preventing delayed splash displays or skipped boot animations.
  - Updated packaging across Arch Linux (`PKGBUILD`), Debian/Ubuntu (`packaging/debian/rules`), and Fedora/RHEL (`packaging/rpm/nouveau-dkms.spec`).

---

## [2.3.2] - 2026-11-03

### Bug Fixes
- **Guard Fermi PMU Diagnostic Self-Tests Behind `NvFermiDiag` Flag**:
  - In `nvkm/subdev/pmu/gt215.c`, experimental Fermi PDAEMON microcode diagnostics (Falcon pause trigger, message audits, DMEM verify sweeps, and INFO/TEST reply waits) ran unconditionally during early probe. On boards with uncooperative PMU firmware (such as GF119M GeForce 410M), this caused repeated 2000 ms timeouts (8.5 seconds total stall during boot).
  - These tests are now guarded behind `nouveau.config=NvFermiDiag=1`, allowing normal boot device initialization to finish instantly without stalling display handover or triggering `plymouth-quit.service` timeouts.
- **Linux 7.2+ Workqueue Affinity (`WQ_PERCPU`)**:
  - Linux 7.2+ enforces that workqueues created via `alloc_workqueue()` specify either `WQ_PERCPU` or `WQ_UNBOUND`. Passing `0` triggered an in-kernel `WARN_ON` stack dump in `alloc_workqueue_va()`.
  - Added compatibility define `NOUVEAU_WQ_FLAGS` (`WQ_PERCPU` for Linux >= 7.2.0, fallback `0` on earlier kernels) in `nouveau_compat.h` and updated scheduler and DRM shared workqueue allocations in `nouveau_drm.c` and `nouveau_sched.c`.

---

## [2.3.1] - 2026-11-03

### Bug Fixes
- **Guard DRIVER_GEM_GPUVA compatibility shim for Linux kernels >= 7.3**:
  - On Linux kernels < 7.3, `DRIVER_GEM_GPUVA` is defined as an enum value rather than a preprocessor macro. Defining it as `0` in `nouveau_compat.h` caused `driver_features` in `nouveau_drm.c` to omit `DRIVER_GEM_GPUVA`, skipping `drm_gem_gpuva_init` and triggering a kernel oops in `drm_gpuvm_bo_evict` during buffer migration/eviction.
  - Fixes desktop failing to load or freezing on boot on Linux 6.18 through 7.2.
- **Packaging and Repository Updates**:
  - Synchronized prebuilt modules and DKMS packaging across Arch User Repository (AUR) and AliveOS repository.

---

## [2.3.0] - 2026-11-02

### Multi-Kernel Support & Infrastructure
- **Universal Linux Kernel Support (6.18 LTS through 7.3)**:
  - Centralized multi-kernel compatibility layer in `nouveau_compat.h`.
  - Full out-of-tree DKMS support across Linux 6.18 LTS (XanMod, CachyOS, upstream), Linux 7.2 Arch, and Linux 7.3 with Clang/LLVM=1.
  - Version-guarded compatibility shims for `drm_client` API, atomic mode setting, and GPUVA features.
- **Modularized Patch Queue**:
  - Reorganized the patch stack into numbered modular series (`patches/series`) separating universal compatibility shims from architecture-specific reclocking logic.
  - Automated monolithic `nouveau.patch` regeneration via Makefile.
- **Cross-Distro Packaging & CI**:
  - Added GitHub Actions multi-kernel CI matrix with automated build and packaging for Arch Linux (`.pkg.tar.zst`), Debian/Ubuntu (`.deb`), and Fedora/RHEL (`.rpm`).

---

## [2.2.3] - 2026-10-27

### VBlank Sync Guarantee
- **Zero-Tear VBlank Leading Edge Guarantee**:
  - Disallow mid-VBlank reclocking starts to prevent raster scan overrun into active picture.
  - Always synchronize reclocking to the true leading edge (`vpos` approach zone), ensuring complete execution inside blanking.

---

## [2.2.2] - 2026-10-26

### Stability & Memory Alignment
- **256-Byte Render Target Base Alignment**:
  - Enforce 256-byte hardware alignment in `nouveau_bo.c` and `nouveau_gem.c` for Fermi+ color targets.
  - Eliminate `PGRAPH DATA_ERROR 00000004 [INVALID_VALUE]` on method `0x0804`.
  - Restore solid upstream engine reset for graceful client recovery.

---

## [2.2.1] - 2026-10-26

### Packaging & Code Separation
- **Decouple Userspace Utilities**:
  - Separated userspace governor daemon, CLI, and TUI into standalone `nouveau-utils`.
  - Kernel module package now cleanly recommends `nouveau-utils`.

---

## [2.2.0] - 2026-10-25

### Zero-Stutter VBlank-Onset Memory Reclocking (`ramgf100.c`)
- **True NV50/GF100 Signed `vpos` VBlank Onset Sync (`gf100_ram_calc_vpos` / `gf100_ram_wait_vblank`)**:
  - Fixed the hardware scanline coordinate bias where NV50/GF100 `rgpos` (`0x616340`) counts `0` from VSync onset (`0..vblanke` is VSync + Back Porch, `vblanke+1..vblanks-1` is Active Scanout, and `vblanks..vtotal-1` is the 5-line Front Porch).
  - Previously, checking only `vline >= vblanks && vline < vtotal` missed 90% of VBlank and timed out after 50 ms during `usleep_range(200, 500)`, firing DRAM retraining mid-frame.
  - Now computes signed `vpos` from `vblanke` (`0x610ae8`), `vblanks` (`0x610af0`), and `vtotal` (`0x610af8`), steps in short 80–150 µs sleeps into the 40-line pre-VBlank approach zone, and tight-polls (`udelay(1)`) for the exact leading edge of VBlank (`vpos == 1077 -> -46`).
- **Zero Pre-Trigger Printk Latency & In-VBlank PHY Commit Latch (`0x001548`)**:
  - Removed the pre-trigger `nvkm_info()` between `gf100_ram_wait_vblank()` and `0x10a084 = cmd`, and replaced the post-trigger `usleep_range(500, 1000)` with a `udelay(2)` tight-poll so both the resident Falcon execution and the host `0x001548` PHY timing commit latch complete in **~470–535 µs (`vpos 1077 -> -12`)** entirely inside a single VBlank interval.
- **Boot-Time Resident Falcon Pre-Warm (`gf100_ram_calc_ddr3`)**:
  - Pre-warms the 896-word resident Falcon microcode executor (`fexec_code.inc`) during initial 324 MHz boot initialization so the very first `07` $\leftrightarrow$ `0f` transition executes on the sub-millisecond resident fast-path without a cold PDAEMON reset.

### ️ Governor Modernization & Zero-Sudo Telemetry (`nouveau-dynclockd` 2.0, `nouveau-ctrl`, `nouveau-tui`)
- **120 Hz Display Floor Guard (`DISPLAY_120HZ_FLOOR=true`)**:
  - Automatically detects active DRM CRTC modes via `libdrm.so.2`. When a high-refresh or high-dot-clock display (>135 MHz pixel clock, e.g. 1920x1080 @ 120 Hz) is active, clamps `idle_floor` to `07` (202/324 MHz), matching NVIDIA `390.157` IMP checks (`_nv002187kms`). Drops to `03` only at low pixel clocks or when DPMS is blanked.
- **Per-Application Profile Engine (`/etc/nouveau-dynclockd.d/*.conf`)**:
  - Added drop-in application profile configuration allowing custom P-state targets (e.g. `steam = 0f`, `blender = 10`, `mpv = 07`) with `apps.conf.sample` installed.
- **Bidirectional Manual Override Coordination (`/run/nouveau/mode`) & 20 ms Interruptible Wakeup**:
  - Coordinated manual locks between `nouveau-ctrl`, `nouveau-tui`, and `nouveau-dynclockd` via `/run/nouveau/mode` (`locked:<pstate>` vs `auto`) without stopping the daemon, keeping thermal runaway protection 100% active.
  - Added `sleep_interruptible()` (20 ms granularity) in `nouveau-dynclockd` so manual lock requests from `nouveau-ctrl set` and `nouveau-tui` are applied by the root daemon and reflected in `/run/nouveau/pstate` within ~20–40 ms—requiring **zero `sudo` password prompts** for normal users.
- **Unprivileged Telemetry Snapshots & Real-Time TUI Reload**:
  - Governor mirrors debugfs `pstate` and `clients` into world-readable `/run/nouveau/` snapshots. Non-root `nouveau-tui` and `nouveau-ctrl` operate with instant refresh and live `SIGHUP` reload hotkey (`R`).
- **Hardware GPU Interrupt Tracking & Hysteresis**:
  - Reads `/proc/interrupts` (`nvkm`) for sub-millisecond GPU load detection, combined with per-PID tick delta verification and PowerMizer hold-down timers (`HOLD_0F_SECONDS=8`, `HOLD_07_SECONDS=5`).

---

## [2.1.0] - 2026-10-04

### Kernel 6.18.55 Rebase & Compatibility
- **DRM client API compat (`nouveau_display.c`)**: version-guarded `drm_client_dev_suspend/resume` calls (1-arg on `>=6.18.55`, 2-arg before), tracking upstream `7910d69376`. Builds clean on both `6.18.52` and `6.18.55` headers.
- **Audited 6.18.53–55 nouveau changes**: only the client API breaks the build; remaining stable backports are logic fixes, not ported in this minimal rebase.

### Live VRAM Telemetry (exact, not estimated)
- **In-kernel accounting (`nouveau_debugfs.c`)**: new `VRAM: <used> MiB / <total> MiB used` line on the `pstate` node from the TTM VRAM manager (`ttm_resource_manager_usage`) and `ram_user`. Replaces the `gpuva` estimate, which stays empty on pre-UVMM Fermi.
- **Unprivileged access without udev**: the governor (root) publishes `/run/nouveau/vram` (`0644`, 15 s freshness guard); `nouveau-ctrl status` and `nouveau-tui` prefer it, fall back to direct debugfs (root). Live-verified as user.

### Governor Battery Awareness
- New `BATTERY_CAP=true` option (`/etc/nouveau-dynclockd.conf`): caps max state to `07` (P8) on DC power, matching proprietary `390.157`; full `0f` on AC. Power source shown in `status`/`tui`. Code-complete, field verification pending.

### VBlank-Aligned Memory Reclock (first iteration)
- New `gf100_ram_wait_vblank()` in `ramgf100.c`: starts the ~5 ms Falcon retraining at blanking onset (NV50 `rgpos 0x616340`, `NvFermiVblankSync=1` default, fail-open 50 ms timeout) so the pause lands on blanking + top lines instead of mid-frame. Full zero-pause remains a TODO. Field verification pending.

---

## [2.0.1] - 2026-09-19

### Bug Fix: S3 Suspend / Resume Resident Executor Self-Healing

This release resolves a critical GPU clock freeze occurring after resuming from system suspend (S3 sleep), where the GPU clock remained locked at P-State `07` (202 MHz core / 324 MHz memory) and refused to scale to higher performance states.

#### Kernel Module (`ramgf100.c`)
- **Zero-Overhead S3 Resume Handshake Signature Detection**:
  - Across system suspend/resume or Falcon hardware resets, PMU IMEM is cleared and `SCRATCH0` (`0x10a080`) drops to `0x00000000`.
  - The driver now verifies the resident microcode handshake signature (`0xE1EC0001`) before submitting fast-path mailbox commands.
  - If the signature is absent, the driver instantly detects the lost resident state, clears `fexec_resident_running = false`, and falls back to the cold initialization path without waiting for the 2-second fast-path timeout.
- **Subdevice Resume Hook Reset**:
  - Automatically resets `fexec_resident_running = false` inside `gf100_ram_init()`, ensuring every subdevice re-initialization cleanly refreshes driver state.
- **Fast-Path Timeout Auto-Recovery**:
  - On any fast-path timeout or mailbox communication failure, `fexec_resident_running` is automatically reset to `false`, allowing subsequent state changes to self-heal and re-initialize via the cold path.

---

## [2.0.0] - 2026-09-18

### Major Milestone: Full Bidirectional DDR3 Memory Reclocking & Telemetry Suite

This major release achieves the long-sought milestone of fully working, bidirectional DDR3 memory reclocking (`324 MHz` ↔ `900 MHz`) on NVIDIA Fermi (GF100–GF119) GPUs under Linux, paired with a flicker-free two-stage dynamic governor and a comprehensive telemetry management suite.

#### Kernel Module & Custom Falcon Executor Engine
- **Custom Resident Falcon Microcode Executor (`ramgf100.c` / `gf100.fuc3`)**:
  - Completely bypasses the legacy Tesla-era PMU MEMX queue interface (`gt215_pmu_send`) that previously failed on Fermi with PRIVRING hardware faults.
  - Implements a dedicated resident microcode loop (`resident_idle`) polling `SCRATCH1` (`0x10a084`), executing bidirectional memory reclocking in sub-millisecond fast-path via MMIO mailboxes.
  - Eliminates destructive PMC hardware resets (`0x000200`) and IMEM re-uploads during runtime state transitions.
  - **Hardware PHY Commit Latch (`0x001548 = 0x80000101`)**: Asserts bit-31 commit strobe immediately after DDR3 PHY register writes, eliminating data-eye phase jitter, page-table corruption, and storage-type faults under 3D load.
  - **Interrupt & Timer Masking**: Masks Falcon periodic timers, watchdogs, and interrupt lines, preventing unhandled double-trap exits into `STOPPED` (`UC=0x10`).
  - **PMU Falcon Clock Domain Protection**: Excludes domain `0x0c` (`nv_clk_src_pmu`) from clock calculation, preventing asynchronous PLL multiplexer switching from glitching the running PDAEMON microcontroller.
- **Synchronous Voltage Regulation (`nvkm_volt`)**:
  - Dynamically commands the Fermi PWM voltage controller (`0x1373f0`) to step core voltage up to factory **1.030 V** before entering P-State `0f`, and safely steps it down to **0.820 V** when downclocking to `07` or `03`.
- **Native 120 Hz eDP Display Support**:
  - Enables continuous VBlank pacing (`vblank_continuous=1`) and 6 bpc color clamp for full 119.97 Hz refresh on internal laptop panels.

#### Dynamic Frequency Governor (`nouveau-dynclockd`)
- **Flicker-Free Two-Stage Scaling**:
  - **Stage 1 (Desktop / Browser / UI)**: Dynamically scales core/shader between `03` (50 MHz) and `07` (202 MHz) while clamping memory at `324 MHz`. Transitions occur without DRAM retiming or scanout delay, achieving **100% flicker-free operation at 120 Hz**.
  - **Stage 2 (Dedicated 3D Graphics)**: Automatically boosts to `0f` (`590 MHz` core / `1180 MHz` shader / `900 MHz` memory @ 1.030 V) when dedicated 3D games, emulators, or benchmarks are launched.
- **Thermal Throttle Protection**:
  - Automatically caps maximum GPU clock state to `07` when core temperature reaches throttle limit (default: `80 °C` with `5 °C` hysteresis).
- **Persistent Configuration**:
  - Reads settings from `/etc/nouveau-dynclockd.conf` with automatic 1-second file mtime change detection and `SIGHUP` support.
- **Low-Power Startup**:
  - Immediately forces low-power idle state `03` upon service startup and boot.

#### Management & Telemetry Utilities (`nouveau-ctrl` & `nouveau-tui`)
- **Hardware Telemetry Integration**:
  - **Dell SMM Fan Speed**: Real-time RPM reading via platform hardware monitor (`dell_smm fan1_input`).
  - **PCIe Link Telemetry**: Real-time PCIe generation and lane width status (`2.5 GT/s Gen1 x16 [Max: 5.0 GT/s Gen2 x16]`).
  - **Colorized Thermal Indicators**: Three-tier status coloring (<65 °C Bold Green, 65–75 °C Bold Yellow, >75 °C Bold Red).
  - **Runtime Throttle Configuration**:
    - CLI: `nouveau-ctrl set_throttle_temp <temp>`
    - TUI: Press `t` to type a limit, or `[` / `]` to adjust interactively in Tab 1.
  - Clean display: Removed all legacy "(target: ...)" references.

#### ️ Reproducible Workflow Tools (`tools/`)
- `tools/nouveau-fermi-diag.py`: Standalone diagnostic tool dumping PCI IDs, VBIOS BIT tables (`P`, `M`, `U`, `C`), MMIO registers, and DRM clients.
- `tools/sniff-memory-reclock.py`: Direct BAR0 memory controller (PFB) and PHY DLL register delta sniffer.
- `tools/run-mmiotrace.sh`: Automated kernel MMIO tracing script for proprietary 390.xx driver analysis.

---

## [1.2.0] - 2026-09-06
- Initial interactive Curses TUI manager (`nouveau-tui`).
- Core & shader reclocking (202/405 MHz <-> 590/1180 MHz).
- Initial dynamic governor daemon (`nouveau-dynclockd`).
- Dell XPS backlight synchronization integration.

## [1.1.0] - 2026-08-30
- Native 120 Hz eDP display patch for Dell XPS L702X.
- Initial CLI reclocking utility (`nouveau-ctrl`).
- DKMS automated packaging.

## [1.0.0] - 2026-08-20
- Baseline out-of-tree Nouveau kernel module repository.
