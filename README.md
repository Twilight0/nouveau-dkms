# nouveau-dkms (`v3.1.1`)

Out-of-tree **Nouveau DKMS kernel module** providing core, shader, voltage, PCIe link, and generic VBIOS-driven Fermi DDR3 memory reclocking (`GF100`–`GF119`), S3 suspend/resume recovery, live TTM/sysfs telemetry, vertical blanking synchronization, and multi-kernel support across Linux 6.18 through 7.3.

> [!WARNING]
> **EXPERIMENTAL HARDWARE DRIVER**
> Generic VBIOS-driven DDR3 reclocking is validated against NVIDIA hardware traces, 1,221 Fermi VBIOS images, and hardware testing anchored on a **Dell XPS 17 L702X (NVIDIA GeForce GT 555M / Fermi `GF106M`, `10de:0dcd`, 3072 MB DDR3, 1920×1080 @ 120 Hz 3D Vision eDP display)**. Behavior on untested boards or memory types (`GDDR5` memory reclocking is still WIP) may vary. Use at your own risk.

---

## Key Features

- **Multi-Kernel Support (Linux 6.18 through 7.3) & Modular Patch Queue**:
  - Centralized multi-kernel compatibility layer (`nouveau_compat.h`) providing version-gated shims for Linux DRM, TTM, MM, and DMA-fence API shifts across Linux 6.18 LTS through 7.3.
  - Numbered patch queue (`patches/series` and `patches/0001`..`0019`) isolating universal driver improvements from architecture-specific reclocking logic.
  - Automated GitHub Actions multi-kernel CI matrix with verified builds for Arch Linux (`.pkg.tar.zst`), Debian/Ubuntu (`.deb`), and Fedora/RHEL (`.rpm`).
  - Early module loading integration via `/usr/lib/modules-load.d/nouveau.conf` to guarantee initialization prior to display manager handoff.

- **Vertical Blanking Synchronization**:
  - Aligns memory frequency transitions in `ramgf100.c` with the vertical blanking approach window and blanking leading edge.
  - Ensures memory reclock cycles complete during blanking intervals on high-refresh displays before scanout begins.

- **Fermi 256-Byte Render Target Alignment**:
  - Enforces 256-byte (`0x100`) base alignment in `nouveau_bo.c` and `nouveau_gem.c` for Fermi+ color targets, eliminating PGRAPH `DATA_ERROR 00000004 [INVALID_VALUE]` on method `0x0804` (`NV9097_SET_COLOR_TARGET_B`) with Wayland/Mesa suballocated buffers.

- **Bidirectional DDR3 Memory Reclocking (VBIOS-Driven, `GF100`–`GF119`)**:
  - Universal resident Falcon DMEM bytecode interpreter (`fexec_interp.inc`) running on the Fermi `PDAEMON` microcontroller (`0x10a000`) via MMIO mailboxes (`SCRATCH2` / `SCRATCH3`), with host-side VBIOS script construction (`ramgf100.c`) across `GF100`–`GF119` (`GF117` has `.pmu = NULL` and skips memory reclocking cleanly while keeping core/shader/voltage scaling).
  - Replaces the legacy PMU `MEMX` queue interface (`gt215_pmu_send`), preventing `PRIVRING` bus faults (`0x10a580`).
  - Hardware DDR3 PHY commit strobe latching (`0x001548 = 0x80000101` on `GF100..GF116`) and VBIOS-driven timings/delays (`nvbios_rammapEm()`, `nvbios_timingEe()`, `nvkm_sddr3_calc()`, `gt215_pll_calc()`), reaching 43.2 GB/s memory bandwidth on 192-bit interfaces (2.78x over the 324 MHz boot clock).

- **Core, Shader, Voltage and Overclock Scaling**:
  - P-state scaling across `03` (idle), `07` (desktop), `0f` (full 3D boost), and synthetic `10` overclock (700 MHz core / 1400 MHz shader / 900 MHz DDR3 @ 1.030 V = 403.2 GFLOPS FP32).
  - Corrects VBIOS `VMAP` undervolting tables on `GF106M` (870 mV adjusted to factory 1.030 V on performance states, stepping down to 0.820 V at idle).

- **S3 Suspend / Resume Recovery**:
  - Verifies the resident Falcon microcode signature (`SCRATCH0 == 0xE1EC0001`) before executing mailbox commands. Re-bootstraps the microcode image if IMEM was cleared during system sleep.

- **Dynamic PCIe Link Scaling**:
  - Scales the x16 PCIe link between Gen1 (2.5 GT/s in P-states `03`/`07`) for reduced idle power and Gen2 (5.0 GT/s in `0f`/`10`) for maximum transfer rates.

- **Two-Stage Dynamic Governor (`nouveau-dynclockd`)**:
  - Desktop state: scales core and shader clocks between `03` (50 MHz) and `07` (202 MHz) while maintaining memory at 324 MHz for flicker-free desktop operation.
  - Performance state: scales to `0f` (590/1180/900 MHz @ 1.030 V) when 3D or compute workloads are active.
  - Thermal and battery management: limits maximum clock state to `07` on battery power and applies thermal throttling at 80 deg C (configurable via `/etc/nouveau-dynclockd.conf`).

- **Live TTM VRAM & Engine Telemetry (`nouveau-ctrl` & `nouveau-tui`)**:
  - Kernel-level TTM VRAM accounting and `PPWR` engine utilization counters (`sysfs` `gpu_busy_percent`, `gpu_busy_detail`, `mem_info_vram_total`, `mem_info_vram_used`, `drm_show_fdinfo`, plus `VRAM:` in debugfs `pstate`), paired with fan RPM, link status, and temperature monitoring.

---

## Supported Hardware & P-State Table (GeForce GT 555M / `GF106M`)

| P-State | Core (`gpc2clk`) | Shader (`sys2clk`) | Memory (`mclk`) | Bandwidth (192-bit) | Voltage | PCIe Link | Compute (`FP32`) | Status |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`03` (P12 Idle)** | 50 MHz | 101 MHz | 135 MHz | 6.5 GB/s | 0.820 V | Gen1 (2.5 GT/s) | 29.1 GFLOPS | Active |
| **`07` (P8 2D/Med)** | 202 MHz | 405 MHz | 324 MHz | 15.5 GB/s | 0.820 V | Gen1 (2.5 GT/s) | 116.6 GFLOPS | Active |
| **`0a` (P3 Balanced)** | 405 MHz | 810 MHz | 650 MHz | 31.2 GB/s | 0.920 V | Gen1 / Gen2 | 233.3 GFLOPS | Derived (`0x10012702`) |
| **`0f` (P0 Boost)** | 590 MHz | 1180 MHz | 900 MHz | 43.2 GB/s | 1.030 V | Gen2 (5.0 GT/s) | 339.8 GFLOPS | Active |
| **`10` (Overclock)** | **700 MHz** | **1400 MHz** | **900 MHz** | **43.2 GB/s** | **1.030 V** | **Gen2 (5.0 GT/s)** | **403.2 GFLOPS** | Verified (`NvFermiSynthClocks=true`) |

---

## Installation

### Arch Linux / Manjaro / CachyOS
```bash
# Install via AUR
yay -S nouveau-dkms

# Or build from source
git clone https://github.com/Twilight0/nouveau-dkms.git
cd nouveau-dkms
makepkg -si
```

### Debian / Ubuntu
```bash
# Install prebuilt deb package from GitHub Releases or build artifact
sudo dpkg -i nouveau-dkms_*.deb || sudo apt-get install -f
```

### Fedora / RHEL
```bash
# Install prebuilt RPM package from GitHub Releases or build artifact
sudo dnf install ./nouveau-dkms-*.noarch.rpm
```

### Generic DKMS Installation
```bash
git clone https://github.com/Twilight0/nouveau-dkms.git
cd nouveau-dkms
sudo make install
sudo dkms add -m nouveau-dkms -v 3.1.0
sudo dkms autoinstall
```

---

## Userspace Utilities (`nouveau-utils`)

The userspace governor daemon (`nouveau-dynclockd`), control CLI (`nouveau-ctrl`), and interactive dashboard (`nouveau-tui`) are maintained in the companion repository:
[github.com/Twilight0/nouveau-utils](https://github.com/Twilight0/nouveau-utils)

```bash
# Enable the clock management daemon
sudo systemctl enable --now nouveau-dynclockd.service

# Query clock telemetry via CLI
nouveau-ctrl status
nouveau-ctrl set auto

# Launch the terminal interface
nouveau-tui
```

---

## Configuration

### Recommended Kernel Parameters (`/etc/default/grub`)
```text
nouveau.modeset=1 acpi_backlight=native video.allow_duplicates=1
```

### Module Options (`/etc/modprobe.d/nouveau.conf`)
`NvFermiVblankSync` and `NvFermiMemReclock` are `config=` sub-options (do **not** pass `NvFermiVblankSync=1` as a standalone module parameter, or the kernel will log `unknown parameter 'NvFermiVblankSync' ignored`). See [`docs/MODULE_OPTIONS.md`](docs/MODULE_OPTIONS.md) for the complete reference.

```text
# Default configuration (Core/shader/voltage reclocking enabled; DDR3 memory reclocking opt-in)
options nouveau modeset=1 vblank_continuous=1

# Opt-in: Enable Fermi DDR3 memory reclocking (NvFermiVblankSync defaults to true)
# options nouveau modeset=1 vblank_continuous=1 config=NvFermiMemReclock=true

# Optional: Also enable board-verified synthetic P-States (0a intermediate + 10 OC on matched boards)
# options nouveau modeset=1 vblank_continuous=1 config=NvFermiMemReclock=true,NvFermiSynthClocks=true
```

| Parameter / Option | Default | Description |
| :--- | :---: | :--- |
| `vblank_continuous` | `0` (`1` in default conf) | Keeps hardware VBlank interrupts active for display pacing. |
| `config=NvFermiMemReclock=true` | `false` (opt-in) | Enables generic VBIOS-driven Fermi DDR3 memory reclocking (`GF100`–`GF119`, excluding `GF117`) via resident Falcon interpreter. |
| `config=NvFermiVblankSync=true` | `true` | Aligns memory transitions with CRTC vertical blanking onset (`0x616340`). |
| `config=NvFermiSynthClocks=true` | `false` | Enables board-verified synthetic P-states (`0a` `405/810/650 MHz @ 0.920 V` and `10` `700/1400/900 MHz @ 1.030 V` on matched boards). |
| `config=NvFermiMemStep1Only=true` | `false` | Diagnostic toggle: stops after Step 1 cold-bypass to low MPLL warm-up. |
| `config=NvFermiDiag=true` | `false` | Enables verbose PDAEMON / FUC bootstrap and mailbox diagnostics in `dmesg`. |
| `config=NvClkMode` / `NvClkModeAC` / `NvClkModeDC` | *(upstream)* | Boot-time P-state override for AC/DC power sources. |

---

## Documentation & References

| Document | Description |
| :--- | :--- |
| **[`DRIVER_COMPARISON.md`](docs/DRIVER_COMPARISON.md)** | Technical comparison: `nouveau-dkms` vs. legacy proprietary NVIDIA drivers (`390.157` / `470.xx`) vs. upstream kernel Nouveau. |
| **[`RECLOCKING_NOTES.md`](docs/RECLOCKING_NOTES.md)** | Hardware and reverse-engineering reference: `GF106` register sequences, Falcon microcode architecture, S3 recovery, and decompiled NVIDIA driver routines. |
| **[`TODO.md`](docs/TODO.md)** | Completed milestones, active engineering items, and driver subsystem roadmap. |
| **[`research/vram-pooling-and-compression.md`](docs/research/vram-pooling-and-compression.md)** | Architectural research paper on OpenCL compute, unified memory pooling, and compressed VRAM swap (`nvzram`). |
| **[`research/vulkan-on-fermi.md`](docs/research/vulkan-on-fermi.md)** | Architectural research paper on bound-descriptor Vulkan 1.0/1.1 on Fermi architectures (`nvk-fermi`). |
| **[`research/video-encoding-architecture.md`](docs/research/video-encoding-architecture.md)** | Video encoding and decoding reference: hybrid compute-shader VA-API encoding, VP4 firmware, and MSENC analysis. |
| **[`research/stereoscopic-3d-vision.md`](docs/research/stereoscopic-3d-vision.md)** | Hardware stereoscopic 3D configuration and active-shutter display notes. |
| **[`MODULE_OPTIONS.md`](docs/MODULE_OPTIONS.md)** | Complete reference of kernel module parameters (`module_param`) and `config=` core options. |
| **[`MEMORY_RECLOCK_TRIAGE.md`](docs/MEMORY_RECLOCK_TRIAGE.md)** | Exhaustive hex register map & per-chipset Fermi memory reclock triage guide. |
| **[`CHANGELOG.md`](docs/CHANGELOG.md)** | Release notes and version history. |
| **[`CONTRIBUTING.md`](docs/CONTRIBUTING.md)** | Instructions for submitting diagnostic dumps from additional hardware configurations. |

---

## Hardware Diagnostics

To generate a hardware diagnostic report for other Fermi, Kepler, or Maxwell GPUs:
```bash
sudo python3 tools/nouveau-fermi-diag.py
```
Reports can be submitted via the issue tracker for inclusion in hardware verification tables.

---

## Support

This project is free and open-source software, maintained by Twilight0.
It is provided free of charge; no physical goods, paid support, priority
service, or other benefits are sold.

If the project helps keep your older NVIDIA GPU useful on a modern Linux
system, you can voluntarily sponsor its maintenance through
[GitHub Sponsors](https://github.com/sponsors/Twilight0) or
[Open Collective](https://opencollective.com/nouveau-dkms).
Sponsorship supports maintainer time, hardware testing, documentation, and
releases. It does not purchase software, support, or priority treatment.

Questions and problem reports are welcome through GitHub Issues and
Discussions. Monthly sponsorships can be cancelled at any time.

---

## License

`GPL-2.0-only`
