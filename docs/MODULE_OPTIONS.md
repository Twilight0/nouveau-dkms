# Nouveau Module Options Reference

Complete reference of kernel module parameters (`module_param`) and core driver configuration flags (`config=...`) available in **`nouveau-dkms`** (`v2.4.2+`), including defaults shipped in [`nouveau.conf`](../nouveau.conf) and guidance for [`nouveau-utils`](TODO.md#companion-suite-nouveau-utils--upstream-strategy).

---

## 1. Shipped Default Configuration ([`nouveau.conf`](../nouveau.conf))

Installed to `/usr/lib/modprobe.d/nouveau.conf` (or `/etc/modprobe.d/nouveau.conf`):

```ini
options nouveau modeset=1 vblank_continuous=1
```

Opt-in Fermi DDR3 memory reclocking (and multiple comma-separated `config=` options):

```ini
options nouveau modeset=1 vblank_continuous=1 config=NvFermiMemReclock=true
# options nouveau modeset=1 vblank_continuous=1 config=NvFermiMemReclock=true,NvFermiSynthClocks=true
```

---

## 2. `nouveau-dkms` Custom Options

### Module Parameter (`module_param`)

| Parameter | Type | Code Default | `nouveau.conf` Default | Patch | Description |
|---|---|---|---|---|---|
| `vblank_continuous` | `int` | `0` | `1` | [`0003`](../patches/0003-drm-nouveau-display-120hz-and-backlight.patch) | Keep VBlank IRQs continuously enabled for high-refresh (120 Hz) panels so DRI swap intervals do not throttle to 60 FPS. |

### `config=` Options (`nvkm_boolopt`)

| Option | Type | Code Default | `nouveau.conf` Default | Patch | Description |
|---|---|---|---|---|---|
| `NvFermiMemReclock` | `bool` | `false` | `false` (opt-in) | [`0010`](../patches/0010-drm-nouveau-fermi-core-shader-pstates.patch), [`0018`](../patches/0018-drm-nouveau-fermi-generic-vbios-ddr3-fexec.patch) | Enable generic VBIOS-driven Fermi DDR3 memory reclocking (`GF100..GF119`, excluding `GF117` `.pmu = NULL`) via the universal resident PDAEMON Falcon DMEM bytecode interpreter (`fexec_interp.inc`). |
| `NvFermiMemStep1Only` | `bool` | `false` | `false` | [`0018`](../patches/0018-drm-nouveau-fermi-generic-vbios-ddr3-fexec.patch) | Diagnostic switch: stop after Step 1 cold-bypass -> low MPLL warm-up before attempting a high DLL-ON transition. |
| `NvFermiSynthClocks` | `bool` | `false` | `false` | [`0005`](../patches/0005-drm-nouveau-hardware-quirk-subsystem.patch), [`0010`](../patches/0010-drm-nouveau-fermi-core-shader-pstates.patch) | Expose board-verified synthetic P-states defined in `quirks.h`/`pci.c` (e.g. `0a` intermediate `405/810/650 MHz @ 0.920 V` and `10` OC `700/1400/900 MHz @ 1.030 V` on Dell XPS L702X). Unmatched GPUs expose strictly VBIOS P-states. |
| `NvFermiVblankSync` | `bool` | `true` | `true` | [`0012`](../patches/0012-drm-nouveau-fermi-resident-falcon-ddr3-vblank.patch) | Synchronize Fermi DDR3 memory reclocking to the VBlank window (`gf100_ram_wait_vblank`). |
| `NvFermiDiag` | `bool` | `false` | `false` | [`0011`](../patches/0011-drm-nouveau-fermi-pdaemon-fuc3-bootstrap.patch) | Enable verbose PDAEMON / FUC3 bootstrap and mailbox diagnostics in `dmesg`. |
| `NvDynClkGov` | `bool` | Maxwell 1: `true`, Fermi: `false` | unset | [`0043`](../patches/0043-drm-nouveau-dynclk-governor.patch) | In-kernel dynamic pstate governor for Fermi (`NV_C0`) and Maxwell 1 (chipset `0x110..0x11f`). On Maxwell 1 it is enabled by default and replaces `nouveau-dynclockd`; on Fermi it is opt-in so `NvClkMode*`, the debugfs `pstate` interface and the userspace daemon keep their existing behaviour. Inert on Kepler, Maxwell 2 and newer. |
| `NvDynClkGovPollMs` | `long` | `250` | unset | [`0043`](../patches/0043-drm-nouveau-dynclk-governor.patch) | Busy-counter poll interval (`100..5000` ms). |
| `NvDynClkGovUpBusy` | `long` | `20` | unset | [`0043`](../patches/0043-drm-nouveau-dynclk-governor.patch) | GR/CE busy percentage that ramps the governor to the top VBIOS state (`1..100`). |
| `NvDynClkGovIdleMs` | `long` | `6000` | unset | [`0043`](../patches/0043-drm-nouveau-dynclk-governor.patch) | Idle hold-down before dropping below the top state (`500..60000` ms). |
| `NvDynClkGovTempC` | `long` | Maxwell 1: `92`, Fermi: `80` | unset | [`0043`](../patches/0043-drm-nouveau-dynclk-governor.patch) | Thermal cap with `5 °C` hysteresis (`40..110`); the governor drops to the idle state above it and restores the previous decision below `cap - 5 °C`. |
| `NvZcullInfo` | `bool` | Maxwell 1: `true`, otherwise `false` | unset | [`0035`](../patches/0035-drm-nouveau-zcull-info.patch) | Fills the `DRM_IOCTL_NOUVEAU_GET_ZCULL_INFO` geometry at the end of GR initialisation, from the floor-swept GPC/TPC counts, the ZCULL bank count in `GPC 0x2608 [20:16]` (one bank per TPC when a part reports none) and the aliquot pool in `GPC0 0x0920 [15:0]`, following the formulas in nvgpu's `gr_gk20a_init_zcull()`/`gr_gk20a_get_zcull_info()` (`gf100_gr_zcull_info()`). GSP parts keep the geometry the RM reports; when `GPC0 0x0920` reads back as zero the ioctl stays unsupported. One `zcull: N aliquots, M banks` line is logged per GR initialisation. `false` leaves the ioctl unsupported. It is on by default only for Maxwell 1, where the GM108 answers `2048` aliquots and `4` banks; every other pre-GSP family turns it on with `config=NvZcullInfo=true`. |
| `NvMaxwell1GrTuning` | `bool` | `false` | unset | [`0045`](../patches/0045-drm-nouveau-maxwell1-gr-tuning.patch) | Replays the RM `580.196.07` second-pass GR init (47 registers over SM, TEX, L1, ZCULL, PE, PES, GPC/PPC and BE) after the Maxwell 1 base script, the RM alpha/beta table (slots `0..21` alpha, `22..31` beta for all three TPCs), the RM tile/ROP map second pass and `0x406500 = 0`. Only honoured on the traced configuration (`GM108`, `chipset 0x118`, one GPC with three TPCs) and logs `gr: applying RM 580.196.07 GR tuning` when active. On hardware it applies at every GR initialisation; the option-off/on matrix shows no measurable difference. See [`research/GM108_GR_RM580_AUDIT.md`](research/GM108_GR_RM580_AUDIT.md). |
| `NvFecsHaltPipeline` | `bool` | `false` | unset | [`0046`](../patches/0046-drm-nouveau-maxwell1-fecs-halt-pipeline.patch) | Generic option: sends `HALT_PIPELINE` (`0x04`) to the HUB Falcon before a GR reset, which only runlist recovery triggers, so the reset starts from a drained, paused engine. It takes effect on any generation whose in-tree GR firmware answers the command; today that is Maxwell 1 (`GM107`/`GM108`) only, the others ignore it. A completed halt logs `gr: pipeline halted for reset`; an incomplete one logs `pipeline halt failed (...)` and the reset proceeds. The firmware runs on the hardware since `2026-12-15`; the halt and resume commands have not been sent yet. See [`research/FECS_FIRMWARE_HARNESS.md`](research/FECS_FIRMWARE_HARNESS.md#8-implemented-running-on-the-hardware-halt-not-sent-yet-pipeline-halt-0046). |

---

## 3. Upstream `module_param` Options (`nouveau.ko`)

| Parameter | Type | Location | Description |
|---|---|---|---|
| `config` | `charp` | `nouveau_drm.c` | Comma-separated `nvkm` core option string (see §4). |
| `debug` | `charp` | `nouveau_drm.c` | Core debug verbosity (`error`, `warn`, `info`, `debug`, `trace`, `spam`, or per-subdev e.g. `fb=debug,clk=trace`). |
| `modeset` | `int` | `nouveau_drm.c` | Enable KMS (`-1` auto, `0` disable, `1` enable). |
| `atomic` | `int` | `nouveau_drm.c` | Expose atomic ioctl (`0` disabled by default). |
| `noaccel` | `int` | `nouveau_drm.c` | Disable kernel/ABI16 acceleration. |
| `runpm` | `int` | `nouveau_drm.c` | Runtime PM (`0` disable, `1` force enable, `-1` Optimus-only default). |
| `mst` | `int` | `nouveau_dp.c` | Enable DisplayPort multi-stream transport (default: enabled). |
| `tv_disable` | `int` | `nouveau_connector.c` | Disable TV-out detection. |
| `ignorelid` | `int` | `nouveau_connector.c` | Ignore ACPI lid switch status. |
| `duallink` | `int` | `nouveau_connector.c` | Allow dual-link TMDS (default: enabled). |
| `hdmimhz` | `int` | `nouveau_connector.c` | Force a maximum HDMI pixel clock (in MHz). |
| `tv_norm` | `charp` | `dispnv04/tvnv17.c` | Default analog TV norm. |
| `vram_pushbuf` | `int` | `nouveau_chan.c` | Place DMA push buffers in VRAM. |
| `kms_vram_pushbuf` | `int` | `dispnv50/disp.c` | Place EVO/NVD display push buffers in VRAM (`-1` auto). |
| `NVreg_RegistryDwords` | `charp` | `nvkm/subdev/gsp/rm/r535/gsp.c` | GSP-RM registry dwords (Turing+ GSP only). |
| `keep_gsp_logging` | `bool` | `nvkm/subdev/gsp/rm/r535/gsp.c` | Keep GSP debugfs logging buffers after init (Turing+ GSP only). |

*(The `ch7006` I2C TV-encoder helper module also exposes `debug`, `tv_norm`, and `scale`.)*

---

## 4. Upstream `config=` (`nvkm_*opt`) Core Options

### Clocks, Memory & Power
| Option | Type | Default | Location | Description |
|---|---|---|---|---|
| `NvClkMode` | `str` | unset | `clk/base.c` | Set initial/target clock mode (`auto`, `disabled`, or pstate hex ID). |
| `NvClkModeAC` | `str` | unset | `clk/base.c` | Clock mode when on AC power. |
| `NvClkModeDC` | `str` | unset | `clk/base.c` | Clock mode when on battery (DC). |
| `NvBoost` | `long` | `0` | `clk/base.c` | Clock boost mode (`0`–`2`). |
| `NvMemExec` | `bool` | `true` | `ramnv50.c`, `ramgt215.c`, `ramgf100.c`, `ramgk104.c` | Execute memory reclock writes (`false` = dry-run calculation without committing DRAM changes). |
| `NvPowerChecks` | `bool` | `true` | `gpio/base.c` | Enforce external power-connector/PSU checks. |
| `NvFanPWM` | `bool` | VBIOS | `therm/fanpwm.c` | Enable/disable PWM fan control. |
| `NvClkGating` | `bool` | `true` | `therm/base.c` | Enable/disable engine clock gating. |

### VBIOS, Chipset, Bus & Subdevices
| Option | Type | Default | Location | Description |
|---|---|---|---|---|
| `NvBios` | `str` | auto | `bios/shadow.c` | Override VBIOS source (`PRAMIN`, `PROM`, `ACPI`, `PCIROM`, or firmware filename in `/lib/firmware`). |
| `NvForcePost` | `bool` | `false` | `devinit/base.c` | Force VBIOS devinit POST at driver load. |
| `NvChipset` | `long` | `0` | `device/base.c` | Override detected PCI chipset ID. |
| `NvEnableUnsupportedChipsets` | `bool` | `false` | `device/base.c` | Allow binding to unverified chipsets. |
| `NvMSI` | `bool` | auto | `pci/base.c` | Enable/disable PCI MSI interrupts. |
| `NvPCIE` | `bool` | `true` | `mmu/nv41.c`, `nv44.c` | Enable/disable PCIe GART (legacy NV4x). |
| `NvAGP` | `long` | auto | `pci/agp.c` | AGP mode override. |
| `NvI2C` | `bool` | auto | `i2c/bus.c` | Enable/disable internal I2C bus handling. |
| `NvMXMDCB` | `bool` | `true` | `mxm/base.c` | Apply MXM DCB patching. |
| `NvFbBigPage` | `long` | arch | `fb/base.c` | Override FB big-page size. |
| `NvBar2Halve` | `bool` | `false` | `bar/gf100.c` | Halve BAR2 size on Fermi+. |
| `MmuDebugBufferSize` | `long` | default | `fb/gf100.c` | Override MMU debug buffer size. |
| `NvGrResetWar` | `bool` | auto | `gr/gf100.c` | GR reset workaround toggle. |
| `NvGrUseFW` | `bool` | `false` | `gr/gf100.c` | Use external GR firmware instead of built-in ctxprog. |
| `War00C800_0` | `bool` | `true` | `pmu/gk104.c` | Kepler PMU PGOB workaround. |
| `NvGspRm` | `bool` | `true` | `gsp/tu102.c` | Enable/disable GSP-RM on Turing+. |
| `NvAcrWpr` / `NvAcrWprCompare` / `NvAcrWprPrevAddr` | `long`/`bool` | `-1`/`false`/`0` | `acr/base.c` | ACR WPR firmware/debug overrides. |
| `GP100MmuLayout` | `bool` | `true` | `mmu/gp100.c`, `gp10b.c` | Pascal MMU layout toggle. |
| `<subdev>=false` | `bool` | `true` | `core/engine.c` | Disable a specific subdev/engine at init (e.g. `sec2=false`). |
| `<fw>=<ver>` | `long` | `-2` | `core/firmware.h` | Force a specific firmware version for a subdev. |

---

## 5. Options Particularly Useful for `nouveau-utils`

These options directly affect or complement **`nouveau-dynclockd`**, **`nouveau-ctrl`**, and **`nouveau-tui`**:

**`config=NvDynClkGov=true|false`** *(Maxwell 1 default: `true`; Fermi default: `false`, [`0043`](../patches/0043-drm-nouveau-dynclk-governor.patch))*
- Runs the pstate decision in the kernel from the hardware `PPWR` busy counters, so the selected state survives resume and a crashed daemon cannot leave the GPU at the boot clock. On Maxwell 1 it supersedes `nouveau-dynclockd`; leave it unset (or `false`) on Fermi to keep the daemon and the debugfs `pstate` interface authoritative.

1. **`config=NvFermiMemReclock=true`** *(opt-in)*
   - Required for `nouveau-dynclockd` / `nouveau-ctrl` pstate transitions to also reclock DDR3 VRAM on supported Fermi boards instead of keeping boot memory clocks.
2. **`config=NvFermiSynthClocks=true`**
   - Exposes board-verified synthetic P-states (`0a` intermediate and `10` OC, when defined in `quirks.h`) in `/sys/kernel/debug/dri/*/pstate` so `nouveau-dynclockd` and `nouveau-tui` can select them.
3. **`config=NvFermiVblankSync=true`** *(default)*
   - Ensures `nouveau-dynclockd` memory transitions execute inside VBlank without display flicker/stutter.
4. **`config=NvClkMode=...` / `NvClkModeAC=...` / `NvClkModeDC=...`**
   - Sets the initial boot, AC, and battery P-state before `nouveau-dynclockd` starts, and acts as a kernel-level fallback if the daemon is stopped (especially useful on **Tesla** and **Kepler** where `ramgt215`/`ramgk104` support pstates natively).
5. **`config=NvBoost=0|1|2`**
   - Controls kernel boost level on architectures that support boost states (helpful when `nouveau-utils` extends to **Kepler**).
6. **`config=NvMemExec=false`**
   - Safe dry-run switch when testing new **Tesla / Fermi / Kepler** pstate paths from `nouveau-ctrl` without committing DRAM register writes.
7. **`config=NvFermiDiag=true`**
   - Useful for hardware bring-up and `nouveau-ctrl` / `dmesg` verification on newly enabled Fermi boards.
8. **`vblank_continuous=1`** *(already enabled in `nouveau.conf`)*
   - Keeps 120 Hz eDP VBlank timing active so `nouveau-dynclockd`'s display-mode floor guard (`>= 07`) and VBlank-synced reclocks stay reliable.
9. **`runpm=0` / `runpm=1`** *(Optimus laptops)*
   - On Optimus laptops (`GF108M`, `GF119M`, `GK104M`), `runpm=-1` (default) runtime-suspends the dGPU when idle. `nouveau-utils` should check `/sys/bus/pci/devices/.../power/runtime_status` before polling `pstate`/`hwmon` so it doesn't wake a sleeping dGPU; users debugging clocks continuously can set `runpm=0`.
10. **`config=NvBios=<filename>`**
    - Lets users test a dumped/patched VBIOS (from `/lib/firmware`) without flashing the GPU EEPROM, useful when validating VBIOS-driven reclocking across `vbios_database` variants.
11. **`drm.edid_firmware=<conn>:<file>`** *(kernel DRM parameter, honored by [`0017`](../patches/0017-drm-nouveau-disp-detect-edid-override-fallback.patch) in `v2.4.2+`)*
    - Enables displays with missing/broken EDID EEPROMs without `video=<conn>:e`, allowing `nouveau-dynclockd` to read accurate display modes/refresh rates.
