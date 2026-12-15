# Cross-Project Hardware Audit: `xnderv/nouveau-fix` Empirical Fermi Findings & Parity Gaps

**Date:** 2026-12-04  
**Source Corpus:** [`xnderv/nouveau-fix`](https://github.com/xnderv/nouveau-fix) (`docs/` — ~175 markdown/research notes spanning `2026-10-19`..`2026-11-28`, `docs/model/`, and `docs/upstream/`)  
**Target:** `nouveau-dkms` (`patches/0018`, `clk/gf100.c`, `volt/`, `therm/`, `dispnv50/`, `nouveau_abi16.c`, `nouveau_fence.c`)

This research note records every hardware-verified Fermi clock, memory, voltage, thermal slowdown, display, and upstream driver bug finding obtained from recursively reading `nouveau-fix/docs` (grounded in Linux kernel `mmiotrace` captures across 44+ NVIDIA `390.157` sessions, 475 VBIOS images, hardware clock counters, and 120+ controlled single-variable hardware experiments), cross-checked against our own NVIDIA `390.157` (`nv-kernel.o_binary`) decompilation and `v3.1.0-rc10` (`0018`).

---

## 1. Direct Overlap & Independent Confirmation of `v3.1.0-rc10` DDR3 Fixes

Across **11 Fermi DDR3 boards** (6 `GF108` + 5 `GF119`, 57 memory scripts) in `docs/2026-11-25/ddr3-field-map.md`, **`47/47` VBIOS-to-register rules matched NVIDIA `390.157` with zero misses**. Key root causes discovered independently in `nouveau-fix` match our `0018` `rc10` fixes bit-for-bit:

### 1.1 Per-Partition FBPA Line Registers (`0x11x620` / `0x11x628` / `0x11x630` & `~0x22222222`)
* **References:** `docs/2026-11-25/ddr3-fbpa-750.md`, `docs/2026-11-25/ddr3-field-map.md` §5 & §12.
* **Finding:** On `GF108M` `GT 630M` (`896 MHz` DDR3 — identical silicon class to `Sony GT 540M`) and `ASUS GT 630` (`896 MHz`), VBIOS `devinit` leaves bit `1` set across nibbles in `0x11x620`, `0x11x628`, and/or `0x11x630` (`0x33333333` / `0x22222222`). Running `> 750 MHz` with bit `1` still set corrupts VRAM immediately (`GT 630`: `RT_WIDTH_OVERRUN` + screen corruption; headless `GT 630M`: silent VRAM corruption that clears upon returning to `324 MHz`).
* **GT21x Lineage & Why Replay Missed It:** This is the exact same `& ~0x22222222` (`> 750 MHz`) rule already in upstream `fb/ramgt215.c` (`0x100760`, `0x1007a0`, `0x1007e0`). Replay-based tools missed it because NVIDIA clears the bit once before captured steady-state transitions (or only writes it when it must change), whereas Nouveau's VBIOS `devinit` re-arms `0x33333333`/`0x22222222` on boot/resume.
* **Verification:**
  * `GT 630M`: VBIOS `devinit` = `0x33333333` / `0x00000000` / `0x22222222`; NVIDIA `390.157` = `0x11111111` / `0x00000000` / `0x00000000`. Clearing `0x22222222` resolved all corruption (`12/12` switches, S3 suspend/resume, `134 GiB` VRAM verified, `0` errors).
  * `Quadro 600`: VBIOS already has bit `1` clear (`0x11111111` / `0x11111111` / `0x00000000`), explaining why `Quadro 600` worked before `rc10`.
  * `Sony GT 540M` & `Sony 410M`: Both VBIOS `devinit` scripts set `0x22222222`/`0x33333333` in `0x11x620`/`0x11x630` (already handled `> 750 MHz` in our `rc10` `0018`).
  * Does **not** apply to GDDR5 (`0/25` GDDR5 traces touch `0x11x620/628/630`).

### 1.2 Confirmed `ramcfg`, Timing, `0x10f618`, and `0x100c00` Mirror Rules
* **References:** `docs/2026-11-25/ddr3-field-map.md`, `docs/2026-11-26/ddr3-generator-driver.md` (§9), `docs/2026-11-28/reg-100c00.md`.
* **Validated `rc10` register derivations:**
  * `0x10f200[12]` and `0x10f808[20]`: both track `!ramcfg[2].3` (`36/36` on `GF108`; crucial for `ramcfg[2] = 0x28` boards such as `Sony GT 540M` and `Sony 410M`).
  * `0x10f870`: `(ramcfg[13] & 0xf) * 0x11111111` (`0xaaaaaaaa` in upper range on `11/11` boards; explains why gating `0x10f870` off on `GF108` broke `Sony GT 540M`).
  * `0x10f618`: `(ramcfg[3] & 0xf) * 0x11111111`, **processed only if VBIOS specifies a non-zero value on at least one strap/level** (`ASUS GT 630` = `1` at `324 MHz`, whereas `GT 630M` and `Quadro 600` leave it untouched by NVIDIA). Writing `0x10f618 = 0` on boards with `0` in VBIOS increments the strobe counter unnecessarily.
  * `0x10f400..0x10f468` (including **`0x10f440`**) unpack directly from packed `rammap` bytes (`Kepler` layout).
  * Timing fields: `0x10f224[23:16] = tb[0x12]`, `0x10f290[31:24] = RP (tb[9])`, `0x10f294[19:14] = RCDRD (tb[0xa])`, `0x10f294[25:20] = RCDWR (tb[0xb])`, `0x10f2a0[20:15] = RRD (tb[0xc])`, and **`0x10f294[6:0] = CL - 1` when `DLLoff == 1`** (matching JEDEC §4.5 and `Sony GT 540M` strap 7).
  * **`0x100c00` mirror proof (Fermi-only; Kepler equivalent `0x100778`):** Across `23` boards / `111` scripts (`reg-100c00.md`), `0x100c00[27]` is an exact mirror of `0x10f614[8]` (`ramcfg[2].0`, **not** `FBVDDQ`, PLL, or `450 MHz`, disproved via 3 `GF104` boards), and `0x100c00[8:6]` mirrors `0x10f610/614[30:28]` (`tb[0x18]`, `162/162`). Must be emitted whenever bits `27` or `8:6` change, **even when `DLLoff == 1`** (e.g., `800 -> 135 MHz` on `Quadro 600`).
  * **DDR3 MCLK PLL readback:** `0x1373f0` bit `1` is never set by DDR3 scripts; hardware PLL mode is `0x137360 == 2` (divider mode = `3`), matching `rc10`.

---

## 2. `GF119` (`0xd9`) DDR3 Gaps & Remaining DDR3/GDDR5/Falcon Items

### 2.1 Four Confirmed `GF119` (`0xd9`) Divergences in Current `patches/0018`
From `docs/2026-11-25/ddr3-field-map.md` (`5/5` `GF119` NVIDIA `390.157` captures vs our `patches/0018` for Bonjour540's `Sony 410M`):

| Register / Field | Current `patches/0018` on `GF119` | NVIDIA `390.157` on `GF119` (`5/5` boards) | Action Required |
|---|---|---|---|
| Display ISO pause | Writes **`0x611200`** (GF100–GF116 Evo) | Writes **`0x62c000`** (`NVD0`/GF119 display) | Verify in `_nv015937rm` & switch GF119 pause target to `0x62c000` |
| `0x10f604` | Written unconditionally | **Omitted** on `GF119` (`5/5` traces) | Skip `0x10f604` write on `chipset == 0xd9` if confirmed by `_nv015937rm` |
| `0x10f830` bits `1–2` | Set (`0x17`) at `<= 500 MHz` | **Always `0`** (`0x01000011` / `0x00000011`) | Keep bits `1–2 = 0` on `GF119` regardless of frequency |
| `0x1373f8` bit `2` + `0x10f60c[28]` | `0x1373f8[2]` tracks `ramcfg[2].0` (`0` on Sony 410M) | **`0x1373f8[2]` always `1`** (only bit `0` tracks `ramcfg[2].0`); **`0x10f60c[28] = 1`** on upper range | Keep `0x1373f8[2] = 1` and verify `0x10f60c[28]` & `0x10f808[5]` (low ranges) on `GF119` |

*(Additional `GF119` traits: `1` active partition × `1` L2 subpartition, **no** `0x13d834` strobe, **no** `0x100b0c` writes, `0x10fe20/24` secondary reference PLL present, `0x10f200[12]` observed contrary to `!ramcfg[2].3` on `2/5` boards, ops `0x0b`/`0x22`, only `2` pstates `07`/`0f`, and almost no host PTHERM slowdown bracket `[1/9 traces]`.)*

### 2.2 Multi-Level (`500–750 MHz`) & `<= 450 MHz` Numeric-Delay DDR3 Rules
Relevant for `GT 730` (`500 MHz`), `nvc1#2` mid-band straps, and synthetic P3 `0a` (`650 MHz` DDR3):
1. **Bidirectional `0x11x620/628/630` in upper range (`> 450 MHz`, `ddr3-generator.md`):** Bit `1` per nibble (`0x22222222`) tracks **`freq <= 750 MHz` only when `rammap[4].3 == 0`** (auto-delay range): **SET** bit `1` (`| 0x22222222`, even if clear after POST!) at `500–700 MHz`, **CLEAR** (`& ~0x22222222`) at `>= 752 MHz`, leave **untouched** at `<= 450 MHz`. Our `0018` currently only clears `0x22222222` above `750 MHz`.
2. **`0x10f874[26]` and `0x132018[28]` = `freq <= 750 MHz`:** Proven via `nvc1#2`'s `50 MHz` sweep (`698 vs 752 MHz` boundary) — NOT tied to `rammap[4].3` (`<= 450 MHz`).
3. **`0x10f668` in numeric-delay (`<= 450 MHz`) mode:** `0x80000000 | (R[9]>>4)<<20 | (R[3]&0xf)<<16 | (R[9]&0xf)` (`GT21x 0x10f804`). Also `0x10f658` (`R[5]`/`R[5]`/`R[6]`, written only if changed), `0x10f660` (`R[7]`/`R[8]`, always written), and `0x10f910`/`0x10f914[13] = !(rammap[4].3)` (NVIDIA reads `0x10f914` only, writes both + `20 µs` wait). Across 262 Fermi DDR3 VBIOS variants, none have a training pattern table (`0` entries).
4. **Additional DDR3 script subtleties (`ddr3-generator.md`, `ddr3-field-map.md`, `reg-100c00.md`):**
   * Pre-write `0x10f290` before `REFRESH` with new `RFC` + old `RC`/`RAS`/`RP` if `RFC` increases.
   * Clear `0x132018[14]` before every MPLL retune (not just on downclock), and clear `0x132000[1]` before first MPLL start (`[17:16]` hardware lock status takes `~20 µs` to settle after PLL disable).
   * Mask VBIOS-left `0x10f300` bit `8` (`0x1f20`) before first rise to avoid an unintended mid-script DLL reset; note JEDEC `DLLoff` `125 MHz` limit (`135 MHz` is `+8%` overclock; `5 µs` wait at script end when `DLLoff == 1`), plus unexplained `0x10f324` (MR3) writes (`6×` on `nvc1#6` at `324 MHz`).
   * `0x10f824[14:13] = 3` at `<= 450 MHz`, `0` above; `ramcfg[2].4` controls host pre/post pair `0x10f808[30]` and `0x10f824[10:7]` (`0x180`/`0x600`).
   * Host resets `0x10f050 = 0xff000450` and `0x10f4xx` to low-range VBIOS values **before every script** (even `500 -> 550 MHz`) and restores target-range values afterward (`0xff001050` upper / `0xff000450` lower).
   * `div -> div up` (`135 -> 324 MHz` on `ASUS GT 630`): no NVIDIA recording exists; safe default is two-step via highest MPLL (`135 -> 900 -> 324 MHz`).

### 2.3 `GF117` (`0xd7`) & GDDR5 Architecture Notes
* **`GF117` (`0xd7`, 28 nm hybrid):** Clusters with Kepler/Maxwell DDR3 (`ramgk104.c`), NOT Fermi DDR3 — uses Kepler VBIOS v1.1 + Kepler DDR3 scripts, has **no strobe `0x13d834`**, uses **XBAR-outside-memory** order (`1 × 2` topology), is **headless** (no display/DISPCLK/vblank — writing display regs fails), and **has a working PMU** (enable PMU subdev instead of `.pmu = NULL`).
* **`GF110` (`0xc8`) GDDR5 CRITICAL WRITE — SEQ Opcode `0x0d` (`seq-ops.md`):** Opcode `0x0d` is **not** a no-op! It writes the accumulated value back to the last read register (`0x10f050` bit 16 RMW: read, set bit 16, write; read, report, clear bit 16, write — `8/8` `GF110` traces).
* **FB Sync Strobe Formula (`0x13d8x4` + `0x39`/`0x3a`):** Every write in `0x10f600..0x10f8ff` increments a controller write counter (`N = 1..7`); before writing clock/FB regs (`0x1373xx`, `0x132xxx`, `0x100xxx`), NVIDIA zeroes `0x13d834 + 0x40 * (active_fbps - 1)` (`active_fbps = rd(0x022438) - hweight(rd(0x022554))`: `GF108=0x13d834`, `GF106=0x13d874`, `GF114/116 3-part=0x13d8b4`, `4-part=0x13d8f4`, `GF100/110=0x13d934/974`) and waits `N * unit` (`250 ns` DDR3; `~25 MCLK` GDDR5: `186 ns @ 135`, `78 ns @ 324`, `11–16 ns @ 1.6–2.1 GHz`).
* **Training FIFO & `Xid 79` Register-Dump Hazards (`nvidia-vs-lab-map.md`, `gf114-state-diff.md`):** Never read `0x10f918..0x10f96c` (training pattern FIFO ports) during debug dumps — reads auto-advance internal pointers and corrupt GDDR5 training; avoid reading unmapped MMIO holes in `0x020000`/`0x132000`/`0x137000` (`Xid 79` bus hang).
* **GDDR5 VBIOS/Generator Details (`memgen-stage2.md`, `mem-meaning.md`, `gf116-recording.md`):** Preserve board constants via RMW (`0x10f830`, `0x10f808`, `0x10f604`, `0x10f824`, `0x10f200`, `0x100b0c`); parse `BIT P+0x1c` opcode `0x8f` for `0x11x640/644` (`0x66666666`), `0x137310[27]` (`FBVDDQ` when `ramcfg[4].3` differs across straps), per-chip REFPLL (`594 MHz` `GF114` vs `567 MHz` `GF106`), target thresholds (`>= 1000 MHz`: `0x10f610[8]`, `0x10f808[19]`, `0x10f824[7,5,1:0]`; `>= 200 MHz`: `0x1373ec[17]`, `[3:0,11:8] = R[0x0b]`), `GF106` direct `324 -> top` (avoid `135 MHz` detour), and `GF116` (`MegaRak64` `324 <-> 2052 MHz`: `0x1373f0` bit 1 = PLL, `0x132000` bit 1 separates cold `Bboot` vs warm `B`).

---

## 3. Core Clocks, `PTHERM` Slowdown, Voltage, Ordering & Upstream Nouveau Bugs

### 3.1 Upstream-Submitted General Nouveau Fixes (`docs/upstream/`)
1. **Desktop Freeze on Chromium / Electron Startup — `v2-0001-drm-nouveau-idle-channel-before-engobj-dtor.patch`:**
   * **Bug:** `nouveau_abi16_ioctl_del()` destroys `ENGOBJ` without waiting for the owning channel to go idle (unlike legacy `nouveau_abi16_ioctl_gpuobj_free()`). Probe 3D object create+destroy bursts under compositor load cause `fifo: fault 00 [VIRT_READ] at 0x0 engine 00 [GR] client 0f [HUB/CTXCTL] reason 00 [PDE] -> PAGE_NOT_PRESENT -> channel killed!`, freezing the desktop.
   * **Fix:** Record `obj->chan` in `nouveau_abi16_ioctl_new()`, clear in `nouveau_abi16_chan_fini()`, and before `nvif_object_dtor(&obj->engobj)` call `nouveau_sched_wait_idle(obj->chan->sched)` + `nouveau_channel_idle(obj->chan->chan)`.
2. **Fan PWM Sawtooth Drop to `3%` — `v2-0006-drm-nouveau-therm-mask-pwm-update-bit.patch` (Acked-by Martin Roukala):**
   * **Bug:** `nv50_fan_pwm_set()` / `gf119_fan_pwm_set()` write `0x00e118 + id*8` with update bit 31 set (`> 25 µs` clear latency). Collisions between the `1 s` `nvkm_therm_alarm` and `500 ms` `nvkm_fan_alarm` read back `0x8000xxxx` unmasked in `*_fan_pwm_get()`, causing `nvkm_fanpwm_get()` (`divs = max(divs, duty)`) to wrap `duty * 100` in `u32` (`0%` → slammed to `3%`).
   * **Fix:** Mask `& 0x7fffffff` on `0x00e118 + id*8` reads (matching `gm107` and PTHERM `0x0200dc`).
3. **Kernel Oops, Deadlocks & Fault Recovery Guards:**
   * **`read_pll()` div-by-zero (`rox4d-build.md`):** Check `M` and `P` for `0` before dividing (crashes `cat pstate` with SIGFPE/kernel oops when REFPLL `0x132024 == 0` on `GF106` at `0f`).
   * **`gt215_pmu_send()` unbounded `wait_event()` (`upstream/README.md`):** Add a timeout (e.g., `1 s`) so a lost PMU reply cannot permanently wedge callers or S3 suspend (`cancel_delayed_work_sync`).
   * **`PGRAPH` ctxsw page-fault reset deadlock (`hang-125.md`):** When PGRAPH reports a page fault during channel switch (`cxid not valid`), Nouveau fails to reset PGRAPH cleanly, causing permanent `failed to idle channel` / `nvkm_runl_preempt_wait` across all channels until reboot.
   * **`nouveau_fence_sync()` UAF (`handoff-2026-10-19`):** Rapid open/close process churn triggers use-after-free in `nouveau_fence_sync()` (compare our `FENCE_SYNC_NULL_DEREF_OOPS.md` root cause in `nouveau_fence_no_signaling()`).
   * **`HDMI` SCDC `< 340 MHz` (`0003`) & AVI InfoFrame `ITC=1` (`0005`, `results-2026-10-21.md`):** Only enforce SCDC above `340 MHz` (`1717fcc5be57`) so `241.5 MHz` (`2560x1440@60`) HDMI modes work, and set `ITC=1` (`PB3 = 0x88`) like NVIDIA `390` for crisp HDMI text.

### 3.2 `PTHERM` / `FSRM` Slowdown Bracket & Exact VBIOS DI/DT Wait Formula
*(Sources: `rfc-gf114-clk-slowdown-draft.patch`, `didt-evolution.md`, `db-fermi-waits.md`, `gpc-counter.md`, `reassessment.md`, `core-audit.md`)*
* **Mandatory around `GPC` (`0x137100` bit 0, `0x137250`) and `SYS2CLK` (`hubk06`, bit 7, `0x13726c`):** Without slowdown, switching under load hangs PGRAPH `7/7` times (`GR_STATUS 0x400700 = 0x03000801`, `0x400504` empty, `0x002640` stuck). Experiment E18 proved slowdown alone stops hangs (`0/200`), whereas clearing `0x020004` without slowdown hangs immediately.
* **Corrected Register Semantics (envytools was wrong):**
  * `0x020180` (`GPC`) / `0x020184` (`SYS`) [`FSRM_3`]: **commanded slowdown divisor** (`factor = 2*div - 2`: `/2 -> 0x02`, `/6 -> 0x0a`, `/8 -> 0x0e`).
  * `0x020160` / `0x020164` [`CLK_SLOWDOWN` / `FSRM_2`]: bits `21:16` = **idle divisor** (overrides commanded when idle is active); bits `5:0` and bit `7` (`0x80`) do **not** slow clocks.
  * `0x0201a0` / `0x0201a4 = 0x4040`: disables idle slowdown triggers, routing active status to `0x0201e0` bit `17` ("commanded").
  * `SYS2CLK` slowdown sits downstream of `HUB2CLK` (`0x020184` does not slow `HUB2CLK`).
* **Why `0x0201e0[17]` Polling Fails (Must Use Fixed PTIMER Wait):** Hardware settling takes `2.3–3.1 µs` on "bad boots" (`~75%` of boots) and up to `~3.5–4.0 µs` when triggered from PMU without PCIe latency, whereas `0x0201e0[17]` trips early at `~2.1–2.3 µs` — causing **permanent GPC mux lockups**. NVIDIA ignores `0x0201e0` and waits via PTIMER (`0x009400`) using VBIOS `devinit` register **`0x020130`** (`b1 = bits[11:8]`) and **`0x020144`** (`bit7 = (val >> 7) & 1`), verified `30/30` intervals:
  * **`GF10x` (`GF100/GF106/GF108`):** `T = 2^(b1 + 6)` ticks of `27 MHz` (`~18.96 µs` desktop `b1=3`, **`~151.7 µs` mobile `b1=6`** e.g. `GF106M`/`GF108M`).
  * **`GF11x` (`GF110/GF114/GF116/GF117/GF119`):** `GPC = 1 + bit7 + ceil(s * 2^b1 / 16) µs` (`8 µs` on `GF114`); `SYS = 2 + bit7 + floor(2^b1 / 16) µs` (`4 µs` on `GF114`).
* **Factors, Cleanup & Timeout Guard:**
  * Per-chip slowdown `(GPC, SYS)`: `GF100` (`/8, /8`), `GF104/106` (`/2, /2`), `GF108` (`/8, /2`), `GF110` (`/6` or `/2`, `/2`), `GF114/116` (`/6, /2`), `GF119` (`/2`, opt), `GF117` (none).
  * Mask all low thermal inputs `ctrl1 & ~0x1ff` (not hardcoded `~0x68`), and restore the saved VBIOS boot values of `0x020004` and `0x020160..1a4`.
  * If `0x137100` mux switch times out, **never turn off the selected PLL or lower voltage (`volt = NULL`)**.

### 3.3 Strict `XBAR2CLK` / MCLK / Voltage Transition Ordering (`44/44` Traces & `18` Hold Tests)
*(Sources: `xbar-order.md`, `hang-hold5.md`, `hang-125.md`, `nvidia-logic.md`)*
* **LIFO Stack Symmetry:**
  * **Rise (`03 -> 0f`):** `Voltage UP (+ ~195 µs PTIMER settle)` → `PCIe Gen2` (`0x02241c`, `0x022680`) → `SYS2CLK` → `HUB2CLK` → `copy` → `GPC2CLK` → `LTC2CLK` → `[MCLK & XBAR2CLK per chip rule]` → `MSDCLK` (`0x137288`) & `DISPCLK` (`0x00e9e0`).
  * **Fall (`0f -> 07/03`):** Exact reverse (`hub` post-div written before mux off; **`PCIe Gen1` and `Voltage DOWN (+ ~195 µs settle)` strictly last**). Never raise MCLK before raising core voltage (`rox4d` round 6 lockup).
* **`XBAR2CLK` vs MCLK Split Rule (`0` exceptions in `44` Fermi traces; `65` Kepler/Maxwell traces use XBAR-outside):**
  * **`GF108` & `GF117` (`active_parts == 1 && slices_per_part >= 2` via `0x022438`/`0x022554`/`0x17e8dc[31:28]`):** **XBAR outside memory** (rise: XBAR before MCLK; fall: MCLK before XBAR).
  * **`GF100`/`GF104`/`GF106`/`GF110`/`GF114`/`GF116`/`GF119`:** **Memory outside XBAR** (rise: MCLK before XBAR; fall: XBAR before MCLK).
  * **GF114 Hang Proof (`hang-hold5.md`, `hang-125.md`):** `18` static hold tests proved `HUB=1645 MHz` (`HUB/MEM == 12.2` at `MEM=135 MHz`) AND `XBAR >= 810 MHz` **simultaneously** hangs PGRAPH (`0x400700 = 0x03000803/0x03000003`, FECS idle `0x409c00 == 2`, FIFO `208/208` full on `0x0804`/`0x2390`). Dynamic XBAR-outside hit `PT_NOT_PRESENT` at `0x0c002000` on rise `#6,727` (`03 -> 0f`), whereas NVIDIA memory-first order passed **`37,800` cycles (`208,800` memory steps)** with `0` errors.

### 3.4 Core Clock Tree, VBIOS Flags, Voltage & Counter Bugs in Upstream `clk/gf100.c` / `volt/`
* **VBIOS Perf Flags (`db-core-check.md`, `ben-devel-clk.md` — `425/425` across `32` boards):** Bits `14–15` of BIT `'P'` v4.0 entries encode `1` = `NO_DIV` (force PLL), `2` = `NO_PLL` (force div), `0` = GT215 divider window (`-2..+3 MHz`), else PLL. Enforce a **`±2%` ceiling (`<= VBIOS + 2%`)** so buggy ASUS `GF108` HUB flag-1 boards (`1595` on flag 1 vs `1282` SYSPLL), `Gigabyte GT 430` (`1400` vs `1460` → `1080 MHz`), and `GT 730` `hubk01` (`1400 -> 1620 MHz` +16% overclock) never silently overclock or underclock by `20%`. Also eliminates whole-MHz `101` (`101.25 MHz`) idle GPC PLL selection and `PWRCLK` (`0x137280`) `216 vs 202.5 MHz` overclock.
* **`ENB_LCKDET` bit `0x10` bug (`field-map.md`, `core-reclock-map.md`):** Upstream sets bit `0x10` on `0x137000 + idx*0x20` after lock, putting the PLL into `~25 MHz` bypass while reporting full clocks. Always keep `bit 4 = 0`, `IDDQ bit 1 = 0`, `SYNC_MODE bit 2 = 0 -> 1`.
* **`hubk06` (`SYS2CLK`, `idx 7`), `SYSPLL`, `PWRCLK` & `LTC2CLK`:** Read `0x13715c` divider for `idx >= 7` (`405 MHz` refclk, not `1620 MHz`); leave VBIOS-programmed `SYSPLL` (`0x1370e0`) and `PWRCLK` (`0x137280`) untouched; **never touch `LTC2CLK` (`idx 1`) when `0x022438 == 1`** (`GF108`/`GF117`/`GF119`, `24/24` traces leave it on `27 MHz` XTAL).
* **`GF108` `HUB2CLK` ← `XBAR2CLK` PLL (`hubk01-source2.md`, `hub2clk-gf108.md`, `hub-alt.md`):** Fix `read_div()` to decode `src == 2` subselect bits `26:24` (`0` = `~100.9 MHz` PCIe refclk, `1` = `280.3 MHz`, `GF108` `7` = `XBAR2CLK` PLL). On `GF108`, route `0x137180 = 0x07000002`/`0x07000102` + post-div `/1` (`0x137270`) whenever `XBAR` runs on PLL and matches `HUB` target — do **not** require boot subselect `7` (`7/39` GF108 VBIOSes boot with subsel `0`), and validate via clock counter `0x1373b0` src `1`.
* **PLL Coeffs & Divider Rules:** Pick **largest `M`** for `GPC` (`304+/390`) and smallest `M` for `ROP`/`XBAR`; keep `GPC` main divider `0x1371d0` at `07` freq (`03` via post-div `0x137250`; `GF119` `540 MHz` `304+` uses `A=0x00` + `/3`); drop redundant `405 MHz` `GPC` pre-step (`0/17,600` difference in Test 107).
* **Domain 7 `DISPCLK` (`0x00e9e0`):** `1620*2/(A+2)` on bits `5:0`, bit `31` enable, preserve bits `13:8`; implement `gf100_clk_read()` if registered (`-EINVAL` otherwise), and clamp safely above `pixel_clock` (underflow ratio boundary between `1.10` and `1.19`). Also wire `nvkm_clk_tstate()` and eliminate the `1216`-byte stack frame in `clk/gf100.c`.
* **Cold-Chip Voltage (`byte 14`/`16`), PWM Regulators & VID GPIO Mask (`volt-levels.md`, `gf108-two-traces.md`):** Parse VBIOS perf **byte 14** (cold voltage, `!= 0x0f`) and **byte 16** (`°C` threshold, `+5 °C` hysteresis) to stop `20–30 mV` cold undervolting on `GT 630M`/`NVS 5200M`/`Quadro 600`/`NVS 315`; add mobile PWM voltage support in `volt/gf100.c`; mask ALL VBIOS VID GPIO lines across `0x00e104`/`0x00e108`/`0x00e280` (e.g., `Quadro 600` GPIO 16–17 in `0x00e280`).
* **Verified Fermi Hardware Clock Counters (`gpc-counter.md`):** `0x134124/28 + i*0x200` (`GPCCLK = GPC2CLK/2`), `0x1373b0/b4` (`0=SYS2CLK`, `1=HUB2CLK`, `2=copy`, `3=MSDCLK`, `4=PCIe ~100.89 MHz`), `0x1373c0/c4` (`0=GPC2CLK`, `1=LTC2CLK`, `2=XBAR2CLK`, `3..5=PLL refs`, `6..7=GPC/LTC div`).
* **`0x10a5xx` & PowerMizer Notes (`nvidia-logic.md`):** Counters `0x10a504..` are **31-bit** (`~10.6 s` wrap at `202.5 MHz`) and reset on S3; NVIDIA ramps straight `03 -> 0f` (`~0.25 s`, `>60%` load) and steps down one level every `8 s` (`<22%` / `<6%`). Also note stale `0x13b154` `GF114` boot fault comes harmlessly from VBIOS `init` writing 4 `PXBAR` ports on 2-GPC silicon.

---

## 7. Delta Audit (`2026-12-05`..`2026-12-15`, `xnderv/nouveau-fix`)

Reviewed 20+ new commits (`399aa60f`..`933d8718`) added after the `2026-12-04` audit:

### 7.1 `GF117` & `GF119` Single-Strobe GPIO Voltage ID (`00dfd8a8`) — **Ported in `v3.1.1-rc4` (`0019`)**
* Upstream `gf119_gpio_drive()` fires `0x00d604 |= BIT(0)` after **every individual GPIO pin**, causing multi-pin VID ramps (`07 -> 0f`) to step through transient intermediate voltages.
* NVIDIA `390.157` stages all VBIOS-mapped VID pins (`0x00d610 + line*4`) under a spinlock and commits them atomically with **one single strobe** (`0x00d604 |= BIT(0)`, polling bit 0 clear up to `1000 us`).
* Ported to `patches/0019-drm-nouveau-gf119-optimus-head-fix.patch` (`gf119_gpio_set_vid()`, gated to `chipset == 0xd7 || chipset == 0xd9`, `drive_lock` spinlock serializing `gf119_gpio_drive()`/`gf119_gpio_reset()`).

### 7.2 `nvkm_memx_fini` & `gf100_ram_prog` Error Propagation (`7acba3c0`, `2c44a6d3`) — **Ported in `v3.1.1-rc4` (`0011`, `0012`)**
* `nvkm_memx_fini()` previously ignored `nvkm_pmu_send()` errors (such as `-EBUSY`), logging uninitialized `reply[0..1]` and returning `0`. Now checks `ret`, frees `memx`, and returns `ret` (`patches/0011`).
* `gf100_ram_prog()` previously discarded `ram_exec()`'s return code and returned `0`. Now returns `ram_exec(...)` directly (`patches/0012`).

### 7.3 `GF119` DDR3 Timing Order & `GF108`/`GF116` Conditional `0x10f324` MR3 (`fccd082a`, `e89e5fe9`, `3df2ce1c`, `90ecc3d8`)
* Independently confirms single-controller `GF119` DDR3 `0x62c000` (`0x03030000` / `0x03030300`) across 26/27 captured scripts (note: `nouveau-fix` has not yet run live active-display `GF119`; our `v3.1.1-rc3` `0x610700`/`0x625008` host bracket from `@Bonjour540`'s Sony VAIO trace is ahead on active-display `GF119`).
* On `GF119` boards with `500`/`600 MHz` targets (`P >= 3`, `<= 750 MHz`), `390.157` updates `0x10f290[16:8]` (`tRFC`) before `0x10f210 = 0`; on `800`/`900 MHz` (`P = 2`), it writes `tRFC` with the rest of the timing block.
* On `GF108` and 3-partition `GF116` (`GT 555M`), the 6× `0x10f324` (`3cb 6cb 1cb 3ca 6ca 1ca`) MR3 sequence on `324 MHz` DLL-ON PLL entry is governed by a 58-byte `BIT 'I'` init subroutine testing raw strap `(0x101000 & 0x3c) == 0x18` (25/25 trace match).

### 7.4 VBIOS-Driven Fermi GDDR5 Generator (`1ea5fdd4`, `cdfe70cf`, `151153c7`) & Sync P-State Errors (`512a1c6e`)
* Complete plain-C VBIOS-driven Fermi **GDDR5** memory reclocking generator (`130/135` scripts word-for-word across 13 boards / 7 chips; hardware-verified overnight on `GF114` `GTX 560 Ti` with active display and `Gigabyte GTS 450` `GF106` GDDR5) — prime reference for our `v3.2.0` Phase 3 Fermi GDDR5 milestone (`#57` `Quadro 3000M`).
* `512a1c6e` also propagates synchronous pstate transition errors back to `debugfs/pstate` writers (tracked for `v3.2.0`).
