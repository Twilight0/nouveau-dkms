# Fermi Memory & Clock Reclocking Triage Reference

Exhaustive variable, VBIOS field, C symbol, MMIO hex register, and bitmask map for triaging `nouveau-dkms` memory and core reclocking issues (`GF100`..`GF119`).

---

## 1. Fast Symptom-to-Register Triage Matrix

| Symptom / Failure Mode | First `dmesg` / Runtime Signals | Variables & Registers to Check Immediately | Relevant Code / Patch |
| :--- | :--- | :--- | :--- |
| Memory never reclocks / skipped silently | `DDR3: no PDAEMON PMU`, stays at boot clock | `NvFermiMemReclock` (`clk/base.c`), `device->pmu`, `device->chipset` (`>= 0xd0`), `ram->base.type == NVKM_RAM_TYPE_DDR3` | [`0010`](../patches/0010-drm-nouveau-fermi-core-shader-pstates.patch), [`0018`](../patches/0018-drm-nouveau-fermi-generic-vbios-ddr3-fexec.patch) |
| Falcon timeout or error code (`SCRATCH2` / `SCRATCH3`) | `SCRATCH2=DEADxxxx`, `UC=`, `PC=`, `ST=` | `0x10a080` (`SCRATCH2`/`SCRATCH0` status: `0xE1EC0001` OK, `0xDEAD0020` pre-block PLL wait, `0xDEAD0108` in-block timeout, `0xDEAD07A0` MMIO port timeout), `0x10a084` (`SCRATCH3` holds failing DMEM PC `0x1000+` when hung), `0x10a100` (`UC_CTRL`), `0x10aff0` (`PC`) | [`build-fexec-interp.py`](../tools/build-fexec-interp.py), [`0012`](../patches/0012-drm-nouveau-fermi-resident-falcon-ddr3-vblank.patch), [`0018`](../patches/0018-drm-nouveau-fermi-generic-vbios-ddr3-fexec.patch) |
| `PRIVRING` fault on `0x10a...` or `0x132...` | `MMIO read FAULT at ... [ PRIVRING ]` | Chipset `FORBIDDEN_REGS`: `GF108` (`0xc1`) lacks `0x132020/24` & `0x10fe20/24`; `GF119` (`0xd9`) lacks `0x10fe20/24`, `0x100b0c`, `0x10f604`, `0x611200`; `GF106` (`0xc3`) lacks `0x132020/24`; cold unlock uses `0x10a048/090/600..610` | [`0011`](../patches/0011-drm-nouveau-fermi-pdaemon-fuc3-bootstrap.patch), [`0018`](../patches/0018-drm-nouveau-fermi-generic-vbios-ddr3-fexec.patch), [`test_fermi_golden.py`](../testing/test_fermi_golden.py) |
| Wrong MCLK readback after transition | `readback X kHz != target Y kHz`, `0` kHz | `0x137360[0]` (mdiv bypass), `0x1373f0[1]` (PLL select), `0x132000` (`IDDQ` bit 1), `0x132004` (`P<<16 \| N<<8 \| M`), `0x132020`/`0x10fe20`, `0x137310` (`GF108` mdiv), `0x137320`/`0x137330` | `clk/gf100.c` (`0018`), `gf100_ram_calc_ddr3_step()` |
| Instant hang / `0xffffffff` BAR / GNOME crash | Display freeze, `timer stalled`, `g84_bar_flush` | `disp_reg` (`0x62c000` `NVD0`/`>=0xd0` vs `0x611200` `Evo`), `fb_block` (`0x001620`, `0x0026f0`), `0x10f808` & `0x10f830` (`GF119` bits `1-2 = 0`), `0x10f60c[28]`, `0x1373f8[2]`, two-step `from_cold_bypass` (`<=450 -> >450 MHz`), `fermi_prog_mask` XBAR/MCLK order | [`0010`](../patches/0010-drm-nouveau-fermi-core-shader-pstates.patch), [`0018`](../patches/0018-drm-nouveau-fermi-generic-vbios-ddr3-fexec.patch) |
| VRAM corruption above `750 MHz` | `RT_WIDTH_OVERRUN`, screen artifacts, bad pixels | Per-partition FBPA `0x110000 + i*0x1000 + {0x620,0x628,0x630}` nibble bit-1 (`& ~0x22222222U`), `MR1` (`0x10f304`) `ODT`/`DLLoff`, `sddr3.c` odd `WR` (`9/11/13`), `PRE_PHY` (`0x10f400..468` + `0x001548`) | [`0018`](../patches/0018-drm-nouveau-fermi-generic-vbios-ddr3-fexec.patch), [`NOUVEAU_FIX_AUDIT_AND_FERMI_FINDINGS.md`](research/NOUVEAU_FIX_AUDIT_AND_FERMI_FINDINGS.md) |
| Active-display `GF119` (`NVD0`) black screen / `PDISP` freeze after MCLK switch | `drm: base-0: timeout`, `core notifier timeout`, `ch 5/1/core fini` while system stays alive & VRAM intact | **Never sleep in `gf100_ram_wait_vblank()` inside split-pass clocks (`ret1`->`mem`->`ret2`) or hold `0x610700[0]` on `>= 0xd0`**; keep in-Falcon `0x62c000=0x03030000 -> 0x03030300`; move `0x10f468..444` & guarded `0x10f050` RMW to host PRE/POST (no in-Falcon `0x001548` or blind `0x10f050`) | [`0010`](../patches/0010-drm-nouveau-fermi-core-shader-pstates.patch), [`0018`](../patches/0018-drm-nouveau-fermi-generic-vbios-ddr3-fexec.patch) (`v3.1.1`) |
| Screen flash / stutter during MCLK change | Flash on `07 <-> 0f`, bottom scanline tear | `NvFermiVblankSync` (`< 0xd0` only), `0x610050` vs `0x612004`, `0x610ae8/f0/f8` vs `0x640414/1c/20/50`, `0x616340`, `vdisplay - 4` threshold (`< 0xd0`), `0x001548` PHY latch (`< 0xd0`). On `GF119` (`>= 0xd0`), `v3.1.1` skips VBlank sleep inside `fexec_run` (brief single-frame blink tradeoff); future zero-blink sync must run *before* `nvkm_clk_fermi_prog()` splits clocks. | [`0018`](../patches/0018-drm-nouveau-fermi-generic-vbios-ddr3-fexec.patch) (`gf100_ram_wait_vblank`) |
| Core / GPC / SYS mux lockup under 3D load | `mux X stuck on PLL (0x137100=...)`, PGRAPH hang | `0x020004` (`ctrl1 & ~0x1ff`), `0x020160/80/a0` (`GPC`), `0x020164/84/a4` (`SYS`), `0x020130[11:8]` & `0x020144[7]` settle delay, `0x137000 + idx*0x20` (`ENB_LCKDET` bit `0x10` must stay 0) | [`0010`](../patches/0010-drm-nouveau-fermi-core-shader-pstates.patch) (`clk/gf100.c`) |
| Cold-chip crash / undervolt on desktop or mobile | Crash when cold (`0f` or `07` before warm-up) | BIT `'P'` `v0x40` byte `+0x0e` (cold VID) & `+0x10` (`°C` threshold, `+5 °C` hysteresis in `nvkm_clk_vc_hot`), `GF106` (`0xc3`) `0x67` clamp on `0f`, `195 us` VRM settle in `volt/base.c` | [`0010`](../patches/0010-drm-nouveau-fermi-core-shader-pstates.patch), [`0013`](../patches/0013-drm-nouveau-fermi-ddr3-board-gate-and-0f-clamp.patch) |

---

## 2. Exhaustive MMIO Register Map (Sorted by Hex Address)

Note: On Fermi, `0x10f000..0x10ffff` is **write-only broadcast** to active FBPA partitions; host **reads** must target unicast active partition `fbpa_base = 0x110000 + __ffs(fbpa_mask) * 0x1000` (stride `0x1000`).

### 2.1 Host Gate, Reset, Thermal, Strap & PCIe Control (`0x000200` .. `0x101000`)

| Address | Name / Role | Bits / Expected Hex Values | Where Used |
| :--- | :--- | :--- | :--- |
| `0x000200` | `PMC_ENABLE` | Bit `13` (`0x00002000`): toggle `0`->`1` resets PDAEMON (refused if `mclk > 450 MHz`). | `0012`/`0018` (`ramgf100.c`) |
| `0x001548` | DDR3 PHY Commit Latch / Host Flag (`<0xd0` only) | `0x00000102` -> `0x80000102` (`PRE_PHY`); `0x00000101` -> `0x80000101` (post-block latch). **Omitted on `GF119` (`>=0xd0`)** (`v3.1.1`). | `0018` (`fexec_emit_phy`) |
| `0x001620` | Engine-to-FB Gate 0 | Block clears `0x0aa2` then `0x0001` (`& ~0xa2` wait / `0xfffff55d`, `0xfffffffe`); unblock sets `0x1` then `0xaa2`. | `tools/build-fexec-interp.py` (`fexec_interp.inc`) |
| `0x0026f0` | Engine-to-FB Gate 1 | Block clears bit `0` (`& 0xfffffffe`); unblock sets `0x1`. | `tools/build-fexec-interp.py` (`fexec_interp.inc`) |
| `0x00e114`, `0x00e118` | Fan PWM divs / duty (`+ id*8`) | Mask readback `& 0x7fffffff` (clears pending bit 31 update trigger). | `0009` (`therm/nv50.c`, `gf119.c`) |
| `0x00e9e0` | Domain 7 `DISPCLK` | Bit `31` (`0x80000000`) enable; bits `5:0` (`0x3f`) divider `a` (`sppll0 * 2 / (a + 2)`). | `0010` (`clk/gf100.c`) |
| `0x020004` | `PTHERM` Thermal Ctrl1 | Save boot val; clear low 9 bits (`ctrl1 & ~0x1ffU`) around `GPC`/`SYS` mux switch, then restore. | `0010` (`gf100_therm_enter/leave`) |
| `0x020130`, `0x020144` | `PTHERM` VBIOS DI/DT Delay Config | `b1 = (rd32(0x020130) >> 8) & 0xf`; `bit7 = (rd32(0x020144) & 0x80) ? 1 : 0`. Computes deterministic `2000..300000 ns` settle wait (never poll `0x0201e0`). | `0010` (`gf100_therm_wait_ns`) |
| `0x020160`, `0x020164` | `FSRM_2` / Idle Slowdown (`GPC` `+0`, `SYS` `+4`) | `(code << 16) \| 0x80 \| code`; restore `fs_boot` on leave. | `0010` (`gf100_therm_enter/leave`) |
| `0x020180`, `0x020184` | `FSRM_3` / Commanded Slowdown | `code`: `0x2` (`/2`), `0xa` (`/6`), `0xe` (`/8`); chip-dependent via `gf100_therm_code()`. | `0010` (`gf100_therm_code`) |
| `0x0201a0`, `0x0201a4` | `FSRM_4` / Idle Trigger Mask | `0x00004040` during mux switch; restore `fs_boot` on leave. | `0010` |
| `0x02241c`, `0x088460`, `0x088088` | PCIe Gen1/Gen2 Cap/Control/Status | `0x02241c`: bit 0 Gen2 cap, bit 7 `5.0 GT/s`; `0x088460`: `[5:4]` `0x10`/`0x20` + bit `0` retrain; `0x088088`: `[19:16]` status. | `0010` / `RECLOCKING_NOTES.md` §8.4 |
| `0x022438`, `0x022554`, `0x17e8dc` | FBP Count / Disable Mask / L2 Slices | `act = rd(0x022438) - hweight32(rd(0x022554))`; `slices = rd(0x17e8dc) >> 28`. Determines XBAR-vs-MCLK order (`act == 1 && slices >= 2`). | `0010` (`nvkm_clk_fermi_xbar_outer`) |
| `0x02243c`, `0x022550` | FBPA Count & Disable Floor Mask | `fbpa_mask = ((1U << rd(0x02243c)) - 1) & ~rd(0x022550)`. Selects `fbpa_base` & `0x137370`/`0x1373f8` bits. | `0018` (`ramgf100.c`) |
| `0x100b0c` | FB/Host Timing Control (`<0xd0` only) | `0x00080012` inside FB block; `0x00080028` post-unblock. **FORBIDDEN on `GF119` (`0xd9`)**. | `0018` (`gf100_ddr3_build_script`) |
| `0x100c00` | FB Config Mirror (`<0xd0` / `>=0xd0`) | Preserves bits; sets `0x00090000` if `<0xd0`; bit `27` (`0x08000000`) mirrors `ramcfg_10_02_01`; `[8:6]` (`0x1c0`) mirrors `timing_10_24 & 7` (`t24 << 6`). | `0018` (`gf100_ddr3_build_script`) |
| `0x101000` | PEXTDEV Boot Strap | `(rd(0x101000) & 0x3c) >> 2` -> RAMCFG strap index. | `0015` / `nvbios_ramcfg_index` |

### 2.2 PDAEMON / PMU Falcon & Mailbox (`0x10a000` .. `0x10aff0`)

| Address | Name / Role | Bits / Expected Hex Values | Where Used |
| :--- | :--- | :--- | :--- |
| `0x10a004`, `0x10a010`, `0x10a014`, `0x10a01c` | Intr Ack / Enable / Disable / Routing | Unlock: `0x10a014 = 0xffff`, `0x10a01c = 0xff81ff52`, `0x10a010 = 0xf3`, ack `0x10a004 = 0x8`. | `0011` (`gt215.c`), `0012` |
| `0x10a048`, `0x10a090` | `ACCESS_EN` / `UNK090` | Set bit `0` (`0x00000001`) on `0x10a048` and bit `16` (`0x00010000`) on `0x10a090` after PMC reset to unlock host I/O. | `0011`, `0012` |
| `0x10a050`, `0x10a054`, `0x10a058`, `0x10a47c` | `CURCTX` / `NXTCTX` / `CTXACK` / `CHANNEL_SETUP` | Live VBIOS channel (`& 0x40000000`) saved pre-reset and reloaded via `0x10a47c` + `0x10a058 = 2`. | `0011` (`gt215.c`) |
| `0x10a080` (`SCRATCH2` / `SCRATCH0`) | Resident `fexec` Status / Result Mailbox | Host clears to `0` before trigger. Falcon writes **`0xE1EC0001`** (ready/done), **`0xDEAD0020`** (pre-block PLL lock timeout), **`0xDEAD0108`** (in-block timeout, FB unblocked), **`0xDEAD07A0`** (MMIO port `0x07a0` timeout). Probe loop writes/reads `0x0000000a`. | `0012`, `0018`, `build-fexec-interp.py` |
| `0x10a084` (`SCRATCH3`) | Resident `fexec` Command / Live DMEM PC | Host writes cmd (`0` = probe, `1` = run DMEM `0x1000`). While executing, interpreter writes current DMEM cursor (`0x1000+`) to `SCRATCH3`, and clears `SCRATCH3 = 0` on completion/error. | `0018`, `build-fexec-interp.py` |
| `0x10a100`, `0x10a104`, `0x10a10c`, `0x10a128`, `0x10aff0` | `UC_CTRL` / `START` / `ENTRY` / `UC_STATUS` / `PC` | `0x10a10c`: bit `1..2` (`0x6`) scrub active; start writes `0x10a10c=0`, `0x10a104=0`, `0x10a100=2`; bit `4` (`0x10`) = `STOPPED`; `0x10a128 & 2` = ctxsw idle. | `0011`, `0012` |
| `0x10a180`, `0x10a184`, `0x10a188` | IMEM Auto-Inc / Data / Tag | `0x10a180 & 0x80000000` scrubber busy; upload writes `0x01000000`, `0x10a188 = page`, 64 words/page (`total_words` padded!) to `0x10a184`. | `0012` (`fexec_upload`) |
| `0x10a1c0`, `0x10a1c4` | DMEM Auto-Inc (`0x01000000 \| off`) & Data | `fexec_dmem_upload()` uploads `fexec_script.buf[]` at DMEM **`0x1000`**. | `0018` (`fexec_dmem_upload`) |
| `0x10a4a0`, `0x10a4b0`, `0x10a4c8`, `0x10a4cc`, `0x10a580` | PMU `FIFO_PUT` / `TAIL` / `RFIFO_PUT` / `RFIFO_GET` / `MUTEX` | `0x10a580` guarded `< NV_C0` (faults on Fermi). `0x10a4a0` probed `0x0a` before FW upload. | `0011` (`gt215.c`) |
| `0x10a504 + i*0x10`, `+8`, `+c` | `PPWR` Engine Busyness (`i=0..4`) | Slot 0 ref `ALWAYS` (`ctrl \|= 3`), slots `1..4` `BUSY` (`ctrl \|= 2`) masks: `0x1` GR, `0x80` FB, `0x70` VDEC, `0x180000` CE. 31-bit counters (`& 0x7fffffff`). | `0006` (`nouveau_drm.c`) |
| `0x10a600..0x10a610` | `MEMIF.PORT[0..4]` | Unlock writes `0, 0, 4, 5, 6`. | `0011`, `0012` |

Note on Falcon I/O port shifts in `fexec_interp.inc` (`build-fexec-interp.py`):
- **`fexec_interp_fuc3`** (`GF100..GF116` + `GF108`): Falcon I/O instructions shift port `<< 6`.
- **`fexec_interp_fuc4`** (`GF119`): unshifted port addressing.
- Internal Falcon I/O ports: `SCRATCH2=0x0080`, `SCRATCH3=0x0084`, `MMIO_ADDR=0x07A0`, `MMIO_DATA=0x07A4`, `MMIO_CTRL=0x07AC` (`0x10001` read, `0x100f2` write, poll `& 0x7000 == 0`), `OUTPUT=0x07C0`, `OUTPUT_SET=0x07E0`, `OUTPUT_CLR=0x07E4` (`0x4` = `FB_PAUSE`).

### 2.3 FBPA (`0x10f000` Write-Broadcast / `0x110000+i*0x1000` Read & Per-Partition), PHY, Timing, MRS

| Address | Role | Exact Construction / Values in `0018` | Triage Notes |
| :--- | :--- | :--- | :--- |
| `0x10f050` | PFB Broadcast Control | `<0xd0`: `0xff000450` (low) / `0xff001050` (high) at script end. **`>=0xd0` (`GF119`): host PRE/POST RMW of bits `0x1400` ONLY if already nonzero** (untouched on Sony 410M where boot `cur & 0x1400 == 0`). | Never blindly overwrite on `GF119`. |
| `0x10f090`, `0x10f210` | Self-Refresh Enter / Exit | Enter: `0x10f210=0`, `0x10f310=1` (x2), `1000 ns`, `0x10f090=0x60` -> `0xc000007e`. Exit: `0x10f090=0x4000007f`, `0x10f210=0x80000000`. | Runs only under `FEXEC_OP_BLOCK`. |
| `0x10f200` | FBPA Config / Refresh Enable | Bit `11` (`0x0800`) cleared in block (`cur_200 & ~0x800`), restored `new_200` then `\| 0x800` post-unblock. Bit `12` (`0x1000`) = `!ramcfg_10_02_08` (`en_cl`); clears bit `11..12` via `& ~0x1800`. | Tracked by `*out_200`. |
| `0x10f224` | Arbiter / Misc Timing | `(cur_224 & 0xffe0ffff) \| ((timing_10_18 & 0x1f) << 16)` | `tb[0x12]` |
| `0x10f290` | `TIMING_0` (`RP`, `RAS`, `RFC`, `RC`) | `(cur_290 & 0x80000000) \| (RP&0x7f)<<24 \| (RAS&0x7f)<<17 \| (RFC&0xff)<<8 \| RC`. Pre-updated before self-refresh if `timing_10_RFC` > current `[16:8]`. | Note pre-refresh RFC bump (`0018`). |
| `0x10f294` | `TIMING_1` (`RCDWR`, `RCDRD`, `CWL`, `CL`) | `(cur_294 & 0xfc000000) \| (RCDWR&0x3f)<<20 \| (RCDRD&0x3f)<<14 \| (CWL&0x7f)<<7 \| (cl&0x7f)` where `cl = ramcfg_DLLoff ? CL-1 : CL`. | Note `CL-1` rule when `DLLoff==1`. |
| `0x10f298` | `TIMING_2` (`WR`, `WTR`) | `(cur_298 & 0xff808011) \| 0x11 \| (WR&0x7f)<<16 \| (WTR&0x7f)<<8` | Low nibble `0x11` fixed. |
| `0x10f29c` | `TIMING_3` (`t20`, `t21`, `t13`) | `(cur_29c & 0xfffe0000) \| (t20&0xff)<<9 \| (t21&0xf)<<5 \| (t13&0x1f)` | `tb[0x14/15/0d]`. |
| `0x10f2a0` | `TIMING_4` (`RRD`) | `(cur_2a0 & 0xffe07fff) \| ((RRD & 0x3f) << 15)` | `tb[0x0c]`. |
| `0x10f300` | DDR3 `MR0` | Bit `8` (`0x100`) DLL reset pulsed twice; computed by `nvkm_sddr3_calc()` (`WR` `[11:9]`, `CL` `[6:4],[2]`). | Keep bit `8` cleared on final write. |
| `0x10f304` | DDR3 `MR1` (`ODT` + `DLLoff`) | Set bit `0` pre-block when `ramcfg_DLLoff`; clear bit `0` post-MPLL when `!ramcfg_DLLoff`; write `mr[1]` if `!= cur_mr1`. | `sddr3.c` encodes `ODT` `[9,6,2]` + `DLLoff` `[0]`. |
| `0x10f310`, `0x10f314` | FB MRS / Refresh Strobes | `0x10f314 = 1`, `0x10f310 = 1` (x2) before entering self-refresh. | Always paired around `0x10f210`. |
| `0x10f320` | DDR3 `MR2` (`CWL`) | `(mr[2] & 0x38) \| 0x00200080U` | `[5:3]` = `CWL` via `sddr3.c`. |
| `0x10f400`, `0x10f410`, `0x10f420`, `0x10f430`, `0x10f440`, `0x10f444`, `0x10f468` | DDR3 PHY (`rammap v0x10`) | Unpacked by `gf100_ddr3_phy_unpack_raw()` from `rm_05` (`+0x05` u32) and `rm_09..rm_0b`: `468` (`0x1ff` + `[17:9]<<12`), `420` (`[18]`), `430` (`[19]`), `400` (`[24:20]`), `410` (`[25]<<9`), `440` (`rm_09<<16 \| rm_0b<<8`), `444` (`rm_0a<<8 \| [27]<<7 \| [26]<<5`). | `<0xd0`: in-Falcon `PRE_PHY`/`POST_PHY` + `0x001548`; **`>=0xd0` (`GF119`): host PRE/POST `gf100_ddr3_host_phy_write()` (no `0x001548`)**. |
| `0x10f604` | FBPA Config (`<0xd0` only) | `(cur_604 & ~0xf1000000) \| (ramcfg_10_02_20 ? 0xf0000000:0) \| (en_r9 ? 0x01000000:0)`. **Skipped on `>=0xd0` (`GF119`)**. | `FORBIDDEN` on `0xd9`. |
| `0x10f60c` | FBPA Config (`>=0xd0` conditional) | `(cur_60c & ~0x10000000) \| (f60c_28 ? 0x10000000 : 0)`. Written on `>=0xd0` if changed; `<0xd0` reads `cur_60c[28]`. | `GF119` sets bit `28` on `is_high`. |
| `0x10f610`, `0x10f614` | FBPA Config / Drive Timing | `614`: bit `8` = `ramcfg_10_02_01`; `610`: bit `8` = `ramcfg_10_02_02`; both set `[30:28] = timing_10_24 & 7`. | Mirrors `[30:28]` into `0x100c00[8:6]`. |
| `0x10f618` | Strap Nibbles (`rm +0x03`) | `0x11111111U * ramcfg_10_03_0f` (written only if `lo_b3 != hi_b3`). | `tb`/`ramcfg[3]&0xf`. |
| `0x10f658`, `0x10f660`, `0x10f668` | Low-Band / Numeric Delays | `658`: `0` when `is_high`; when `!is_high`, `rm_06<<16 \| rm_05<<8 \| rm_05` (or `boot_f658`). `660`: `rm_08<<8 \| rm_07` (else `0x1010`). `668`: if `en_668`, `0x80000000 \| r09_f0<<20 \| r03_0f<<16 \| r09_0f` in `!is_high` and clear bit `31` in `is_high`. | `ramcfg_10_03/05..09`. |
| `0x10f808` | FBIO Control / VBIOS Bitfields | `>=0xd0`: `(cur_808 & ~0x5ef20024) \| 0x20000 \| ... \| (!is_high ? 0x20 : 0)`. `<0xd0`: driven by `f60c_28`, `en_r9`, `en_cl`, `en_c4`; bit `30` (`0x40000000`) staged on rise & cleared at end on downclock. | Tracked by `*out_808`. |
| `0x10f824` | PHY DLL Feedback Divider | `(cur_824 & 0xffff0000)` + low nibble: pre-block `0x7867`/`0x1867`; inside block low=`0x7867`, high=`0x1867`; post-unblock high=`0x1e67`, low/cold=`0x79e7`. | Also check `[14:13]` notes in §2.2 of audit. |
| `0x10f830` | FBIO DLL Reset & Mode | `<0xd0`: `freq <= 500000` -> `0x00000017`, `freq > 500000` -> `0x00000011` (pre-writes `0x17` when `!is_high \|\| cur > 500000`). **`>=0xd0` (`GF119`): always `0x00000011`**. Strobe `r830 \| 0x01000000` -> `r830`. | Bits `1-2` must stay 0 on `GF119`! |
| `0x10f870` | `r0d` Nibble Pattern | `0x11111111U * tgt_r0d` (emitted if `lo_r0d != hi_r0d \|\| tgt_r0d != 0`). | From `ramcfg +0x0d & 0xf`. |
| `0x10f874` | DLL/Timing Range Flag | `(freq <= 750000 \|\| !is_high) ? 0x04000000 : 0x00000000` (bit 26). | Follows GT21x `750 MHz` threshold. |
| `0x10f910`, `0x10f914` | Training / Auto-Delay Mode | `is_high ? 0x00002000 : 0x00000000` (bit 13). | **Never read `0x10f918..6c`!** |
| `0x10fe20`, `0x10fe24` | Secondary MPLL REFPLL (`has_refpll`) | Used only when `has_refpll` (`chipset != 0xc1 && chipset < 0xd0`). Writes `0x20030000` -> `0x20030001` -> wait `0x137390[17]` -> `0x20030005` (clearing bit 1 `IDDQ` first if set). | **FORBIDDEN on `0xc1` (`GF108`) and `0xd9` (`GF119`)**. |
| `0x110000 + i*0x1000 + {0x620,0x628,0x630}` | Unicast Per-Partition FBPA Line Regs | In `is_high` (`>450 MHz`): `& ~0x22222222U` above `750 MHz`, `\| 0x22222222U` at `451..750 MHz` on every active partition in `fbpa_mask`. | Fixes `GT 540M`/`GT 630M`/`410M` & mid-band boards. |

### 2.4 PLLs, Dividers, Clock Muxes & Counters (`0x132000` .. `0x1373f8`)

| Address | Role | Bits / Expected Hex Values | Where Used |
| :--- | :--- | :--- | :--- |
| `0x132000` | `MEMPLL_CTRL` | Pre-clear `IDDQ` (`bit 1 = 0x2`) if set; set base `0x18030000` (`0x18010000` on cold bypass), write `ctrl \| 1`, wait `0x137390 & 2`. | `0018` |
| `0x132004` | `MEMPLL_COEFF` | `((u32)P << 16) \| ((u32)N1 << 8) \| (u32)M1` (Fermi does NOT OR bit 28 on MCLK PLL). | `0018` / `GF108_QUADRO600.md` §8 |
| `0x132018` | `MEMPLL` Misc / SDM | Before MPLL retune (`!is_high \|\| from_high`): `0x00001000` (clears bit 14); after lock: `is_high ? ((freq <= 750000) ? 0x10005000 : 0x00005000) : 0x10001000`; end low: `0x10001000`. | `0018` |
| `0x132020`, `0x132024` | Alt MPLL REFPLL (`GF119` `>=0xd0`) | Base `(cur_2020 & ~7) \| 0x20010000`, coeff `(rP<<16)\|(rN<<8)\|rM`, wait `0x137390[17]`, set `base \| 5`. | **FORBIDDEN on `0xc1` (`GF108`) & `0xc3` (`GF106`)**! |
| `0x137000 + idx*0x20` | Core Engine PLLs (`+0` ctrl, `+4` coeff) | `gf100_clk_prog_2()`: NEVER set `ENB_LCKDET` (`0x10`) after lock; lock wait bit `0x20000`; sync bit `0x4`. `0x137040` = `XBAR2CLK` PLL. | `0010` (`clk/gf100.c`) |
| `0x137100` | Engine Clock Mux Select | Clear `(1 << idx)` to bypass (`prog_1`, wrapped in `PTHERM` slowdown + 3 retries), set `info->ssel` for PLL (`prog_3`). Bit `1` = `LTC2CLK` (skip on `GF119`). | `0010` (`clk/gf100.c`) |
| `0x137180`, `0x137270` | `GF108` `HUB2CLK` Alt Switch | Routes `XBAR2CLK` PLL to `HUB2CLK`: `0x137180` `(src0 & ~0x07000103) \| 0x07000002`, post-div `0x137270` `(post0 & ~0x3f) \| 0x80000000 \| a`. Verified via `0x1373b0` src `1`. | `0010` (`gf100_hub01_alt_apply`) |
| `0x137250 + idx*4` | Core Post-Dividers (`& 0x3f3f`) | Wrapped in `PTHERM` slowdown when `idx == 0 \|\| idx == 7`. On downshift (`!ssel`), `gf100_clk_prog_1()` pre-writes `0x13726c`/`0x137270` (`SYS2CLK`/`HUB2CLK`) before clearing `0x137100` to prevent transient 1620 MHz spikes (`v3.1.1`). | `0010` (`gf100_clk_prog_1`/`prog_4`) |
| `0x137300`, `0x137310` | MCLK `mdiv` Ctrl & Div | `0x137300 = 0x103`; on `GF108` (`0xc1`) rise from low: `0x137310 = (cur_310 & 0xffff0000) \| 0x0608`. | `0018` |
| `0x137320`, `0x137330` | MPLL Ref Ctrl & Div (`mpllsrcref`) | `0x137320 = 0x103`; `0x137330 = 0x81200600` (`has_refpll`) else `0x81200606`. | `0018` (`fexec_emit_refpll_core`) |
| `0x137360` | Memory Clock Mux (`mdiv` vs `MPLL`) | Bit `0`: `1` = on bypass (`on_bypass`). `r360_hi`/`r360_lo`: `1`/`0` if `uses_refpll` (`chipset != 0xc1`, incl. `GF119`), else `3`/`2` (`GF108`). | `0018` |
| `0x137370`, `0x137380` | FBPA Clock / Sync Gates | `0x137370 = fbpa_mask`, `0x137380 = 1` (zeroed around MPLL retune). | `0018` |
| `0x137390` | MPLL / REFPLL Lock Status | Wait mask `0x00000002` (MPLL), `0x00020000` (REFPLL). | `0018` |
| `0x1373b0/b4` | Hardware Freq Counter | `gf100_meas_khz(device, 0x1373b0, src)`: `1 = HUB2CLK`, verified `27000 * count / (8191+4)`. | `0010` (`clk/gf100.c`) |
| `0x1373ec` | Unknown FB/Clock Ctrl | Set `[17:16] = 2` (`0x20000`) when `is_high && !from_high && en_c4`; clear `& ~0x30000` if `!en_c4`. | `0018` |
| `0x1373f0` | MCLK Readback Source Flag | `!(rd(0x137360) & 1) \|\| (rd(0x1373f0) & 2)` -> reads `nv_clk_src_mpll` else `nv_clk_src_mdiv`. | `0018` (`clk/gf100.c`) |
| `0x1373f8` | Per-FBPA Bit-Pair Mask | Sets/clears `f3f8_bits` (`BIT(2*i)` per active FBPA) from `ramcfg_10_02_01`. **`GF119` (`>=0xd0`) forces `\|= 0x4` (bit 2)**. | `0018` |

### 2.5 Display VBlank & ISO Pause Registers (`0x610050` .. `0x640450`)

| Address | Generation | Meaning / Calculation | Where Used |
| :--- | :--- | :--- | :--- |
| `0x611200` / `0x62c000` | `<0xd0` (`Evo`) / `>=0xd0` (`NVD0`) | ISO Pause/Unpause inside `fexec`: `0x611200` (`0x3300` -> `0x3330`, before `BLOCK`); `0x62c000` (`0x03030000` right after `BLOCK` -> `0x03030300` right after `UNBLOCK`). Skipped if `!has_disp \|\| is_muxless`. | `0018` (`gf100_ddr3_build_script`) |
| `0x610050` | `<0xd0` (`max_heads = 2`) | Active head mask (`heads & (2 << (head << 3))`). | `0018` (`gf100_ram_read_head_timing`) |
| `0x610ae8` / `ae0+state` (`+0x540*h`) | `<0xd0` | `>> 16`: `vblanke` (`ae8`), `vblanks` (`af0`), `vtotal` (`af8`). | `0018` (`gf100_ram_read_head_timing`) |
| `0x612004`, `0x640414/1c/20/50` | `>=0xd0` (`NVD0`, `max_heads = 4`, `+0x300*h`) | Active heads `rd(0x612004) & 0xf` (`BIT(h)`); `640450` active hz; `640414>>16` `vtotal`; `64041c>>16` `vblanke`; `640420>>16` `vblanks`. | `0018` (`gf100_ram_read_head_timing`) |
| `0x616340 + head*0x800` | `GF100..GF116` (`<0xd0`) | `vline = rd32(...) & 0xffff` (current raster line for `gf100_ram_calc_vpos`). Trigger fires at `vdisplay - 4` (`<0xd0`); skipped on `>=0xd0` inside `gf100_ram_wait_vblank()` so `GF119` never sleeps 10–16 ms inside split-pass clocks. | `0012`/`0018` |

---

## 3. VBIOS Table Offsets -> C Struct Variables -> Register Targets

### 3.1 `struct fexec_ddr3_input` & `struct gf100_ddr3_phy` ([`0018`](../patches/0018-drm-nouveau-fermi-generic-vbios-ddr3-fexec.patch))

| VBIOS Source (`nvbios_*`) | C Field in `fexec_ddr3_input` / `phy` | Bit Extraction / Meaning | Destination MMIO Register(s) |
| :--- | :--- | :--- | :--- |
| `rammap +0x05` (u32) | `phy.r468/420/430/400/410/444` (`rm_05`) | Bits `[8:0]`, `[17:9]<<12`, `[18]`, `[19]`, `[24:20]`, `[25]<<9`, `[27]<<7`, `[26]<<5` (boot RMW). | `0x10f468`, `0x10f420`, `0x10f430`, `0x10f400`, `0x10f410`, `0x10f444` |
| `rammap +0x09/+0x0a/+0x0b` | `phy.r440`, `phy.r444` (`rm_09/0a/0b`) | `(rm_09<<16)\|(rm_0b<<8)` into `0x10f440`; `rm_0a<<8` into `0x10f444`. | `0x10f440`, `0x10f444` |
| `ramcfg +0x01` | `ramcfg_timing` (`0xff` = none) | Index into BIT `timing` (`v0x10`) table. | Selects `timing_10_*` |
| `ramcfg +0x02` bit `0..6` | `ramcfg_10_02_{01,02,04,08,10,20}`, `ramcfg_DLLoff` | `01`: `is_high` check & `614[8]`, `c00[27]`, `3f8`; `02`: `610[8]`; `04`: `!en_r9` (`604[24]`, `808`); `08`: `!en_cl` (`200[12]`, `808`); `10`: `!en_c4` (`3ec`, `808`); `20`: `604[31:28]`; `40`: `DLLoff` (`MR1[0]`, `CL-1`). | `0x10f200`, `0x10f604`, `0x10f610`, `0x10f614`, `0x10f808`, `0x100c00`, `0x1373f8`, `0x1373ec`, `0x10f304`, `0x10f294` |
| `ramcfg +0x03 & 0x0f` | `ramcfg_10_03_0f` (`lo_b3`/`hi_b3`) | Multiplied by `0x11111111U` if `lo_b3 != hi_b3`. | `0x10f618` |
| `ramcfg +0x05/+0x06` | `ramcfg_10_05`, `ramcfg_10_06` | Forces `!is_high` when non-zero; builds low `r658`. | `is_high`, `0x10f658` |
| `ramcfg +0x07/+0x08` | `ramcfg_10_07`, `ramcfg_10_08` | `(0x08 << 8) \| 0x07` (default `0x1010`). | `0x10f660` |
| `ramcfg +0x0d & 0x0f` | `tgt_r0d` (`lo_r0d`/`hi_r0d`) | Multiplied by `0x11111111U` (`0xaaaaaaaa` etc.). | `0x10f870` |
| `timing +0x00..+0x18` | `timing_10_{WR,WTR,CL,RC,RFC,RAS,RP,RCDRD,RCDWR,RRD,13,ODT,18,CWL,20,21,24}` | Exact byte offsets mapped in `test_fermi_golden.py:parse_ramcfg_and_timing` and `sddr3_calc_mrs()`. Note `timing_10_24` (`tb[0x18] & 7`) drives `[30:28]` of `610`/`614` & `[8:6]` of `0x100c00`. | `0x10f224`, `0x10f290..2a0`, `0x10f300/304/320`, `0x10f610/614`, `0x100c00` |
| `perf v0x40` sub `0x05` | `ram->ddr3_lo`, `ram->ddr3_hi` | Min/max non-135 MHz memory clocks discovered in `gf100_ram_init` (`0014`). | `gf100_ram_calc_ddr3_step()` |
| `perf v0x40` `+0x0e/+0x10` | `clk->cold_volt_state` (`0/1/2`) | Cold voltage ID (`+0x0e`) below temp threshold (`+0x10`) with `+5 °C` hysteresis (`0010`). | `nvkm_volt_set_id()` |

---

## 4. Per-Chip Divergence Summary (`GF100`..`GF119`)

| Chipset | `has_refpll` | `disp_reg` | `0x10f604` | `0x10f830` | `0x1373f8[2]` | `0x100b0c` | XBAR vs MCLK Order |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `GF100/104/106/110/114/116` (`<0xd0`, !=`0xc1`) | `true` (`0x10fe20`) | `0x611200` | Written | `0x17`/`0x11` | `ramcfg[2].0` | Written | **Memory outside XBAR** (`fermi_prog_mask`) |
| `GF108` (`0xc1`) | `false` (`0x137320/30`) | `0x611200` | Written | `0x17`/`0x11` | `ramcfg[2].0` | Written | **XBAR outside Memory** (`act==1 && slices>=2`) |
| `GF119` (`0xd9`) | `false` (`0x132020/24`) | `0x62c000` | **Omitted** | **Always `0x11`** | **Always `1`** | **Omitted** | **Memory outside XBAR** (host `0x10f4xx`/guarded `0x10f050`, no `0x001548`, no mid-split VBlank sleep) |
| `GF117` (`0xd7`) | `.pmu = NULL` | Headless | Skipped | Skipped | Skipped | Skipped | DDR3 `fexec` skipped (`no PDAEMON PMU`); core-only |

Per-chip `FORBIDDEN_REGS` enforced by [`testing/test_fermi_golden.py`](../testing/test_fermi_golden.py):
- `0xc1` (`GF108`): `{0x10fe20, 0x10fe24, 0x132020, 0x132024}`
- `0xc3` (`GF106`): `{0x132020, 0x132024}`
- `0xd9` (`GF119`): `{0x10fe20, 0x10fe24, 0x100b0c, 0x10f604, 0x611200}`

---

## 5. Voltage Tables, VMAP/Speedo Binning & Regulator Triage

### 5.1 VBIOS Voltage Table Formats (`nvkm/subdev/bios/volt.c`, `nvkm/subdev/volt/base.c`)

Across the 1,221 Fermi ROMs in `vbios_database`, boards use two GPIO VID table formats (plus `v0x50` PWM on Kepler+):

| Format | Hardware / Pin Layout | Chipset Distribution (`vbios_database`) | Representative Voltage Ranges |
| :--- | :--- | :--- | :--- |
| **`v0x30` Entry-based GPIO VID** | 2–4 discrete GPIO VID pins (`vidmask` `0x03`..`0x0f`), 3–8 fixed steps (`entry[0]*10 mV`, `vid = entry[1] >> 2`). | **100% of `GF108` (`116/116`) & `GF119` (`22/22`)**, plus mobile/entry `GF100`/`104`/`106`/`110`/`114`/`116` (`6..25` each). | `GF106M` L702X: `820 / 920 / 1030 mV`; `GF108M` Sony GT 540M: `830 / 900 / 980 / 1000 mV`; `GF108` Quadro 600: `880–1060 mV` (8 steps); `GF119M` Sony 410M: `880 / 1000 / 1030 mV`; `GF119` GT 610: `900 / 930 / 1040 / 1110 mV`. |
| **`v0x40` Ranged Linear-step GPIO VID** | 5 GPIO VID pins (`vidmask 0x1f`), 32 steps with signed `s16` step (typically `-12.5 mV` from `base` `~1212.5 mV`). | Most desktop big-Fermi cards: `GF100` (`145/151`), `GF104` (`203/211`), `GF106` (`72/81`), `GF110` (`284/292`), `GF114` (`226/251`), `GF116` (`85/97`). | GTX 480: `825.5–1150.0 mV`; GTX 460: `825.0–1087.5 mV`; GTX 580: `825.5–1213.0 mV`; GTX 560 Ti: `825.0–1150.0 mV`; GTX 550 Ti: `825.0–1187.5 mV`. |
| **`v0x50` PWM Regulator** | Hardware PWM (`0x20340` div / `0x20344` `0x80000000 \| duty` in `volt/gk104.c`). | Kepler+ (and rare late mobile Fermi boards; not yet wired in `volt/gf100.c` / `volt/gf117.c`). | Board-specific `base .. base + pwm_range`. |

### 5.2 Per-Die Speedo Binning, Cold-Chip Voltage & `0010` Quirk Notes

- **Speedo Fuse + VMAP (`nvkm_volt_map`)**: `gf100_volt_speedo_read()` reads fuse `0x1cc` (`0x3a8` on `GF117`/`GK104`) and evaluates the VBIOS VMAP table (`nvbios_vmap_entry_parse`) at the current GPU temperature. If `id` is outside the VMAP table, `nvkm_volt_map` falls back to `id * 10000` uV (`0x67` = `1030 mV`, `0x5c` = `920 mV`).
- **Cold-Chip Voltage (`perfE +0x0e` / `+0x10`)**: `nvkm_clk_vc_id()` / `nvkm_clk_vc_poll()` in [`0010`](../patches/0010-drm-nouveau-fermi-core-shader-pstates.patch) apply the higher cold-chip voltage ID (`+20–30 mV`) below the VBIOS temperature threshold with `5 °C` hysteresis.
- **VRM Settle Delay**: `nvkm_volt_set()` in [`0010`](../patches/0010-drm-nouveau-fermi-core-shader-pstates.patch) waits `udelay(195)` whenever `vid` changes on `NV_C0`, and `nvkm_cstate_prog()` keeps voltage raised if a mux or memory switch fails.
- **L702X-Scoped `0x67` (`1030 mV`) Floor in `0010`**: `nvkm_pstate_new()` restricts the `0x67` (`1030 mV`) `0f` voltage floor strictly to the Dell XPS 17 L702X (`chipset == 0xc3 && NOUVEAU_QUIRK_DELL_SMM_THERMAL`) so all other Fermi cards follow their own factory VMAP curves cleanly without hitting `-EINVAL` on boards capped below `1030 mV` (e.g., `Sony GT 540M` `1000 mV` max).

---

## 6. Platform, DMA Addressing, Interrupt & Notebook Triage Notes (NVIDIA `390.157` README)

High-signal non-reclocking hardware limits and platform caveats documented in the NVIDIA `390.157` Linux README (`addressingcapabilities.html`, `dma_issues.html`, `knownissues.html`, `configlaptop.html`, `vdpausupport.html`):

### 6.1 Per-Chip Physical DMA Addressing Widths (Chapter 35 / Chapter 10)
Because BIOS `e820` maps ACPI/PCI holes below `4 GiB`, host RAM often extends slightly past `RAM_SIZE` (e.g., `128 GiB` installed maps above `128 GiB`). If physical host RAM exceeds the GPU's DMA width, addresses truncate or fall back to `< 4 GiB` (`__GFP_DMA32`) / SWIOTLB exhaustion:

| DMA Width | Max Physical Host Address | Fermi GPUs |
| :--- | :---: | :--- |
| **37-bit** | **128 GiB** | `GF108`/`GF108M`, `GF106M`, `GF119`/`GF119M`: GT 420/430/440/520/530/610/620/630, GT 415M–635M (incl. **GT 555M**, **GT 540M**, **GT 520M**, **GT 610M**, **GT 630M**), Quadro 500M/**600**/1000M. |
| **39-bit** | **512 GiB** | `GF100`/`GF104`: GTX 460/460 SE/465/470/480, GTX 470M/480M/485M, Quadro 3000M/4000/4000M/5000/5000M/6000, Tesla T20/C2050/C2070/M2070. |
| **40-bit** | **1 TiB** | `GF110`/`GF114`/`GF116`/`GF117` (GTX 550 Ti, GTX 560 Ti, GTX 580, etc.) and Kepler+. |

### 6.2 Interrupts, S3/S4 Power States, Video & HDMI Caveats
- **MSI Interrupts & Suspend/Resume (`Chapter 9`)**: Certain chipsets/laptops fail GPU initialization or S3 suspend/resume when MSI is enabled. Triage knob in Nouveau: `nouveau.config=NvMSI=false`.
- **Notebook S4 Hibernation & PCIe Bus Clocks (`Chapter 16`)**: NVIDIA notes S4 hibernation hangs caused by PCIe bus clock interactions (relevant when triaging S4 with dynamic PCIe Gen1/Gen2 link scaling) and warns that `vbetool` corrupts NVIDIA VBIOS state on resume.
- **VDPAU / PureVideo Surface Ceiling (`Appendix G`)**: All Fermi GPUs (`VP4` Feature Set C on `GF100`–`GF116`, `VP5` Feature Set D on `GF119`) cap hardware `VdpVideoSurface` dimensions at **`4096x4096`** (`8192x8192` starts at Feature Set H/I on Maxwell 2/Pascal).
- **HDMI Idle Blanking (`Chapter 9` / `Appendix H`)**: Invalid HDMI audio infoframes from ALSA HDA can make some HDMI TVs blank video when audio is idle — worth distinguishing from display reclocking flicker during triage.
