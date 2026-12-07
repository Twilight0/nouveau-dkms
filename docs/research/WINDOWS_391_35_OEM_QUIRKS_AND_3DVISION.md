# NVIDIA 391.35 WHQL Notebook OEM Quirks & 3D Vision USB Reference

This document records cross-vendor hardware quirks, display/power-management flags, and 3D Vision USB firmware/timing findings extracted from the final Fermi-supporting Windows WHQL notebook package (`391.35-notebook-win10-64bit-international-whql.exe`, 59 OEM `Display.Driver/*.inf` files + `NV3DVisionUSB.Driver/`).

These findings apply broadly across **Fermi (`GF100`–`GF119`), Kepler (`GK104`–`GK208`), and Maxwell 1 (`GM107`–`GM108`)** laptops from Dell, Lenovo, ASUS, Acer, HP, Toshiba, Sony, Clevo, MSI, and others.

---

## 1. Cross-OEM Notebook Hardware & RM Quirks (`Display.Driver/*.inf`, 59 INFs)

Frequency counts below are across all 59 OEM notebook `.inf` files in `391.35`:

| Registry Key | Value | Occurrences | Architectural Meaning & Relevance to `nouveau-dkms` |
| :--- | :---: | :---: | :--- |
| `RmFbsrPagedDMA` | `0x1` | 2,516 | Uses paged DMA for framebuffer save/restore (`FBSR`) across S3 suspend/resume on notebooks. |
| `VarBusLinkWidth` | `0` | 526 | **Disables PCIe lane-width narrowing (`x16 -> x1`)** across hundreds of mobile platforms. Confirms mobile PCIe PM should scale **link speed** (Gen1 `2.5 GT/s` <-> Gen2 `5.0 GT/s` / Gen3) while keeping full physical lane width. |
| `DitherAlgo6` / `DitherAlgo8` / `DitherToBpcAlgo` | `3` | 806 / 296 / 178 | Enables **dynamic 2x2 temporal dithering** (`algo = 3`) on 6-bpc and 8-bpc laptop panels. Directly validates enabling temporal/spatial dithering in `dispnv50` when stepping down high-refresh eDP panels (`8 bpc -> 6 bpc`, e.g., 120 Hz HBR1). |
| `ModesetBlankDelay` | `1` | 346 | Inserts a short blanking delay during modesets to prevent panel artifacts on notebook eDP/LVDS bridges. |
| `PanelPWMFrequency` | `210` / `220` | 148 / 226 | Standard OEM backlight PWM frequencies (`210–220 Hz`) on Fermi/Kepler panels; reference for `nouveau_backlight.c` flicker/banding triage. |
| `RmAvoidBusyReadingTimer` | `1` | 152 | Avoids tight `PTIMER` MMIO busy-polling loops on affected mobile chipsets (matches `nouveau-dkms`'s `usleep_range` approach-zone strategy). |
| `RmCrtAnx9805DdcPartner` | `1` | 148 | Analogix `ANX9805` DP-to-LVDS/VGA bridge DDC quirk on laptops. |
| `RmEnableAcpiRom` | `1` | 130 | Forces ACPI `_ROM` VBIOS shadowing on laptops where PCI expansion ROM or `PRAMIN` is incomplete. |
| `DP2VGAFakeEdid` | `0` | 100 | Disables fake EDID injection on DP-to-VGA dongles/bridges. |
| `RmCeElcgWar1895530` | `0x1` | 80 | **Copy Engine (CE) Engine-Level Clock Gating (ELCG) workaround** — important hazard to respect when enabling Fermi/Kepler BLCG/SLCG/ELCG tables. |
| `RMGpuSurpriseRemoval` | `1` | 60 | Marks eGPU / Thunderbolt / hot-unpluggable MXM configurations for surprise-removal handling. |
| `RMI2cRevalidateDdcPortWAR` | `1` | 42 | Revalidates DDC I2C ports on hotplug/resume for laptops with flaky EDID detection (aligns with `0017-drm-nouveau-disp-detect-edid-override-fallback.patch`). |
| `RMEdpPowerOnToMLTimeMs` | `0x1F4` (`500 ms`) | 28 | Extends eDP panel power-on to Main Link training delay to `500 ms` on slow-waking eDP panels. |
| `DDIBacklightControl` | `0x1` | — | Uses DisplayPort AUX / DDI backlight control rather than legacy PWM GPIO on supported eDP panels. |

### Dell XPS 17 L702X Example (`Display.Driver/nvdmi.inf`, `10DE:0DCD` / `1028:04B7`)
Maps to `Section007` / `Section008` (`nv_miscBase_addreg__07` / `__08`), which explicitly sets:
- `DitherAlgo6 = 3` (6-bit dynamic temporal dithering for `LGD_02C5` 1080p@120 Hz eDP)
- `VarBusLinkWidth = 0` (fixed `x16` PCIe width, speed-only scaling)
- `ModesetBlankDelay = 1`, `DDIBacklightControl = 1`, `RmFbsrPagedDMA = 1`, `HDMI_3DCtrl = 1`

---

## 2. NVIDIA 3D Vision USB Protocol, PIDs & Panel Calibrations (`NV3DVisionUSB.Driver/`)

Tracked in the standalone DKMS companion project [`nouveau-3dvision`](../../../nouveau-3dvision):

### Supported USB PIDs (`nvstusb.inf`, Vendor `0x0955`)
| PID | Description | Role |
| :---: | :--- | :--- |
| `0x0007` | NVIDIA Stereoscopic 3D USB controller | Operational IR emitter |
| `0x7001`, `0x7002`, `0x7003` | NVIDIA Stereoscopic 3D USB controller | Cold-boot / built-in laptop & 3D Vision 2 FX2 emitters |
| `0x7004` | NVIDIA 3D Vision Pro Hub | 3D Vision Pro RF Hub |
| `0x7008`, `0x700D&MI_00` | NVIDIA 3D Vision RF Controller | Operational RF controller |
| `0x7009` | NVIDIA Stereoscopic 3D USB controller | Operational IR emitter variant |
| `0x700A` | NVIDIA 3D Vision Pro Embedded Hub | Embedded Pro Hub |
| `0x700C`, `0x700E&MI_00` | NVIDIA 3D Vision Glasses | Wired / USB glasses interface |

### Embedded Cypress EZ-USB FX2 `0xC2` Firmware Images (`nvstusb64.sys` `.data`)
`nvstusb64.sys` embeds 7 complete Cypress EZ-USB FX2 `0xC2` EEPROM images directly in `.data`:
- Header: `0xC2 <VID_u16le=0x0955> <PID_u16le> <DID_u16le> <cfg_u8>`
- Body: repeated `[u16be len][u16be fx2_addr][payload...]` records, terminated by a record with bit 15 set in `len` (`0x8001` at `0xE600` = `CPUCS` reset release).
- Present PIDs in `391.35` `nvstusb64.sys`: `0x0007` (6,932 B), `0x7001` (7,221 B / 7,197 B), `0x7002` (7,471 B), `0x7003` (7,746 B), `0x7004` (13,430 B), `0x700A` (13,408 B).

### Per-Panel Shutter Timing Calibration (`nvstusb.inf`)
`nvstusb.inf` ships **171 unique calibrated 3D panel IDs** (`ACI_*`, `ACR_*`, `AUO_*`, `CMO_*`, `LGD_*`, `SEC_*`, `PHL_*`, `AOC_*`, etc.) under `Services\NvStUSB\Parameters\<PANEL_ID>`, each storing EDID-timing-keyed shutter open/close phase offsets for `100 Hz`, `110 Hz`, and `120 Hz` (for example `LGD_02C5` on Dell XPS 17 L702X).
