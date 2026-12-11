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
- [x] **Pre-Warm Falcon Executor at Boot/Resume & Decouple PCIe Retraining**:
  - Pre-warms the resident Falcon executor at initial 324 MHz boot (`gf100_ram_calc_ddr3()`) so runtime P-state changes execute on the sub-millisecond resident fast-path without cold PDAEMON resets. PCIe link retraining ordering is preserved before `calc`.
- [x] **DRM / `dispnv50` Kernel Warning Cleanliness (`blend mode` & `workqueue`)**:
  - [x] Registered `DRM_MODE_BLEND_PREMULTI` blend mode property on `NV50`–`GP10x` `PRIMARY`/`CURSOR` planes in `dispnv50/wndw.c` (`0003-drm-nouveau-display-120hz-and-backlight.patch`) to eliminate `[PLANE:*] pixel format with alpha exposed but blend mode not setup`.
  - [x] Migrated `nv50_disp_atomic_commit_work` away from deprecated `system_unbound_wq` to `system_dfl_wq` on Linux `6.18+` (`0004-drm-nouveau-compat-shims.patch`).
- [x] **Optimus Runtime PM (`D3cold`) `fexec` State Reset**:
  - `gf100_ram_init()` resets `fexec_resident_running = false` on every subdev reinit/resume/D3cold wake-up (verified on Optimus `GF108M` `D3cold` wake-ups).
- [ ] **Dynamic PCIe Link Scaling, `VarBusLinkWidth = 0` Parity, `CorrErr` W1C Clear & Kepler / Maxwell 1 Support (`v3.2.0`)**:
  - **Prevent PCIe lane-width narrowing (`VarBusLinkWidth = 0`, 526x OEM notebook INFs in `391.35`):** Keep full physical link width instead of passing narrower `03` VBIOS `pstate->pcie_width` values to `nvkm_pcie_set_link()` (`0010`), ensuring speed-only `Gen1 <-> Gen2/Gen3` scaling with zero width-retrain stalls on laptops.
  - **Extend AC/DC PCIe pin, LIFO order & battery `07` cap to Kepler (`NV_E0`):** Generalize `0010`'s `card_type == NV_C0` gate so Kepler (`GK104`–`GK208`) stays pinned at Gen2/Gen3 across active P-states on AC, scales LIFO outside memory reclocks, and inherits the `pstate < 0` `kworker` guard. **Maxwell 1 is chipset `0x110..0x11f` (`card_type == GM100`), not `NV_110`.**
  - [x] **Maxwell 1 (`GM107`/`GM108`) link-speed pin (`0006`):** The in-kernel `NvDynClkGov` governor pins every governed state's `pcie_speed` to `NVKM_PCIE_SPEED_8_0` on AC; `nvkm_pcie_set_link()` clamps it to the card/bus maximum, so `07 <-> 0f` no longer retrains `Gen1 <-> Gen3`. `gk104_pcie_set_link()` changes speed only, so lane width is never narrowed. Applied on AC and battery alike: the 940M VBIOS keeps Gen3 at its top state on DC, and the link powers down with the GPU when it runtime-suspends. Kepler, LIFO ordering and PMU-offloaded switching remain open.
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
  - Disassembled `_nv028626rm` (`0x49c450`), `_nv028221rm` (`0x49c830`), and `_nv028219rm` (`0x49c920`) in `390.157` (`0x10a600..0x10a610` are `MEMIF.PORT[0..4]`; the real idle counters are at `0x10a504 + i*0x10`). Configured Slot 0 (`ALWAYS` ref clock), Slot 1 (`0x1` GR), Slot 2 (`0x80` FB), Slot 3 (legacy VDEC only when `msvld`/`mspdec`/`msppp` are bound), and Slot 4 (one PCOPY bit per bound CE instance: GM108 CE0+CE2 -> `0x280000`, Tegra GK20A/GM20B CE2 -> `0x200000`, GF100/GF104/GF110 CE0+CE1 -> `0x180000`) in `0006-drm-nouveau-pmu-busy-telemetry-and-governor.patch` and exposed `gpu_busy_percent` / `gpu_busy_detail` via sysfs; the same counters now drive the in-kernel `NvDynClkGov` governor.
  - [x] **Per-generation mask fix (2026-12-10):** The original hard-coded `0x70` VDEC mask selected `PVLD`/`PPDEC`/`PPPP` on Maxwell 1, where nvkm binds none of them; their idle signals read active, so the `INCR_IF_NOT_ALL` counter incremented every cycle and `gpu_busy_detail` reported a false `vdec:100`. The hard-coded `0x180000` CE mask also assumed CE0+CE1, while GM108 enables CE0+CE2 and Tegra GK20A/GM20B enable CE2 only. Masks are now derived from bound engines; disabled slots are stopped rather than counting an empty mask, and `gpu_busy_signals` exposes the raw `0x10a500` idle map plus the armed masks for diagnostics.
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
- [x] **ZCULL info ioctl and non-GSP geometry (`0035`)**:
  - `DRM_IOCTL_NOUVEAU_GET_ZCULL_INFO` is registered and `nvkm_gr_zcull_info` is filled for GF100..GM2xx from the GR topology: `width/subregion align = tpc_total * 16`, `pixel_squares_by_aliquots = 4 * 256` (`NUM_ACTIVE_BANKS=4` in `gf100/gf117_gr_init_zcull`), 16 subregions, 5120 aliquots, 128 B/aliquot, 224/1344 headers.
  - GM108 validation: `chipset=118 tpc=3 size=0 enable=1`, ioctl returns 0; NVK `vkmark` cube/effect2d/shading/texture run clean at 1920x1080.
  - The FECS `size_zcull` query returns 0 on GM108; `ctxsw_size` is informational, and NVK allocates the ZCULL plane in the depth image itself.
  - GSP RM `GET_ZCULL_INFO` is backported to r535/r570. `NvZcullInfo` gates the non-GSP fallback (default on Maxwell 1, opt-in elsewhere).
  - [ ] Performance A/B on GM108 and Fermi/Kepler: compare `NvZcullInfo=true/false` on `terrain`/`refract`/`effect2d` and record FPS/bandwidth/temperature (the original GF106M signal targeted ~20-40% DDR3 traffic reduction).
  - [ ] GP100+ LTC TAGRAM: `gp100_ltc` still needs the PMU LS TAGRAM setup.
- [x] **Maxwell 1 BLCG / SLCG Clock Gating (`0031`/`0032`, GM107/GM108)**:
  - Extracted the 580.196.07 RM `{reg,value}` BLCG tables from `nvidia.ko` `.data` and verified them against the GM108 mmiotrace capture (102,603 BAR0 writes). The GM107 values are not the GK104 table: `0x40590c`/`0x418500`/`0x418c70`/... use `0x4044`, `0x407000` uses `0x4041`, `0x419cd4`/`0x419cdc`/`0x419f90` use `0x00000002`, and `0x419acc`/`0x419ccc` are absent.
  - `nvkm/engine/gr/gm107.c` now has the `gm107_clkgate_pack` and `.clkgate_pack`; `nvkm/subdev/therm/gm107.c` switches only `ENG_CLK` to AUTO on GR/CE0/CE1 (`0x20200`/`0x20210`/`0x20214`, `0x...45`), leaving `ENG_MANT/ENG_FILTER` and the `0x20288/0x2028c` idle filter untouched (the GK104 helper does not match this chip).
  - `0032` adds the RM's separate `{mask,reg+4,value}` half: the shared tuple grew a `mask` field, `gm107_clkgate_init()` does `nvkm_mask()` when the mask is nonzero (0 means a full write), and the GR pack now carries the GPC/ROP/main mask entries (`0x41871c`, `0x418bc0`, `0x41986c`, `0x41be2c`, `0x408a84`.., `0x4041f4`, ...).
  - `0032` also wires the RM's FB/LTC/CE entries: `gm107_fb` gets the `0x100d10..`/`0x17e030..`/`0x17e3e0`/`0x17e3c8` pack with masks (`0x100d14`, `0x17e050`, `0x17e35c`, `0x13c824`, `0x13cbe4`), and the GR/CE/PMU registers (`0x08e000`, `0x0884e8`, `0x10aa70`) are applied from `gm107_clkgate_enable()` because the CE engine has no clkgate hook.
  - Gated by the existing `NvPmEnableGating` option (default false).
  - [x] Measured `NvPmEnableGating=true` on GM108 (`vkmark` cube, 10 s, 1280x720): gating off `300 FPS` / `48 C`; gating on `325`, `306`, `300 FPS` / `44`, `45`, `49 C`. Clocks (`1063125/1001000`) and pstate (`0f`) are identical. No performance regression and no measurable power win; there is no `power1_input` on this board, so temperature is the only proxy. Keep the driver default `false`; enabling it in the local boot config is safe on this GM108.
  - Do not obtain the A/B by unbinding `0000:06:00.0`. Unbinding with an open nouveau ABI16 channel oopses `nouveau_fence_emit()` during `nouveau_drm_device_remove()`; see [`PCI_UNBIND_ABI16_TEARDOWN.md`](research/PCI_UNBIND_ABI16_TEARDOWN.md). Use a logged-out session or a reboot with the option instead.
- [ ] **Fermi / Kepler BLCG / SLCG Tables**:
  - Source the RM `{reg,value}` and `{mask,reg+4,value}` packs from the same `580.196.07` `nvidia.ko` `.data` blob used for Maxwell 1 (`0031`/`0032`), then verify each pack against a per-chip mmiotrace before enabling it.
  - Cover GF100/GF104/GF106/GF108/GF110/GF114/GF116/GF119 and GK104/106/107/110/208; the tables are per-chip, not a shared Fermi/Kepler pack.
  - Wire `.clkgate_pack` in `nvkm/engine/gr/gf100.c` / `gk104.c`, plus the FB/LTC/CE entries where the RM writes them; add `*_clkgate_enable()`/`fini()` only for engines that lack a clkgate hook.
  - Keep the result opt-in under `NvPmEnableGating` (default false) and measure idle power/temperature on a board with a power sensor where available.

#### Compression & Clock-Gating Applicability (evidence, per technique)

| Technique | Hardware | Kernel (`nvkm`) today | Userspace | Verdict |
|---|---|---|---|---|
| Texture format compression (BC1–7/RGTC) | All | n/a (format) | Mesa advertises `GL_EXT_texture_compression_*` | Works, same hardware for both drivers |
| ZBC (compressed clears, color/depth/stencil) | Fermi+ | Implemented: `gm107_ltc` `zbc_color = 16`, `zbc_depth = 16`, `gf100_gr_zbc` | Mesa programs the clear entries | Available; nothing left to add in-kernel |
| Framebuffer/display compression (FBC) + block-linear `Compression` modifiers | Kepler+ | `dispnv50` format modifiers | Wayland/compositor | Irrelevant: muxless, dGPU never scans out |
| Delta Color Compression (DCC) | Fermi+ | `NVKM_VMM_PAGE_COMP`; `0033` permits UVMM comp kinds and comp pages; `0034` selects the 128K UVMM page instead of 4K | NVK: `0001` + kernel capability. nvc0 GL: `0003` 32bpp MS0 kind `0xd8`, scanout/shared excluded, `NVC0_NO_COMPRESSION` opt-out | NVK on Maxwell A+; nvc0 GL on Fermi-Pascal. A/B: `NVK_DEBUG=no_compression`, `NVC0_NO_COMPRESSION=1` |
| Lossless memory compression | Turing+ | n/a | n/a | Not present |
| Tiling/swizzling (page kinds) | Fermi+ | Layout modifiers exposed | Mesa chooses layouts | Userspace decision |
| `TAGRAM`/Z-Cull + tile depth compression | Fermi+ | LTC compression tags implemented for GF100..GM200 (`gf100_ltc_oneinit_tag_ram`). ZCULL geometry is exposed by `0035` for non-GSP GF100..GM2xx; GP100+ TAGRAM TBD. | NVK allocates the ZCULL plane in the depth image and programs `0x7c0..0x7f4`. | GM108 validated; performance A/B and Fermi/Kepler remain |
| BLCG/SLCG clock gating | Fermi–Maxwell 1 | Maxwell 1 implemented in `0031`/`0032` (RM BLCG values+masks, FB/LTC/CE packs, GR/CE0/CE1 `ENG_CLK`); Fermi/Kepler still need per-chip packs | n/a | Power-only; opt-in with `NvPmEnableGating=true`. Mask-aware iterator and FB/LTC/CE packs are in `0032` |

- [ ] **Test nvc0 32bpp MS0 on Fermi (`mesa/patches/0003`)**:
  - GL only: NVK requires Kepler A+, so Fermi stays on nvc0 Gallium.
  - On GF100/GF106/GF108/GF110/GF116/GF119, compare `NVC0_NO_COMPRESSION=1` with the default on a 32bpp GL workload (on-screen and offscreen FBO).
  - Check the legacy VMM 64K/128K `xVxC` comp page, no `gf100_vmm_valid()` `-EINVAL` or corruption, and that scanout/shared surfaces stay uncompressed.
  - Check the PPWR masks: VDEC `0x70`; CE0+CE1 on GF100/GF104/GF110, CE0 on GF106/GF108/GF116/GF119.
  - Record FPS/temperature under `scratch/bench` and update this table.

- [x] **Zink + NVK compression stability (`0004`)**:
  - Images below 2 MiB stay uncompressed; NVK aligns them to 64K, which cannot satisfy the 128K comp page on GM10x, and the UVMM 4K fallback faults the compressed PTE.
  - GM108 `glmark2` via Zink+NVK with compression on: `222` (jellyfish `290`, terrain `36`, refract `66`, shadow `224`, texture `501`); no device lost. Native nvc0 `393`; proprietary `1622`.
  - Zink on NVK is functional but not yet a native GL replacement.

- [x] **Compressed-map validation (`0036`) and small comp BO guard (`0037`)**:
  - `0036` rejects a compressed UVMM kind when `select_page_shift()` lands on a non-comp-capable page. The bind now fails with `-EINVAL` before the GPUVA is registered, instead of `gf100_vmm_valid()` failing after registration and surfacing as a device-lost.
  - `0037` skips a compressed page larger than the BO in `nouveau_bo_alloc()`; compression is cleared and the uncompressed kind maps through a fitting page. This protects the legacy VMM/nvc0 GL path from the same 128K-page/small-image mismatch.
  - Both compile-tested against 7.3.8; the Mesa small-image guard (`0004`) remains the default NVK fix.

- [x] **Compressed-page shift, clock telemetry and submit-path overhead (`0038`–`0042`)**:
  - `0038` exposes `NOUVEAU_GETPARAM_NVK_COMP_PAGE_SHIFT` (`0x1001`): the largest comp-capable VRAM page shift, or `0` when none. NVK can align a compressed image to the real page instead of using a fixed size threshold.
  - `0039` adds unprivileged `gpu_clock` (the cstate the governor applied), `gpu_clock_measured` (GPC PLL readback) and `gpu_pstate` (`%02x` VBIOS state ID) sysfs nodes so benchmarks can verify the governor without root. The GPC domain divider is read from the domain table instead of a chipset check, and the GPCPLL SDM fraction is decoded when `EN_SDM` is set. On GM108, upstream `NvBoost=NONE` capped the governor at the VBIOS base cstep (`1063 MHz` core); with the boost cstep enabled the target is `1176 MHz` and the integer PLL readback is `1164 MHz`. A 60 s load holds the boost cstep at 1.2 V and 48-50 C; `vkmark` cube is memory/WSI-bound and stays at 309-317 FPS (1280x720) / 128-130 FPS (1920x1080), so the win is correct clock selection and telemetry.
  - `0040` kicks the governor from `DRM_NOUVEAU_EXEC` before the first push and holds the top state for `400 ms`, removing the cold-start poll latency.
  - `0041` transfers the `vmemdup_user()` push/sync buffers to the exec/bind job instead of `kmemdup()`-ing them; `0042` allocates all VM_BIND ops as one array. Together they drop the duplicate push/sync copies and replace N per-op allocations per VM_BIND with one.
  - Hardware validated on GM108 (`C2F7CBE8308932BF52AB502`): the governor ramps `405 -> 1176 MHz` (target; integer readback `1164 MHz` with the boost cstep), NVK `vkmark` cube runs clean, and Zink+NVK no longer loses the device. All patches apply with `--fuzz=0` and compile against 7.3.8.
  - [x] Proprietary Vulkan reference (`NVIDIA 580.196.07`, `vkmark` cube, 1280x720, immediate): `429`/`428`/`412 FPS` (mean `423`) at `1176 MHz` core / `900 MHz` mem. NVK GM108: `300-325 FPS` (mean ~`310`) at `1063125/1001000`. Proprietary is ~`1.36x`; after normalising for the core clock, ~`1.23x`. The old `100 FPS` figure was vsync-capped.
  - [x] Batched PTE updates: profiled on GM108 with `ftrace` (8 s NVK `vkmark` cube): 5,128 `DRM_NOUVEAU_EXEC` ioctls but only 61 `DRM_NOUVEAU_VM_BIND` ioctls, and `nvif_vmm_raw_map()`/`nouveau_uvmm_vmm_map()` did not reach the top 40. Keep one map per GPUVA; a batch API is not justified.
  - [x] Submit profile: `nouveau_exec_ioctl_exec` averages `26.3 us` (5,128 calls), with `nouveau_job_submit` at `20.7 us`, `drm_gpuvm_exec_lock` `4.1 us`, `nouveau_dynclk_kick` `1.9 us`. At 641 exec/s that is about 1.7% of one CPU; the dominant measured time is blocking `drm_syncobj_array_wait_timeout`/`drm_syncobj_timeline_wait_ioctl`, not CPU. `0041`/`0042` are sufficient for the kernel side; the next useful target is the NVK/WSI syncobj churn (16.8k create + 16.8k destroy + 11.2k handle-to-fd ioctls in the same 8 s).
  - [x] Clock-path audit: the VBIOS vpstate table has a base clock (2143 MHz internal, 1071.5 MHz core) and a boost clock (2352 MHz internal, 1176 MHz core). Upstream `NvBoost=NONE` rejects csteps above the base clock, so the governor selected cstep 46 and the integer GPC PLL programmed `N=42` (1063.1 MHz core); the `1063 MHz` value was the real base-clock cstep, not a decode artifact. The dynamic governor now selects the VBIOS boost clock unless `NvBoost` is set, and the voltage feasibility check selects cstep 54. The proprietary `1176/900` uses the same core and lower memory. Resolution sweep on XCB/Xwayland: `640x360` `1010 FPS` / GR `57%`, `1280x720` `318 FPS` / GR `82%`, `1920x1080` `130 FPS` / GR `77%`. Native Wayland initially collapsed because the dma-buf feedback proxy was on the default queue; `0005` moves it to the display queue. Cross-GPU explicit sync then stalled at `9-20 FPS`; `0006` falls back to implicit sync when the compositor's display device differs from the client, restoring `41-73 FPS` (typically `50-55`) on the 60 Hz eDP panel. The earlier `1690 FPS` figure was the client's unthrottled render rate, not the presented rate; the real Wayland ceiling is the compositor's composite rate. XCB/Xwayland remains the high-throughput fallback at about `310 FPS`. See [`NVIDIA_GM108_CLOCK_ALGORITHM.md`](research/NVIDIA_GM108_CLOCK_ALGORITHM.md).

- [ ] **GM108 NVDEC/NVENC**:
  - NVIDIA documents GM108 as the Maxwell 1 exception without any video encode/decode hardware (NVENC/NVDEC matrix: "Except GM108"). There is nothing to bind; `.nvdec`/`.nvenc` stay absent from `nv118_chipset`, and video stays on the iGPU.

- [x] **Compression bandwidth audit (GM108)**:
  - Raw DRAM fill/copy is `14.8 GB/s` of the `16.0 GB/s` DDR3-2002 ceiling (92%). DCC is already active for NVK color/depth/storage images; an offscreen A/B is neutral-to-slightly-negative (`836-852` versus `855-857` passes/s at 1920x1080, `101.7` versus `103.9` at 4096x4096) because those tests are ROP/L2-fill-bound, not DRAM-bound.
  - Sampled-only texture compression was tested in a scratch NVK build (`vkmark texture`: `264` versus `266 FPS`) and reverted. Maxwell 1 has no generic lossless memory compression, and FBC is irrelevant because this muxless dGPU never scans out. Raw buffers cannot use the color/depth comp kinds.
  - Remaining compression work is limited to a compressed DRM modifier plus a same-GPU compositor, or a GPU-side compressed texture-upload path; neither raises the raw DRAM ceiling.

**Bottom line:** the MMU/`nvkm` compression plumbing exists on Fermi+.
NVK uses it on Maxwell A+ (kernel `0033`/`0034` + Mesa `0001`); nvc0
GL uses it from Fermi through Pascal (Mesa `0003`). `TAGRAM`: LTC
compression tags are implemented through GM200; the ZCULL geometry is
exposed by `0035` and NVK binds the ZCULL plane. GP100+ TAGRAM and the
performance A/B remain. BLCG/SLCG is implemented
for Maxwell 1 (`0031`/`0032`, opt-in via `NvPmEnableGating`); the
Fermi/Kepler packs still need vendor-table extraction (see above).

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

> **Superseded:** dynamic scaling now runs in-kernel (`NvDynClkGov`, universal
> `0006`). The items below describe the retired `nouveau-dynclockd` prototype
> and are kept for historical context; `nouveau-utils` is telemetry/control
> only. The kernel governor covers Fermi (`NV_C0`) and Maxwell 1
> (chipset `0x110..0x11f`); signed-Falcon Maxwell 2+ is excluded.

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
  2. Reverse-engineer Kepler (`GK104+`) & Maxwell (`GM107+`) fixed-function `MSENC` (`0x1c8000`) kernel/firmware initialization for `VA-API` H.264 encoding in `mesa-aliveos`.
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
      - `0030-drm-nouveau-maxwell1-therm-fuse-fallback.patch` (`therm/gm107.c` PTherm read when fuse strap `0x1a8` is clear; exposes `temp1` + real `clk->temp`)
      - Dynamic scaling lives in the universal in-kernel governor (`0006`): Fermi `NV_C0` + Maxwell 1 chipset `0x110..0x11f`, signed-Falcon Maxwell 2+ excluded. The old `nouveau-dynclockd.py` userspace governor is retired.
      - Planned: `pmu/gm107.c`, `clk/gm107.c`, `fb/ramgm107.c` pstate/DDR3 coordination (upstream `gk104_ram_calc_sddr3` already drives DDR3, verified on GM108)
      - **`0f` top clock finding (verified on GM108):** the V/F ladder tops out at cstep 54 (`2352 MHz` internal, displayed `1176`). Its voltage is vmap id `64`; the nominal vmap value is above this board's `1.2 V` limit, so upstream `NvBoost=NONE` selects cstep 46 (`2143 MHz`, `1.08 V`, `1063 MHz` core). The dynamic governor now uses the VBIOS boost entry and `nvkm_cstate_valid()` accepts a cstep when the board can supply its minimum vmap voltage, selecting cstep 54; `nvkm_volt_set_id()` clamps the request to `1.2 V`. The integer GPC PLL readback is `1164 MHz`; there is no board-specific vmap quirk or overvolt.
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
  - Implements `check-isolation`, standalone monolithic patch synthesis (`build-patch <gen>`), independent tree construction (`build-tree <gen>`), and 2D compilation testing against installed kernels (`test-generation`/`test-matrix`).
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
- [ ] 5-tier ladder completion with synthetic P3 state `0a` (and verify Fermi `FB` `IDLE_MASK` bit). The in-kernel governor uses lowest/top with a one-step high-refresh floor; a mid-state ladder would need per-generation validation (on Maxwell the mid state still reclocks DDR3).
- [x] Real-time ASCII sparkline activity history, $P_{est}$, per-client `fdinfo` VRAM/GTT, and battery `07` cap alignment in `nouveau-tui` and `nouveau-ctrl` (`nouveau-utils 2.5.0`).
- [ ] Multi-GPU / dynamic PCI BDF & DRM card discovery (`card0`/`card1`/`dri/128`) in `nouveau-ctrl` and `nouveau-tui` for Optimus and multi-GPU systems.
- [ ] `nv3dvision-ir` USB emitter synchronization daemon (`0955:0007`) and `nouveau-extract-fw` PureVideo HD / MSENC firmware extractor.

### Upstream User-Space Strategy (`Twilight0/mesa-aliveos`)
All Mesa `nvc0` / `nv50_ir` / `Rusticl` / `VA-API` / `nvk-fermi` tasks are tracked in [`mesa-aliveos/TODO.md`](https://github.com/Twilight0/mesa-aliveos/blob/main/TODO.md). When upstream acceptance for legacy hardware patches is uncertain:
1. **Downstream Custom Package (`aliveos-repo`)**: Maintain targeted `patches/` in `mesa-nouveau-enhanced` / `mesa` `PKGBUILD` so users receive capabilities via standard package updates.
2. **Overlay Library Prefix (`/opt/nouveau-enhanced/`)**: Test isolated Mesa builds via `LIBVA_DRIVERS_PATH`, `VK_ICD_FILENAMES`, and `/etc/OpenCL/vendors/` without replacing system Mesa.
3. **Upstream Draft / RFC MRs**: Open draft Merge Requests on `gitlab.freedesktop.org/mesa/mesa` for public visibility, CI validation, and easy cherry-picking.
