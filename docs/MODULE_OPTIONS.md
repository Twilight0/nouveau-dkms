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

### `config=` Options (`nvkm_boolopt` / `nvkm_longopt`)

| Option | Type | Code Default | `nouveau.conf` Default | Patch | Description |
|---|---|---|---|---|---|
| `NvDynClkGov` | `bool` | `true` | `true` | [`0006`](../patches/0006-drm-nouveau-pmu-busy-telemetry-and-governor.patch) | In-kernel dynamic pstate governor. Scales `GR`/`CE` load (PPWR counters) between the lowest and highest VBIOS state with idle/thermal hysteresis and a resume self-heal. Applies to Fermi (`NV_C0`) and Maxwell 1 (`GM10x`, chipset `0x110..0x11f`); Maxwell 2+ signed-Falcon parts and Kepler are excluded. Set `false` for manual `pstate` control. |
| `NvDynClkGovUpBusy` | `long` | `20` | `20` | [`0006`](../patches/0006-drm-nouveau-pmu-busy-telemetry-and-governor.patch) | Percent `GR` or `CE` busy required to request the highest state. |
| `NvDynClkGovIdleMs` | `long` | `6000` | `6000` | [`0006`](../patches/0006-drm-nouveau-pmu-busy-telemetry-and-governor.patch) | Milliseconds of continuous idle before stepping down. |
| `NvDynClkGovPollMs` | `long` | `250` | `250` | [`0006`](../patches/0006-drm-nouveau-pmu-busy-telemetry-and-governor.patch) | Governor poll interval. A runtime-resume wake also boosts to the top state for 2 s immediately, so the first frames after an idle period are not clock-starved. |
| `NvDynClkGovTempC` | `long` | `92` | `92` | [`0006`](../patches/0006-drm-nouveau-pmu-busy-telemetry-and-governor.patch) | Temperature (deg C) at which clocks are capped to the lowest state; the cap lifts 5 deg C lower. |
| `NvFermiMemReclock` | `bool` | `false` | `false` (opt-in) | [`0010`](../patches/0010-drm-nouveau-fermi-core-shader-pstates.patch), [`0018`](../patches/0018-drm-nouveau-fermi-generic-vbios-ddr3-fexec.patch) | Enable generic VBIOS-driven Fermi DDR3 memory reclocking (`GF100..GF119`, excluding `GF117` `.pmu = NULL`) via the universal resident PDAEMON Falcon DMEM bytecode interpreter (`fexec_interp.inc`). |
| `NvFermiMemStep1Only` | `bool` | `false` | `false` | [`0018`](../patches/0018-drm-nouveau-fermi-generic-vbios-ddr3-fexec.patch) | Diagnostic switch: stop after Step 1 cold-bypass -> low MPLL warm-up before attempting a high DLL-ON transition. |
| `NvFermiSynthClocks` | `bool` | `false` | `false` | [`0005`](../patches/0005-drm-nouveau-hardware-quirk-subsystem.patch), [`0010`](../patches/0010-drm-nouveau-fermi-core-shader-pstates.patch) | Expose board-verified synthetic P-states defined in `quirks.h`/`pci.c` (e.g. `0a` intermediate `405/810/650 MHz @ 0.920 V` and `10` OC `700/1400/900 MHz @ 1.030 V` on Dell XPS L702X). Unmatched GPUs expose strictly VBIOS P-states. |
| `NvFermiVblankSync` | `bool` | `true` | `true` | [`0012`](../patches/0012-drm-nouveau-fermi-resident-falcon-ddr3-vblank.patch) | Synchronize Fermi DDR3 memory reclocking to the VBlank window (`gf100_ram_wait_vblank`). |
| `NvFermiDiag` | `bool` | `false` | `false` | [`0011`](../patches/0011-drm-nouveau-fermi-pdaemon-fuc3-bootstrap.patch) | Enable verbose PDAEMON / FUC3 bootstrap and mailbox diagnostics in `dmesg`. |
| `NvPmEnableGating` | `bool` | `false` | `false` (opt-in) | [`0031`](../patches/0031-drm-nouveau-maxwell1-blcg-slcg.patch) (upstream option) | Enable hardware clock gating. `0031` wires the RM-derived GM107/GM108 BLCG pack and the GR/CE0/CE1 `ENG_CLK` AUTO switch; without this option the tables are skipped. Test with `config=NvPmEnableGating=true`. |
| `NvZcullInfo` | `bool` | Maxwell 1 (`0x110..0x11f`): `true`; others: `false` | Maxwell 1: `true` | [`0035`](../patches/0035-drm-nouveau-zcull-info.patch) | Publish `DRM_IOCTL_NOUVEAU_GET_ZCULL_INFO` from the non-GSP GR path for GF100..GM2xx. GSP firmware fills the same fields automatically. Set `true` on Fermi/Kepler/Maxwell 2 for testing. |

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
| `NvBoost` | `long` | `0` | `clk/base.c` | Clock boost mode (`0` = VBIOS base clock, `1` = VBIOS boost clock, `2` = full). When `NvDynClkGov` is active and the option is not set, the governor selects `1` so the top VBIOS cstep is reachable. |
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

These options directly affect or complement **`nouveau-ctrl`**, **`nouveau-tui`** and the in-kernel clock governor. `nouveau-dynclockd` is retired: dynamic scaling is now done by the kernel (`NvDynClkGov`), so `nouveau-utils` is telemetry/control only.

1. **`config=NvDynClkGov=true`** *(default)*
   - In-kernel dynamic pstate governor for Fermi (`NV_C0`) and Maxwell 1 (`GM10x`, chipset `0x110..0x11f`). It reads the same PPWR busy counters and applies the same `07`/`0f` policy the userspace daemon used. Set `false` to hand control back to manual `pstate` writes.
2. **`config=NvDynClkGovUpBusy=` / `NvDynClkGovIdleMs=` / `NvDynClkGovPollMs=` / `NvDynClkGovTempC=`**
   - Runtime tuning of the governor's up-threshold, idle hold-down and thermal cap without rebuilding the module.
3. **`config=NvFermiMemReclock=true`** *(opt-in)*
   - Required for pstate transitions to also reclock DDR3 VRAM on supported Fermi boards instead of keeping boot memory clocks.
4. **`config=NvFermiSynthClocks=true`**
   - Exposes board-verified synthetic P-states (`0a` intermediate and `10` OC, when defined in `quirks.h`) in `/sys/kernel/debug/dri/*/pstate` so tools can select them. The governor itself never targets `10`.
5. **`config=NvFermiVblankSync=true`** *(default)*
   - Ensures memory transitions execute inside VBlank without display flicker/stutter.
6. **`config=NvClkMode=...` / `NvClkModeAC=...` / `NvClkModeDC=...`**
   - Sets the initial boot, AC, and battery P-state before the governor takes over, and acts as a kernel-level fallback when `NvDynClkGov=false`.
7. **`config=NvBoost=0|1|2`**
   - Controls kernel boost level on architectures that support boost states. The in-kernel governor selects `1` (VBIOS boost clock) by default when the option is unset, so the validated boost cstep is not blocked by the upstream `NvBoost=NONE` base-clock cap. Set `NvBoost=0` to restore the base-clock behavior.
8. **`config=NvMemExec=false`**
   - Safe dry-run switch when testing new **Tesla / Fermi / Kepler** pstate paths without committing DRAM register writes.
9. **`config=NvFermiDiag=true`**
   - Useful for hardware bring-up and `dmesg` verification on newly enabled Fermi boards.
10. **`vblank_continuous=1`** *(already enabled in `nouveau.conf`)*
   - Keeps 120 Hz eDP VBlank timing active so the governor's display-mode floor guard and VBlank-synced reclocks stay reliable.
11. **`runpm=0` / `runpm=1`** *(Optimus laptops)*
   - On Optimus laptops (`GF108M`, `GF119M`, `GK104M`), `runpm=-1` (default) runtime-suspends the dGPU when idle. `nouveau-utils` should check `/sys/bus/pci/devices/.../power/runtime_status` before polling `pstate`/`hwmon` so it doesn't wake a sleeping dGPU; users debugging clocks continuously can set `runpm=0`.
12. **`config=NvBios=<filename>`**
   - Lets users test a dumped/patched VBIOS (from `/lib/firmware`) without flashing the GPU EEPROM, useful when validating VBIOS-driven reclocking across `vbios_database` variants.
13. **`drm.edid_firmware=<conn>:<file>`** *(kernel DRM parameter, honored by [`0017`](../patches/0017-drm-nouveau-disp-detect-edid-override-fallback.patch) in `v2.4.2+`)*
   - Enables displays with missing/broken EDID EEPROMs without `video=<conn>:e`, allowing userspace and telemetry to read accurate display modes/refresh rates.
14. **Unprivileged clock telemetry (`0039`)**
   - `gpu_clock` reports the cstate the governor applied as `gpc:<kHz> mem:<kHz>`; `gpu_clock_measured` reports the GPC PLL readback; `gpu_pstate` reports the current VBIOS state (`%02x`). On GM108 the base cstep is `1063 MHz`; with the boost cstep enabled the target is `1176 MHz` and the integer PLL readback is `1164 MHz`. The GPCPLL SDM fraction is decoded when `EN_SDM` is set. Use `gpu_pstate`/`gpu_clock` to confirm the governor state; no root or debugfs access is needed.
