# Custom FECS/GPC Firmware Harness (Maxwell 1)

Status: FECS toolchain and command dispatch verified on `GM108` (`GeForce 940M`,
`10de:1347`) with `nouveau-dkms` `3.1.1` on `7.3.8-1-cachyos`.  The HUB image
with the pipeline halt of `0046` (§8) runs on the hardware (boot, context
switches, NVK rendering).  The idle halt and resume commands are verified:
`0x04` answers `1` in `CC_SCRATCH[1]` and `0x05` answers `1` with no error or
IRQ, with NVK rendering cleanly; the reset-path and under-load steps are
unverified.

This note records how the in-kernel `PGRAPH` HUB/GPC Falcon blobs are rebuilt,
how the host talks to the FECS, why a custom FECS does **not** unlock the
ZCULL context-switch size, and how the proprietary driver's own Falcon
firmware can be read from an `mmiotrace`.

---

## 1. Build toolchain

The kernel ships pre-assembled `nvkm/engine/gr/fuc/*.fuc5.h` blobs; the
`.fuc`/`.fuc3`/`.fuc5` sources are not part of the build.  The current
envytools frontend is `envyas` (CMake build), and it
has no preprocessor.  The nouveau sources rely on:

- `#define`/`#include`/`#if` (`macros.fuc`, `os.h`);
- the historical `/*\n*/` line-join trick, where a definition spans physical
  lines but is one logical line;
- one instruction per line for `envyas`.

`tools/fuc-preproc.py` implements the needed subset and remembers the join
points as instruction separators; `tools/build-fuc.sh` drives it and `envyas`:

```bash
tools/build-fuc.sh <source.fuc5> <output.h>
```

With `ENVYAS` pointing at a built `envyas`, the stock blobs rebuild
**byte-for-byte identically**:

| Blob | Result |
| :--- | :--- |
| `hubgm107.fuc5.h` | identical |
| `gpcgm107.fuc5.h` | identical |
| `hubgk208.fuc5.h` | identical |
| `gpcgk208.fuc5.h` | identical |

That is the baseline: any firmware change can be diffed against a known-good
build, and a changed word is the change we intended.

---

## 2. Host to FECS command path

The host `gf100_gr_fecs_*()` helpers write:

- `0x409500` — argument;
- `0x409504` — method / command ID.

The method is delivered to the internal `hub.fuc` as a **FIFO command** and
handled by the firmware main loop.  It is *not* the `FWMTHD` trap path used for
unknown channel methods (that path lives in the interrupt handler and reports
`E_BAD_FWMTHD` through `CC_SCRATCH[2..4]`).

Internal `hub.fuc` main-loop commands:

| Command | Action |
| :---: | :--- |
| `0x0001` | `ctx_chan($r15)` — select current channel |
| `0x0002` | `ctx_xfer` — save current channel context |
| `0x4001` | automatic context switch (`CHAN_ADDR` → `CHAN_NEXT`) |
| `0x0004` | `ctx_halt` — halt the pipeline, answers in `CC_SCRATCH[1]` (`0046`, §8) |
| `0x0005` | `ctx_resume` — release the pause (`0046`, §8) |
| other | `error((cmd << 16) | E_BAD_COMMAND)` |

`CC_SCRATCH[0]` (`0x409800`) carries the HUB-init ready bit (`31`), and
`CC_SCRATCH[1]` (`0x409804`) the firmware-computed **total PGRAPH context
size**.

Probe on `GM108`:

```text
before: scratch[0..7] = 80000000 00014b00 00000000 00000000 00000000 00000000 00000006 00000000
send 0x16
after:  scratch[0..7] = 80000000 00014b00 00000000 00000000 00000000 00160001 00000006 00000000
dmesg:  gr: FECS ucode error 1441793
```

- `0x80000000` — HUB init complete.
- `0x00014b00` — total context size, **84,736 bytes (82.8 KiB)**.
- `0x00160001` — command `0x16`, `E_BAD_COMMAND`.

Useful probes:

```bash
sudo fecs-poke 0x16          # stock: rejected with 0x00160001
sudo fecs-poke 0x7e 0x1234  # custom echo: returns 0x1234
```

The `fecs-poke` helper maps BAR0 through `/dev/mem` (needs
`iomem=relaxed`), writes the method/argument, and dumps the scratch registers.
Do not run it while the NVIDIA driver owns the device.

---

## 3. ZCULL and `ctxsw_size`

The original motivation for a custom FECS was the host-FECS ZCULL
context-image size (`DRM_IOCTL_NOUVEAU_GET_ZCULL_INFO.ctxsw_size`).  The probe
and the UAPI settle it:

- `include/uapi/drm/nouveau_drm.h` documents `ctxsw_size` as *"the size, in
  bytes, of a zcull context switching region. Will be zero if the kernel does
  not support zcull context switching."*
- Pre-GSP nouveau has a single firmware-managed context image, so `0` is the
  correct answer, not a missing value.
- NVK/Mesa does **not** consume `ctxsw_size`:
  `nil_zcull_new()` sizes the per-image ZCULL plane from the geometry
  (`aliquot_count * zcull_region_byte_multiplier + region_header +
  subregion_header`).  `has_zcull_info` is enough to enable the path.
- The 16 MiB figure seen with `RMForceZCullRamSize` is the **TAGRAM size**, not
  the context image.  The whole PGRAPH context is 82.8 KiB.

Therefore a custom FECS must not invent a non-zero `ctxsw_size`; the honest
`0` is already correct.

---

## 4. Custom command harness

A private echo command validates the pipeline without touching any kernel code
or real command:

```asm
	main_not_ctx_save:
	cmpu b32 $r14 0x007e
	bra ne #main_bad_cmd
		nv_iowr(NV_PGRAPH_FECS_CC_SCRATCH_VAL(0), 0, $r15)
		bra #main

	main_bad_cmd:
		shl b32 $r15 $r14 16
		or $r15 E_BAD_COMMAND
		call(error)
		bra #main
```

Observed on `GM108`:

```text
before: scratch[0..7] = 80000000 00014b00 00000000 00000000 00000000 00000000 00000006 00000000
send 0x7e arg 0x5a5a1234
after:  scratch[0..7] = 5a5a1234 00014b00 00000000 00000000 00000000 00000000 00000006 00000000
```

`0x16` is still rejected, so the change is isolated to the new command.

The test module is built from the current patched source with only
`hubgm107.fuc5.h` replaced:

```bash
tools/build-fuc.sh .../hubgm107.fuc5 /tmp/hubgm107-echo.fuc5.h
# copy into a source tree, then:
make -j"$(nproc)" -C /lib/modules/$(uname -r)/build M="$PWD" \
     CONFIG_DRM_NOUVEAU=m LLVM=1 modules
```

The target kernel is built with Clang; `LLVM=1` is required (GCC rejects
`-mllvm`).

---

## 5. Implemented: context-switch watchdog

The internal FECS has no remaining user-facing gap that the ZCULL path needs.
The first real firmware feature is the **CTXCTL watchdog**:

- `CC_WATCHDOG` (`0x409430`): `TIME_REMAINING[29:0]`, `ENABLE[31]`.
- The internal path never armed it; only the external-FECS path calls
  `SET_WATCHDOG_TIMEOUT` (`0x21`).  The kernel ISR already handles the
  host-visible `INTR_UP` bit 19 (`"FECS watchdog timeout"` +
  `gf100_gr_ctxctl_debug()`).
- The counter advances with **active CTXCTL time**, not wall-clock time.  At
  idle the PGRAPH clock is gated and the counter barely moves, so an idle GPU
  cannot fire it.
- `patches/0044-drm-nouveau-maxwell1-fecs-ctxsw-watchdog.patch` arms
  `0x80000000 | 0x3fffffff` at the top of `ctx_chan`/`ctx_xfer` and disarms at
  the end, guarded by `NVKM_FECS_CTXSW_WATCHDOG` so only `hubgm107.fuc5.h`
  changes.
- The same firmware records the current stage in `CC_SCRATCH[8]` (`0x409820`)
  and the active channel in `CC_SCRATCH[9]` (`0x409824`).  On a timeout the
  kernel logs `FECS watchdog timeout (ctxsw stage ... chan ...)`, so the stall
  can be attributed to the idle wait, `ctx_load`, the GPC transfer, the strand
  transfer, or the mmctx transfer.
  - Stages: `0x01` xfer entry, `0x02` idle done, `0x03` exec, `0x04` load
    entry, `0x05` load done, `0x06` GPC issued, `0x07` mmctx done, `0x08`
    GPC done, `0x09` strand done, `0x0a` xfer done, `0x0b` chan entry,
    `0x0c` chan done.
- On the timeout the GR ISR schedules `gf100_gr_wd_work`, which calls
  `nvkm_fifo_engine_stuck(&gr->base.engine)`.  The FIFO marks the GR engine
  stuck and schedules the existing runlist recovery.  `nvkm_runl_rc()` now
  resets a stuck engine even when `nvkm_engn_cgrp_get()` returns no channel
  group (`cxid not valid`), and still falls back to the wedged/kill-channels
  path when the reset fails.  This is what turns the watchdog from a log line
  into recovery: the stuck engine is reinitialised instead of remaining
  wedged until reboot.

Injected-fault test on `GM108` (`0x01` / `0xdeadbeef`, an invalid channel
pointer):

```text
fifo: fault ... UNBOUND_INST_BLOCK on channel -1
gr: FECS watchdog timeout (ctxsw stage 0x4 chan deadbeef)
fifo:000000: rc scheduled
(GR reset / FECS reinitialised; CC_SCRATCH[8..9] cleared)
GPU smoke test: 2148 passes/s
```

Stage `0x04` is `ctx_load` entry, so the stall was exactly where the bad
channel header was fetched.  The runlist recovery ran, the engine came back,
and the desktop stayed alive.

Measured on `GM108`:

- userspace `--wd-arm 0x100` + a 5-minute glmark2 run → the counter reached
  zero and `dmesg` showed `gr: FECS watchdog timeout`; the GPU kept running.
- the installed firmware leaves the register at `0` at idle and produces no
  timeouts during normal rendering.
- `0x7e` is rejected by the watchdog build (`0x007e0001`), proving the new
  blob is loaded.

A stuck `ctx_xfer_idle`/`xdld`/`xdwait` (the `cxid not valid` scenario) now
raises a host-visible event instead of hanging silently.  Turning that event
into automatic engine recovery still needs a kernel-side action (mark the
runlist wedged and reset), tracked in `WEDGED_RUNLIST_HANG.md`.

The two firmware projects that were open after the watchdog are closed, one
way or the other: the pipeline halt is implemented (§8), and ELPG is
something the proprietary driver does not do on this board (§9).  How
both were determined is in §7.

The highest-value unsigned-Falcon target on Maxwell 1 is the **PMU**, not the
FECS: `nvkm/subdev/pmu/gm107.c` loads the in-kernel `gk208.fuc5.h` blob, and
the same `tools/build-fuc.sh` toolchain assembles it.  That is where PLL and
memory reclocking live (see the Maxwell 1 row in `docs/TODO.md`).

---

## 6. Performance: what firmware can and cannot buy

Firmware on this board is **not** a frame-rate lever.  Under NVK load the
GM108 already runs at its ceilings (`1176 MHz` GPC, `1001 MHz` memory, PCIe
Gen3) and reports `93..97 %` busy from the `PPWR` counters, so there is no
clock, link or sequencing slack for a custom FECS or PMU program to recover.
The stock PMU MEMX sequencer already drives every memory transition, and the
host-side context image matches NVIDIA's (icmd table 845/845).

What firmware work is still good for: recovery (the watchdog above and the
pipeline halt in §8) and context-switch latency.

The measured gap to NVIDIA is in fill and texture throughput, and the one
kernel-side difference the audit found is host C, not firmware: the RM's
second-pass GR init, ported as opt-in `config=NvMaxwell1GrTuning` in `0045`.  See
[`GM108_GR_RM580_AUDIT.md`](GM108_GR_RM580_AUDIT.md).

---

## 7. Reading NVIDIA's own Falcon firmware from an `mmiotrace`

The proprietary driver uploads its FECS and GPCCS as plain words through the
falcon's memory ports, so an `mmiotrace` of its init contains both programs
verbatim.  From the GM108 capture (`2026-12-09`, BAR0 at `0xd3000000`):

| Image | Port | Words | Trace time |
| :--- | :--- | :--- | :--- |
| FECS code | `0x409184` | 4160 | `13.955 s` |
| FECS data | `0x4091c4` | 485 | `13.952 s` |
| GPCCS code | `0x41a184` | 2432 | `13.930 s` |
| GPCCS data | `0x41a1c4` | 511 | `13.926 s` |

Both disassemble completely, with no unknown instruction, using the same ISA
the in-tree blobs are built with:

```bash
awk '$1=="W" && strtonum($5) == 0xd3409184 { printf "%08x\n", strtonum($6) }' \
    mmiotrace.raw > fecs.hex
envydis -m fuc -V fuc5 -w -n fecs.hex
```

`-w` is required: without it `envydis` reads its input one byte per word.
The data section of both images begins with an ASCII build date.

Registers appear as Falcon I/O addresses,
`((offset & 0xffc) << 6) | (index << 2)` with the offset taken inside the
falcon's own `0x409000` or `0x41a000` window.  `mov $r9 0x30700;
iowr I[$r9]` is therefore a write to `NV_PGRAPH_FECS_INTR_UP_SET`
(`0x409c1c`).  The names used below come from `macros.fuc` and from envytools'
`rnndb/graph/gf100_pgraph/ctxctl.xml`.

How the `580.196.07` FECS handles host commands (command in `$r10`, argument
in `$r11`):

- The interrupt handler reads `FIFO_CMD`/`FIFO_DATA`, acks the FIFO and hands
  the pair to a dispatcher.
- The dispatcher sorts commands into three 8-entry ring buffers with the same
  layout as the in-tree `queue_put`/`queue_get`: a general one, one for
  `0x04`, `0x05`, `0x07`, `0x38`, `0x39`, and one for `0x10002`.
- The main loop sleeps until one of the three is non-empty, then services
  each in turn.
- Control commands answer in `CC_SCRATCH[1]`: `1` success, `2` failure.  That
  is what the host helper `gf100_gr_fecs_ctrl_ctxsw()` polls; it was written
  for this firmware.

`HALT_PIPELINE` (`0x04`), as decoded:

1. write `0x100` to `0x400144`, acknowledging a PGRAPH interrupt bit;
2. send command `4` to every GPC (see below);
3. wait for `SIGNAL` bit 14;
4. set `0x12` in `0x404170` and wait for its bit 4 to clear;
5. if `0x40988c` bit 4 is clear, done: the engine is already quiet;
6. otherwise request a pause and keep power and enables: `RED_SWITCH`
   (`0x409614`) `|= 0x771`, `GPC_BROADCAST.GPCCS RED_SWITCH` (`0x41a614`)
   `|= 0xa22`, ROP broadcast (`0x408a10`) `|= 0x444`;
7. write `PAUSE` (`8`) to `ENGINE_TRIGGER` (`0x409c08`);
8. wait for `SIGNAL` bit 15 and then bit 8, each for at most as many polls as
   the argument says (the host passes `0xffffffff`);
9. set `0x11` in `0x404170` and wait for bit 4 to clear;
10. disarm `CC_WATCHDOG`, set the firmware's halted flag and return the poll
    count.  The caller reports `2` when the count equals the argument.

On the GPC side command `4` makes each GPCCS poll a per-TPC status register
until bit 30 is set, wait for its own `SIGNAL` bit 14, set its bit in the
HUB's `BAR_SET` (`0x409418`), disarm its watchdog and set its halted flag.
Command `5` is ignored there.

`RESUME` (`0x05`) sends command `5` to the GPCs and clears the halted flag.
It leaves the pause bits alone: the next context load rewrites all three
registers, which the in-tree `ctx_redswitch()` does as well.

`0x38`/`0x39` set and clear a flag that keeps the FECS from taking context
switches (after saving the current context, when one is loaded).  nouveau
only calls them from the GP100 MMU-fault path, so Maxwell 1 never needs them.

---

## 8. Implemented, running on the hardware, halt not sent yet: pipeline halt (`0046`)

With the in-tree firmware `gf100_gr_reset()` used to skip the halt: disable
the engine, `fini()` — which stops the Falcon wherever it is — and reset.
`patches/0046-drm-nouveau-maxwell1-fecs-halt-pipeline.patch` gives the
Maxwell 1 HUB firmware the two commands.

Firmware (`hub.fuc`, under `NVKM_FECS_PIPELINE_HALT`, defined only by
`hubgm107.fuc5`):

- command `0x0004` → `ctx_halt`: trigger `IDLE` and wait for
  `ENGINE_STATUS.IDLE_BUSY` to clear; set `0x12` in `0x404170` and wait for
  bit 4.  If `UNK86C` (`0x40988c`) bit 4 is clear, answer `1`.  Otherwise set
  the same three masks as the NVIDIA firmware, trigger `PAUSE`, finish the
  `0x404170` handshake with `0x11` and answer `1`.
- command `0x0005` → `ctx_resume`: clear the three pause bits and answer `1`.
- Every wait is bounded: `0x400000` polls for the idle wait and `0x100000`
  for each handshake.  A wait that runs out answers `2`.  Only the last one
  runs after the pause has been requested.

Not reproduced, because they need NVIDIA's GPC firmware: the GPC broadcast
and the TPC idle polls behind it, the `SIGNAL` bit 14 and 15 waits, and the
PGRAPH interrupt acknowledge.

Host: `config=NvFecsHaltPipeline=true` makes `gf100_gr_fecs_halt_pipeline()`
send `0x04` on the in-tree firmware as well.  Only the Maxwell 1 function
table sets `fecs.halt_pipeline`, so on the other generations the option is
ignored.  The name is generic on purpose: the host path is the same one the
external-firmware path uses on every generation, and an in-tree firmware of
another generation that learns the two commands enables the option by setting
that member.  A halt the firmware cannot complete is logged as a warning and
the reset proceeds; a completed one logs `gr: pipeline halted for reset`.

Verified:

- the data section is unchanged, the other GM107 blobs still build
  byte-identically, and `hubgk208`, built from the same `hub.fuc`, is
  unchanged;
- `tools/fuc-equiv.py` on the old and new listing: 26 of 27 functions are
  identical modulo relocation, the 27th gained the 8-instruction dispatch and
  nothing else, and the only additions are `ctx_halt` (65 instructions) and
  `ctx_resume` (24);
- the module builds with Clang on `7.3.8` and GCC on `6.18.67`.

Hardware: the image with `NvFecsHaltPipeline=true` passes three GR
initialisations and the NVK tests in
[`GM108_BOOT_ANOMALIES_RCA.md`](GM108_BOOT_ANOMALIES_RCA.md) §1 without a
watchdog timeout or a reset, proving the dispatch loop and the context
switches.  The idle poke (step 1) exercises both commands: `0x04 0xffffffff`
changes `CC_SCRATCH[1]` from `0x00014b00` to `1` with `CC_SCRATCH[5]` clear,
`0x05` leaves `1` in `CC_SCRATCH[1]` and `0` in `CC_SCRATCH[5]`, FECS IRQ
status stays `0`, and an NVK `vk-gr-stress64` run produces its normal hash.
The under-load poke (step 3) also passes: `0x04` and `0x05` keep
`CC_SCRATCH[5]` clear and FECS IRQ at `0`, a 600-frame `vk-gr-stress64`
workload finishes cleanly at its normal FPS and hash, and no GR fault, reset
or watchdog timeout appears.  The fault-injection reset (step 2) recovers
the GPU, but the halt itself times out (`pipeline halt failed (-110),
resetting anyway`) because the injected stuck `ctx_load` keeps FECS from
answering.  `gf100_gr_fecs_ctrl_ctxsw()` takes a `warn` flag and the in-tree
halt path passes `false`, so the recoverable timeout logs only the single
`nvkm_warn` line with no `dev_WARN` stack; the reset completes, the NVK
smoke test passes (`1793.3 passes/s`), and the success path
(`gr: pipeline halted for reset`) is unverified.

After a halt the engine is meant to be reset.  A context load clears the
pause bits too, so a later channel switch resumes it; whether `0x05` alone
lets work continue without a switch is unknown.

Testing it, least risky first:

1. **Verified, GPU idle:** `sudo fecs-poke 0x04 0xffffffff` leaves `1` in
   `scratch[1]` of the `after:` dump (`scratch[5]` clear, engine status `0`),
   and `sudo fecs-poke 0x05` leaves `1` as well; no error, no FECS IRQ, and
   an NVK run matches its normal readback hash.
2. **Fault injection: recovery works with halt failure.** Injected
   `0x01 0xdeadbeef` gives `UNBOUND_INST_BLOCK`, `FECS watchdog timeout
   (ctxsw stage 0x4 chan deadbeef)`, `watchdog recovery - resetting stuck
   engine`, and `gr: pipeline halt failed (-110), resetting anyway`, then a
   clean GR reset (with tuning re-applied when the option is on) and a
   `1793.3 passes/s` NVK smoke test.  There is no `WARNING:`/stack dump:
   the in-tree halt path passes `warn=false` to `gf100_gr_fecs_ctrl_ctxsw()`.
   The `pipeline halted for reset` success path is unverified.
3. **Verified under load:** with `vk-gr-stress64 dynamic` running,
   `0x04 0xffffffff` and `0x05` leave `CC_SCRATCH[5]` clear (`0`), FECS IRQ
   `0`, trace stage `0x0a`; the 600-frame workload finishes with `rc=0` at
   `78.8 fps` and its normal hash, with no new dmesg lines.

---

## 9. ELPG: the proprietary driver does not use it on this board

Engine-level power gating needs the FECS reglist mechanism:
`gf100_gr_fecs_elpg_bind()` sends `0x30`, `0x31` and `0x32` to bind the
register lists that are saved before the engine loses power.  Upstream
disables the call and notes that the RM enabled ELPG on Kepler and Turing but
on none of the GPUs in between, as decided by PCI ID.

The GM108 capture agrees:

- the RM sent six FECS methods in total: `0x21`, `0x10`, `0x16`, `0x25` at
  init and `0x03`, `0x09` when the first channel was set up.  No reglist bind.
- the host touched the PMU only while bringing the driver up: 2552 writes in
  BAR0 `0x10a000..0x10afff` at `13 s` (the firmware upload among them), 22 at
  `15 s` (data-memory addressing for reads, no message) and 108 at `17 s`
  (two short messages, one carrying an ASCII board identification:
  `1347-655-A2`, a VBIOS-style version string, the PCI IDs and four hash
  words).  Nothing between `17.63 s` and the end of the capture at `19.63 s`.
- the proprietary modules hold only registry keys for it, never a symbol
  name: `470.256.02` has `RMElpg`, `RMElpgStateOnInit`, `RmAelpgExpIdleMask`
  and `RmBug3530097GrElpg`; `390.157` the first two, `RmAelpgExpIdleMask` and
  `RMElpgThresholdMs`; the traced `580.196.07` only `RMElpg` and
  `RMElpgStateOnInit`.
- envytools' database names the per-block `ELPG0`/`ELPG1` registers and not a
  single bit of them.

There is no sequence to port.  Doing it anyway would mean writing reglist
save and restore into both Falcon programs, inventing the PMU gating script,
and finding the host-to-PMU protocol by experiment on hardware that may not
support it.  Not attempted.
