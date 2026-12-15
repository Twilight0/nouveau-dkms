# GM108 GR Audit Against NVIDIA `580.196.07`

Status: static audit of a `GM108` (`GeForce 940M`, `10de:1347`, Lenovo
`17aa:504d`) `mmiotrace` against the `nouveau-dkms`
Maxwell 1 GR paths.  The ported result is
[`patches/0045-drm-nouveau-maxwell1-gr-tuning.patch`](../../patches/0045-drm-nouveau-maxwell1-gr-tuning.patch),
opt-in behind `config=NvMaxwell1GrTuning=true`.  It reproduces the traced
writes exactly and builds on `6.18`..`7.3`, and replays the RM alpha/beta
table for the traced geometry.  On hardware it applies at every GR
initialisation.  The option-off/on offscreen comparison on `NVK GM108`
shows no measurable difference (identical readback hashes; `dynamic-1` is
short and noisy).
Hardware results:
[`GM108_BOOT_ANOMALIES_RCA.md`](GM108_BOOT_ANOMALIES_RCA.md) §1.

---

## 1. Why a custom Falcon firmware cannot add frame rate on this board

The work started as "custom `fuc` for Maxwell 1 to gain performance".
`GM107`/`GM108` boot their Falcon engines unsigned ([see the `470.256.02`
findings](NVIDIA_470_256_KEPLER_MAXWELL1_FINDINGS.md)), so custom FECS and
PMU firmware is possible, and the toolchain for it exists
([`FECS_FIRMWARE_HARNESS.md`](FECS_FIRMWARE_HARNESS.md)).  It cannot raise
throughput here, because nothing the firmware controls is below its
ceiling under NVK load:

| Domain | Board ceiling | Measured under NVK load |
| :--- | :--- | :--- |
| GPC clock | `1176 MHz` (VBIOS `0a`/`0f`) | `1176 MHz` |
| Memory clock | `1001 MHz` (`2002 MT/s`, VBIOS `0f`) | `1001 MHz`, pstate `0f` |
| PCIe link | Gen3 x4 | Gen3, pinned by `0043` |
| Engine busy (`PPWR` counters) | | `93..97 %` |

(`07`, the idle state, is `405 MHz` / `810 MT/s`.)  The stock PMU memory
sequencer (`gk208.fuc5.h`) already performs every memory transition, the
governor holds the top state under load, and the GPU is busy rather than
waiting.  NVIDIA's driver sits at `1176 MHz` core and `900 MHz` memory in
`P0` under the same tests, so nouveau clocks memory higher and trails:

| Offscreen test, `1600x900` | NVK | NVIDIA `580` |
| :--- | :---: | :---: |
| vertex-bound (`count = 200000`) | `~368` | `328` |
| texture, RGBA8 `1024` | `85` | `98` |
| texture, BC1 `1024` | `203` | `331` |
| texture, BC3 `1024` | `265` | `319` |
| texture, BC1 mipmapped `2048` | `233` | `329` |
| dynamic, `1` / `4` / `16` passes | `977` / `271` / `78.5` | `614` / `239` / `69.1` |
| `1` layer, UBO / no UBO | `172` / `183` | `274` / `276` |

Frames per second, same test binary on both drivers.  NVK leads only on the
vertex-bound test and trails by `12..39 %` on the fill- and texture-bound
ones.  That is image layout, sampler and fragment-throughput work in Mesa
(NVK/NAK), outside both the kernel and the firmware.

FECS/PMU changes remain worth having for **reliability, power and latency**
(the `0044` context-switch watchdog is one), not for frame rate.

---

## 2. How the trace was compared

The capture is the RM bringing GR up (BAR0 at `0xd3000000`):

| Trace time | RM activity |
| :--- | :--- |
| `13.457 s` | reset: GPC/TPC/PPC registers restored to their defaults |
| `13.80 .. 13.84 s` | GR init script, the second pass, exception enables |
| `13.84 .. 13.96 s` | context bind, GPCCS and FECS load and start |
| `17.37 s` | first channel: context generation (ROP map, alpha/beta, bundles) |

Every GR write in that window was matched against three nouveau sources:

- the indirect command table (`0x400200`/`0x400204`) against
  `gm107_grctx_init_icmd_0`: **845 of 845 indices, no value mismatch**;
- direct context registers against the ctx packs: `393` equal, `46`
  differ, `443` not in the packs;
- init-window writes against `gm107_gr_pack_mmio`: of `335` addresses,
  `124` match the pack, `45` are written with a different sequence and
  `166` are not in the pack.

The 46 differing registers are all rewritten in the `17.37 s` pass, and
that pass writes what nouveau's own context generators compute:
`0x4064c8 = 0x018002c0` (bundle state and token limits), the attrib
pointers (`0x408004`, `0x408008`, `0x418810`, `0x418e24`, `0x418ea0`).
The context image and the icmd table are therefore at parity.  The gap is
in the **init script**.

---

## 3. The missing second pass

`gm107_gr_pack_mmio` is the RM's *first-pass* script.  On the GM108 the RM
follows it with a second pass over the same blocks — one group right
after the script (`13.8387 .. 13.8392 s`, 40 writes) and one right before
the engine is enabled (`13.8413 .. 13.8414 s`, 59 writes).  No nouveau
generation has it, so these registers keep their first-pass values:

| Block | Registers | First pass (current nouveau) | RM second pass |
| :--- | :--- | :--- | :--- |
| SM | `0x419ed8`, `0x419ee0`, `0x419f80..0x419f8c` | `0` | `0x80000f90`; hash table; `0x80000000`; 15-entry table; `0x80000000`; `0x36` |
| TEX | `0x419ad4`, `0x419ae4`, `0x419af0`, `0x419af4`, `0x419afc` | `0` | hash table ×4; `0xfc000f90` |
| TEX | `0x419aa8`, `0x419aac` | `0` | `0x80000000`; 14-entry table |
| L1 | `0x419ccc`, `0x419cd0` | `0` | `0x80000000`; 6-entry table |
| ZCULL | `0x418980..0x41898c` | `0x77777770`, `0x77777777` ×3 | `0x210`, `0` ×3 |
| GPC / PPC | `GPC_UNIT(0,0x910)`, `(0,0x914)`, `(0,0x918)`, `PPC_UNIT(0,0,0x018)`, `0x4188ac`, `0x41bfd4` | `0`, `0`, `0`, `0`, `0`, `0x00800000` | `0x40003`, `0x203`, `0x2aaaab`, `1`, `1`, `0x2aaaab` |
| PE | `0x419894`, `0x419898`, `0x41989c`, `0x419804` | `0x00100401` ×3, `0` | `0x01a03801`, `0x02501808`, `0`, `0` |
| PES | `0x41be3c..0x41be4c`, `0x41be00` | `0x00100401` ×5, `0` | `0x01403000`, `0xe`, `0x05008814`, `0x03500021`, `0x2e`, `0` |
| BE | `0x408850`, `0x408878..0x408884` | `4`, `0x00c81603`, `0x80543432`, `0x0010581e`, `0x00001205` | `1`, `0`, `0x8000001c`, `7`, `0` |
| BE | `0x408958..0x408970` | `0x34`, `0x8531a003`, `0x0561985a`, `0x04e15c4f`, `0x02808833`, `0x01f02438`, `0x00012c00` | `0x31`, `0x8001e400`, `0x04706831`, `0x00800c12`, `0x00a01406`, `0x00010400`, `0x1b` |

47 registers, 99 writes.  Addresses written more than once are tables
behind a single register; the order of the words is part of the data.
None of them is touched again after init, so they are pure setup.

The hash table is `0x0feef37a 0x11111111 0x24924911 0x00000049 0x00000000`
(SM `0x419ee0`, TEX `0x419ad4`, `0x419ae4`, `0x419af4`, `0x419afc`); the
other three tables are the `gm107_gr_tuning_{sm,tex,l1c}` arrays in the
patch.

---

## 4. What `0045` does

- Two optional hooks in `struct gf100_gr_func`: `init_tuning_early()`
  runs right after the mmio pack, `init_tuning_late()` right before
  `0x400500` enables the engine — the two places the RM uses.
- `gm107.c` implements both with the tables above, in trace order.
- `ctxgm107.c` replaces the generic alpha/beta generator with the RM
  table for the traced geometry: all three TPCs to alpha for slots
  `0..21`, to beta for `22..31`.  Every other geometry keeps
  `gk104_grctx_generate_alpha_beta_tables()`.
- `ctxgm107.c` adds `gm107_grctx_generate_rop_mapping()`, which replays the
  RM tile/ROP map second pass for the traced geometry (the generic
  `gf117_grctx_generate_rop_mapping()` computes the same map for this
  geometry).
- `gm107_grctx_generate_r406500()` writes `0` instead of `1` for the traced
  geometry, matching the RM and the GM200+ context path.
- Gate: `config=NvMaxwell1GrTuning=true` (default `false`) **and** the traced
  configuration (`chipset == 0x118`, one GPC, three TPCs).  The values
  are only known to be right for that part; any other chip keeps the
  stock init.
- When active, dmesg shows `gr: applying RM 580.196.07 GR tuning` once.

Verification done so far, all static:

- the hooks replay the trace: early 40/40 and late 59/59 writes match in
  address, value and order; 47/47 registers covered;
- `check-isolation`, the `--fuzz=0` series, series/monolithic identity and
  the upstream `v6.18`..`v7.3` matrix pass;
- modules build with Clang on `7.3.8` and GCC on `6.18.67`.

---

## 5. Seen in the trace, and what was ported

1. **Per-TPC exception / HWW enables** (`13.8414 s`, each of the three
   TPCs): `TPC_UNIT(gpc, tpc, 0xa24)`, `0xc30`, `0xc8c` ← `0xc0000000`
   and `0xd08`, `0xd0c` ← `0xffffffff`.  These names are un-masked; the
   real register offsets are `0x224`, `0x430`, `0x48c`, `0x508` and
   `0x50c`.  Nouveau already writes all five, through
   `gf100_gr_init_tex_hww_esr()` (`0x224`), `gm107_gr_init_504430()`
   (`0x430`), `gf100_gr_init_419cc0()` (`0x48c`) and
   `gf100_gr_init_fecs_exceptions()` (`0x508`/`0x50c`), with the traced
   values.  Only the timing differs: the RM writes them just before the
   engine is enabled, nouveau after.  Nothing to port.
2. **Reset-phase writes**: `0x418c74 ← 0xffffffc0`,
   `0x418cf4 ← 0xfffffffe`, `0x419024 ← 0x1fe` at `13.457 s` (repeated at
   `13.847 s`).  Not written by nouveau on any generation.  They are
   exception/status masks, not performance setup, and enabling them
   without the RM handlers risks spurious faults; left unported.
3. **Context-generation deltas** (`17.37 s`, host C, no firmware):
   - alpha/beta table (`0x406800 + slot * 0x20`,
     `0x406c00 + slot * 0x20`): the RM assigns slots `0..21` to alpha and
     `22..31` to beta, all three TPCs each.  nouveau's
     `gk104_grctx_generate_alpha_beta_tables()` splits alpha and beta
     between the two PPCs instead (the PPC0 TPCs to alpha and the PPC1
     TPCs to beta for `0..21`, swapped from `22` on).
     `gm107_grctx_generate_alpha_beta_tables()`
     replays the RM table behind `NvMaxwell1GrTuning`, gated to the
     traced one-GPC / three-TPC part.
   - ROP tile map (`0x40780c..`, `0x418b08..`, `0x41bf00..`): the RM
     writes the static first map and then the second map for slots
     `3..31` (`0x0e738000`, `0x0e739ce7`, ...) with
     `0x41bfd0 ← 0x08780302` (bit 27) and `0x41bfe4 ← 0x11044110`.
     `gm107_grctx_generate_rop_mapping()` replays this second pass behind
     `NvMaxwell1GrTuning`; the generic `gf117` generator computes the same
     values for this geometry.
   - `0x406500`: the RM writes `0` around context generation; nouveau's
     GM107 path writes `1` (`gm107_grctx_generate_r406500`), while
     nouveau's GM200+ paths already write `0`.  `NvMaxwell1GrTuning` makes
     the traced GM108 write `0`.
4. **Firmware**: the RM's FECS is 4160 code + 485 data words
   (`0x409184`/`0x4091c4`) and its GPCCS 2432 + 511 words
   (`0x41a184`/`0x41a1c4`), a larger program than the in-tree blobs.  With
   the host interface at parity (§2) there is no evidence that swapping
   firmware would move throughput.

---

## 6. Measuring `NvMaxwell1GrTuning`

1. Boot nouveau with the option on the kernel command line:
   `nouveau.config=<existing>,NvMaxwell1GrTuning=true`, and confirm the dmesg
   line from §4.
2. Run the same offscreen tests as §1 with the option off and on; compare
   FPS and the `hash=` field of each run (a changed hash means the output
   changed, which a pure tuning pass must not do).
3. Watch for new `gr:` faults, `PGRAPH` errors or FIFO recoveries in
   dmesg.  Remove the option to roll back; nothing else changes.
