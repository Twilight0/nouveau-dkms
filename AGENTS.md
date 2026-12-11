# nouveau-dkms Agent Navigation Guide

Quick technical index for navigating, modifying, building, and verifying the `nouveau-dkms` repository (`v3.1.0`).

---

## 1. Source-of-Truth Model (Read First)

Do **not** edit files in `src/` or `build/` directly expecting changes to persist in git:

1. **Upstream Base Tarball**: [`nouveau-source.tar.gz`](nouveau-source.tar.gz) contains the unpatched upstream `drivers/gpu/drm/nouveau` tree.
2. **Modular Patch Queue (Source of Truth)**: All driver changes live in [`patches/`](patches/) and are applied in exact order via [`patches/series`](patches/series) (`0001`..`0019`, `0030`..`0034`).
3. **Monolithic Artifact**: [`nouveau.patch`](nouveau.patch) is **generated** from `patches/series` via `make regen-patch` (consumed by [`PKGBUILD`](PKGBUILD), [`packaging/debian/rules`](packaging/debian/rules), and [`packaging/rpm/nouveau-dkms.spec`](packaging/rpm/nouveau-dkms.spec)). Always edit the numbered `patches/*.patch` file and run `make regen-patch`.
4. **Gitignored Local Directories**: `build/`, `src/`, `pkg/`, `binary_driver/`, `vbios_database/`, `scratch/`, `tmp/` (plus `nouveau_fermi_diag_report.md`, `fermi_memory_reclock_report.md`, and local root helper [`dev-reload.sh`](dev-reload.sh)).

---

## 2. Repository Directory Layout

| Path | Purpose | Key Files |
| :--- | :--- | :--- |
| Root | Build, DKMS, modprobe, Arch packaging | [`Makefile`](Makefile), [`dkms.conf`](dkms.conf), [`nouveau.conf`](nouveau.conf), [`nouveau-load.conf`](nouveau-load.conf), [`PKGBUILD`](PKGBUILD), [`.SRCINFO`](.SRCINFO), [`README.md`](README.md) |
| `patches/` | Modular `--fuzz=0` patch queue | [`patches/series`](patches/series), `0001`..`0009` (Universal), `0010`..`0019` (Fermi), `0030`..`0034` (Maxwell 1) |
| `tools/` | Microcode generators, matrix builder, diags | [`nouveau-matrix-builder.py`](tools/nouveau-matrix-builder.py), [`build-fexec-interp.py`](tools/build-fexec-interp.py), [`nouveau-fermi-diag.py`](tools/nouveau-fermi-diag.py), [`reload_nouveau.sh`](tools/reload_nouveau.sh) |
| `testing/` | C/Python DDR3 tests, CI kernel matrix, traces | [`test_fermi_golden.py`](testing/test_fermi_golden.py), [`test_fermi_fexec_c.c`](testing/test_fermi_fexec_c.c), [`test-kernel-matrix.sh`](testing/test-kernel-matrix.sh), [`testing/README.md`](testing/README.md) |
| `docs/` | Architecture specs, options, changelog, TODO | [`MEMORY_RECLOCK_TRIAGE.md`](docs/MEMORY_RECLOCK_TRIAGE.md), [`RECLOCKING_NOTES.md`](docs/RECLOCKING_NOTES.md), [`MODULE_OPTIONS.md`](docs/MODULE_OPTIONS.md), [`TODO.md`](docs/TODO.md), [`CHANGELOG.md`](docs/CHANGELOG.md), [`CONTRIBUTING.md`](docs/CONTRIBUTING.md) |
| `mesa/` | Optional out-of-tree Mesa tarball + patch queue (`patches/series`) | [`mesa/Makefile`](mesa/Makefile), [`mesa/patches/series`](mesa/patches/series), [`mesa/PKGBUILD`](mesa/PKGBUILD) |
| `docs/research/` | Hardware deep-dives & incident RCAs | [`NOUVEAU_FIX_AUDIT_AND_FERMI_FINDINGS.md`](docs/research/NOUVEAU_FIX_AUDIT_AND_FERMI_FINDINGS.md), [`GF108_QUADRO600.md`](docs/research/GF108_QUADRO600.md), [`WEDGED_RUNLIST_HANG.md`](docs/research/WEDGED_RUNLIST_HANG.md) |
| `packaging/` | Distro packaging & build helpers | [`packaging/debian/`](packaging/debian/), [`build-deb.sh`](packaging/build-deb.sh), [`nouveau-dkms.spec`](packaging/rpm/nouveau-dkms.spec), [`arch/README.md`](packaging/arch/README.md) |
| `.github/` | Automated CI matrix & release publishing | [`ci-kernel-matrix.yml`](.github/workflows/ci-kernel-matrix.yml), [`package-and-release.yml`](.github/workflows/package-and-release.yml) |

Generation patch slot allocation in [`tools/nouveau-matrix-builder.py`](tools/nouveau-matrix-builder.py):
- `0001`..`0009`: `universal` (active)
- `0010`..`0019`: `fermi` (active)
- `0020`..`0029`: `kepler` (staged)
- `0030`..`0038`: `maxwell1` (active; includes compression validation `0036`/`0037` and comp page shift `0038`)
- `0039`..`0042`: `universal_ext` (active; clock telemetry, governor kick, submit-path allocation)
- `0043`..`0049`: `tesla` (staged)

---

## 3. Complete Patch Queue (`patches/series`)

| # | Patch File | Touched Files | Summary & Key Symbols |
| :---: | :--- | :--- | :--- |
| `0001` | [`0001-drm-nouveau-bo-enforce-256b-alignment.patch`](patches/0001-drm-nouveau-bo-enforce-256b-alignment.patch) | `nouveau_bo.c`, `nouveau_gem.c` | Enforces 256-byte (`256`) BO alignment on `NV_DEVICE_INFO_V0_FERMI`+ to prevent method `0x0804` `INVALID_VALUE`. |
| `0002` | [`0002-drm-nouveau-ttm-vram-accounting-debugfs.patch`](patches/0002-drm-nouveau-ttm-vram-accounting-debugfs.patch) | `nouveau_debugfs.c` | Prints `VRAM: <used> MiB / <total> MiB used` from `ttm_resource_manager_usage` in debugfs `pstate`. |
| `0003` | [`0003-drm-nouveau-display-120hz-and-backlight.patch`](patches/0003-drm-nouveau-display-120hz-and-backlight.patch) | `dispnv50/disp.c`, `nouveau_backlight.c` | Preserves 120 Hz modes, adds `vblank_continuous` param, sets HDMI AVI `itc=true`/`HDMI_CONTENT_TYPE_GRAPHICS`, always registers `nv_backlight`. |
| `0004` | [`0004-drm-nouveau-compat-shims.patch`](patches/0004-drm-nouveau-compat-shims.patch) | `dispnv04/crtc.c`, `nouveau_bo.h`, `nouveau_compat.h`, `nouveau_dmem.c`, `nouveau_drm.c`, `nouveau_drv.h`, `nouveau_fence.c`, `nouveau_sched.c` | `LINUX_VERSION_CODE` compatibility layer for Linux `6.18` through `7.3`. |
| `0005` | [`0005-drm-nouveau-hardware-quirk-subsystem.patch`](patches/0005-drm-nouveau-hardware-quirk-subsystem.patch) | `include/nvkm/core/device.h`, `include/nvkm/core/quirks.h`, `nvkm/engine/device/pci.c` | OEM PCI subsystem ID quirk table (`quirks.h`) and device matching in `pci.c`. |
| `0006` | [`0006-drm-nouveau-pmu-busy-telemetry-and-governor.patch`](patches/0006-drm-nouveau-pmu-busy-telemetry-and-governor.patch) | `nouveau_drm.c`, `nouveau_drv.h`, `nvkm/subdev/clk/base.c`, `nvkm/subdev/volt/base.c` | Configures `PPWR` idle counters (`0x10a504..0x10a54c`), exposes `gpu_busy_percent`/`gpu_busy_detail`/`mem_info_vram_*`, and implements the **in-kernel dynamic pstate governor** (Fermi `NV_C0` + Maxwell 1 chipset `0x110..0x11f`; signed-Falcon Maxwell 2+ excluded) with idle/thermal hysteresis, high-refresh floor, resume restore and `NvDynClkGov*` tunables. The governor selects the VBIOS boost clock unless `NvBoost` is set, `nvkm_cstate_valid()` accepts csteps by their minimum vmap voltage, and `nvkm_volt_set_id()` clamps to the board maximum. |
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
| `0030` | [`0030-drm-nouveau-maxwell1-therm-fuse-fallback.patch`](patches/0030-drm-nouveau-maxwell1-therm-fuse-fallback.patch) | `nvkm/subdev/therm/gm107.c` | `gm107_temp_get()` falls back to a sanity-checked `0x20400` PTherm read when fuse strap `0x1a8` is clear (GM108 Lenovo 940M), un-hiding hwmon `temp1` and giving `clk->temp` a real value. |
| `0031` | [`0031-drm-nouveau-maxwell1-blcg-slcg.patch`](patches/0031-drm-nouveau-maxwell1-blcg-slcg.patch) | `nvkm/engine/gr/gm107.c`, `nvkm/subdev/therm/gm107.c` | RM-derived GM107/GM108 BLCG `{reg,value}` pack plus `gm107_clkgate_enable()`/`fini()` (`ENG_CLK` AUTO on GR/CE0/CE1, `0x20200`/`0x20210`/`0x20214`), gated by `NvPmEnableGating` (default false). |
| `0032` | [`0032-drm-nouveau-maxwell1-blcg-masks-fb-ce.patch`](patches/0032-drm-nouveau-maxwell1-blcg-masks-fb-ce.patch) | `include/nvkm/subdev/therm.h`, `nvkm/subdev/therm/gm107.c`, `nvkm/engine/gr/gm107.c`, `nvkm/subdev/fb/gm107.c` | Adds the RM `{mask,reg+4,value}` half (`mask` field in `nvkm_therm_clkgate_init`, `gm107_clkgate_init()`), the GR mask table, the FB/LTC pack (`0x100d10..`/`0x17e030..`), and the CE/PMU pack (`0x08e000`/`0x0884e8`/`0x10aa70`). |
| `0033` | [`0033-drm-nouveau-nvk-maxwell-compression.patch`](patches/0033-drm-nouveau-nvk-maxwell-compression.patch) | `nouveau_abi16.c`, `nouveau_bo.c`, `nvkm/subdev/mmu/uvmm.c` | Local `NOUVEAU_GETPARAM_NVK_COMPRESSION` capability, UVMM `no_comp=false`, and comp-capable page selection in `nouveau_bo_alloc()` so NVK/NIL can use the nvc0 compressed PTE kinds on Maxwell 1. |
| `0034` | [`0034-drm-nouveau-uvmm-page-shift.patch`](patches/0034-drm-nouveau-uvmm-page-shift.patch) | `nouveau_uvmm.c`, `nouveau_uvmm.h` | Ports upstream `select_page_shift()` so UVMM maps a compressed BO with its 128K comp-capable page instead of `PAGE_SHIFT` (4K); without it a compressed kind maps through a 4K page and the GPU faults with `reason 02 [PTE]`. |
| `0035` | [`0035-drm-nouveau-zcull-info.patch`](patches/0035-drm-nouveau-zcull-info.patch) | `include/uapi/drm/nouveau_drm.h`, `nouveau_abi16.c`, `nouveau_drm.c`, `nvkm/engine/gr/*`, GSP paths | `DRM_IOCTL_NOUVEAU_GET_ZCULL_INFO` plus non-GSP GF100..GM2xx geometry and r535/r570 GSP backport; `NvZcullInfo` gates the fallback (default on Maxwell 1). |
| `0036` | [`0036-drm-nouveau-uvmm-comp-page.patch`](patches/0036-drm-nouveau-uvmm-comp-page.patch) | `nouveau_uvmm.c` | Rejects a compressed UVMM kind when `select_page_shift()` chose a non-comp-capable page, before `drm_gpuva_map()` registers the mapping. |
| `0037` | [`0037-drm-nouveau-bo-small-comp.patch`](patches/0037-drm-nouveau-bo-small-comp.patch) | `nouveau_bo.c` | Skips a compressed page larger than the BO in `nouveau_bo_alloc()`; compression is cleared and the uncompressed kind maps through a fitting page. |
| `0038` | [`0038-drm-nouveau-comp-page-shift.patch`](patches/0038-drm-nouveau-comp-page-shift.patch) | `nouveau_abi16.c` | Local `NOUVEAU_GETPARAM_NVK_COMP_PAGE_SHIFT` (`0x1001`): largest comp-capable VRAM page shift, `0` if none. |
| `0039` | [`0039-drm-nouveau-clk-telemetry.patch`](patches/0039-drm-nouveau-clk-telemetry.patch) | `nouveau_drm.c`, `include/nvkm/subdev/clk.h`, `nvkm/subdev/clk/base.c`, `nvkm/subdev/clk/gk104.c` | Unprivileged `gpu_clock` (applied cstate, `gpc:`/`mem:` kHz), `gpu_clock_measured` (GPC PLL readback, including the GPCPLL SDM fraction when `EN_SDM` is set), and `gpu_pstate` (`%02x` VBIOS state ID) sysfs nodes. The GPC domain `mdiv` is used generically instead of a chipset check. The VBIOS base/boost csteps are `2143`/`2352 MHz` internal; the governor selects the boost cstep and the integer GPC PLL reads back `1164 MHz`. |
| `0040` | [`0040-drm-nouveau-dynclk-kick.patch`](patches/0040-drm-nouveau-dynclk-kick.patch) | `nouveau_drm.c`, `nouveau_drv.h`, `nouveau_exec.c` | `nouveau_dynclk_kick()` from `DRM_NOUVEAU_EXEC`: immediate sample and a 400 ms top-state hold when parked low. |
| `0041` | [`0041-drm-nouveau-ucopy-ownership.patch`](patches/0041-drm-nouveau-ucopy-ownership.patch) | `nouveau_sched.{c,h}`, `nouveau_exec.c`, `nouveau_uvmm.c` | Transfers the `vmemdup_user()` push/sync buffers to the job (`kvfree()`), dropping the second `kmemdup()` copy per EXEC/VM_BIND. |
| `0042` | [`0042-drm-nouveau-bind-op-array.patch`](patches/0042-drm-nouveau-bind-op-array.patch) | `nouveau_uvmm.{c,h}` | Allocates VM_BIND ops as one `kcalloc()` array and frees it once instead of one `kzalloc()` per op. |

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
  - Custom `config=` (`nvkm_boolopt`/`nvkm_longopt`): `NvDynClkGov` (in-kernel governor, default `true`), `NvDynClkGovUpBusy`, `NvDynClkGovIdleMs`, `NvDynClkGovPollMs`, `NvDynClkGovTempC` (`0006`), `NvFermiMemReclock` (`0010`/`0018`), `NvFermiSynthClocks` (`0010`), `NvFermiVblankSync` (`0012`/`0018`), `NvFermiDiag` (`0011`), `NvFermiMemStep1Only` (`0018` debug flag), `NvPmEnableGating` (upstream, Maxwell 1 BLCG/SLCG in `0031`/`0032`, default `false`)
- **Sysfs / Debugfs / fdinfo telemetry**:
  - `/sys/class/drm/card*/device/{gpu_busy_percent,gpu_busy_detail,gpu_busy_signals,gpu_clock,gpu_clock_measured,gpu_pstate,mem_info_vram_total,mem_info_vram_used}`: [`0006`](patches/0006-drm-nouveau-pmu-busy-telemetry-and-governor.patch), `0039`
  - `/sys/kernel/debug/dri/*/pstate` (`VRAM:` line): [`0002`](patches/0002-drm-nouveau-ttm-vram-accounting-debugfs.patch)
  - `/proc/<pid>/fdinfo/*` (`drm-*-vram`, `drm-*-gtt`): [`0007`](patches/0007-drm-nouveau-drm-show-fdinfo.patch)
- **Kernel version compatibility shims (`6.18..7.3`)**: [`0004`](patches/0004-drm-nouveau-compat-shims.patch) (`nouveau_compat.h`).
- **Hardware research & reverse-engineering corpus**:
  - Primary register / Falcon / `390.157` RM notes: [`docs/RECLOCKING_NOTES.md`](docs/RECLOCKING_NOTES.md)
  - Empirical cross-audit (`nouveau-fix`, 47/47 DDR3 rules, `GF119`, `GDDR5`): [`docs/research/NOUVEAU_FIX_AUDIT_AND_FERMI_FINDINGS.md`](docs/research/NOUVEAU_FIX_AUDIT_AND_FERMI_FINDINGS.md)
  - Specific hardware & crash RCAs: [`GF108_QUADRO600.md`](docs/research/GF108_QUADRO600.md), [`FENCE_SYNC_NULL_DEREF_OOPS.md`](docs/research/FENCE_SYNC_NULL_DEREF_OOPS.md), [`WEDGED_RUNLIST_HANG.md`](docs/research/WEDGED_RUNLIST_HANG.md), [`PCI_UNBIND_ABI16_TEARDOWN.md`](docs/research/PCI_UNBIND_ABI16_TEARDOWN.md), [`NVIDIA_GM108_CLOCK_ALGORITHM.md`](docs/research/NVIDIA_GM108_CLOCK_ALGORITHM.md)
  - Exploratory research (separate from core driver): [`vulkan-on-fermi.md`](docs/research/vulkan-on-fermi.md), [`video-encoding-architecture.md`](docs/research/video-encoding-architecture.md), [`vram-pooling-and-compression.md`](docs/research/vram-pooling-and-compression.md), [`stereoscopic-3d-vision.md`](docs/research/stereoscopic-3d-vision.md)
  - Open tasks & backlog: [`docs/TODO.md`](docs/TODO.md)

---

## 5. Build, Verification & Tooling Workflows

| Task | Command | What It Does |
| :--- | :--- | :--- |
| Rebuild monolithic patch | `make regen-patch` | Regenerates `nouveau.patch` from `patches/series` (stripping `# ` comment headers). |
| Run unit + patch matrix suite | `make check` | Runs `python3 -m unittest testing/test_fermi_golden.py -v` (9 tests incl. `gcc -Werror` `FEXEC_CORE` parity via `testing/test_fermi_fexec_c.c` + VBIOS DB sweep) and `bash testing/test-kernel-matrix.sh --check-series --upstream-matrix`. |
| Compile against installed kernels | `make test-compile` | Runs `bash testing/test-kernel-matrix.sh --compile-installed` across `/usr/lib/modules/*/build`. |
| Apply/build Mesa patches | `make mesa-check` / `make mesa-build` | Applies `mesa/patches/series` to the pinned `mesa-$(VERSION).tar.xz` with `--fuzz=0`, then builds with Meson. |
| Check generation isolation | `python3 tools/nouveau-matrix-builder.py check-isolation` | Ensures non-universal generation patch ranges (`0010..0019`, `0020..0029`, etc.) do not collide on subdev files and apply with `--fuzz=0`. |
| Prepare build tree | `make src-prep` | Extracts `nouveau-source.tar.gz` and applies `patches/series` into `build/nouveau-source` + `build/nouveau-dkms-$(VERSION)`. |
| Install via DKMS | `sudo make dkms-install` | Installs prepared sources + modprobe config and runs `dkms install nouveau-dkms/$(VERSION) --force` for all kernels. |
| Collect hardware telemetry | `sudo python3 tools/nouveau-fermi-diag.py` | Dumps PCI IDs, VBIOS BIT tables (`P`, `M`, `U`, `C`, `d`), and live MMIO regs into `nouveau_fermi_diag_report.md`. |
| Sniff / trace NVIDIA reclock | `sudo python3 tools/sniff-memory-reclock.py` / [`run-mmiotrace.sh`](tools/run-mmiotrace.sh) | Captures idle vs 3D BAR0 register diffs or kernel `mmiotrace` + `demmt`/`demmio` decode; decode PMU scripts with [`decode-pmu-memx.py`](tools/decode-pmu-memx.py) or RM disassembly with [`extract-nv6997-writes.py`](tools/extract-nv6997-writes.py). |
| Reload module / live PCIe fix | `./dev-reload.sh` / [`tools/reload_nouveau.sh`](tools/reload_nouveau.sh) / [`tools/nouveau-pcie-live-recovery.sh`](tools/nouveau-pcie-live-recovery.sh) | Rebuilds/reloads `nouveau.ko` (optionally stopping/restarting DM via `-d`), or restores cleared PCIe BARs/MSI after ASPM hot link resets. |

---

## 6. Known Documentation & Codebase Quirks to Watch

- [`README.md`](README.md) still mentions `patches/0001..0013` in its Key Features bullets and shows `NvFermiVblankSync=1` as a top-level `module_param` in its snippet, whereas `NvFermiVblankSync` is actually a `config=` option (`nvkm_boolopt`, default `true` in `0012`/`0018`), and the live queue is `0001..0019` plus `0030..0042`.
- [`packaging/arch/README.md`](packaging/arch/README.md) references `nouveau-dkms.install`, though [`PKGBUILD`](PKGBUILD) only lists `nouveau-source.tar.gz`, `nouveau.patch`, `dkms.conf`, `nouveau.conf`, and `nouveau-load.conf` in `source=`.
- [`docs/TODO.md`](docs/TODO.md) keeps an item-by-item roadmap (`v1.0`..`v3.1.0-rc10`); check before claiming or re-implementing work already landed in `0006`–`0019`.
