# Roadmap & TODO (`TODO.md`)

This document tracks completed milestones, open engineering tasks, and the multi-architecture roadmap for **`nouveau-dkms`**.

### Documentation Map
- **[`RECLOCKING_NOTES.md`](RECLOCKING_NOTES.md)**: Hardware register tables, Falcon microcode architecture, and decompiled NVIDIA `390.157` (`nv-kernel.o_binary` & `nv-modeset-kernel.o_binary`) specifications.
- **[`research/NOUVEAU_FIX_AUDIT_AND_FERMI_FINDINGS.md`](research/NOUVEAU_FIX_AUDIT_AND_FERMI_FINDINGS.md)**: Exhaustive cross-project hardware audit of `xnderv/nouveau-fix` (`mmiotrace` captures, 475 VBIOS images, 47 DDR3 rules, `GF119`/`GF117`/GDDR5 divergences, `PTHERM` `0x020130`/`0x020144` slowdown waits, `XBAR`/MCLK ordering, cold-chip voltage, and upstream bugs).
- **[`research/vram-pooling-and-compression.md`](research/vram-pooling-and-compression.md)**: Research paper on OpenCL 3.0 (`Mesa Rusticl`), quantized SLM execution, Unified `VRAM + GART` memory pooling, and GPU-compressed `nvzram`.
- **[`research/vulkan-on-fermi.md`](research/vulkan-on-fermi.md)**: Architectural analysis of Fermi (`NVC0_3D` / `NVC0_COMPUTE`) bound-descriptor Vulkan 1.0/1.1 feasibility (`nvk-fermi`).
- **[`research/video-encoding-architecture.md`](research/video-encoding-architecture.md)**: Video encoding architecture (`x264` OpenCL, Hybrid Compute-Shader `VA-API` H.264 encoder, Kepler/Maxwell `MSENC`) & PureVideo HD (`VP4`) hardware decode.
- **[`research/stereoscopic-3d-vision.md`](research/stereoscopic-3d-vision.md)**: Active-shutter stereoscopic 3D hardware reference and USB IR emitter protocol.
- **[`research/WINDOWS_391_35_OEM_QUIRKS_AND_3DVISION.md`](research/WINDOWS_391_35_OEM_QUIRKS_AND_3DVISION.md)**: Cross-OEM Fermi/Kepler/Maxwell notebook RM quirks (`VarBusLinkWidth`, `DitherAlgo6`, `ModesetBlankDelay`, `RmCeElcgWar1895530`, `RMI2cRevalidateDdcPortWAR`, `RMEdpPowerOnToMLTimeMs`) and 3D Vision USB PIDs/FX2 `0xC2` firmware layout from Windows WHQL `391.35`.
- **[`research/NVIDIA_470_256_KEPLER_MAXWELL1_FINDINGS.md`](research/NVIDIA_470_256_KEPLER_MAXWELL1_FINDINGS.md)**: Static binary findings from `NVIDIA-Linux-x86_64-470.256.02` (`flcnBootstrapOS_GK104` unsigned PMU through `GM107`/`GM108`, `acr*_GM200` ACR boundary, `750 us` `ISOHUB` MCLK FB-stop budget, `RMPcieGenSwitchOnPmu`, `RmMClkP5LinkTrainingWckStopClks`).
- **[`research/FECS_FIRMWARE_HARNESS.md`](research/FECS_FIRMWARE_HARNESS.md)**: Maxwell 1 custom FECS/GPC Falcon build toolchain (`tools/build-fuc.sh`), the host-to-FECS command path, why `ctxsw_size = 0` is correct, the `0044` context-switch watchdog, how the proprietary FECS/GPCCS images are read from an `mmiotrace`, the `0046` pipeline halt, and why ELPG is not ported.
- **[`research/GM108_GR_RM580_AUDIT.md`](research/GM108_GR_RM580_AUDIT.md)**: `GM108` GR audit against a `580.196.07` `mmiotrace`: why a custom Falcon firmware adds no frame rate at `1176 MHz` / `1001 MHz` / Gen3, context and icmd parity, the RM second-pass GR init behind `NvMaxwell1GrTuning`, and the deltas left unported.
- **[`research/GM108_BOOT_ANOMALIES_RCA.md`](research/GM108_BOOT_ANOMALIES_RCA.md)**: GM108 boot analysis and hardware results: the three `PRIVRING` read faults (`0x619444`, `0x6013d5`, `0x022554`), how the fault handler masks addresses, the NVK `VM_BIND` range that is not page-aligned, and the `nvidia.ko` load loop behind `NVRM ... already bound to nouveau`.
- **[`research/NVIDIA_340_108_TESLA_FERMI_FINDINGS.md`](research/NVIDIA_340_108_TESLA_FERMI_FINDINGS.md)**: Static binary findings from `NVIDIA-Linux-x86_64-340.108` (Tesla `GT212`/`GT21x` `OBJSEQ` `0x14` & `0x2d` VBlank opcodes, `750 us` / `1.2 ms` `ISOHUB` FB-stop ceiling, `GT21x` SDDR3 shmoo registers `0x100720`/`0x1111e0`/`0x111400`, `RMFBTrainingCMOS`/`CML`, and HWSQ `RmUnrollBurstForFbstop`).
- **[`CHANGELOG.md`](CHANGELOG.md)**: Release changelog and version history.

---

## Table of Contents
1. [Architectural Overview & Project Separation Blueprint](#architectural-overview--project-separation-blueprint)
2. [Completed Milestones](#completed-milestones)
3. [Kernel & Hardware Subsystems Roadmap](#kernel--hardware-subsystems-roadmap)
4. [Falcon Microcode & Memory Controller Expansion](#falcon-microcode--memory-controller-expansion)
5. [Dynamic Governor Modernization](#dynamic-governor-modernization)
6. [Telemetry, Modern DRM/DRI APIs & Wayland Explicit Sync](#telemetry-modern-drmdri-apis--wayland-explicit-sync)
7. [Compute, VRAM Pooling, Video Firmware & Research](#compute-vram-pooling-video-firmware--research)
8. [Wayland EGL Stability, Full OpenGL 4.3–4.6 Feature Parity & Robust MMU Fault Recovery](#wayland-egl-stability-full-opengl-4346-feature-parity--robust-mmu-fault-recovery)
9. [Project Evolution: nouveau-dkms, Multi-Kernel CI & Cross-Distro Packaging](#project-evolution-nouveau-dkms-multi-kernel-ci--cross-distro-packaging)
10. [Companion Suite (`nouveau-utils`) & Upstream Strategy](#companion-suite-nouveau-utils--upstream-strategy)

---

## Architectural Overview & Project Separation Blueprint

This project strictly separates components requiring direct MMIO register access, hardware interrupt servicing, or kernel DRM hooks (**`nouveau-dkms`**) from companion userspace daemons/CLI tools (**`nouveau-utils`**) and graphics/compute compilers (**`mesa-aliveos`** / upstream Mesa & runtimes).

```mermaid
graph TD
    subgraph KERNEL["1. Kernel Driver Repository (nouveau-dkms)"]
        K1["nouveau.ko (Out-of-Tree DKMS Driver)"]
        K2["Resident Falcon Microcode (memx_exec_custom.fuc)"]
        K3["Kernel Compatibility Shims (nouveau_compat.h)"]
        K4["VRAM Block Device /dev/nvram0 (Mode B Engine)"]
    end

    subgraph TOOLS["2. Standalone Companion Suite (nouveau-utils)"]
        T1["Dynamic Governor 2.0 (nouveau-dynclockd.py)"]
        T2["Management CLI & TUI (nouveau-ctrl & nouveau-tui)"]
        T3["3D Vision USB IR Emitter Daemon (nv3dvision-ir)"]
        T4["Firmware Extractor (nouveau-extract-fw)"]
    end

    subgraph MESA["3. User-Space Graphics & Compute (Mesa & Runtimes)"]
        M1["Mesa Rusticl: Raise CL_DEVICE_MAX_MEM_ALLOC_SIZE"]
        M2["Mesa Gallium VA-API: Hybrid Compute-Shader H.264 Encoder"]
        M3["Mesa NVK: Bound-Descriptor Vulkan for Fermi (nvk-fermi)"]
        M4["llama.cpp / CLBlast: Local SLM / LLM Inference"]
    end

    KERNEL <--> TOOLS
    KERNEL <--> MESA
```

---

## Completed Milestones

- [x] **`v1.0` — Baseline Fermi Core & Shader Reclocking**:
  - Implemented core and 2× hot-clock shader scaling (`50/101 MHz`, `202/405 MHz`, `590/1180 MHz`).
  - Unlocked 120 Hz eDP display mode (`1920x1080 @ 120 Hz`, pixel clock `396.36 MHz`). *(Zero-flash VBlank transitions tracked in §1 below.)*
- [x] **`v1.1` — Factory Voltage Regulation & State `10` Overclock**:
  - Resolved `0f` VMAP undervolting bug (`870 mV` → factory `1030 mV` / `VID 0x01`).
  - Added and verified synthetic **`10` OC P-State** (`700 MHz` core / `1400 MHz` shader / `900 MHz` DDR3 @ `1.030 V`, **403.2 GFLOPS FP32**, +18.6% compute), gated by `config=NvFermiOC=true`.
- [x] **`v1.2` — Telemetry Suite (`nouveau-ctrl` / `nouveau-tui`) & Dynamic Governor (`nouveau-dynclockd`)**:
  - Built CLI utility [`nouveau-ctrl`](nouveau-ctrl), interactive curses dashboard [`nouveau-tui`](nouveau-tui), and background governor [`nouveau-dynclockd.py`](nouveau-dynclockd.py) with thermal hysteresis protection and Dell SMM fan RPM readout.
- [x] **`v2.0.0` — Full Bidirectional DDR3 Memory Reclocking (`324 MHz` ↔ `900 MHz`)**:
  - Built custom resident Falcon microcode executor (`memx_exec_custom.fuc`) running on `PDAEMON` (`0x10a000`) via MMIO mailboxes (`SCRATCH2`/`SCRATCH3`), bypassing broken Tesla `MEMX` queues.
  - Added hardware DDR3 PHY commit strobe latch (`0x001548 = 0x80000101`) and excluded PMU clock domain `0x0c` from PLL switching (`RECLOCKING_NOTES.md` §8.3), unlocking full **43.2 GB/s** bandwidth (2.78× over boot clock).
- [x] **`v2.0.1` — S3 Suspend/Resume Self-Healing & Dynamic PCIe Gen1 ↔ Gen2 Scaling**:
  - Implemented `SCRATCH0 == 0xE1EC0001` handshake verification in `ramgf100.c` to detect cleared Falcon IMEM after S3 sleep and automatically cold-bootstrap without timeout (`RECLOCKING_NOTES.md` §8.4).
  - Verified automatic PCIe link speed switching between **Gen1 (`2.5 GT/s x16`)** in `03`/`07` and **Gen2 (`5.0 GT/s x16`, `8.0 GB/s`)** in `0f`/`10` (`0x02241c` / `0x088460` / `0x088088`).
- [x] **`v2.1.0` — Kernel `6.18.55` DRM Rebase, Live TTM VRAM Telemetry, Battery Cap & Initial VBlank Wait**:
  - Added `LINUX_VERSION_CODE`-guarded compatibility for the 1-argument `drm_client_dev_suspend()` / `drm_client_dev_resume()` API introduced in Linux `6.18.55` (`nouveau_display.c`).
  - Added exact in-kernel TTM VRAM accounting (`VRAM: <used> MiB / <total> MiB used` on debugfs `pstate`) and unprivileged `/run/nouveau/vram` snapshot for `nouveau-ctrl` and `nouveau-tui`.
  - Added `BATTERY_CAP=true` AC/DC power-supply awareness to `nouveau-dynclockd` (capping to `07` on battery, allowing `0f`/`10` on AC).
  - Added initial host-side `gf100_ram_wait_vblank()` (`NvFermiVblankSync=1`).
- [x] **`v2.2.0` — Zero-Stutter Signed-`vpos` VBlank Memory Reclocking & Zero-Sudo Dynamic Governor**:
  - Implemented true NV50/GF100 signed `vpos` calculation in `ramgf100.c` (`gf100_ram_calc_vpos()` / `gf100_ram_wait_vblank()`), stepping in 80–150 µs sleeps to the 40-line approach zone and tight-polling (`udelay(1)`) the exact VBlank leading edge (`vpos 1077 -> -46`).
  - Removed pre-trigger printk delays and tight-polled resident Falcon completion (`udelay(2)`), latching host `0x001548` DDR3 PHY timing commit in 477–535 µs entirely within VBlank.
  - Added boot-time resident Falcon pre-warm (`cmd = 0`) at 324 MHz in `gf100_ram_calc_ddr3()`.
  - Upgraded `nouveau-dynclockd.py` 2.0 with unprivileged `/run/nouveau/mode` coordination, real-time unprivileged telemetry snapshots, 120 Hz display floor guard (`>= 07`), and `/etc/nouveau-dynclockd.d/*.conf` per-application profiles.
  - Co-located Falcon assembly source `fexec_code.fuc` with `fexec_code.inc` and added `tools/build-fexec.py`.
- [x] **Decompilation of `NVIDIA-Linux-x86_64-390.157` (`nv-kernel.o_binary` & `nv-modeset-kernel.o_binary`)**:
  - Solved the Fermi `PDAEMON` context-switch handshake (`_nv029647rm`), `OBJSEQ` opcode `0x3a` + `0x13d7f4` partition write-buffer flush (`_nv031754rm`), zero-flash `ISOHUB` + in-Falcon `WAIT_VBLANK` (`_nv031916rm`), `0x132004 = 0x10012702` P3 `650 MHz` formula (`_nv010738rm`), and 120 Hz 3D Vision eDP `8 bpc → 6 bpc` step-down (`_nv002219kms`). Documented in [`RECLOCKING_NOTES.md` §10](RECLOCKING_NOTES.md#10-concrete-reverse-engineering-findings-from-nvidia-390157-nv-modeset-kernelo_binary--nv-kernelo_binary).

---

## Kernel & Hardware Subsystems Roadmap

### 1. Eliminating Screen Flashes During Clock Changes (True Zero-Flash VBlank Memory Reclocking)
*(Full hardware specification in [`RECLOCKING_NOTES.md` §10.4](RECLOCKING_NOTES.md#104-nv-kernelo_binary-the-rm-sequencer-objseq--seqscript--memx-bytecode-emitter-api--zero-flash-vblank-pipeline) and cross-validated against `xnderv/nouveau-fix` empirical traces (`docs/2026-11-24/seq-ops.md`, `docs/2026-11-25/ddr3-field-map.md`, `docs/2026-11-26/two-monitors.md`, `docs/upstream/`). 390-blob REA: `nv-kernel.o_binary` string-anchored functions `_nv010494rm` (`RmIsoHubMCLKSwitch`), `_nv012821rm` (`RMOnDemandVBlank`), `_nv012818rm` (`RMGlitchlessModeset`, 0xdb5 bytes), `_nv011282rm` (`RmNvsrFlickerControl`), `_nv019868rm` (`RMFermiMinGpmFifoDepth`); static objdump+reloc-xref route, Ghidra not required)*
- [x] **Zero-Stutter Signed-`vpos` VBlank Memory Reclocking (`v2.2.0` / `v2.2.1`)**:
  - Implemented in host-side `ramgf100.c` with signed `vpos` calculation (`gf100_ram_calc_vpos` / `gf100_ram_wait_vblank`), approach-zone micro-sleeps (`80–150 µs`), tight polling the leading edge of VBlank (`vpos == 1077 -> -46`), and host `0x001548` PHY commit latch completing in `470–535 µs` inside VBlank without visual stutter.
- [x] **Move `WAIT_VBLANK` Inside `fexec` (`FEXEC_OP_WAIT_VBLANK`, `< 50 ns` Reaction Latency, `v3.1.0-rc3`)**:
  - Implemented `FEXEC_OP_WAIT_VBLANK` directly inside `fexec_interp.inc` (`0018`) to poll display `rgpos` from Falcon before `fexec_block()`, eliminating VBlank-entry jitter without host/Falcon PRIVRING faults.
- [x] **Active-Display `GF119` (`NVD0`) DDR3 Memory Reclocking & `PDISP` Hang Fix (`v3.1.1`)**:
  - Verified on Sony VAIO VPCEH18FA (`GF119M` 410M, discrete LVDS): skipped `gf100_ram_wait_vblank()` sleep inside `nvkm_clk_fermi_prog()`'s split-clock window (`~10–16 ms` -> `~2 ms`), dropped `0x610700[0]` DMA hold, restored in-Falcon `0x62c000 = 0x03030000 -> 0x03030300`, moved `0x10f468..444` and guarded `0x10f050` RMW to host PRE/POST (removing in-Falcon `0x001548` & blind `0x10f050`), and added `HUB2CLK`/`SYS2CLK` pre-mux post-divider updates on downshift (`0010`, `0018`).
- [ ] **Zero-Blink Pre-Split VBlank Alignment for `GF119` (`NVD0`, `v3.1.2`)**:
  - Eliminate the brief single-frame transition blink on active-display `GF119` boards by synchronizing to VBlank **before** `nvkm_clk_fermi_prog()` splits core/HUB/XBAR clocks (accounting for ~0.8–1.0 ms `ret1` lead time) — never reintroducing a VBlank sleep *inside* `gf100_ram_fexec_run()` between `ret1` and `ret2`.
- [ ] **Single-Kernel DKMS Build/Install Helper Script (`v3.1.2`)**:
  - Add a lightweight root helper script (per `@Bonjour540`'s suggestion) to build and install the DKMS module only for the currently running kernel (`-k $(uname -r)`), saving 15+ minutes on multi-kernel setups during RC testing.
- [ ] **Match NVIDIA `op 0x14` VBlank-End Phase (`0x0` → `0x10000`, `nouveau-fix` `seq-ops.md`)**:
  - `nouveau-fix` decoded `OBJSEQ` opcode `0x14(state, timeout)`: bit `0` = head index, bit `16` = negate (`0x0` = wait for Head 0 vblank, `0x10000` = wait for Head 0 **not** vblank). NVIDIA executes the memory script right **after** VBlank ends rather than at VBlank start like upstream `memx`. Test whether waiting for VBlank entry + end (or keeping shortest critical section inside active VBlank vs blank-end window) eliminates `0x616308` bit 4 underflows at `120 Hz` (`~0.33 ms` VBlank vs `0.67 ms` at `60 Hz`).
- [ ] **Dual-Monitor VBlank Phase Synchronization & `0x62c000` GF119 Display Pause (`two-monitors.md`, `ddr3-field-map.md`)**:
  - **Multi-monitor phase skew (`0x616308` / `0x616b08` bit 4 underflows):** Identical heads connected at boot share a `~590 µs` common VBlank (`~3 µs` skew → `0/15` glitches), whereas a hotplugged secondary output sits shifted by `~5.3 ms` (`0 µs` common VBlank), causing horizontal bands and full-screen blinks on long scripts (`0.4–0.8 ms`); mixed `50/60 Hz` yields a drifting band. Even NVIDIA 390 locks clocks at top P-state on affected dual-monitor setups (`ASUS GT 630`). Evaluate atomic phase resync via two-step `drm_atomic_helper_suspend()` / `drm_atomic_helper_resume()` (note: single-commit `nv50_head_atomic_check` skips unless `off -> on`) or governor multi-head skew detection via PMU `0x10a7c4` (bit 3 = Head 0 vblank, bit 4 = Head 0 hblank/line pulse, bit 5 = Head 1 vblank).
  - **Display ISO pause register & head masks:** `0x611200` nibble groups (`[5:4]`, `[9:8]`, `[13:12]`) control Head 0 vs Head 1 pause; `0x3300`/`0x3330` masks underflow flags while shifting glitches to black bands. Crucially, on **`GF119` (`0xd9`, `NVD0` display)**, NVIDIA pauses display memory reads via **`0x62c000`** (`5/5` GF119 traces) rather than GF100–GF116 `0x611200` — verify against `_nv015937rm` and update `fexec` DDR3 emitter.
- [ ] **Pre-`STOP_FB` Display `ISOHUB` Critical Watermark Spool-Up (`_nv031916rm` / `_nv031860rm`, `_nv010494rm`)**:
  - Boost `ISOHUB` (`0x616300+` / `0x610050`) watermarks to critical force-fill mode before `WAIT_VBLANK` so the display line buffer FIFO is 100% full before DRAM enters Self-Refresh, and restore normal watermarks after `RESTART_FB`. `_nv010494rm` (`.text+0xebac0`, string-xref at `+0xebba7`) is the blob's hub-switch sequencer — disassemble for exact order. *(Note: `nouveau-fix` Test 98 proved EVO manual hold `0x610300` / GF119 `0x610700` bit 0 is not needed for single-head underflow prevention across 2,400 cycles.)*
- [ ] **GPM FIFO Minimum-Depth Guard (`_nv019868rm`, `RMFermiMinGpmFifoDepth`)**:
  - Check/program display FIFO watermark depths before retraining (blob uses `$0x700`/`$0x6050`/`$0x100`-class constants); abort-or-defer the reclock if margins are below threshold instead of retraining blindly. Nouveau currently inherits whatever the VBIOS left — thinnest margin is at 120 Hz scanout during retrain.
- [ ] **Treat Glitchless as a Modeset Property (`_nv012818rm`, `RMGlitchlessModeset`)**:
  - Blob sequences display-timing changes through a dedicated state machine that keeps the pipeline fed; our reclock bypasses modeset entirely. Long-term: route MCLK transitions through the atomic commit path instead of firing them from the governor side-channel.
- [ ] **FB Partition Write-Buffer / Sync Strobe Flush (`0x13d834 + 0x40 * (active_parts - 1)` & `0x13d7f4`, `_nv031754rm` Opcode `0x3a`)**:
  - `nouveau-fix` (`mem-meaning.md` §7–9, `ddr3-generator.md`, `seq-ops.md`) established the exact NVIDIA `0x13d8x4 = 0` strobe rule across 1,087 occurrences on 9 Fermi chips: present iff `active_fbps >= 2` (derived from `0x022438 - hweight(0x022554)`: `GF108` 1 active FBP / 2 FBPA = `0x13d834`; `GF106` 2-part = `0x13d874`; `GF114`/`GF116` 3-part = `0x13d8b4`; 4-part = `0x13d8f4`; `GF100`/`GF110` 5–6-part = `0x13d934`/`0x13d974`; **absent** on single-controller `GF117`/`GF119` and Kepler+). Functions as an XBAR-side write counter tracking `0x10f600..0x10f8ff` writes (`N = 1..7`), flushed via `wr32(0x13d8x4, 0)` + `0x3a(N)` wait (`250 ns * N` on DDR3; `~25 MCLK` cycles on GDDR5: `186 ns @ 135`, `78 ns @ 324`, `11–16 ns @ 1.6–2.1 GHz`) before clock/FB writes. Pair with `0x13d7f4 + (part << 6)` partition write-buffer drain. *(Never access non-existent partitions — causes `PRIVRING` fault.)*
- [x] **Port `GF117`/`GF119` Single-Strobe GPIO VID (`00dfd8a8`) & MEMX/`gf100_ram_prog` Error Propagation (`7acba3c0`/`2c44a6d3`) (`v3.1.1-rc4`)**:
  - `0019`: Added `gf119_gpio_set_vid()` (serialized with `drive_lock`) to stage all VBIOS VID pins (`0x00d610 + line*4`) before firing a single `0x00d604[0]` strobe on `GF117`/`GF119`, preventing transient intermediate VRM voltages during `07 <-> 0f` transitions.
  - `0011` / `0012`: Propagate `nvkm_pmu_send()` errors in `nvkm_memx_fini()` and `ram_exec()` errors in `gf100_ram_prog()`.
- [ ] **Synchronous P-State Error Reporting (`nouveau-fix` `512a1c6e`) & `GF119` Early `tRFC` (`<= 750 MHz`) / `GF108`+`GF116` `BIT 'I'` Conditional 6× `0x10f324` (`90ecc3d8`) (`v3.2.0`)**:
  - Return synchronous pstate transition errors to `debugfs/pstate` callers (`#57`), handle `GF119` `500`/`600 MHz` early `0x10f290[16:8]` `tRFC` update, and check `BIT 'I'` raw-strap predicate `(0x101000 & 0x3c) == 0x18` for 6× `0x10f324` on `GF108`/`GF116` `324 MHz` DLL-ON entry.
- [x] **Pre-Warm Falcon Executor at Boot/Resume & Decouple PCIe Retraining**:
  - Pre-warms the resident Falcon executor at initial 324 MHz boot (`gf100_ram_calc_ddr3()`) so runtime P-state changes execute on the sub-millisecond resident fast-path without cold PDAEMON resets. PCIe link retraining ordering is preserved before `calc`.
- [x] **DRM / `dispnv50` Kernel Warning Cleanliness (`blend mode` & `workqueue`)**:
  - [x] Registered `DRM_MODE_BLEND_PREMULTI` blend mode property on `NV50`–`GP10x` `PRIMARY`/`CURSOR` planes in `dispnv50/wndw.c` (`0003-drm-nouveau-display-120hz-and-backlight.patch`) to eliminate `[PLANE:*] pixel format with alpha exposed but blend mode not setup`.
  - [x] Migrated `nv50_disp_atomic_commit_work` away from deprecated `system_unbound_wq` to `system_dfl_wq` on Linux `6.18+` (`0004-drm-nouveau-compat-shims.patch`).
- [x] **Optimus Runtime PM (`D3cold`) `fexec` State Reset**:
  - `gf100_ram_init()` resets `fexec_resident_running = false` on every subdev reinit/resume/D3cold wake-up (verified on Optimus `GF108M` `D3cold` wake-ups).
- [ ] **Dynamic PCIe Link Scaling, `VarBusLinkWidth = 0` Parity, `CorrErr` W1C Clear & Kepler / Maxwell 1 Support (`v3.2.0`)**:
  - **Prevent PCIe lane-width narrowing (`VarBusLinkWidth = 0`, 526x OEM notebook INFs in `391.35`):** Keep full physical link width instead of passing narrower `03` VBIOS `pstate->pcie_width` values to `nvkm_pcie_set_link()` (`0010`), ensuring speed-only `Gen1 <-> Gen2/Gen3` scaling with zero width-retrain stalls on laptops.
  - **Extend AC/DC PCIe pin, LIFO order & battery `07` cap to Kepler (`NV_E0`) and Maxwell 1 (`NV_110`):** Generalize `0010`'s `card_type == NV_C0` gate so Kepler (`GK104`–`GK208`) and Maxwell 1 (`GM107`–`GM108`) stay pinned at Gen2/Gen3 across active P-states on AC, scale LIFO outside memory reclocks, and inherit the battery `07` cap and `pstate < 0` `kworker` guard.
  - [x] **Clear `PCIe DevSta` `CorrErr` (`PCI_EXP_DEVSTA_CED`, W1C) after speed changes (`0005`):** Clears `CorrErr+` via `pcie_capability_write_word(pci->pdev, PCI_EXP_DEVSTA, PCI_EXP_DEVSTA_CED)` in `nvkm_pcie_set_link()` across Tesla/Fermi/Kepler/Maxwell.
  - **PMU-offloaded PCIe Gen switching (`RMPcieGenSwitchOnPmu`, `470.256.02` `.text+0xa25a2`):** When porting the resident Falcon executor to Kepler/Maxwell 1, evaluate offloading `Gen1 <-> Gen2 <-> Gen3` link retraining to the PMU Falcon to eliminate host CPU wait stalls.
- [ ] **Desktop PWM Fan Control & Hardware Power Sensors (`hwmon`)**:
  - [x] **Ported `nouveau-fix` upstream patch `v2-0006` (`0009-drm-nouveau-therm-mask-pwm-update-bit.patch`):** Masks `nvkm_rd32(device, 0x00e118 + id*8) & 0x7fffffff` in `nv50_fan_pwm_get()` and `gf119_fan_pwm_get()`, fixing the 3% fan sawtooth bug.
  - Support native NVIDIA PWM fan curves (`nvkm/subdev/therm/fan.c` `pwm1`) on desktop cards (`Quadro 600`, `GTX 560`, `GT 730`) and read real `INA219`/`INA3221` power sensors via `hwmon` where present.

### 2. Synthetic Clocks (Intermediate P3 `0a` & Overclocked `10`)
*(Full derivation in [`RECLOCKING_NOTES.md` §10.5–§10.7](RECLOCKING_NOTES.md#105-nv-kernelo_binary-fermi-mclk--mempll-0x132000--0x132004-reclocking-state-machines) and `xnderv/nouveau-fix` `500–750 MHz` DDR3 sweep in `docs/2026-11-25/ddr3-generator.md` & `ddr3-field-map.md`)*
- [x] **Unified Single-Option Gate for All Synthetic P-States (`0a` & `10`, `NvFermiSynthClocks=true`)**:
  - Replaced `NvFermiOC` with **`NvFermiSynthClocks`** (`clk/base.c`), gating board-verified synthetic P-states defined in `include/nvkm/core/quirks.h` / `nvkm/engine/device/pci.c` (`0a` `405/810/650 MHz @ 0.920 V` and `10` `700/1400/900 MHz @ 1.030 V` on Dell XPS L702X `1028:04b7`).
  - By default (when disabled), the driver strictly exposes only native VBIOS-defined P-states (`03`, `07`, `0f`).
- [ ] **Inject Synthetic P3 State `0a` (`405 MHz` Core / `810 MHz` Shader / `650 MHz` DDR3 @ `0.920 V`)**:
  - **DDR3 `650 MHz` (`31.2 GB/s`) & `500–750 MHz` Intermediate Range Rules (`nouveau-fix` `nvc1#2` `50 MHz` sweep):** Because `650 MHz` falls above the `450 MHz` auto-delay boundary (`rammap[4].3 = 0`) yet **at or below `750 MHz`**, `nouveau-fix` proved three distinct register behaviors required for all `500–750 MHz` DDR3 targets (including `0a` `650 MHz` and native `GT 730` `500 MHz`):
    1. **`0x11x620` / `0x11x628` / `0x11x630` must be bidirectional in upper range (`> 450 MHz`):** SET bit 1 of every nibble (`| 0x22222222`, even if VBIOS init had it clear!) when `500 <= freq <= 750 MHz`, CLEAR (`& ~0x22222222`) when `freq >= 752 MHz`, and leave untouched when `<= 450 MHz`. (Our `rc10` `0018` currently only clears `0x22222222` above `750 MHz`.)
    2. **`0x10f874[26]` and `0x132018[28]` encode `freq <= 750 MHz` (NOT numeric-delay `<= 450 MHz`):** Set bit 26 / bit 28 for `650 MHz` (`0a`) and clear only above `750 MHz`.
    3. Use **`0x132004 = 0x10012702`** ($M=2, N=39, P=1$, or best-error M/N/P over VBIOS ref bounds with P descending per `ddr3-generator.md`) and respect `500 MHz` receiver threshold (`0x10f830` bits `1–2` clear above `500 MHz` on GF108; always `0` on GF119).
  - **Voltage Mapping (`VID 0x03`)**: Map P-state `0a` to hardware VID `0x03` (`0.920 V`, ~18–22 W) in `nvkm_pstate_new()`, enabled under the unified synthetic-clocks option.

### 3. 120 Hz 3D Vision eDP Display Pipeline & Stereoscopic 3D Support
*(Full decompilation in [`RECLOCKING_NOTES.md` §10.2](RECLOCKING_NOTES.md#102-nv-modeset-kernelo_binary-120-hz-3d-vision-edp-validation--automatic-dp-bpc-step-down) and `xnderv/nouveau-fix` display findings in `docs/2026-10-21/results-2026-10-21.md`, `docs/2026-11-16/field-map.md`, `docs/2026-11-17/core-constants.md`, `docs/2026-11-18/core-audit.md`)*
- [ ] **Automatic DP/eDP BPC Step-Down (`8 bpc` → `6 bpc`), EDID `+5.0 MHz` Grace, `DISPCLK` (`0x00e9e0`) & HDMI InfoFrames**:
  - In `dispnv50` / `nouveau_connector.c`, automatically step down `bpc` from `8` (`24 bpp` = `9.51 Gbps > 8.64 Gbps` HBR1 limit) to **`6 bpc` (`18 bpp` = `7.13 Gbps <= 8.64 Gbps`)** with spatial/temporal dithering when `mode->clock * 24 > dp_link_bw` (matching `_nv002219kms`).
  - Grant the `+5.0 MHz` pixel-clock tolerance and ignore self-contradicting EDID range descriptors on 3D Vision panels (`LGD 0x02c5`, matching `_nv000659kms`).
  - **Program Domain 7 `DISPCLK` (`0x00e9e0`) from VBIOS + Active Pixel Clock Floor (`nouveau-fix` Tests 91 & 95):** `nouveau-fix` proved Domain 7 (`0x00e9e0`, PCLOCK format `1620*2/(A+2)` on bits `5:0`, bit 31 enable, preserve bits `13:8` field B) is **`DISPCLK`**, programmed by NVIDIA between `LTC2CLK` and `XBAR2CLK`. Wire Domain 7 in `gf100.c` **including `gf100_clk_read()` support** (omitting read support fails `nvkm_clk_init` with `-EINVAL`), and clamp `DISPCLK` safely above active `pixel_clock` (`07` `dispclk = 405 MHz` when `pixel_clock > 135,000 kHz`; empirical underflow boundary falls between `pclk/dispclk` ratios `1.10` and `1.19`).
  - **HDMI SCDC `< 340 MHz` (`0003`) & AVI InfoFrame `ITC=1` (`0005`):** Verify upstream commit `1717fcc5be57` is active across all supported kernel trees (don't reject `241.5 MHz` `2560x1440@60` HDMI modes when GPU lacks SCDC), and evaluate setting AVI InfoFrame `ITC=1` (`PB3 = 0x88`, matching NVIDIA 390) to fix blurry text rendering on HDMI monitors.
- [ ] **Stereoscopic 3D (`NVIDIA 3D Vision`) Support (`LGD 0x02c5` + Internal USB IR Emitter `0955:0007`)**:
  - Trace EVO stereo head registers (`0x61xxxx`) in `nv-modeset-kernel.o_binary` and build a lightweight `nv3dvision-ir` helper synchronizing the built-in USB IR emitter (`0955:0007`) with `DRM_IOCTL_WAIT_VBLANK` at 120 Hz (`60 Hz` per eye) for `bino`, `mpv`, and quad-buffered stereo.

### 4. Fermi Engine Clock-Gating (BLCG / SLCG) & Hardware Load Counters (`0x10a504..0x10a54c`)
*(Documented in [`RECLOCKING_NOTES.md` §10.3 & §10.8](RECLOCKING_NOTES.md#108-how-390157-handles-dynamic-reclocking-powermizer-vs-nouveau-dynclockd) and `xnderv/nouveau-fix` `docs/2026-10-21/results-2026-10-21.md`, `docs/2026-11-18/unknown-regs.md`, `docs/2026-11-26/two-monitors.md`)*
- [ ] **Extract & Program Fermi BLCG / SLCG Clock-Gating Tables**:
  - Extract the static per-chip Block-Level and Second-Level Clock Gating tables from `.rodata` in `nv-kernel.o_binary` for `GF100`–`GF119` and program them during `gr`, `fb`, `copy`, and `therm` init to cut idle power by `2–4 W`. (`nouveau-fix` `gf114-state-diff.md` also catalogs ~18 clock-gating register diffs, e.g. `0x42/0x44` vs `0x00f00000`, and `node-atlas.md` notes `CLK26/27` `0x1371c8`/`0x1371cc = 0x30000` at NVIDIA driver init.)
- [x] **Hardware GPU Engine Utilization Counters (`0x10a504..0x10a54c`, `PPWR_IDLE_MASK/COUNT/CTRL`)**:
  - Disassembled `_nv028626rm` (`0x49c450`), `_nv028221rm` (`0x49c830`), and `_nv028219rm` (`0x49c920`) in `390.157` (`0x10a600..0x10a610` are `MEMIF.PORT[0..4]`; the real idle counters are at `0x10a504 + i*0x10`). Configured Slot 0 (`ALWAYS` ref clock), Slot 1 (`0x1` GR), Slot 2 (`0x80` FB), Slot 3 (`0x70` VDEC), and Slot 4 (`0x180000` CE) in `0019-drm-nouveau-pmu-hw-busy-sysfs.patch` and exposed `gpu_busy_percent` / `gpu_busy_detail` via sysfs.
  - [x] **31-Bit Wrap & S3 Reset Hardening (`0006`):** Hardened `nouveau_hw_busy_sample()` with a `5 s` `ktime_get_mono_fast_ns()` staleness re-prime (before 31-bit wrap even at 405 MHz) and counter-reset anomaly guard (`delta_cnt > delta_ref + (delta_ref >> 4)`).

### 5. Closing the Performance Parity Gap & Core/Voltage/Ordering Stability with NVIDIA 390.157
*(Full technical analysis: Beyond `590/1180 MHz` core/shader, `900 MHz` DDR3, and PCIe Gen2 parity, `xnderv/nouveau-fix` (`docs/2026-10-23`..`2026-11-28`, 44+ NVIDIA mmiotraces, 475 VBIOS images, and 120+ controlled hardware experiments) uncovered critical core-clock, PTHERM slowdown, XBAR ordering, and cold-voltage bugs in upstream `clk/gf100.c` / `volt/` that explain intermittent PGRAPH hangs, mux lockups, and undervolting. Userspace `nv50_ir` / Gallium compiler items are in [`Twilight0/mesa-aliveos`](https://github.com/Twilight0/mesa-aliveos/blob/main/TODO.md).)*
- [x] **Hardware `PTHERM` / `FSRM` Clock-Slowdown Bracket & Exact VBIOS DI/DT Wait Formula (`0010`, `didt-evolution.md`, `db-fermi-waits.md`, `core-audit.md`)**:
  - **Root cause of load-dependent PGRAPH hangs (`7/7` without bracket):** Switching `0x137100` on `GPC` (bit 0) or `SYS2CLK`/`hubk06` (bit 7) or writing their post-dividers (`0x137250`/`0x13726c`) under load without engaging PTHERM FSRM forced slowdown hangs `PGRAPH` (`GR_STATUS 0x400700 = 0x03000801`, `0x400504` empty, `0x002640` stuck). Experiment E18 proved slowdown alone prevents hangs (`0/200`), whereas clearing `0x020004` without slowdown hangs immediately.
  - **Corrected PTHERM register semantics (envytools was wrong):** `0x020180` (GPC) / `0x020184` (SYS) [`FSRM_3`] = **commanded slowdown divisor** (`factor = 2*div - 2`: `/2 -> 0x02`, `/6 -> 0x0a`, `/8 -> 0x0e`); `0x020160`/`0x020164[21:16]` = idle divisor (overrides commanded if idle enabled; bits `5:0` & bit `7` do not slow clocks); `0x0201a0`/`0x0201a4 = 0x4040` disables idle triggers; `SYS2CLK` slowdown sits downstream of `HUB2CLK` (`0x020184` does not slow `HUB2CLK`).
  - **CRITICAL: Do NOT poll `FSRM_STATUS` (`0x0201e0` bit 17) as the switch gate!** In ~75% of boots ("bad boots"), `0x0201e0` trips at `~2.1–2.3 µs` before true hardware settling (`2.3–3.1 µs` via bisection; `~4.0 µs` measured inside PMU without PCIe MMIO latency), causing **permanent GPC mux lockups** (unrecoverable without reboot). Instead compute NVIDIA's exact fixed PTIMER settle wait from VBIOS-initialized `0x020130` (`b1 = bits[11:8]`) and `0x020144` (`bit7 = (val >> 7) & 1`):
    - **`GF10x` path** (`GF100/GF106/GF108`): `T = 2^(b1 + 6)` ticks of `27 MHz` (`~18.96 µs` desktop `b1=3`, **`~151.7 µs` mobile `b1=6`** e.g. GF106M/GF108M).
    - **`GF11x` path** (`GF110/GF114/GF116/GF117/GF119`): `GPC = 1 + bit7 + ceil(s * 2^b1 / 16) µs` (`8 µs` GF114); `SYS = 2 + bit7 + floor(2^b1 / 16) µs` (`4 µs` GF114).
  - **Per-chip factors & clean save/restore:** `GF100` (`/8, /8`), `GF104/106` (`/2, /2`), `GF108` (`/8, /2`), `GF110` (`/6` or `/2`, `/2`), `GF114/116` (`/6, /2`), `GF119` (`/2` when used), `GF117` (none); mask all low bits (`ctrl1 & ~0x1ff` instead of hardcoded `~0x68`) and restore VBIOS boot `0x020004` + `0x020160..1a4`.
  - **Mux timeout guard (`hang-20261024-1654.md`):** If `0x137100` times out, **never turn off the selected PLL or lower voltage (`volt = NULL`)** — retry/abort cleanly.
- [x] **Upstream `clk/gf100.c` Clock Tree, PLL, `DISPCLK` Floor & VBIOS Flag Fixes (`0010`, `db-core-check.md`, `deviations.md`, `hub2clk-gf108.md`, `field-map.md`)**:
  - **Stop setting `ENB_LCKDET` (`0x10`) in `0x137000 + idx*0x20` after lock:** Setting bit `0x10` forces the PLL into `~25 MHz` bypass while reporting full clocks; NVIDIA always keeps `bit 4 = 0`, `IDDQ bit 1 = 0`, and toggles only `SYNC_MODE bit 2` (`0` during setup → `1` after lock).
  - **Enforce VBIOS BIT `'P'` v4.0 Perf Entry Source Flags (`bits 14–15`) + `±2%` Anti-Overclock Rule:**
    - `1` (`0x4000`, `NO_DIV`) = force PLL; `2` (`0x8000`, `NO_PLL`) = force divider; `0` = GT215 divider window (`-2..+3 MHz`), else PLL. Accept only within **`<= VBIOS + 2%`**; if a flagged route misses by `> ±2%` (fixes **3 buggy ASUS GF108 VBIOSes** with flag `1` requesting `1595 MHz` `HUB2CLK` where `SYSPLL` only reaches `1282 MHz`, **1 Gigabyte GT 430** `1400 vs 1460 MHz` → `1080 MHz`, and **EVGA GT 730** `hubk01` `1400 -> 1620 MHz` +16% overclock), fall back to divider / `XBAR` PLL rather than silently overclocking or underclocking by `20%`.
    - Fixes upstream whole-MHz `101 MHz` (`101.25 MHz` = `1620 / 16`) wrongly putting idle `GPC` on PLL, and `PWRCLK` (`idx 0x0c`, `0x137280`) rounded to `216 MHz` instead of `202.5 MHz` (`0x81200e0e`).
  - **Fix `hubk06` (`SYS2CLK`, `idx 7`) Refclk & `read_div` Subselects:** Read `0x13715c` divider for `idx >= 7` (`405 MHz` refclk, not assumed `1620 MHz`); leave VBIOS-programmed `SYSPLL` (`0x1370e0`) and `PWRCLK` (`0x137280`) untouched; parse `src == 2` subselect bits `26:24` (`0` = `~100.9 MHz` PCIe refclk, `1` = `280.3 MHz`, `GF108` `HUB2CLK` `7` = `XBAR2CLK` PLL).
  - **GF108 `HUB2CLK` ← `XBAR2CLK` PLL Routing:** On `GF108`, route `0x137180 = 0x07000002`/`0x07000102` (`src=2, subsel=7`, post-div `0x137270 = /1`) whenever XBAR runs on PLL and matches HUB target — do **not** gate on boot subselect `7` (`7/39` GF108 VBIOSes boot with subselect `0`). Switch `HUB2CLK` right after its master (`SYS2CLK` or `XBAR2CLK`) and verify via clock counter `0x1373b0` src `1`.
  - **Skip `LTC2CLK` (`idx 1`) when `0x022438 == 1` (`GF108` / `GF117` / `GF119`, `24/24` traces):** Leave `LTC2CLK` untouched on `27 MHz` XTAL even if VBIOS lists non-zero `0f` numbers (e.g., `GF119` `810/1701/1099 MHz`).
  - **PLL Coefficient Selection, Divider Discipline & `read_pll` / `base.c` Guards:** Pick **largest `M`** among exact solutions for `GPC` (304+/390 parity) and smallest `M` for `ROP`/`XBAR`; hold `GPC` main divider `0x1371d0` at `07` freq (derive `03` via post-div `0x137250`; on `GF119` `540 MHz` `304+` uses `A=0x00` + `/3`); drop unnecessary `405 MHz` GPC pre-step (`0/17,600` difference in Test 107); add **`M`/`P` zero-check in `read_pll()`** (prevents `cat pstate` oops when `0x132024 == 0` on GF106); wire **`nvkm_clk_tstate()`** + `clk/base.c` missing-pstate guards (`<= 7.3`); eliminate `1216`-byte stack frame in `clk/gf100.c`; and expose optional verification via Fermi hardware clock counters (`0x134124/28` `GPCCLK`, `0x1373b0/c0` all domains).
- [x] **Strict LIFO Transition Order, Chip-Specific `XBAR2CLK` vs MCLK Ordering & Cold-Chip Voltage (`0010`, `xbar-order.md`, `volt-levels.md`)**:
  - **Strict LIFO stack order:** Rise = `Voltage UP (+ ~195 µs PTIMER settle) -> PCIe Gen2 -> SYS2CLK -> HUB2CLK -> copy -> GPC2CLK -> LTC2CLK -> [Memory / XBAR2CLK] -> MSDCLK (0x137288) / DISPCLK (0x00e9e0)`; Fall = exact mirror (`hub` post-div written before mux off, `PCIe Gen1` + `Voltage DOWN (+ ~195 µs settle)` last). Never run high memory before raising voltage (`rox4d` round 6 lockup), and verify `copy` (`idx 09`, `0x137184` — `HOSTCLK`/`LEGCLK`/`XCLK`/`PCIEGENCLK` candidate) + post-memory `MSDCLK` ordering (`seq-ops.md` §3.4).
  - **CRITICAL `XBAR2CLK` vs MCLK Order Rule (`44/44` Fermi traces, `hang-125.md`, `hang-hold5.md`):**
    - `GF108` & `GF117` (`active_parts == 1 && slices_per_part >= 2`, `0x022438`/`0x022554`/`0x17e8dc[31:28]`): **XBAR outside memory** (rise: XBAR before MCLK; fall: MCLK before XBAR).
    - `GF100`/`GF104`/`GF106`/`GF110`/`GF114`/`GF116`/`GF119`: **Memory outside XBAR** (rise: MCLK before XBAR; fall: XBAR before MCLK). `18` static hold tests on `GF114` proved simultaneously having `HUB/MEM == 12.2` (`1645 / 135 MHz`) AND `XBAR >= 810 MHz` deterministically freezes PGRAPH (`0x400700 = 0x03000803` / `0x03000003`, FECS idle, FIFO `208/208` full on `0x0804`/`0x2390`), and dynamic `XBAR-outside` hit `PT_NOT_PRESENT` at `0x0c002000` on rise `#6,727` (`03 -> 0f`), whereas NVIDIA memory-first order passed **`37,800` cycles (`208,800` memory steps)** with `0` errors.
  - **Cold-Chip Voltage (`byte 14`/`16`), Mobile PWM Regulators & Full VID GPIO Mask (`volt-levels.md`, `gf108-two-traces.md`):**
    - Parse VBIOS perf entry **byte 14** (cold-chip voltage, when `!= 0x0f`) and **byte 16** (temp threshold °C, `+5 °C` hysteresis) and dynamically adjust voltage within the active P-state on temperature transitions (fixes `20–30 mV` cold undervolting on `GT 630M`, `NVS 5200M`, `Quadro 600`, `NVS 315` — also trigger recheck outside governor loops so manual static P-states update on warm-up).
    - Add **PWM voltage regulator support** in `nvkm/subdev/volt/gf100.c` for mobile `GF108M`/`GF117M`/`GF119M` boards lacking discrete GPIO VID pins.
    - Mask ALL VBIOS-table VID GPIO lines across `0x00e104`, `0x00e108`, and `0x00e280` in memory scripts (`Quadro 600` puts VID1/VID2 on GPIO 16–17 in `0x00e280`; never leave unmasked GPIO writes that drop voltage before core downclocking). Also add PTHERM hardware slowdown (`T2`/`CRIT`, e.g., `0x204c0`/`0x20480`) + progressive `nouveau-dynclockd` step-down (`10` → `0f` at `78 °C` → `0a` at `82 °C` → `07` at `86 °C`) for shared single-blower laptops (XPS L702X).
- [ ] **Kernel `TAGRAM` Allocation for Z-Cull & Tile Depth Compression (`PLTCG` `0x140000` / `PGRAPH`)**:
  - Audit and decompile `_nv010721rm` / `_nv031754rm` (`objseq` raster config) so the kernel allocates and exposes `TAGRAM` backing buffers for userspace Mesa (`mesa-aliveos`) to bind Z-Cull and ROP color tile compression tags.
  - *1080p `GF106M` (`0f`, `590/1181/902 MHz`) benchmark signal:* `terrain` (`60 FPS`), `refract` (`124 FPS`), and `effect2d` (`941 FPS`) saturate the GPU at `95%` HW busy (`60 °C`, `20 °C` below throttle limit) on `43.2 GB/s` DDR3 — hardware Z-Cull + tile compression is the highest-impact remaining kernel-side GPU-bound win (~20–40% DDR3 traffic reduction).
  - *Status (`2026-12-16`, Maxwell 1):* Z-Cull needs no kernel-side allocation on `GM108`: NVK keeps the per-image ZCULL plane in ordinary VRAM, the hardware culls with it (prepass plus depth-rejected `discard` pass `216 -> 347 FPS`, and the `vk-stress64` prepass scene `489 -> 48 FPS` at 720p with ZCULL forced off through the ioctl-failing shim), and no `TAGRAM` register is touched. The Z-Cull half of this item is therefore narrowed to Fermi: capture the `390.157` driver on `GF106`/`GF108` with `tools/run-mmiotrace.sh` and check whether it programs a `TAGRAM`/`PLTCG` range for Z-Cull before allocating anything. The ROP colour tile compression half is untouched.
- [ ] **Fine-Grained BLCG / SLCG Hardware Clock Gating (`0x00020xxx`)**:
  - Extract `.rodata` tables from `nv-kernel.o_binary` and program them during `gr`/`fb`/`therm` init, cutting idle leakage by `2–4 W` and providing dynamic power/thermal headroom so the core maintains maximum boost frequency without thermal throttling.

### 6. Hardware Quirk & Device Profile Database (`quirks.h`)
- [x] **Unified `quirks.h` Subsystem Table (`include/nvkm/core/quirks.h` & `0005` patch)**:
  - Implemented PCI Subsystem ID (SSID) quirk subsystem matching vendor and device IDs (`pdev->subsystem_vendor` / `pdev->subsystem_device`).
  - Added initial quirk profiles for Dell XPS 17 L702X (`1028:04b7`), ASUS K53SJ Optimus muxless (`1043:xxxx`), Sony VAIO VPCEH18FA (`104d:908b`), Lenovo ThinkPad T520 (`17aa:21d1`), Dell Latitude E6430 (`1028:1534`), EVGA GTX 560 (`3842:1461`), and Lenovo ThinkPad W510 (`17aa:2145`).
  - Guarded VBlank sync and unclocked display engine access via `NOUVEAU_QUIRK_OPTIMUS_MUXLESS` in `ramgf100.c` to resolve bus lockups on muxless hybrid laptops (Issue #7).
- [ ] **Handle Blank-SSID Flashed VBIOSes, Stale `0x13b154` Boot Faults & VBIOS Table Bugs (`gf116-recording.md`, `hang-121.md`, `deviations.md`)**:
  - Support fallback matching (VBIOS version string + strap `0x101000`) when flashed cards report `0000:0000` PCI subsystem IDs (e.g., Palit GTX 550 Ti `GF116` `70.26.28.00.00`).
  - Note stale boot `MMIO write of 00000002 FAULT at 13b154` on `GF114` originates from VBIOS init writing 4 GPC `PXBAR` ports when only 2 GPCs exist (harmless, stays latched in PRIVRING from POST).
  - Account for the `3/475` malformed Fermi VBIOS images found in `nouveau-fix`'s `deviations.md` (`3` ASUS GF108 HUB flag-1 boards, `1` GF100 `1451` vs `1401` MHz HUB, `1` Gigabyte GT 430 `1400` vs `1460` MHz) automatically via the generic `±2%` clock rule rather than board-specific quirks.

---

## Falcon Microcode & Memory Controller Expansion

- [x] **Custom FECS/GPC Firmware Harness (Maxwell 1, `GM107`/`GM108`)**:
  - Added `tools/fuc-preproc.py` + `tools/build-fuc.sh`: `envyas` has no preprocessor, so the helper handles `#define`/`#include`/`#if` and the historical `/*\n*/` line-join trick. `hubgm107`/`gpcgm107`/`hubgk208`/`gpcgk208` now rebuild **byte-identically**.
  - Mapped the host interface: `0x409500` (arg) / `0x409504` (method) is delivered to the internal `hub.fuc` as a **FIFO command** handled by the main loop, not the `FWMTHD` trap path. The internal fw implements `0x0001` (set channel), `0x0002` (save context) and `0x4001` (auto ctxsw); everything else becomes `(cmd << 16) | E_BAD_COMMAND` in `CC_SCRATCH[5]`.
  - Probed `GM108` (`10de:1347`): `CC_SCRATCH[1]` reports a **total PGRAPH context size of `0x14b00` (84,736 bytes)**; method `0x16` is rejected with `0x00160001`.
  - Validated a custom `0x7e` echo command end-to-end (`scratch[0]` returns the argument, `0x16` still rejected).
  - Closed the ZCULL premise: `ctxsw_size = 0` is the documented pre-GSP value; NVK sizes the ZCULL plane from geometry and does not read `ctxsw_size`; the 16 MiB `RMForceZCullRamSize` figure is TAGRAM, not the context image.
  - Shipped `0044-drm-nouveau-maxwell1-fecs-ctxsw-watchdog.patch`: arms `CC_WATCHDOG` (`0x409430`, `0x80000000 | 0x3fffffff`) around `ctx_chan`/`ctx_xfer` and disarms on completion, guarded so only `hubgm107.fuc5.h` changes. The counter advances with active CTXCTL time, so idle GPUs never fire it; a stuck context transfer raises the existing host-visible `"FECS watchdog timeout"` ISR path instead of hanging silently.
  - Records the transfer stage in `CC_SCRATCH[8]` and the active channel in `CC_SCRATCH[9]` (`0x01` xfer entry, `0x02` idle done, `0x03` exec, `0x04` load entry, `0x05` load done, `0x06` GPC issued, `0x07` mmctx done, `0x08` GPC done, `0x09` strand done, `0x0a` xfer done, `0x0b` chan entry, `0x0c` chan done); `gf100_gr_ctxctl_isr()` logs both on the timeout.
  - Measured on `GM108`: userspace `--wd-arm 0x100` plus glmark2 fired the watchdog with no GPU loss; the installed firmware leaves `0x409430 = 0` at idle and produces no timeouts under normal rendering.
  - Turns the timeout into recovery: the GR ISR schedules `gf100_gr_wd_work`, which calls `nvkm_fifo_engine_stuck()`. The FIFO marks the GR engine stuck and runs the existing runlist recovery; `nvkm_runl_rc()` resets a stuck engine even when `cxid` is not valid, and falls back to the wedged/kill-channels path if the reset fails.
  - Validated with an injected bad channel pointer (`0x01 0xdeadbeef`): `UNBOUND_INST_BLOCK` FIFO fault, `FECS watchdog timeout (ctxsw stage 0x4 chan deadbeef)`, `rc scheduled`, GR reset, and a clean `2148 passes/s` smoke test afterward.
  - Details and the remaining FECS/PMU options: [`docs/research/FECS_FIRMWARE_HARNESS.md`](research/FECS_FIRMWARE_HARNESS.md).

- [ ] **Maxwell 1 Open Items (`0045`, `0046`)**:
  - [ ] **`0045` reset-phase writes** (`0x418c74`/`0x418cf4`/`0x419024`): left unported until a fault report justifies them; they are exception/status masks with no RM handlers.
  - [ ] **`0046` finish the halt path**: idle and under-load `0x04`/`0x05` pass (no error/IRQ, NVK workload completes with normal hash); fault-injected reset recovers via `pipeline halt failed (-110), resetting anyway` with no `WARNING:`/stack dump, and the NVK smoke test passes. Still unverified: the `pipeline halted for reset` success path and the `NvFecsHaltPipeline` default decision.
  - Details: [`docs/research/GM108_GR_RM580_AUDIT.md`](research/GM108_GR_RM580_AUDIT.md), [`docs/research/FECS_FIRMWARE_HARNESS.md`](research/FECS_FIRMWARE_HARNESS.md), [`docs/research/GM108_BOOT_ANOMALIES_RCA.md`](research/GM108_BOOT_ANOMALIES_RCA.md).

- [x] **Tier 1 — Board-Gated DDR3 Executor, Perf `v0x40` Discovery & GF108 Quadro 600 (`v2.4.0`)**:
  - Added board gate in `gf100_ram_calc_ddr3()` (`GF100_DDR3_L702X`, `GF100_DDR3_Q600`) so unsupported DDR3 boards log once cleanly and keep their boot memory clock while still scaling core, shader, and voltage (`07`/`0f`/`10`) with zero `-EINVAL` errors.
  - Added VBIOS Performance Table `v0x40` (`perfS[0x05]`) memory pair discovery in `gf100_ram_init()` (`Quadro 600` `324/800 MHz`, `GT 730` `405/500 MHz`).
  - Verified `GF108` clock tree & MPLL readback (`0x137320`/`0x137330`, no `0x10fe20`/`0x10fe24` refpll) in `docs/research/GF108_QUADRO600.md`.

- [ ] **Recommended Order of Work — Generic VBIOS-Driven Reclocking (Fermi, Tesla & Kepler)**:
  1. [x] **Phase 1: Fermi `GF100..GF116` + `GF108` Generic DDR3 `fexec` (`v3.1.0-rc1..rc10`, No Board-Specific Scripts)**:
     - Replaced hardcoded per-board `fexec_code*.inc` payloads with a **generic PDAEMON `fexec` command interpreter** (`wr32`, `mask`, `wait`, `nsec`, `fb_block`/`fb_unblock`, `vblank` sync) fed by host-built `ramgf100.c` sequences.
     - Built DDR3 transitions dynamically from VBIOS (`nvbios_rammapEm()`, `nvbios_timingEe()`, `nvkm_sddr3_calc()`, `gt215_pll_calc()`) + `chipset == 0xc1` `GF108` `0x137320`/`0x137330` path; **390.157 + `nouveau-fix` (`47/47` rules across 11 DDR3 boards) cross-verified & integrated in `v3.1.0-rc10` (`0018`)**:
       - Clear `0x11x620`/`0x11x628`/`0x11x630` nibble bit 1 (`& ~0x22222222`, GT21x `0x100760/7a0/7e0`) above `750 MHz` (root cause of `896 MHz` corruption on `GT 630M`/`GT 540M`/`GT 630` — `Quadro 600` VBIOS already has bit 1 clear).
       - Exact `ramcfg[+0x02]` bit formulas (`0x10f200[12]` & `0x10f808[20]` = `!ramcfg[2].3` fixing `b2=0x28` boards, `0x10f604`, `0x10f610`/`614`, `0x1373ec`/`3f8`), full PHY unpack (`0x10f400..468` incl. `0x10f440`), `0x10f870` (`ramcfg[13] & 0xf` — removed wrong `chipset != 0xc1` gate), `0x10f618` (only emitted when VBIOS non-zero), 5 swapped timing fields (`0x10f224`, `0x10f290`, `0x10f294`, `0x10f2a0`) + `CL - 1` when `DLLoff`, `0x100c00[27]` (`= 0x10f614[8]`, even when `DLLoff == 1`), `0x100c00[8:6]` (`= 0x10f610/614[30:28]`), and `0x137360 == 2` MCLK PLL readback.
     - [x] **Resolved Universal DDR3 Refinements (`rc11`, `nouveau-fix` `ddr3-field-map.md`):**
       - Program numeric-delay `0x10f668` (`0x80000000 | (R[9]>>4)<<20 | (R[3]&0xf)<<16 | (R[9]&0xf)`) and low `0x10f658` when `135 MHz` (`ramcfg`) differs from `324/405 MHz` (`en_668`), and clear bit `31` when `is_high`; pre-write `0x10f290` with new `RFC` before `REFRESH`; clear `0x132018[14]` before every MPLL retune from `from_high`; make `0x11x620/628/630` (`750 MHz`), `0x10f874[26]`/`0x132018[28]` (`750 MHz`), and `0x10f830` (`500 MHz`) bidirectional for all `64/129` mid-band (`451..750 MHz`) VBIOSes; and bound `gt215_pmu_send()` `wait_event()` with `1 s` timeout (`0011`).
     - [ ] **Remaining Long-Tail Polish (only if field-needed):** verify `0x10f914` readback + `0x10f824[14:13]` (`3` `<= 450 MHz`, `0` above), mask VBIOS bit 8 on `0x10f300` before first rise, host pre/post `ramcfg[2].4` (`0x10f808[30]` + `0x10f824[10:7]`), rare `0x10f324` (MR3 `nvc1#6`) / `div->div` `135->324 MHz`, and MPLL disable settle (`~20 us`).
  2. **Phase 2: Complete `GF119M` / `GF117M` (`410M` / `GT 520M` / `NVS 4200M` / `GT 610M` / `820M`)**:
     - [x] **Resolved `GF119` (`0xd9`) DDR3 Support (`0018`, `rc11`):**
       1. Fixed **`0x137360` REFPLL mux** (`uses_refpll = (chipset != 0xc1)`, bit 1 = 0 so `0x132020/24` REFPLL feeds MPLL instead of `405 MHz` bypass — fixes `rc10` GNOME crash on `jfouquart`'s `GF119`).
       2. Uses **`0x62c000`** (`NVD0`) display ISO pause + `gf119_head_state()`/`0x612004` vblank timing (`5/5` GF119 traces).
       3. Skips forbidden **`0x10f604`** & **`0x100b0c`**, keeps **`0x10f830[2:1] = 0`**, keeps **`0x1373f8[2] = 1`**, sets **`0x10f60c[28] = 1`** on upper range, runs `GF119` **`0x10f808`** + **`0x100750`/`0x100710`** handshake, and programs **`0x132020/24`** REFPLL.
     - [ ] **Handle `GF117` (`0xd7`, 28 nm Hybrid, `_nv015936rm`)** *(currently safely skipped by `!device->pmu` while core/shader/voltage scale via `0010`)*:
       - `GF117` uses **Kepler VBIOS v1.1 + Kepler DDR3 scripts (`ramgk104.c`)**, has **no strobe `0x13d834`**, uses `XBAR`-outside-mem order, is **headless** (no display block — must skip all `0x61xxxx`/`DISPCLK`/vblank waits), and **does possess a working PMU** (enable PMU subdev instead of leaving `.pmu = NULL`).
     - Validate `rc11` against community hardware reports (`#32`, `#33`, `#34`, `#36`, `#37`, `#53`).
  3. **Phase 3: Fermi GDDR5 VBIOS-Driven Reclocking (`GF114` GTX 560, `GF116` GTX 550 Ti, `GF110`, `GF106`)**:
     - Replace upstream `gf100_ram_calc()`'s hardcoded GF100 reference GDDR5 values with `nvbios_rammapEm()`, `nvbios_timingEe()`, `nvkm_gddr5_calc()`, and generic `fexec` (`#22`, `#30`, `#31`; `1,086` GDDR5 ROMs in `vbios_database`), incorporating `nouveau-fix` GDDR5 findings:
       - **CRITICAL `GF110` SEQ opcode `0x0d` (`seq-ops.md`):** `0x0d` is a **real RMW write** back to the last read register (`0x10f050` bit 16 set → write → clear → write, `8/8` GF110 traces) — **must never be skipped**.
       - **Hardware training FIFO & `Xid 79` hazards (`nvidia-vs-lab-map.md`, `gf114-state-diff.md`):** Never read `0x10f918..0x10f96c` (training pattern FIFO ports) blindly in debug snapshots (reads advance internal pointer & corrupt training); avoid unmapped MMIO holes in `0x020000`/`0x132000`/`0x137000` (`Xid 79` bus hang).
       - **RMW masks, `BIT P+0x1c` `0x8f` & per-chip skeletons (`memgen-stage2.md`, `mem-meaning.md`):** Preserve board constants via RMW (`0x10f830`, `0x10f808`, `0x10f604`, `0x10f824`, `0x10f200`, `0x100b0c`); parse `BIT P+0x1c` opcode `0x8f` (`0x11x640/644` = `0x66666666`), `0x137310[27]` (`FBVDDQ` when `ramcfg b4.3` differs across straps), REFPLL (`594 MHz` `GF114` vs `567 MHz` `GF106`), `0x13d8x4` partition strobe (`0x13d874`/`8b4`/`8f4`/`934`), `>= 1000 MHz` (`0x10f610[8]`, `0x10f808[19]`, `0x10f824[7,5,1:0]`), `>= 200 MHz` (`0x1373ec[17]`), direct `324 -> top` without `135 MHz` detour on `GF106` (`rox4d`), and `GF116` (`MegaRak64` `324 <-> 2052 MHz` `0x1373f0` bit 1 + `0x132000` bit 1 cold/warm discriminator).
  4. **Phase 4: Tesla (`nv50` / `gt215`) & Kepler (`gk104` / `gk107`) Integration**:
     - Tesla (`ramnv50.c` `hwsq`, `ramgt215.c` `ramfuc` + `gt215` PMU) and Kepler (`ramgk104.c` `nvkm_sddr3_calc` / `nvkm_gddr5_calc` + `gf119.fuc4` PMU) **already** use generic VBIOS-driven reclocking upstream. (Cross-check `ramgk104.c` against `nouveau-fix` `0x100778` findings: `0x100778[31]` = `ramcfg_11_01_01` and `[10:8]` = `Voltage0..5` mirror.)
     - Focus on `nouveau-utils` automatic dynamic governor integration, display/VBlank safety, and per-SKU quirk testing against reported hardware (`G84` 8600M GT #47, `GT216` FX 880M #29, `GK107` GT 740 #44).
  5. **Phase 5 (Optional Polish): Universal Glitchless Display Protection During MCLK Switches**:
     - Pair generic VBIOS-driven MCLK transitions with `ISOHUB` critical watermark spool-up (`_nv010494rm` / `_nv031916rm`), `GPM` FIFO minimum-depth margin checks (`_nv019868rm`), `op 0x14` VBlank-end phase validation, and per-partition FB write-buffer drains (`0x13d7f4 + (part << 6)`, `_nv031754rm` opcode `0x3a`) so arbitrary panels and high refresh rates remain tear- and flash-free across all boards (see §1 above for register details).

---

## Dynamic Governor Modernization

- [x] **Replace `/proc` CPU-Tick Scanning with Hardware GPU Load Counters (`0x10a504..0x10a54c`)**:
  - Replaced `get_monitored_app_ticks()` `/proc` scanning with a single `< 0.05 ms` read of hardware `GR %`, `FB %`, `VDEC %`, and `CE %` utilization counters via `/sys/class/drm/card*/device/gpu_busy_detail` (with automatic fallback to `/proc` on pre-3.0.0 kernels).
- [x] **120 Hz Display-Aware Idle Floor (`>= 07`)**:
  - Automatically clamp `IDLE_STATE` to `07` (`405 MHz` `dispclk`, `324 MHz` DDR3) when a `> 135 MHz` pixel-clock mode (120 Hz) is active, dropping to `03` only at 60 Hz or DPMS off.
- [x] **5-Tier Scaling Ladder (`03` ↔ `07` ↔ `0a` ↔ `0f` ↔ `10`) with Hold-Down Timers**:
  - Scale across all 5 states based on hardware `GR`/`FB`/`VDEC` load with `5–8 s` PowerMizer-style hold-down timers so brief loading screens never trigger mid-game memory reclocks.
  - [ ] **NVIDIA PowerMizer Rise/Fall Asymmetry (`nouveau-fix` `nvidia-logic.md`):** Evaluate matching NVIDIA's fast direct-to-top rise (`03/07 -> 0f` in `~0.25 s` at `>60%` load, skipping intermediate states on ramp-up — eliminates the 1–2 s cold-start dip observed on `glmark2` `build` `392 FPS`) vs single-step hysteresis downshift every `8 s` (`0f -> 07` `<22%`, `07 -> 03` `<6%`), plus optional hardware `PTHERM` slowdown wiring (`T2 = 102 °C` `0x204c0` `/2`, `CRIT = 104 °C` `0x20480` `/6`, `T6/8/10` PMU alerts). *(Tracked in `nouveau-utils/TODO.md`.)*
- [x] **Manual Override Coordination (`/run/nouveau/mode`)**:
  - Coordinate `nouveau-ctrl set <pstate>` and `nouveau-tui` with `nouveau-dynclockd` via `/run/nouveau/mode` (`locked:<pstate>` vs `auto`) so manual locks are not overwritten on the next daemon poll while retaining thermal runaway protection.
- [x] **Event-Driven Wakeups & Per-Application Profiles (`/etc/nouveau-dynclockd.d/`)**:
  - Support netlink/udev power-supply events and per-app P-state rules (Steam/Proton → `0f`/`10`, MPV/VLC → `07`/`0a`, OBS → `0a`/`0f`).

---

## Telemetry, Modern DRM/DRI APIs & Wayland Explicit Sync

- [x] **Standard Linux DRM `drm_show_fdinfo` (`nvtop` / `btop` / `MangoHud` / `nouveau-utils 2.5.0` Support)**:
  - Wired `drm_driver.show_fdinfo` in `0007-drm-nouveau-drm-show-fdinfo.patch` to export per-client `drm-total-vram`, `drm-resident-vram`, and `drm-total-gtt`.
- [x] **Unprivileged `sysfs` Telemetry (`gpu_busy_percent`, `gpu_busy_detail`, `mem_info_vram_used`, `mem_info_vram_total`)**:
  - Exposed standard DRM `sysfs` attributes under `/sys/class/drm/card*/device/` (`0444`, zero root/debugfs required; runtime-PM safe on Optimus).
- [x] **Real-Time ASCII Sparklines & Power Estimation ($P_{est}$) in `nouveau-tui` / `nouveau-ctrl watch` (`nouveau-utils 2.5.0`)**:
  - Rendered scrolling sparklines (` ▂▃▄▅▆▇█`) and estimated Watt dissipation (`03`: ~4.2 W, `07`: ~8.5 W, `0a`: ~19.5 W, `0f`: ~38.0 W, `10`: ~46.5 W).
- [~] **ZCULL Geometry Ioctl for Pre-GSP Parts (`DRM_IOCTL_NOUVEAU_GET_ZCULL_INFO`, `0035`)**:
  - *Done:* `gf100_gr_zcull_info()` answers the ioctl for pre-GSP parts; on `GM108` the registers report `2048` aliquots and `4` banks, and the default of `config=NvZcullInfo` is on for Maxwell 1 (`0x110..0x11f`) and off elsewhere. Accepted on `GM108`: no `SET_ZCULL_*` errors from `1x1` to `4096x4096` (the `16369..16384` px rounding past the `16384` register limit is clamped mesa-side in `vulkan-nouveau-aliveos` `0030`, which fixed `DATA_ERROR INVALID_VALUE mthd 07c0 data 0x4020`), and NVK measures `216 -> 347 FPS` on a prepass plus depth-rejected `discard` pass and `489 -> 48 FPS` at 720p (`208 -> 22` at 1080p, `129 -> 12` at 1440p, `10 -> 5` at 4K) on the `vk-stress64` prepass scene with ZCULL forced off.
  - *Done (mesa):* stencil x depth x ZCULL probe, 4 seeds, D32 model-checked and D24 hashed, with and without transfer writes: ZCULL on vs forced off identical, no mismatches (`vulkan-nouveau-aliveos` `0029` makes transfer-written depth images conservative; the build without it shows the stale-depth row).
  - *Left:* the one-bank-per-TPC fallback (`GPC 0x2608 [20:16]` reads zero) has never executed; the `GM108` bank register answered. Header sizes come from `gr->gpc_nr`, which is only checked on a one-GPC part.
  - *Left:* every other pre-GSP family is opt-in (`config=NvZcullInfo=true`) until its geometry is checked on hardware: Kepler (`0xe0..0xf0`, `0x110`-adjacent parts), Fermi (`0xc0..0xc9`), and the upper `0x11a+` Maxwell 1 parts. Needs the proprietary driver capture per family, the GPC count and a verified bank count, as for the `GM108`.
  - *Left:* the `2048` aliquot pool allocates `8` of `16` subregions at 4K and nothing above about `67 MP`. Re-measure the prepass workload at `720p`/`1080p`/`1440p`/`4K` with ZCULL on versus off once the allocator heuristic changes.
- [ ] **Wayland Explicit Sync (`linux-drm-syncobj-v1` / `drm_syncobj`) & Atomic Async Page-Flip (`DRM_MODE_PAGE_FLIP_ASYNC`)**:
  - Validate `drm_syncobj` timeline fences and enable atomic async page-flips on `dispnv50` (`wndw.c` / `head.c`) for tear-free 120 Hz Wayland pacing and unthrottled benchmarking.

---

## Compute, VRAM Pooling, Video Firmware & Research

*(Userspace Mesa `Rusticl`, `VA-API` compute-shader H.264 encoder, and `nvk-fermi` Vulkan tasks have moved to [`Twilight0/mesa-aliveos`](https://github.com/Twilight0/mesa-aliveos/blob/main/TODO.md). Below are the remaining kernel-side and research items.)*

- [ ] **Unified `VRAM + GART` AI Inference & GPU-Compressed `nvzram` ([`research/vram-pooling-and-compression.md`](research/vram-pooling-and-compression.md))**:
  1. Implement Mode A (`TTM_PL_VRAM | TTM_PL_TT` transparent oversubscription + `PCOPY` layer prefetching) for `> 3 GiB` LLMs.
  2. Implement Mode B (`/dev/nvram0` `PCOPY1` DMA-backed upper-VRAM block device with automatic 3D/AI balloon eviction).
  3. Implement **`nvzram`** (`PCOPY0` batch DMA + `NVC0_COMPUTE` `SM20` Warp-LZ4 compression inside VRAM storing `~6.0–7.5 GiB` of compressed RAM in `2.5 GiB` VRAM, with `< 0.6 µs` compressed-DMA single-page `swapin`).
- [ ] **Video Firmware (`VP4` Decode) & `MSENC` Hardware Enablement ([`research/video-encoding-architecture.md`](research/video-encoding-architecture.md))**:
  1. Ship `nouveau-extract-fw` (in `nouveau-utils`) to extract PureVideo HD `VP4` decode firmware (`nv98_fuc084/085/086`) from `390.157`.
  2. Reverse-engineer Kepler (`GK104+`) & Maxwell (`GM107+`) fixed-function `MSENC` (`0x1c2000` / `0x1c8000`) kernel/firmware initialization for `VA-API` H.264 encoding in `mesa-aliveos`.
  3. **Investigate `@Youssef3mk`'s Kepler (`GK104`) VP5 Video Decode & NVENC Encode Patches** ([`Youssef3mk/kernelpatch/patches`](https://github.com/Youssef3mk/kernelpatch/tree/main/patches), Discussion `#51`; companion userspace tracked in [`Twilight0/mesa-aliveos/TODO.md`](https://github.com/Twilight0/mesa-aliveos/blob/main/TODO.md)):
     - **VP5 Decode (`0002-video_deoce_gk104_fix.patch`, `0003_video_decode_gk104.patch`)**: *(Note: upstream Linux 7.4 `45eaf328e2` legacy FIFO nonstall fix, `0820004c34` Kepler VP5 non-privileged `gk104_ectx_ctor`, and `a1f7f37417` `use.enabled` failure cleanup are now backported in `0055`.)* Remaining: verify `0003`'s `nve4_mspdec_init` / `gk104_msppp_init` / `nve4_msvld_init` (`0x084010`/`0x085010`/`0x086010` = `0x0000ffd2`, `+0x1c` = `0x0000fff2`) against upstream `gf100_ms*_init` and other Kepler VP5 chips (`GK106`/`GK107`/`GK110`/`GK208`).
     - **NVENC / MSENC Encode (`0004_video_encode_gk104.patch`)**: Audit `nvkm/engine/nvenc/gk104.c` (`GK104_NVENC` `0x90b7`, MMIO base `0x1c2000`, `nouveau/nve4_fuc1c2` firmware loader with resident DMEM `0xb200..0xb2ff` & IMEM `0x000..0x3ff`), TOP `0x0b` & `0x022500[3]` fuse remapping (`MSENC` -> `NVENC` on `0xe4`), and `gk104_ectx_ctor` unprivileged context wiring.
     - **Safety, UAPI & Portability Checks**: Verify missing `nouveau/nve4_fuc1c2` fails `nvenc` gracefully without breaking GPU boot, review firmware extraction/licensing (`nouveau-extract-fw`), check `NOUVEAU_FIFO_ENGINE_NVENC` (`0x400`) in `nouveau_abi16.c` for upstream DRM UAPI collision risk, check multi-kernel `6.18..7.3` `fini()` signature (`enum nvkm_suspend_state` vs `bool suspend`), evaluate generalization beyond `0xe4` (`GK106`/`GK107`/`GK110`/`GK208`/`GM107`), and verify `nouveau_drm.c` PPWR telemetry extensions (`NOUVEAU_PPWR_VENC = 0x00020000`, `NOUVEAU_PPWR_CE = 0x00380000`, `venc:%u` in `gpu_busy_detail`, `video_decode_percent`/`video_encode_percent`) against `nouveau-utils` parsers.
- [ ] **`llama.cpp` / `CLBlast` OpenCL Acceleration**:
  - Build and tune `llama.cpp` with `-DGGML_OPENCL=ON` for Small Language Models (SLMs) on Fermi.

---

## Wayland EGL Stability, Full OpenGL 4.3–4.6 Feature Parity & Robust MMU Fault Recovery

*(Thorough investigation via REA, decompilation of `nv-kernel.o_binary` / `libnvidia-glcore.so.390.157`, Khronos conformance verification, and hardware trap tracing on GF106/Fermi)*

### Hardware Architecture: Fermi Silicon is Fully OpenGL 4.6 Capable
A critical finding from decompiling NVIDIA's official legacy production driver (`390.157`) and reviewing Khronos conformance specifications is that **Fermi hardware (`GF100`–`GF119`) physically supports the complete OpenGL 4.6 feature set**:
* **Khronos Compatibility**: The OpenGL 4.6 specification is designed to be fully backward-compatible with any GPU that supports OpenGL 4.5.
* **Proprietary Driver Proof**: NVIDIA driver `390.157` officially exposes `OpenGL 4.6.0 (NVIDIA 390.157)` and `GLSL 4.60` on Fermi chips under both Linux and Windows.
* **Hardware Capabilities Present in Silicon**:
  1. **Native FP64 Arithmetic**: Hardware double-precision floating point units in SM20.
  2. **Indirect Multi-Draw Execution**: Hardware draw parameter streaming (`GL_ARB_indirect_parameters`).
  3. **Direct State Access (DSA)**: Full object and framebuffer manipulation without target binding.
  4. **Hardware Polygon Offset Clamp**: Native slope and depth clamping in rasterizer class `9097`.
  5. **Atomic Counters & Subgroup Operations**: Native atomic ops on global/shared memory (`GL_ARB_shader_atomic_counter_ops`, `GL_ARB_shader_group_vote`).
  6. **SPIR-V Intermediate Representation (`GL_ARB_gl_spirv`)**: Purely a driver compiler ingestion layer (translating SPIR-V bytecode into Fermi machine code), requiring no new physical hardware logic.

Modern heavy desktop and 3D applications (e.g. Blender 4.0+, modern browsers, and Wayland compositors) expose edge cases in the open-source Nouveau stack that do not trigger under legacy OpenGL 3.3 workloads:
1. **`EGL Error (0x3009): EGL_BAD_MATCH`**: Blender queries Wayland EGL for 10-bit color (`RGB10_A2`), 16-bit float surfaces (`EGL_COLOR_COMPONENT_TYPE_FLOAT_EXT`), and sRGB buffers. Mesa's Wayland platform fails visual matching on Fermi due to absent HDR/float scanout modifiers, spamming bad match errors.
2. **`DATA_ERROR 00000004 [INVALID_VALUE]` on Method `0x0804`**: Class `9097` (`GF100_3D`) method `0x0804` (`NV9097_SET_COLOR_TARGET_B(0)`) requires render target base addresses to be aligned to **256 bytes (`0x100`)**. Passing suballocated or unaligned offsets (e.g. `0x03c9b908`, 8-byte aligned) trips hardware validation.
3. **`GPC0/TPC1/MP trap: warp [OOR_ADDR]` & `fifo: fault [PT_NOT_PRESENT]`**: Blender 4.x UI and viewport rendering dispatch OpenGL compute shaders (`PIPE_SHADER_COMPUTE`). Because Fermi lacks Kepler-style native hardware SSBO descriptors, Mesa lowers SSBO pointer arithmetic to 64-bit integer calculations. Unchecked buffer offsets or sign extensions wrap to non-canonical addresses (e.g. `0x000000a7da7c4000`), triggering an out-of-range address (`OOR_ADDR`) hardware warp trap and MMU page-table miss.
4. **Catastrophic Channel Recovery (`nvkm_runl_rc_cgrp`) & Upstream Kernel Channel/Fault Bugs**: In `nvkm/engine/fifo/gf100.c`, Nouveau responds to any MMU fault by unconditionally killing the client channel (`channel killed!`). Subsequent pushbuf submissions return `ENODEV` (`nouveau: kernel rejected pushbuf: No such device`), immediately crashing the application with `SIGSEGV` instead of isolating the fault. `nouveau-fix` (`docs/2026-10-19/handoff-2026-10-19-evening-nouveau-fix.md`, `docs/2026-11-26/hang-125.md`, `docs/upstream/`) additionally isolated three critical upstream kernel bugs in this path:
   - **Busy-Channel `ENGOBJ` Destruction Race (`v2-0001-drm-nouveau-idle-channel-before-engobj-dtor.patch`):** `nouveau_abi16_ioctl_del()` destroys `ENGOBJ` without waiting for `nouveau_sched_wait_idle()` + `nouveau_channel_idle()`, triggering `VIRT_READ at 0x0` [`HUB/CTXCTL`] `PAGE_NOT_PRESENT` when Chromium/Electron apps probe & tear down 3D contexts under compositor animation.
   - **PGRAPH Context-Switch Fault Recovery Deadlock (`cxid not valid`, `hang-125.md`):** When PGRAPH faults during a channel switch, upstream Nouveau fails to reset PGRAPH cleanly, stranding the engine (`failed to idle channel` / `nvkm_runl_preempt_wait` every `10 s` until reboot) instead of sacrificing only the faulting channel.
   - **`nouveau_fence_sync()` Use-After-Free Under Process Churn:** Rapid open/close bursts expose a UAF in `nouveau_fence_sync()` referencing already-closed channel pointers (insufficiently fixed by single-check `prev->cli`).
5. **`mesa_glthread=true` Pushbuf Races**: Asynchronous multi-threaded command batching in Mesa triggers pushbuf reordering and race conditions on Nouveau, worsening buffer alignment and sync faults.

### Full OpenGL 4.3–4.6 Specification & Feature Parity Roadmap (Kernel vs. Mesa)

*(Userspace Mesa tasks for `nv50_ir` SSBO bounds clamping, `nvc0_surface.c` alignment, `platform_wayland.c` EGL visual fallback, `drirc`, and OpenGL 4.5–4.6 / `nvk-fermi` / Zink extensions have moved to [`Twilight0/mesa-aliveos`](https://github.com/Twilight0/mesa-aliveos/blob/main/TODO.md). Below are the remaining kernel-side tasks in `nouveau-dkms`.)*

- [x] **Kernel: Color Target 256-Byte (`0x100`) Base Alignment Enforcement (`0001-drm-nouveau-bo-enforce-256b-alignment.patch`)**:
  - Enforced `ALIGN(..., 256)` in `nouveau_bo.c` / `nouveau_gem.c` for render target base addresses (`NV9097_SET_COLOR_TARGET_B` `0x0804`). Userspace Mesa-side alignment, Wayland EGL fallback, SSBO bounds clamping, and fault-recovery work are tracked in [`Twilight0/mesa-aliveos`](https://github.com/Twilight0/mesa-aliveos/blob/main/TODO.md).
- [x] **Port Upstream Channel-Idle (`0008`), Thermal PWM Mask (`0009`)**; **[ ] Remaining: PGRAPH Fault-Reset (`cxid not valid`) & `nouveau_fence_sync` UAF Fixes (`nouveau-fix`)**:
  - Track `obj->chan` on `ENGOBJ` ctor and call `nouveau_sched_wait_idle(obj->chan->sched)` + `nouveau_channel_idle(obj->chan->chan)` in `nouveau_abi16_ioctl_del()` (done in `0008-drm-nouveau-abi16-idle-channel-before-engobj-del.patch`); integrate PGRAPH ctxsw fault reset recovery; audit `nouveau_fence_sync()` lifetime under rapid Chromium/Wayland client churn.
- [ ] **Investigate WebGL / Desktop Micro-Stutter Under Working Reclocking (`GF108M` GT 540M `v3.1.0-rc10` / Basemark Web 3.0 — likely Mesa `nvc0`)**:
  - **Context:** Reported by tester `Dani-Thanks-You` on Sony `GF108M` (`GeForce GT 540M`, VBIOS `70.08.44.00.29`) where `v3.1.0-rc10` full core+memory reclocking (`672/1344/900 MHz`, `NvFermiMemReclock=true`) runs smoothly (1440p60 YouTube clean, Basemark Web 3.0 score 309) aside from occasional micro-stutter.
  - **Triage / Isolation Steps:**
    1. **Governor vs Userspace Split:** Compare `auto` dynamic scaling vs locking `0f` via `nouveau-ctrl` — if stutter persists at locked `0f`, reclock transitions (`03`/`07`↔`0f` hysteresis cadence) are ruled out and the cause is userspace Mesa/compositor.
    2. **Mesa `nvc0` / Browser Profiling:** Profile `nvc0` Gallium shader compile/upload stalls, disk shader cache hits, `mesa_glthread` / Chromium ANGLE/WebGL buffer synchronization, and kernel `nouveau_fence` / TTM waits (track Mesa-side fixes in [`Twilight0/mesa-aliveos`](https://github.com/Twilight0/mesa-aliveos/blob/main/TODO.md)).

---

## Project Evolution: nouveau-dkms, Multi-Kernel CI & Cross-Distro Packaging

Because upstream Linux's new Rust driver (`Nova`) exclusively supports Turing (`NV160+`) and newer GSP-based GPUs while upstream `nouveau` is in maintenance freeze for pre-Turing silicon, this project serves as **`nouveau-dkms`**—an actively maintained out-of-tree DKMS driver and compute stack covering all **pre-`Nova` NVIDIA architectures**:

| Generation | Chip Families | GeForce Series | Firmware Security | `nouveau-dkms` Target Roadmap |
| :--- | :--- | :--- | :---: | :--- |
| **Fermi** (`NVC0`–`NVCF`) | `GF100`–`GF119` | GeForce 400 / 500 / 600M–800M | **Unsigned Falcon** | **Working on GF106 (`v2.2.0+`)**. Expand DDR3/GDDR5 tables, BLCG/SLCG, P3 (`0a`), and zero-flash VBlank to all `GF100`–`GF119` chips. |
| **Kepler** (`NVE0`–`NV108`) | `GK104`–`GK208` | GeForce 600 / 700 / 800M | **Unsigned Falcon** | Add automatic governor support, GPU Boost 1.0/2.0 interpolation, mobile `GK107M`/`GK208M` RAM fixes, and `MSENC` (`0x1c8000`) VA-API encode. |
| **Maxwell 1** (`NV117`–`NV118`) | `GM107`–`GM108` | GTX 750 / 750 Ti, GTX 850M–960M, MX110/MX130 | **Unsigned Falcon!** | **High-Value Target**: First-gen Maxwell has **no signed PMU lockdown** and is fully supported in `390.157`! Port custom Falcon PMU + PLL/RAM reclocking to `GM107`/`GM108`. |
| **Tesla** (`NV50`–`NVA8`) | `G80`–`GT218` | GeForce 8000 / 9000 / 200 / 300 | **Unsigned** | Stabilize `GT215`–`GT218` PDAEMON/host reclocking and integrate `nouveau-dynclockd`. |
| **Maxwell 2 & Pascal** (`NV120`–`NV138`) | `GM200`–`GP108` | GeForce GTX 900 & GTX 10-series | **HS RSA-Signed ACR/PMU** | Investigate extracting signed PMU/ACR images from official redistributables + unified governor and `fdinfo` telemetry. |

### Out-of-Tree Maintenance, Multi-Kernel CI & Cross-Distro Packaging Tasks
- [x] **Deconstruct Monolithic `nouveau.patch` into a Modular Multi-Generation Patch Queue (`patches/`)**:
  - Organized the patch series into tiered, logical series ranges:
    - **`0001`–`0009` — Universal Subsystem Improvements (All Architectures)**:
      - `0001-drm-nouveau-bo-enforce-256b-alignment.patch` (Fermi+ color target hardware alignment in `nouveau_bo.c` / `nouveau_gem.c`)
      - `0002-drm-nouveau-ttm-vram-accounting-debugfs.patch` (In-kernel TTM VRAM usage reporting in `nouveau_debugfs.c`)
      - `0003-drm-nouveau-display-120hz-and-backlight.patch` (High-refresh 120 Hz view preservation in `dispnv50/disp.c`)
      - `0004-drm-nouveau-compat-shims.patch` (`nouveau_compat.h` multi-kernel compatibility layer)
    - **`0010`–`0019` — Fermi (`GF100`–`GF119`) Reclocking & VBlank Synchronization**:
      - `0010-drm-nouveau-fermi-core-shader-pstates.patch` (`clk/base.c`, `clk/gf100.c`)
      - `0011-drm-nouveau-fermi-pdaemon-fuc3-bootstrap.patch` (`pmu/fuc/gf100.fuc3.h`, `pmu/memx.c`, `pmu/gt215.c`)
      - `0012-drm-nouveau-fermi-resident-falcon-ddr3-vblank.patch` (`ramgf100.c` zero-tear approach-zone VBlank synchronization)
    - **`0020`–`0029` — Kepler (`GK104`–`GK208`) Reclocking & Hardware Boost**:
      - `0020-drm-nouveau-kepler-pstate-tables.patch` (`clk/gk104.c`, `clk/gk20a.c`)
      - `0021-drm-nouveau-kepler-ram-timings.patch` (`fb/ramgk104.c` mobile `GK107M`/`GK208M` DDR3 fix bypassing GDDR5 link training)
    - **`0030`–`0039` — Maxwell 1 (`GM107`–`GM108`) Reclocking (Unsigned PMU)**:
      - `0030-drm-nouveau-maxwell1-pmu-falcon.patch` (`pmu/gm107.c`, `clk/gm107.c`, `fb/ramgm107.c`)
    - **`0040`–`0049` — Tesla (`GT215`–`GT218`) PDAEMON Reclocking**:
      - `0040-drm-nouveau-gt215-pdaemon-clk.patch` (`clk/gt215.c`, `fb/ramgt215.c`)
  - **Generation Isolation & Portability**:
    - Universal patches apply cleanly across all GPUs.
    - Generation-specific patches touch isolated subdev paths (`clk/gk104.c` vs `clk/gf100.c`, `fb/ramgk104.c` vs `fb/ramgf100.c`), ensuring changes to one generation can never regress or conflict with another.
    - Enables testing and rolling out support for new silicon (such as Kepler or Maxwell 1) independently without touching tested Fermi production code.
- [x] **Centralized Multi-Kernel Compatibility Header (`nouveau_compat.h`)**:
  - Consolidated all `LINUX_VERSION_CODE` API wrappers (including Linux `6.18.55` `drm_client_dev_suspend()` argument change and `7.0`..`7.3+` TTM/DRM-scheduler shifts) into a single `nouveau_compat.h` header.
  - Allows the same unified driver tree to compile out-of-tree without modifications across `6.18 LTS`, `7.2` Arch, and `7.3` CachyOS Clang.
- [x] **Multi-Generation Chip Matrix Builder (`tools/nouveau-matrix-builder.py` & `testing/test-kernel-matrix.sh`)**:
  - Automated builder supporting generation profiling (`universal`, `fermi`, `kepler`, `maxwell1`, `tesla`, `all`).
  - Implements `--check-isolation`, standalone monolithic patch synthesis (`--build-patch <gen>`), independent tree construction (`--build-tree <gen>`), and 2D compilation testing against installed kernels.
  - Accommodates Kepler and Maxwell 1 "hybrid" V/F Boost reclocking curves and mobile DDR3 bypass (detailed in `RECLOCKING_NOTES.md` §11).
- [ ] **Upstream Ingestion & Dual-Branch Tracking Workflow (Transition to Owned C Source Tree)**:
  - Move from the `nouveau-source.tar.gz` + `patches/` + `nouveau.patch` patch-stack model to an owned, git-tracked C source tree under `src/`:
    1. **Unpack into `src/` with an `upstream` branch**:
       - Maintain an `upstream` branch containing *only* vanilla `drivers/gpu/drm/nouveau` under `src/` (seeded from `nouveau-source.tar.gz`).
       - On `master`, bring in `upstream` and replay `0001`–`0015` as individual commits so `git log` and `git blame` preserve each feature cleanly.
       - Keep `0004` in-tree via `src/nouveau_compat.h` (`LINUX_VERSION_CODE` guards) so multi-kernel DKMS continues to work out of the box.
    2. **Simplify Build & Packaging**:
       - Update `Makefile` (`src-prep` / `install`) to build directly from `src/` instead of untarring `nouveau-source.tar.gz` and applying `patches/series`.
       - Update `PKGBUILD` and `.SRCINFO` to drop `nouveau-source.tar.gz` and `nouveau.patch`.
       - Remove `nouveau-source.tar.gz`, `nouveau.patch`, and `patches/` (full patch history remains in git).
    3. **Update CI & Upstream Sync**:
       - Update `testing/test-kernel-matrix.sh` and `.github/workflows/` to run the multi-kernel compile matrix directly against `src/`.
       - Add a `tools/sync-upstream.sh <linux-tag>` helper to update the `upstream` branch from `drivers/gpu/drm/nouveau` so future kernel syncs are a single `git merge upstream` (no force-pushing `master`).
- [x] **GitHub Actions Multi-Kernel DKMS CI Test Pipeline (`.github/workflows/ci-kernel-matrix.yml`)**:
  - Automated CI workflow triggered on push, PR, and weekly schedule that verifies patch application, compiles `nouveau.ko` out-of-tree across 8 active modern distribution targets: Arch `linux-lts` (6.18 LTS), Arch `linux` (7.2+ Mainline), CachyOS `linux-cachyos` (7.3+ / Clang `LLVM=1`), Fedora latest (`kernel-devel`), Ubuntu 26.04 LTS / Rolling (`linux-headers-generic`), Ubuntu 24.04 LTS / Linux Mint 22 HWE (`linux-headers-generic-hwe-24.04`), Debian Testing (`linux-headers-amd64`), and openSUSE Tumbleweed (`kernel-default-devel`), and packages `.deb`, `.rpm`, and `.pkg.tar.zst` artifacts.
- [x] **Community Triage & Workflow Shift (Discussions vs. Issues)**:
  - Transitioned the community triage model: raw hardware diagnostic dumps and general compatibility tests are routed to GitHub Discussions (e.g. dedicated compatibility threads), freeing the GitHub Issue tracker strictly for actionable bug reports, panics, and regressions.
  - Subsystem IDs and board-level findings reported in Discussions are triaged and ingested into `include/nvkm/core/quirks.h`.
  - Updated `docs/CONTRIBUTING.md` and issue templates to reflect the strict issue reporting scheme.
- [x] **Package Rename / Transition (done: `nouveau-dkms`, was `nouveau-fermi-reclock-dkms`)**:
  - `PKGBUILD` carries `provides=('nouveau-fermi-reclock-dkms')`, `conflicts=('nouveau-fermi-reclock-dkms' 'nouveau-fermi-reclock-cachyos-lts-v2')`, `replaces=('nouveau-fermi-reclock-dkms')` so the old AUR package and prebuilt upgrade cleanly. Completed on AUR and AliveOS repository.
- [x] **Codebase Decoupling (`nouveau-dkms` & `nouveau-utils`)**:
  - Decoupled monolithic repository into pure kernel driver (`nouveau-dkms`) and standalone userspace governor/CLI/TUI suite (`nouveau-utils`).
  - History preserved cleanly via `git-filter-repo`.
  - Independent versioning and releases starting at `v2.2.0` / `v2.2.1`.
- [x] **Cross-Distribution Packaging & GitHub Actions CI Pipelines**:
  1. **Arch Linux (`.pkg.tar.zst`)**: Standalone `PKGBUILD` + `.SRCINFO`, tested and published on AUR (`nouveau-dkms`, `nouveau-utils`) and `aliveos-repo`.
  2. **Debian / Ubuntu (`.deb`)**: Standalone `packaging/debian/` and `build-deb.sh` producing clean architecture-independent `.deb` packages.
  3. **Fedora / RHEL (`.rpm`)**: Standalone `.spec` files producing `.noarch.rpm` packages.
  4. **Automated CI Matrix (`.github/workflows/package-and-release.yml`)**: Continuous multi-distro containerized packaging pipeline building and publishing release assets on every tag.
- [ ] **Golden-Script / `fexec` Regression Verifier (`testing/`)**:
  - Add a host-side test harness that validates `fexec` opcode sequences generated from `vbios_database/*.rom` (`GF106`, `GF108`, `GF119`) against expected register writes in CI without requiring physical GPUs.
- [ ] **Universal Distro-Agnostic `Makefile` (`sudo make dkms-install`)**: Fallback source installer for any Linux distribution.
- [ ] **Gentoo (`sys-kernel/nouveau-dkms` ebuild)** & **NixOS (`flake.nix` kernelModulePackage + NixOS service module)**.

---

## Companion Suite (`nouveau-utils`) & Upstream Strategy

### Companion User-Space Utilities (`Twilight0/nouveau-utils`)
User-space tools are decoupled into [Twilight0/nouveau-utils](https://github.com/Twilight0/nouveau-utils) with independent releases and cross-distribution packaging (AUR, `.deb`, `.rpm`, `aliveos-repo`):
- [x] `nouveau-dynclockd.py` 2.4.0 (hysteresis hold timers, 120 Hz display floor, `/run/nouveau/mode` zero-sudo coordination, `/etc/nouveau-dynclockd.d/*.conf` per-app profiles, hardware `PPWR` sysfs utilization scaling, `/run/nouveau/` telemetry snapshots).
- [x] `nouveau-ctrl`, `nouveau-tui`, and `tools/nouveau-fermi-diag.py`.
- [x] Expose `BUSY_HIGH_THRESHOLD` / `BUSY_LOW_THRESHOLD` / `LOAD_2D_STATE` configuration in `nouveau-ctrl` and `nouveau-tui` (`nouveau-utils 2.4.1`, updating `/etc/nouveau-dynclockd.conf`, matching `set_throttle_temp`).
- [ ] 5-tier ladder completion with synthetic P3 state `0a` (and verify Fermi `FB` `IDLE_MASK` bit).
- [x] Real-time ASCII sparkline activity history, $P_{est}$, per-client `fdinfo` VRAM/GTT, and battery `07` cap alignment in `nouveau-tui` and `nouveau-ctrl` (`nouveau-utils 2.5.0`).
- [ ] Multi-GPU / dynamic PCI BDF & DRM card discovery (`card0`/`card1`/`dri/128`) in `nouveau-ctrl`, `nouveau-tui`, and `nouveau-dynclockd.py` for Optimus and multi-GPU systems.
- [ ] `nv3dvision-ir` USB emitter synchronization daemon (`0955:0007`) and `nouveau-extract-fw` PureVideo HD / MSENC firmware extractor.

### Upstream User-Space Strategy (`Twilight0/mesa-aliveos`)
All Mesa `nvc0` / `nv50_ir` / `Rusticl` / `VA-API` / `nvk-fermi` tasks are tracked in [`mesa-aliveos/TODO.md`](https://github.com/Twilight0/mesa-aliveos/blob/main/TODO.md). When upstream acceptance for legacy hardware patches is uncertain:
1. **Downstream Custom Package (`aliveos-repo`)**: Maintain targeted `patches/` in `mesa-nouveau-enhanced` / `mesa` `PKGBUILD` so users receive capabilities via standard package updates.
2. **Overlay Library Prefix (`/opt/nouveau-enhanced/`)**: Test isolated Mesa builds via `LIBVA_DRIVERS_PATH`, `VK_ICD_FILENAMES`, and `/etc/OpenCL/vendors/` without replacing system Mesa.
3. **Upstream Draft / RFC MRs**: Open draft Merge Requests on `gitlab.freedesktop.org/mesa/mesa` for public visibility, CI validation, and easy cherry-picking.
