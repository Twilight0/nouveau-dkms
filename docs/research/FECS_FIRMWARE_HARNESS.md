# Custom FECS/GPC Firmware Harness (Maxwell 1)

Status: FECS toolchain and command dispatch verified on `GM108` (`GeForce 940M`,
`10de:1347`) with `nouveau-dkms` `3.1.1` on `7.3.8-1-cachyos`.

This note records how the in-kernel `PGRAPH` HUB/GPC Falcon blobs are rebuilt,
how the host talks to the FECS, and why a custom FECS does **not** unlock the
ZCULL context-switch size.

---

## 1. Build toolchain

The kernel ships pre-assembled `nvkm/engine/gr/fuc/*.fuc5.h` blobs; the
`.fuc`/`.fuc3`/`.fuc5` sources are not part of the build.  The current
envytools frontend is `envyas` (CMake build under `scratch/envytools`), and it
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
sudo scratch/fecs-poke 0x16          # stock: rejected with 0x00160001
sudo scratch/fecs-poke 0x7e 0x1234  # custom echo: returns 0x1234
```

`scratch/fecs-poke.c` maps BAR0 through `/dev/mem` (needs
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

Remaining firmware projects:

1. **ELPG / power gating** — the `0x30`/`0x31`/`0x32` reglist bind methods are
   currently external-FECS only and gated behind `if (0)` because they need PMU
   cooperation.  This is a PMU project more than a FECS one.
2. **Pipeline halt / ctxsw pause** (`0x04`, `0x38`, `0x39`) — the internal path
   skips `gf100_gr_fecs_halt_pipeline()`; implementing it could make GR reset
   safer, but the current reset path works without it.

The highest-value unsigned-Falcon target on Maxwell 1 is the **PMU**, not the
FECS: `nvkm/subdev/pmu/gm107.c` loads the in-kernel `gk208.fuc5.h` blob, and
the same `tools/build-fuc.sh` toolchain assembles it.  That is where PLL and
memory reclocking live (see the Maxwell 1 row in `docs/TODO.md`).
