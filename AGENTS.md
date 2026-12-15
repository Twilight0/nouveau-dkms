# nouveau-dkms Agent Navigation Guide

Quick technical index for navigating, modifying, building, and verifying the `nouveau-dkms` repository (`v3.1.0`).

---

## 1. Source-of-Truth Model (Read First)

Do **not** edit files in `src/` or `build/` directly expecting changes to persist in git:

1. **Upstream Base Tarball**: [`nouveau-source.tar.gz`](nouveau-source.tar.gz) contains the unpatched upstream `drivers/gpu/drm/nouveau` tree.
2. **Modular Patch Queue (Source of Truth)**: All driver changes live in [`patches/`](patches/) and are applied in exact order via [`patches/series`](patches/series) (`0001`..`0019`).
3. **Monolithic Artifact**: [`nouveau.patch`](nouveau.patch) is **generated** from `patches/series` via `make regen-patch` (consumed by [`PKGBUILD`](PKGBUILD), [`packaging/debian/rules`](packaging/debian/rules), and [`packaging/rpm/nouveau-dkms.spec`](packaging/rpm/nouveau-dkms.spec)). Always edit the numbered `patches/*.patch` file and run `make regen-patch`.
4. **Mandatory Pre-Commit Arch Checksums**: Whenever any file listed in [`PKGBUILD`](PKGBUILD)'s `source=()` array changes (especially [`nouveau.patch`](nouveau.patch), `dkms.conf`, `nouveau.conf`, or `nouveau-load.conf`), **always update `sha256sums` in [`PKGBUILD`](PKGBUILD) and regenerate [`.SRCINFO`](.SRCINFO) before committing** (`updpkgsums && makepkg --printsrcinfo > .SRCINFO`), otherwise the Arch Linux package build fails checksum validation.
5. **Mandatory AUR Sync on Stable Releases**: Cutting a stable release tag (e.g., `v3.1.0`, `v3.1.1` — **not** `-rc*` pre-releases) does **not** auto-publish to the AUR. Whenever a stable release is tagged, sync `PKGBUILD`, `nouveau.patch`, `dkms.conf`, `nouveau.conf`, and `nouveau-load.conf` from that tag into `~/Projects/aur-nouveau-dkms`, verify with `makepkg -Cf`, regenerate `.SRCINFO` (`makepkg --printsrcinfo > .SRCINFO`), commit, and push `master` to `ssh://aur@aur.archlinux.org/nouveau-dkms.git` (which also feeds `aliveos-repo`).
6. **Gitignored Local Directories**: `build/`, `src/`, `pkg/`, `binary_driver/`, `vbios_database/`, `scratch/`, `tmp/` (plus `nouveau_fermi_diag_report.md`, `fermi_memory_reclock_report.md`, and local root helper [`dev-reload.sh`](dev-reload.sh)).
7. **Mandatory Runtime Logging / Disk-Write Budget**: every new or changed patch must be audited for console output and SSD write amplification before it lands (journald persists `/var/log/journal`, so kernel `printk` volume is disk traffic):
   - `nvkm_info` / `NV_INFO` / `dev_info` only for one-off probe/init events or transitions that occur at human-observable rates (e.g. one line per GR init, per memory reclock). Anything per frame, draw, submit, fence, BO or vblank must be `nvkm_debug` / `NV_DEBUG` / `nvkm_trace`, which are off at the default `CONFIG_NOUVEAU_DEBUG_DEFAULT=3` and `drm.debug=0`.
   - Never log unconditionally from a periodic work item (governor poll, thermal, watchdog) or from a retry loop. Gate it on a state change or `*_once`: a `250 ms` poll that warns on every failure writes roughly `14 MB/day`.
   - Recoverable hot-path errors use `nvkm_error_ratelimited()` / `*_ONCE`; `WARN_ON` is for genuine driver bugs and dumps a stack, so keep it off recoverable paths.
   - No new file writes, `sysfs_notify`, `kobject_uevent`, `request_firmware` or `dump_stack` unless the event is exceptional and self-limiting.
   - Quantify before committing: keep the patch's added kernel output in the KB/day range. See the measurement row in §5.
8. **Mandatory Pre-Push Patch Queue & Matrix Verification**: Before committing or pushing any patch edit:
   - Run `python3 tools/nouveau-matrix-builder.py check-isolation` (must pass with 0 collisions), verify every patch in `patches/series` applies with `patch -p1 --fuzz=0`, and run `python3 testing/test_fermi_golden.py`.
   - Always keep **3 trailing context lines** on unified diff hunks (when not at EOF) so GNU `patch --fuzz=0` never rejects them.
   - Whenever a patch touches a **new** upstream kernel file, add that file path to `UPSTREAM_FILES` in [`testing/test-kernel-matrix.sh`](testing/test-kernel-matrix.sh) so the `v6.18..v7.3` upstream CI matrix stays green.
9. **Strict Hardware & Cross-Generation Gating**: Gate every architecture- or RAM-specific path tightly (`NVKM_RAM_TYPE_DDR3` for Fermi DDR3 `fexec`, `chipset >= 0xd0 && has_disp && !is_muxless` for `GF119` `NVD0`, `chipset == 0xd7 || chipset == 0xd9` for `GF117`/`GF119` single-strobe GPIO VID) so unrelated GPUs never regress.
10. **Evidence-First Hardware Debugging**: When a user provides a real NVIDIA `mmiotrace` or `nvapeek` dump, diff every register (including host-side writes outside the PMU sequencer) against it before modifying hardware sequences.
11. **Clean Commits, Tags & CI Verification**: Never commit stray `scratch/`, `tmp/`, `pkg/`, `src/`, or `*.pkg.tar.zst` files; never force-move a tag already published to AUR without updating the AUR `sha256sums`; and always verify GitHub Actions CI is green before announcing releases to users.
12. **Work Queue & File Safety**: Update `docs/TODO.md`, `/home/twilight/Projects/NOUVEAU.md`, and the secret Gist after completing milestones. Never delete duplicate or untracked files automatically without explicit user confirmation.

---

## 2. Repository Directory Layout

| Path | Purpose | Key Files |
| :--- | :--- | :--- |
| Root | Build, DKMS, modprobe, Arch packaging | [`Makefile`](Makefile), [`dkms.conf`](dkms.conf), [`nouveau.conf`](nouveau.conf), [`nouveau-load.conf`](nouveau-load.conf), [`PKGBUILD`](PKGBUILD), [`.SRCINFO`](.SRCINFO), [`README.md`](README.md) |
| `patches/` | Modular `--fuzz=0` patch queue | [`patches/series`](patches/series), `0001`..`0009` + `0016` (Universal), `0010`..`0019` (Fermi), `0030`..`0038` + `0045`/`0046`/`0050` (Maxwell 1), `0039`..`0044` (Universal ext) |
| `tools/` | Microcode generators, matrix builder, diags | [`nouveau-matrix-builder.py`](tools/nouveau-matrix-builder.py), [`build-fexec-interp.py`](tools/build-fexec-interp.py), [`build-fuc.sh`](tools/build-fuc.sh), [`fuc-equiv.py`](tools/fuc-equiv.py), [`nouveau-fermi-diag.py`](tools/nouveau-fermi-diag.py), [`reload_nouveau.sh`](tools/reload_nouveau.sh) |
| `testing/` | C/Python DDR3 tests, CI kernel matrix, traces | [`test_fermi_golden.py`](testing/test_fermi_golden.py), [`test_fermi_fexec_c.c`](testing/test_fermi_fexec_c.c), [`test-kernel-matrix.sh`](testing/test-kernel-matrix.sh), [`testing/README.md`](testing/README.md) |
| `docs/` | Architecture specs, options, changelog, TODO | [`MEMORY_RECLOCK_TRIAGE.md`](docs/MEMORY_RECLOCK_TRIAGE.md), [`RECLOCKING_NOTES.md`](docs/RECLOCKING_NOTES.md), [`MODULE_OPTIONS.md`](docs/MODULE_OPTIONS.md), [`TODO.md`](docs/TODO.md), [`CHANGELOG.md`](docs/CHANGELOG.md), [`CONTRIBUTING.md`](docs/CONTRIBUTING.md) |
| `docs/research/` | Hardware deep-dives & incident RCAs | [`NOUVEAU_FIX_AUDIT_AND_FERMI_FINDINGS.md`](docs/research/NOUVEAU_FIX_AUDIT_AND_FERMI_FINDINGS.md), [`GF108_QUADRO600.md`](docs/research/GF108_QUADRO600.md), [`WEDGED_RUNLIST_HANG.md`](docs/research/WEDGED_RUNLIST_HANG.md) |
| `packaging/` | Distro packaging & build helpers | [`packaging/debian/`](packaging/debian/), [`build-deb.sh`](packaging/build-deb.sh), [`nouveau-dkms.spec`](packaging/rpm/nouveau-dkms.spec), [`arch/README.md`](packaging/arch/README.md) |
| `.github/` | Automated CI matrix & release publishing | [`ci-kernel-matrix.yml`](.github/workflows/ci-kernel-matrix.yml), [`package-and-release.yml`](.github/workflows/package-and-release.yml) |

Generation patch slot allocation in [`tools/nouveau-matrix-builder.py`](tools/nouveau-matrix-builder.py):
- `0001`..`0009`, `0016`: `universal` (active)
- `0010`..`0015`, `0017`..`0019`: `fermi` (active)
- `0020`..`0029`: `kepler` (staged)
- `0030`..`0038`, `0045`, `0046`, `0050`: `maxwell1` (active)
- `0039`..`0044`: `universal_ext` (active)
- `0047`..`0049`: `tesla` (staged)

---

## 3. Complete Patch Queue (`patches/series`)

| # | Patch File | Touched Files | Summary & Key Symbols |
| :---: | :--- | :--- | :--- |
| `0001` | [`0001-drm-nouveau-bo-enforce-256b-alignment.patch`](patches/0001-drm-nouveau-bo-enforce-256b-alignment.patch) | `nouveau_bo.c`, `nouveau_gem.c` | Enforces 256-byte (`256`) BO alignment on `NV_DEVICE_INFO_V0_FERMI`+ to prevent method `0x0804` `INVALID_VALUE`. |
| `0002` | [`0002-drm-nouveau-ttm-vram-accounting-debugfs.patch`](patches/0002-drm-nouveau-ttm-vram-accounting-debugfs.patch) | `nouveau_debugfs.c` | Prints `VRAM: <used> MiB / <total> MiB used` from `ttm_resource_manager_usage` in debugfs `pstate`. |
| `0003` | [`0003-drm-nouveau-display-120hz-and-backlight.patch`](patches/0003-drm-nouveau-display-120hz-and-backlight.patch) | `dispnv50/disp.c`, `nouveau_backlight.c` | Preserves 120 Hz modes, adds `vblank_continuous` param, sets HDMI AVI `itc=true`/`HDMI_CONTENT_TYPE_GRAPHICS`, always registers `nv_backlight`. |
| `0004` | [`0004-drm-nouveau-compat-shims.patch`](patches/0004-drm-nouveau-compat-shims.patch) | `dispnv04/crtc.c`, `nouveau_bo.h`, `nouveau_compat.h`, `nouveau_dmem.c`, `nouveau_drm.c`, `nouveau_drv.h`, `nouveau_fence.c`, `nouveau_sched.c` | `LINUX_VERSION_CODE` compatibility layer for Linux `6.18` through `7.3`. |
| `0005` | [`0005-drm-nouveau-hardware-quirk-subsystem.patch`](patches/0005-drm-nouveau-hardware-quirk-subsystem.patch) | `include/nvkm/core/device.h`, `include/nvkm/core/quirks.h`, `nvkm/engine/device/pci.c` | OEM PCI subsystem ID quirk table (`quirks.h`) and device matching in `pci.c`. |
| `0006` | [`0006-drm-nouveau-pmu-hw-busy-sysfs.patch`](patches/0006-drm-nouveau-pmu-hw-busy-sysfs.patch) | `nouveau_drm.c`, `nouveau_drv.h` | Configures `PPWR` idle counters (`0x10a504..0x10a54c`) for `GR`/`FB`/`VDEC`/`CE` on `NV_C0+ && device->pmu`; exposes `gpu_busy_percent`, `gpu_busy_detail`, `mem_info_vram_total`, `mem_info_vram_used`. |
| `0007` | [`0007-drm-nouveau-drm-show-fdinfo.patch`](patches/0007-drm-nouveau-drm-show-fdinfo.patch) | `nouveau_drm.c` | Implements `nouveau_drm_show_fdinfo` (`drm-resident-vram`, `drm-active-vram`, `gtt`) on `nouveau_driver_fops` / `drm_driver`. |
| `0008` | [`0008-drm-nouveau-abi16-idle-channel-before-engobj-del.patch`](patches/0008-drm-nouveau-abi16-idle-channel-before-engobj-del.patch) | `nouveau_abi16.c`, `nouveau_sched.c`, `nouveau_sched.h` | Calls `nouveau_sched_wait_idle()` + `nouveau_channel_idle()` before `nvif_object_dtor(&obj->engobj)`. |
| `0009` | [`0009-drm-nouveau-therm-mask-pwm-update-bit.patch`](patches/0009-drm-nouveau-therm-mask-pwm-update-bit.patch) | `nvkm/subdev/therm/nv50.c`, `nvkm/subdev/therm/gf119.c` | Masks bit 31 (`& 0x7fffffff`) on `0x00e118` PWM duty readback. |
| `0010` | [`0010-drm-nouveau-fermi-core-shader-pstates.patch`](patches/0010-drm-nouveau-fermi-core-shader-pstates.patch) | `include/nvkm/subdev/clk.h`, `nvkm/subdev/clk/base.c`, `nvkm/subdev/clk/gf100.c`, `nvkm/subdev/volt/base.c` | Fermi core/shader/XBAR/DISPCLK/HUB2CLK pstates, `PTHERM` slowdown bracket, `fermi_prog_mask` XBAR/MCLK ordering, AC/DC PCIe Gen1/Gen2 + battery `07` cap, `cold_volt_state` VID floor, `NvFermiSynthClocks`. |
| `0011` | [`0011-drm-nouveau-fermi-pdaemon-fuc3-bootstrap.patch`](patches/0011-drm-nouveau-fermi-pdaemon-fuc3-bootstrap.patch) | `nvkm/subdev/pmu/fuc/gf100.fuc3.h`, `nvkm/subdev/pmu/gt215.c`, `nvkm/subdev/pmu/memx.c` | PDAEMON `fuc3` bootstrap, IMEM/DMEM scrubber wait, `NvFermiDiag`, bounded `gt215_pmu_recv()`, `wait_event_timeout(..., 1000 ms)` on non-Fermi `gt215_pmu_send()`. |
| `0012` | [`0012-drm-nouveau-fermi-resident-falcon-ddr3-vblank.patch`](patches/0012-drm-nouveau-fermi-resident-falcon-ddr3-vblank.patch) | `nvkm/subdev/fb/fexec_code.inc`, `nvkm/subdev/fb/ramfuc.h`, `nvkm/subdev/fb/ramgf100.c` | Initial resident Falcon executor (`fexec_code.inc`), signed-`vpos` `gf100_ram_wait_vblank()`, `NvFermiVblankSync`. |
| `0013` | [`0013-drm-nouveau-fermi-ddr3-board-gate-and-0f-clamp.patch`](patches/0013-drm-nouveau-fermi-ddr3-board-gate-and-0f-clamp.patch) | `nvkm/subdev/clk/base.c`, `nvkm/subdev/fb/ramgf100.c` | Scopes `0f` `0x67` VID clamp to `chipset == 0xc3` (`GF106`) and introduces board gate in `ramgf100.c` (overridden generically in `0018`). |
| `0014` | [`0014-drm-nouveau-fermi-perf-v40-memory-discovery.patch`](patches/0014-drm-nouveau-fermi-perf-v40-memory-discovery.patch) | `nvkm/subdev/fb/ramgf100.c` | Discovers DDR3 `ddr3_lo`/`ddr3_hi` frequency pair from BIT perf table `ver == 0x40` sub-entry domain `0x05`. |
| `0015` | [`0015-drm-nouveau-fermi-gf108-quadro600-ddr3-script.patch`](patches/0015-drm-nouveau-fermi-gf108-quadro600-ddr3-script.patch) | `nvkm/subdev/clk/gf100.c`, `nvkm/subdev/fb/fexec_code_gf108.inc`, `nvkm/subdev/fb/ramgf100.c` | `GF108` (`0xc1`) MPLL readback (`0x137320/0x137330`, `0x137360[0]`) and legacy Quadro 600 script (runtime superseded by `0018`). |
| `0016` | [`0016-drm-nouveau-fifo-kill-channels-on-rc-failure.patch`](patches/0016-drm-nouveau-fifo-kill-channels-on-rc-failure.patch) | `nvkm/engine/fifo/{runl.h,runl.c,uchan.c,chan.c}`, `dispnv50/disp.c` | Sets `runl->wedged = true`, kills remaining channels, emits `WEDGED=rebind` uevent on `nvkm_runl_rc` failure, bounds `nv50_disp_wait_for_fences` (`10 * HZ`). |
| `0017` | [`0017-drm-nouveau-disp-detect-edid-override-fallback.patch`](patches/0017-drm-nouveau-disp-detect-edid-override-fallback.patch) | `nouveau_connector.c` | Falls back to `drm_edid_override_connector_update()` for TMDS/DP/LVDS connectors when DDC detects nothing. |
| `0018` | [`0018-drm-nouveau-fermi-generic-vbios-ddr3-fexec.patch`](patches/0018-drm-nouveau-fermi-generic-vbios-ddr3-fexec.patch) | `nvkm/subdev/clk/gf100.c`, `nvkm/subdev/fb/fexec_interp.inc`, `nvkm/subdev/fb/ramgf100.c`, `nvkm/subdev/fb/sddr3.c` | Active generic VBIOS-driven DDR3 `fexec` reclocking (`fexec_interp_fuc3`/`fuc4`), two-step cold-bypass (`gf100_ram_calc_ddr3_step`), `PRE_PHY`, `MR1` ODT/`DLLoff`, bidirectional `0x11x620/628/630` & `0x10f668`, `GF119` (`NVD0`) `0x132020/0x137360` REFPLL mux & display regs, `FEXEC_CORE_BEGIN..END`, `sddr3.c` odd `WR` timings. |
| `0019` | [`0019-drm-nouveau-gf119-optimus-head-fix.patch`](patches/0019-drm-nouveau-gf119-optimus-head-fix.patch) | `nvkm/engine/disp/gf119.c` | Replaces `WARN_ON(1)` with `nvkm_debug()` in `gf119_head_state` when `or.depth` is unknown on cold Optimus boot. |
| `0030` | [`0030-drm-nouveau-maxwell1-therm-fuse-fallback.patch`](patches/0030-drm-nouveau-maxwell1-therm-fuse-fallback.patch) | `nvkm/subdev/therm/gm107.c` | Keeps the fuse temperature path, sanity-checks the full `0x20400` PTherm value (`> 150`), and falls back to it when the fuse strap is clear. |
| `0031` | [`0031-drm-nouveau-maxwell1-blcg-slcg.patch`](patches/0031-drm-nouveau-maxwell1-blcg-slcg.patch) | `nvkm/engine/gr/gm107.c`, `nvkm/subdev/therm/gm107.c` | RM-derived GM107/GM108 BLCG/SLCG packs, including CE2 at `0x1c`, behind `NvPmEnableGating`. |
| `0032` | [`0032-drm-nouveau-maxwell1-blcg-masks-fb-ce.patch`](patches/0032-drm-nouveau-maxwell1-blcg-masks-fb-ce.patch) | `include/nvkm/subdev/therm.h`, `nvkm/subdev/therm/gm107.c`, `nvkm/engine/gr/gm107.c`, `nvkm/subdev/fb/gm107.c` | `{mask, reg + 4, value}` half, `nvkm_mask(..., init->data & init->mask)`, FB/LTC and CE/PMU packs, `gm107_clkgate_enable()`/`fini()`. |
| `0033` | [`0033-drm-nouveau-nvk-maxwell-compression.patch`](patches/0033-drm-nouveau-nvk-maxwell-compression.patch) | `nouveau_abi16.c`, `nouveau_bo.c`, `nvkm/subdev/mmu/uvmm.c` | `NOUVEAU_GETPARAM_COMPRESSION` gated to `NV_DEVICE_INFO_V0_FERMI+`, stops forcing `no_comp`, selects a comp-capable UVMM page. |
| `0034` | [`0034-drm-nouveau-uvmm-page-shift.patch`](patches/0034-drm-nouveau-uvmm-page-shift.patch) | `nouveau_uvmm.c`, `nouveau_uvmm.h` | Maps a compressed BO through its 128K comp-capable page instead of 4K. |
| `0035` | [`0035-drm-nouveau-zcull-info.patch`](patches/0035-drm-nouveau-zcull-info.patch) | `include/nvkm/engine/gr.h`, `nouveau_abi16.c`, `nouveau_abi16.h`, `nouveau_drm.c`, `nouveau_drv.h`, `nvkm/engine/gr/gm107.c`, `nvkm/subdev/gsp/rm/gr.h`, `nvkm/subdev/gsp/rm/r535/gr.c`, `nvkm/subdev/gsp/rm/r535/nvrm/gr.h`, `nvkm/subdev/gsp/rm/r570/gr.c` | `DRM_IOCTL_NOUVEAU_GET_ZCULL_INFO` with the GSP RM fetch backported from mainline and GM10x geometry filled after engine init; returns `-ENOTTY` when `gr` is absent or unsupported. |
| `0036` | [`0036-drm-nouveau-uvmm-comp-page.patch`](patches/0036-drm-nouveau-uvmm-comp-page.patch) | `nouveau_uvmm.c` | Rejects a compressed kind when the selected page is not comp-capable, before the GPUVA is registered. |
| `0037` | [`0037-drm-nouveau-bo-small-comp.patch`](patches/0037-drm-nouveau-bo-small-comp.patch) | `nouveau_bo.c` | Clears compression when the comp page would be larger than the BO and maps the uncompressed kind through a fitting page. |
| `0038` | [`0038-drm-nouveau-comp-page-shift.patch`](patches/0038-drm-nouveau-comp-page-shift.patch) | `nouveau_abi16.c`, `nouveau_bo.c` | `NOUVEAU_GETPARAM_COMP_PAGE_SHIFT` (`0x1001`) returns the smallest compressed page in the client VMM page table (falls back to `fb->page` before the VMM exists); debug-logs compressed BO demotions. |
| `0039` | [`0039-drm-nouveau-clk-telemetry.patch`](patches/0039-drm-nouveau-clk-telemetry.patch) | `include/nvkm/subdev/clk.h`, `nouveau_drm.c`, `nvkm/subdev/clk/base.c`, `nvkm/subdev/clk/gk104.c` | Unprivileged `gpu_clock`, `gpu_clock_measured` and `gpu_pstate` sysfs, generic GPC divider scaling, and GPCPLL SDM decode with signed math. |
| `0041` | [`0041-drm-nouveau-ucopy-ownership.patch`](patches/0041-drm-nouveau-ucopy-ownership.patch) | `nouveau_sched.c`, `nouveau_sched.h`, `nouveau_exec.c`, `nouveau_uvmm.c` | Hands the `vmemdup_user()` push/sync buffers to the exec/bind job instead of copying them again. |
| `0042` | [`0042-drm-nouveau-bind-op-array.patch`](patches/0042-drm-nouveau-bind-op-array.patch) | `nouveau_uvmm.c`, `nouveau_uvmm.h` | Allocates VM_BIND ops as one array and frees them once. |
| `0043` | [`0043-drm-nouveau-dynclk-governor.patch`](patches/0043-drm-nouveau-dynclk-governor.patch) | `nouveau_drm.c`, `nouveau_drv.h`, `nouveau_exec.c`, `include/nvkm/subdev/volt.h`, `nvkm/subdev/clk/base.c`, `nvkm/subdev/volt/base.c` | In-kernel `NvDynClkGov` governor for Fermi (`NV_C0`) and Maxwell 1 (`0x110..0x11f`): `PPWR` busy decision, resume restore, first-submit kick, modeset-locked high-refresh floor, runtime-PM-safe reads, and generation-scoped cstate-voltage acceptance. |
| `0044` | [`0044-drm-nouveau-maxwell1-fecs-ctxsw-watchdog.patch`](patches/0044-drm-nouveau-maxwell1-fecs-ctxsw-watchdog.patch) | `include/nvkm/engine/fifo.h`, `nvkm/engine/fifo/{runl.h,runl.c}`, `nvkm/engine/gr/fuc/hubgm107.fuc5.h`, `nvkm/engine/gr/{gf100.c,gf100.h}` | Arms `CC_WATCHDOG` (`0x409430`) around `ctx_chan`/`ctx_xfer` in the Maxwell 1 HUB Falcon, records the ctxsw stage and channel in `CC_SCRATCH[8..9]`, and turns a `FECS watchdog timeout` into runlist recovery even when `cxid` is not valid. |
| `0045` | [`0045-drm-nouveau-maxwell1-gr-tuning.patch`](patches/0045-drm-nouveau-maxwell1-gr-tuning.patch) | `nvkm/engine/gr/{ctxgm107.c,gf100.c,gf100.h,gm107.c}` | Opt-in `NvMaxwell1GrTuning`: replays the RM `580.196.07` second-pass GR init (47 registers over SM, TEX, L1, ZCULL, PE, PES, GPC/PPC, BE) through `init_tuning_early`/`init_tuning_late` hooks, the RM alpha/beta table, the RM tile/ROP map second pass and `0x406500 = 0` for the traced GM108 configuration (one GPC, three TPCs). |
| `0046` | [`0046-drm-nouveau-maxwell1-fecs-halt-pipeline.patch`](patches/0046-drm-nouveau-maxwell1-fecs-halt-pipeline.patch) | `nvkm/engine/gr/fuc/hubgm107.fuc5.h`, `nvkm/engine/gr/{gf100.c,gf100.h,gm107.c}` | Adds `HALT_PIPELINE` (`0x0004` → `ctx_halt`) and `RESUME` (`0x0005` → `ctx_resume`) to the Maxwell 1 HUB Falcon (`NVKM_FECS_PIPELINE_HALT`, bounded waits, `1`/`2` replies in `CC_SCRATCH[1]`); opt-in `NvFecsHaltPipeline` sends the halt before a GR reset. The firmware runs on the hardware; idle and under-load `0x04`/`0x05` pass (`CC_SCRATCH[1] = 1`, no error/IRQ, NVK workload completes), and fault-injected reset recovers after `pipeline halt failed (-110), resetting anyway` with no `WARNING:`/stack dump; the `pipeline halted for reset` success path is unverified. |
| `0050` | [`0050-drm-nouveau-maxwell1-gm108-privring-read-faults.patch`](patches/0050-drm-nouveau-maxwell1-gm108-privring-read-faults.patch) | `nvkm/engine/gr/gm107.c`, `nvkm/subdev/devinit/{base.c,nv50.c}`, `nvkm/subdev/fb/ramgk104.c` | On GM108 (`chipset 0x118`), skips the `0x619444` save/restore around the ICCSENSE init script, the `nvkm_lockvgac()` unlock/lock pair and the legacy VGA CRTC POST probe, and reads the Maxwell FBPA mask `0x021c14` instead of the Fermi/Kepler `0x022554`, all of which raise `PRIVRING` read faults on a chip that does not answer those registers/ports. |

---

## 4. Fast Lookup: "Where Is X?"

- **Exhaustive memory reclock triage (hex registers, bitfields, VBIOS offsets, `fexec` codes, per-chip `FORBIDDEN_REGS`)**: See [`docs/MEMORY_RECLOCK_TRIAGE.md`](docs/MEMORY_RECLOCK_TRIAGE.md).
- **DDR3 memory reclocking script generator (`FEXEC_CORE`)**: Inside [`0018`](patches/0018-drm-nouveau-fermi-generic-vbios-ddr3-fexec.patch) between `/* FEXEC_CORE_BEGIN */` and `/* FEXEC_CORE_END */` (`gf100_ddr3_build_script`, `fexec_emit_refpll_core`, `gf100_ddr3_phy_unpack_raw`), followed by `gf100_ram_calc_ddr3_step()` in `nvkm/subdev/fb/ramgf100.c`.
- **Falcon DMEM bytecode interpreter (`fexec_interp.inc`)**: Generated by [`tools/build-fexec-interp.py`](tools/build-fexec-interp.py) (emits both `fexec_interp_fuc3[]` with `<< 6` I/O for `GF100..GF116` + `GF108`, and `fexec_interp_fuc4[]` unshifted I/O for `GF119`).
  - Legacy static executors (superseded by `0018`): [`tools/build-fexec.py`](tools/build-fexec.py) (`fexec_code.inc` in `0012`) and [`tools/gen-fexec-gf108.py`](tools/gen-fexec-gf108.py) (`fexec_code_gf108.inc` in `0015`).
- **Core / Shader / XBAR / HUB2CLK / DISPCLK / PCIe / Cold-chip voltage**: [`0010`](patches/0010-drm-nouveau-fermi-core-shader-pstates.patch) (`nvkm/subdev/clk/base.c`, `nvkm/subdev/clk/gf100.c`, `nvkm/subdev/volt/base.c`).
- **Module options & `config=` flags**: Documented in [`docs/MODULE_OPTIONS.md`](docs/MODULE_OPTIONS.md) and [`nouveau.conf`](nouveau.conf):
  - Shipped default: `options nouveau modeset=1 vblank_continuous=1 config=NvFermiMemReclock=true`
  - Custom `module_param`: `vblank_continuous` (`0003`)
  - Custom `config=` (`nvkm_boolopt`): `NvFermiMemReclock` (`0010`/`0018`), `NvFermiSynthClocks` (`0010`), `NvFermiVblankSync` (`0012`/`0018`), `NvFermiDiag` (`0011`), `NvFermiMemStep1Only` (`0018` debug flag), `NvMaxwell1GrTuning` (`0045`, Maxwell 1 GR init), `NvFecsHaltPipeline` (`0046`, halt before GR reset)
- **Sysfs / Debugfs / fdinfo telemetry**:
  - `/sys/class/drm/card*/device/{gpu_busy_percent,gpu_busy_detail,mem_info_vram_total,mem_info_vram_used}`: [`0006`](patches/0006-drm-nouveau-pmu-hw-busy-sysfs.patch)
  - `/sys/kernel/debug/dri/*/pstate` (`VRAM:` line): [`0002`](patches/0002-drm-nouveau-ttm-vram-accounting-debugfs.patch)
  - `/proc/<pid>/fdinfo/*` (`drm-*-vram`, `drm-*-gtt`): [`0007`](patches/0007-drm-nouveau-drm-show-fdinfo.patch)
- **Kernel version compatibility shims (`6.18..7.3`)**: [`0004`](patches/0004-drm-nouveau-compat-shims.patch) (`nouveau_compat.h`).
- **Hardware research & reverse-engineering corpus**:
  - Primary register / Falcon / `390.157` RM notes: [`docs/RECLOCKING_NOTES.md`](docs/RECLOCKING_NOTES.md)
  - Empirical cross-audit (`nouveau-fix`, 47/47 DDR3 rules, `GF119`, `GDDR5`): [`docs/research/NOUVEAU_FIX_AUDIT_AND_FERMI_FINDINGS.md`](docs/research/NOUVEAU_FIX_AUDIT_AND_FERMI_FINDINGS.md)
  - Maxwell 1 Falcon firmware harness (`tools/build-fuc.sh`, FECS commands, `0044` watchdog, reading the proprietary FECS image from an `mmiotrace`, the `0046` pipeline halt, why ELPG is not ported): [`docs/research/FECS_FIRMWARE_HARNESS.md`](docs/research/FECS_FIRMWARE_HARNESS.md)
  - Maxwell 1 performance audit (why custom Falcon firmware adds no frame rate on `GM108`, RM `580.196.07` second-pass GR init, unported deltas): [`docs/research/GM108_GR_RM580_AUDIT.md`](docs/research/GM108_GR_RM580_AUDIT.md)
  - Specific hardware & crash RCAs: [`GF108_QUADRO600.md`](docs/research/GF108_QUADRO600.md), [`FENCE_SYNC_NULL_DEREF_OOPS.md`](docs/research/FENCE_SYNC_NULL_DEREF_OOPS.md), [`WEDGED_RUNLIST_HANG.md`](docs/research/WEDGED_RUNLIST_HANG.md), [`GM108_BOOT_ANOMALIES_RCA.md`](docs/research/GM108_BOOT_ANOMALIES_RCA.md) (hardware boots of `0045`/`0046`/`0050`: the `PRIVRING` read faults at `0x619444`, `0x6013d5` and `0x022554`, how the fault handler masks addresses, the NVK `VM_BIND` range that is not page-aligned, the `nvidia.ko` load loop behind `NVRM ... already bound to nouveau`)
  - Exploratory research (separate from core driver): [`vulkan-on-fermi.md`](docs/research/vulkan-on-fermi.md), [`video-encoding-architecture.md`](docs/research/video-encoding-architecture.md), [`vram-pooling-and-compression.md`](docs/research/vram-pooling-and-compression.md), [`stereoscopic-3d-vision.md`](docs/research/stereoscopic-3d-vision.md)
  - Open tasks & backlog: [`docs/TODO.md`](docs/TODO.md)

---

## 5. Build, Verification & Tooling Workflows

| Task | Command | What It Does |
| :--- | :--- | :--- |
| Rebuild monolithic patch | `make regen-patch` | Regenerates `nouveau.patch` from `patches/series` (stripping `# ` comment headers). |
| Run unit + patch matrix suite | `make check` | Runs `python3 -m unittest testing/test_fermi_golden.py -v` (9 tests incl. `gcc -Werror` `FEXEC_CORE` parity via `testing/test_fermi_fexec_c.c` + VBIOS DB sweep) and `bash testing/test-kernel-matrix.sh --check-series --upstream-matrix`. |
| Compile against installed kernels | `make test-compile` | Runs `bash testing/test-kernel-matrix.sh --compile-installed` across `/usr/lib/modules/*/build`. |
| Check generation isolation | `python3 tools/nouveau-matrix-builder.py check-isolation` | Ensures non-universal generation patch ranges (`0010..0019`, `0020..0029`, etc.) do not collide on subdev files and apply with `--fuzz=0`. |
| Audit logging / disk traffic | `journalctl -k -b -o cat \| wc -c` and `journalctl -k -b -o cat \| sed -E 's/[0-9a-f]+/N/g' \| sort \| uniq -c \| sort -rn \| head` | Required for every new patch (§1.7): kernel journal bytes per boot and the top repeated messages. Keep new output in KB/day; any per-poll/per-frame message is a bug. |
| Rebuild a GR Falcon blob | `tools/build-fuc.sh <name>.fuc5 <out.h> <include dir>` + `tools/fuc-equiv.py old.dis new.dis <added functions>` | Assembles `hubgm107`/`gpcgm107`/`hubgk208`/`gpcgk208` byte-identically with envytools, then proves from two `envydis` listings that a changed blob only adds code (see [`docs/research/FECS_FIRMWARE_HARNESS.md`](docs/research/FECS_FIRMWARE_HARNESS.md)). |
| Prepare build tree | `make src-prep` | Extracts `nouveau-source.tar.gz` and applies `patches/series` into `build/nouveau-source` + `build/nouveau-dkms-$(VERSION)`. |
| Collect hardware telemetry | `sudo python3 tools/nouveau-fermi-diag.py` | Dumps PCI IDs, VBIOS BIT tables (`P`, `M`, `U`, `C`, `d`), and live MMIO regs into `nouveau_fermi_diag_report.md`. |
| Sniff / trace NVIDIA reclock | `sudo python3 tools/sniff-memory-reclock.py` / [`run-mmiotrace.sh`](tools/run-mmiotrace.sh) | Captures idle vs 3D BAR0 register diffs or kernel `mmiotrace` + `demmt`/`demmio` decode; decode PMU scripts with [`decode-pmu-memx.py`](tools/decode-pmu-memx.py) or RM disassembly with [`extract-nv6997-writes.py`](tools/extract-nv6997-writes.py). |
| Reload module / live PCIe fix | `./dev-reload.sh` / [`tools/reload_nouveau.sh`](tools/reload_nouveau.sh) / [`tools/nouveau-pcie-live-recovery.sh`](tools/nouveau-pcie-live-recovery.sh) | Rebuilds/reloads `nouveau.ko` (optionally stopping/restarting DM via `-d`), or restores cleared PCIe BARs/MSI after ASPM hot link resets. |
| Publish stable release to AUR | `for f in PKGBUILD nouveau.patch dkms.conf nouveau.conf nouveau-load.conf; do git show vX.Y.Z:$f > ~/Projects/aur-nouveau-dkms/$f; done && (cd ~/Projects/aur-nouveau-dkms && makepkg -Cf && makepkg --printsrcinfo > .SRCINFO && git add -A && git commit -m "Update to X.Y.Z" && git push origin master)` | Syncs a **stable** release tag (never `-rc*` pre-releases) to `~/Projects/aur-nouveau-dkms` and pushes to AUR (`aliveos-repo` consumes `aur\|nouveau-dkms\|`). |

---

## 6. Known Documentation & Codebase Quirks to Watch

- [`README.md`](README.md) still mentions `patches/0001..0013` in its Key Features bullets and shows `NvFermiVblankSync=1` as a top-level `module_param` in its snippet, whereas `NvFermiVblankSync` is actually a `config=` option (`nvkm_boolopt`, default `true` in `0012`/`0018`), and the live queue is `0001..0019`.
- [`packaging/arch/README.md`](packaging/arch/README.md) references `nouveau-dkms.install`, though [`PKGBUILD`](PKGBUILD) only lists `nouveau-source.tar.gz`, `nouveau.patch`, `dkms.conf`, `nouveau.conf`, and `nouveau-load.conf` in `source=`.
- [`docs/TODO.md`](docs/TODO.md) keeps an item-by-item roadmap (`v1.0`..`v3.1.0-rc10`); check before claiming or re-implementing work already landed in `0006`–`0019`.
