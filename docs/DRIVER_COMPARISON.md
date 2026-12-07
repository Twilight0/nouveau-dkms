# Driver Comparison: Nouveau Reclocking (`nouveau-dkms`) vs. NVIDIA Official Drivers & Stock Nouveau

This document provides an objective, architectural, and practical comparison between **`nouveau-dkms` (v3.1.0+)** paired with the companion userspace suite [**`nouveau-utils`**](https://github.com/Twilight0/nouveau-utils), the **official legacy NVIDIA drivers (390.157 / 470.xx)**, and **stock upstream kernel Nouveau**.

---

## 1. Executive Summary: Why Nouveau Benefits Users *Right Now*

For years, the consensus on pre-Turing NVIDIA GPUs (Tesla, Fermi, Kepler, Maxwell 1) was that users had to choose between two broken worlds:
1. **The Proprietary Driver (NVIDIA 390.157 / 470.xx)**: High performance, but abandoned upstream, incompatible with modern Linux kernels (`6.x+` / `7.x`), broken on modern Wayland compositors, stuck on legacy X11, and reliant on fragile third-party patches to compile.
2. **Stock In-Tree Nouveau**: Standard modern kernel integration and native Wayland desktop compatibility, but crippled by **boot-state clock locking** (running at ~200 MHz core / 324–405 MHz memory, or ~20–30% of hardware potential) with severe 3D performance bottlenecks, root-only debugfs telemetry, and no dynamic clock governor.

**`nouveau-dkms` + [`nouveau-utils`](https://github.com/Twilight0/nouveau-utils) changes this reality.** By combining a VBIOS-driven resident Falcon memory reclocking interpreter, VBlank-synchronized transitions, hardware `PPWR` utilization telemetry (`sysfs` + `drm_show_fdinfo`), and an automatic userspace frequency governor (`nouveau-dynclockd`), users get **the best of both worlds**: native modern kernel and Wayland support paired with full hardware performance.

---

## 2. Comprehensive Comparison Matrix

| Architectural Feature | Official NVIDIA `390.157` (Legacy) | Official NVIDIA `470.xx` (Kepler Legacy) | Stock Upstream Nouveau (`kernel.org`) | **`nouveau-dkms` (v3.1.0+) + [`nouveau-utils`](https://github.com/Twilight0/nouveau-utils)** |
| :--- | :---: | :---: | :---: | :---: |
| **Target Architectures** | Fermi (`GF100`–`GF119`) | Kepler (`GK104`–`GK208`) | All NVIDIA architectures | **Fermi `GF100`–`GF119` (DDR3 verified on `GF106`, `GF108`/`GF108M`; `GF119` WIP; GDDR5 / Kepler / Maxwell 1 next)** |
| **Linux Kernel Compatibility** | Legacy / Out-of-tree community patches | Legacy / Frozen | Native upstream | **DKMS across Linux 6.18 through 7.3 (incl. `system_dfl_wq` shim)** |
| **Core & Shader Clocks** | Full hardware P-States | Full Boost 1.0/2.0 | Manual debugfs only; uncoordinated | **Full Hardware P-States (`03`, `07`, `0f`, optional `10` OC) with `PTHERM` FSRM & voltage hysteresis** |
| **DDR3 Memory Reclocking** | Full board clocks | Full | Stuck at boot (`324` / `405 MHz`) | **Universal VBIOS-driven Falcon DMEM interpreter (`324/405 <-> 500..900 MHz`, opt-in via `NvFermiMemReclock=true`)** |
| **PCIe Link Scaling** | Gen1 `2.5 GT/s` <-> Gen2 `5.0 GT/s` | Gen1 <-> Gen3 | Stalled or manual | **Dynamic Gen1 (`2.5 GT/s`) <-> Gen2 (`5.0 GT/s`)** |
| **Memory Bandwidth** | Full physical DDR3/GDDR5 | Up to `200+ GB/s` (GDDR5) | Boot-clock limited (~35–50%) | **Full physical DDR3 bandwidth (`43.2 GB/s` on 192-bit `GF106`; `25.9 GB/s` on 128-bit `GF108`)** |
| **Screen Flash / Optimus Guard** | Synchronized | Synchronized | Screen flash, blanking, or timeouts | **In-Falcon `FEXEC_OP_WAIT_VBLANK` (`~142–511 us`) + dynamic `gf100_ram_has_active_head()` Optimus guard** |
| **Dynamic Frequency Governor** | PowerMizer | PowerMizer | None (static clock state) | **[`nouveau-utils`](https://github.com/Twilight0/nouveau-utils) `nouveau-dynclockd` (hysteresis, app profiles, battery `07` cap)** |
| **Wayland Support (KMS / GBM)** | Unsupported (EGLStreams only) | Partial (lacks explicit sync) | Native | **Native (Qtile, Plasma 6, GNOME 46+, Sway, Hyprland)** |
| **Wayland Explicit Sync (`syncobj`)** | None | None | Linux 6.8+ syncobj | **Full `linux-drm-syncobj-v1` support** |
| **Browser / Electron Stability** | Native | Native | Occasional freezes on context teardown | **ABI16 channel-idle teardown fix (eliminates Chromium/Electron hangs)** |
| **Display Server ABI** | Legacy X11 ABI | Deprecated | Modern KMS/DRM standard | **Standard Linux KMS & Xwayland** |
| **120 Hz eDP Display Protection** | Proprietary IMP check (`_nv002187kms`) | Proprietary | FIFO underflows / tearing risk | **`DISPLAY_120HZ_FLOOR=true` CRTC guard in [`nouveau-utils`](https://github.com/Twilight0/nouveau-utils)** |
| **Thermal & Fan Protection** | Built-in hardware curve | Built-in | Fan PWM bit-31 sawtooth bug on Fermi | **Fan PWM `0x7fffffff` mask fix, `PTHERM` hysteresis, plus `dell_smm` integration in [`nouveau-utils`](https://github.com/Twilight0/nouveau-utils)** |
| **Modern OpenCL / Compute** | CUDA 9.1 | CUDA 11.4 | Basic Clover | **OpenCL 3.0 via Mesa Rusticl** |
| **Unprivileged Telemetry** | `nvidia-smi` (root daemon) | `nvidia-smi` | Root-only `/sys/kernel/debug` | **`PPWR` hardware busyness `sysfs` + `drm_show_fdinfo` (`nvtop`, `btop`, `MangoHud`) + [`nouveau-utils`](https://github.com/Twilight0/nouveau-utils) `nouveau-ctrl` / `nouveau-tui`** |
| **S3 Resume & Optimus D3cold** | Unmaintained on modern kernels | Fragile on modern kernels | Clock freeze after resume | **Automatic resident Falcon re-init & handshake recovery across S3 and `D3cold`** |

---

## 3. Key Benefits for Users Today

### 1. Native Wayland & Desktop Stability Without Compromise
- **The Problem with NVIDIA 390/470**: NVIDIA 390 relies on legacy `EGLStreams` instead of the Linux standard Generic Buffer Management (`GBM`). Modern Wayland compositors (Plasma 6.1+, GNOME 46+, Sway, Qtile Wayland) have dropped EGLStreams support, trapping users on X11.
- **The `nouveau-dkms` Advantage**: Runs natively on standard Mesa GBM and modern DRM KMS with explicit sync (`linux-drm-syncobj-v1`). Combined with the `0008` ABI16 channel-idle teardown fix, Chromium/Electron applications and Wayland compositors stay smooth and hang-free.

### 2. Reliable DKMS Kernel Updates Across Linux 6.18–7.3
- **The Problem with NVIDIA 390/470**: Every upstream Linux kernel update alters internal DRM, workqueue, and memory management APIs (`drm_client_dev_suspend`, `system_unbound_wq -> system_dfl_wq`, etc.). Proprietary legacy drivers require manual third-party patches that frequently break during system upgrades.
- **The `nouveau-dkms` Advantage**: Built as an active out-of-tree DKMS module with `LINUX_VERSION_CODE` compatibility shims (`0004`) validated by CI across Arch, CachyOS, Debian, Fedora, openSUSE Tumbleweed, and Ubuntu.

### 3. Hardware Clocks Without Boot-State Bottlenecks
- Stock in-tree Nouveau leaves Fermi GPUs locked at boot clocks (`202 MHz` core / `324–405 MHz` DDR3), delivering sluggish 3D performance and choppy browser compositing.
- `nouveau-dkms` unlocks full hardware P-States (`03` / `07` / `0f` / optional `10` OC) and universal VBIOS-driven DDR3 memory reclocking (opt-in via `config=NvFermiMemReclock=true` in `/etc/modprobe.d/nouveau.conf`):
  - **`GF106` (GT 555M, 192-bit DDR3, `324 <-> 900 MHz`)**: Reaches **2,700–3,500+ FPS** in unthrottled `glxgears` (vs. ~320 FPS on stock Nouveau) with sub-millisecond dynamic downclocking.
  - **`GF108` Desktop (GT 630/730, 128-bit DDR3, `405 <-> 810 MHz`)**: Community-verified `glmark2 --fullscreen` score nearly doubles from **470** (`07` / `405 MHz`) to **936** (`0f` / `810 MHz`) with zero faults across repeated transitions (`383–472 us`).
  - **`GF108M` Optimus Laptops (GT 540M / GT 630M, `324/405 <-> 800/900 MHz`)**: Community-verified Minecraft frame rates jump from **~15 FPS to 80–100 FPS**, with clean Optimus `D3cold` and dynamic display-head detection.

### 4. Automatic Dynamic Reclocking & Native Linux Telemetry (`nouveau-utils`)
- The kernel driver stays strictly focused on MMIO, Falcon microcode, and DRM hooks, while [**`nouveau-utils`**](https://github.com/Twilight0/nouveau-utils) provides the companion userspace daemon and tools:
  - **`nouveau-dynclockd`**: Polls hardware `PPWR` engine busyness (`0x10a504..0x10a54c`) exposed via unprivileged `sysfs` (`gpu_busy_percent`, `gpu_busy_detail`, `mem_info_vram_*`) to scale P-States automatically with configurable hysteresis, per-application profiles, 120 Hz eDP display floors, and battery `07` power caps.
  - **`nouveau-ctrl` & `nouveau-tui`**: Unprivileged CLI and TUI monitors with real-time ASCII sparklines, estimated power draw ($P_{est}$), and live P-State/thermal inspection.
  - **Standard Ecosystem Tools**: Because `nouveau-dkms` implements `drm_show_fdinfo` (`0007`) and standard `sysfs` attributes (`0006`), third-party monitors like **`nvtop`**, **`btop`**, and **`MangoHud`** work out of the box without root privileges.

### 5. OpenCL 3.0 and Modern Compute
- NVIDIA 390 is locked to CUDA 9.1, which cannot run modern compute stacks.
- `nouveau-dkms` pairs with **Mesa Rusticl** to provide conformant **OpenCL 3.0**, enabling modern GPU compute and local Small Language Model (SLM) inference via `CLBlast` and unified GART memory.

---

## 4. The Path Forward: Expanding to More Chips

With the universal VBIOS-driven Falcon DMEM bytecode interpreter (`0018`) proven across multiple `GF106` and `GF108`/`GF108M` DDR3 systems, the roadmap expands coverage across pre-`Nova` GPUs:

```
               ┌─────────────────────────────────────────────────────────────┐
               │                nouveau-dkms + nouveau-utils Roadmap         │
               └─────────────────────────────────────────────────────────────┘
                                              │
         ┌────────────────────────────────────┼───────────────────────────────────┐
         ▼                                    ▼                                   ▼
 ┌───────────────────┐                ┌───────────────────┐               ┌───────────────────┐
 │  Fermi (GF1xx)    │                │ Tesla & Kepler    │               │ Maxwell 1 (GM1xx) │
 ├───────────────────┤                ├───────────────────┤               ├───────────────────┤
 │ • GF106 DDR3 Done │                │ • G84 / GT21x     │               │ • GM107 / GM108   │
 │ • GF108 DDR3 Done │                │ • GK104 / GK107   │               │ • GTX 750 / 750Ti │
 │ • GF119 DDR3 WIP  │                │ • GK208 / Mobile  │               │ • Unsigned PMU    │
 │ • GDDR5 (v3.2.0)  │                │ • dynclockd + PM  │               │ • High-Value      │
 └───────────────────┘                └───────────────────┘               └───────────────────┘
```

1. **Fermi Family Completion (`GF100`–`GF119`)**:
   - **Phase 1–2 (DDR3 — `v3.1.0`)**: Generic VBIOS-driven DDR3 reclocking verified on `GF106`, `GF108`, and `GF108M` across 5 hardware systems; `GF119` (`NVD9`) DDR3 high-band validation is in active community testing.
   - **Phase 3 (GDDR5 — `v3.2.0`)**: Extend the resident Falcon interpreter with GDDR5 timing/training sequences for desktop `GF100`/`GF110`/`GF104`/`GF114`/`GF116` cards (GTX 460/470/480, GTX 550 Ti/560/570/580).
2. **Tesla (`G80`–`GT21x`) & Kepler (`GK104`–`GK208`)**:
   - Expand [`nouveau-utils`](https://github.com/Twilight0/nouveau-utils) automatic dynamic governor integration, display/VBlank safety, and per-SKU quirk testing without relying on the unmaintained proprietary 340/470 drivers.
3. **Maxwell 1 (`GM107` / `GM108` — GTX 750 / 750 Ti / 850M–960M)**:
   - Unlike Maxwell 2 and Pascal, First-Gen Maxwell has **no signed PMU firmware lockdown**. The microcontroller runs unsigned Falcon code just like Fermi, making GM107/GM108 a high-value target for porting the resident Falcon reclocking executor.

---

## 5. Performance Metrics & Architecture: Understanding `glxgears` vs. Real-World 3D Workloads

A common observation when comparing drivers is that the official proprietary NVIDIA driver can reach **~12,000 FPS** in `glxgears`, whereas `nouveau-dkms` with full DDR3 memory reclocking reaches **~2,800–3,500+ FPS**. Understanding this discrepancy requires analyzing what `glxgears` actually measures and where the architectural differences lie.

### Note on `glxgears` vs. Real-World GPU Benchmarks

`glxgears` is widely misunderstood as a 3D graphics benchmark. In reality:
* **Negligible GPU Workload**: `glxgears` renders approximately 300 trivial flat-shaded triangles per frame. The GPU rasterizer completes this workload in less than **5 microseconds**.
* **What It Actually Measures**: It is purely an **API command-dispatch latency and CPU-to-GPU pushbuffer roundtrip benchmark**:
  $$\text{At } 12,000\text{ FPS} \implies \text{Frame Time} = \frac{1}{12,000}\text{ s} \approx 83\text{ us per frame}$$
  $$\text{At } 2,800\text{ FPS} \implies \text{Frame Time} = \frac{1}{2,800}\text{ s} \approx 357\text{ us per frame}$$

The ~4x difference in `glxgears` has almost nothing to do with GPU silicon speed, shader clocks, or memory bandwidth; it is entirely governed by how the driver communicates between the CPU and GPU.

```
[ NVIDIA Proprietary Driver: 12,000 FPS (~83 us/frame) ]
  glDrawElements() ──> Handwritten ASM Dispatcher ──> Direct MMIO Hardware Doorbell
  (Zero kernel context switches! Writes directly to GPU ring buffer in userspace memory)

[ Nouveau + Mesa Gallium: 2,800+ FPS (~357 us/frame) ]
  glDrawElements() ──> st/mesa State Tracker ──> pipe_context ──> nvc0 Pushbuf
                         └──> ioctl(DRM_IOCTL_NOUVEAU_GEM_PUSHBUF) ──> Kernel GEM Validation
  (Full Linux CPU context switch, spinlock acquisition & buffer validation on every flush)
```

### Architectural Differences: Proprietary Runtime vs. Mesa Gallium

#### 1. The Syscall Wall (`ioctl` vs. Direct Userspace Doorbell)
* **Proprietary NVIDIA (`libnvidia-glcore.so`)**:
  NVIDIA maps the GPU FIFO pushbuffer and hardware doorbell registers directly into userspace virtual memory (`mmap` via BAR1). When the proprietary driver submits commands, it writes directly to user-mapped GPU memory and rings the hardware doorbell with a single CPU instruction. **Zero kernel syscalls or context switches are made per batch.**
* **Nouveau + Mesa Gallium**:
  Every pushbuffer flush requires a standard Linux kernel syscall: `ioctl(fd, DRM_IOCTL_NOUVEAU_GEM_PUSHBUF, ...)`. Entering the kernel, validating GEM buffer objects, checking memory relocations, acquiring spinlocks, and context-switching back to userspace incurs dozens of microseconds of pure CPU overhead. Doing this thousands of times per second caps micro-benchmarks at ~3,000 FPS.

#### 2. Mesa Gallium Abstraction Overhead
* Mesa's **Gallium3D** architecture is intentionally designed for universal portability across AMD, Intel, ARM, and NVIDIA hardware.
* Every draw call traverses multiple abstraction layers:
  `OpenGL API` -> `st/mesa` (Mesa State Tracker) -> `CSO` (Constant State Objects cache) -> `pipe_context` -> `nvc0` Gallium driver.
* In real-world games running at 60–120 FPS, this ~50 us abstraction overhead represents less than **0.3% of a 16 ms frame budget** (completely imperceptible). But in a 10,000+ FPS micro-benchmark, it becomes the primary bottleneck.

#### 3. Compositor Synchronization (Wayland vs. Raw X11)
* Under Wayland / Xwayland, every frame swap (`glXSwapBuffers()`) negotiates DMA-BUF buffer passing, damage tracking, and fence synchronization with the Wayland compositor.
* The proprietary driver on legacy X11 performs unthrottled front/back buffer blits directly to the screen with internal software queues.

---

### Real-World 3D Gaming & Applications: The Gap Closes

In real-world GPU-bound 3D games (Minecraft, Portal, Half-Life 2, Left 4 Dead 2), synthetic GPU benchmarks (`glmark2`), and 3D modeling (**Blender 3.6 LTS**):
* The bottleneck shifts away from CPU syscall dispatch to **GPU shader execution cores and DDR3 memory bandwidth**.
* With **VBIOS-driven DDR3 reclocking** (`v3.1.0+`) and full core P-State scaling (`0f` / `10`) managed by [`nouveau-utils`](https://github.com/Twilight0/nouveau-utils), Nouveau delivers **75% to 90%+ of the proprietary driver's frame rates** in actual gameplay (for example, `glmark2` doubling from 470 to 936 on `GF108`, and Minecraft jumping from ~15 FPS to 80–100 FPS on `GF108M`).
* The legacy perception of Nouveau being "sluggish" was largely caused by the stock kernel leaving memory locked at 324–405 MHz and core at ~202 MHz. With clocks unlocked, the user experience is smooth, responsive, and fully hardware-accelerated.

### The Long-Term Solution: Vulkan & Modern UAPI
This exact pushbuffer submission bottleneck is why the industry developed **Vulkan** and modern kernel memory models:
* Vulkan removes driver state-tracking by allowing applications to pre-record command lists without CPU overhead.
* Modern Linux kernel UAPIs (`DRM_NOUVEAU_VM_BIND` and timeline sync objects) eliminate the `GEM_PUSHBUF` syscall wall by moving buffer binding and queue synchronization into userspace—paving the way for maximum submission throughput on open-source drivers.
