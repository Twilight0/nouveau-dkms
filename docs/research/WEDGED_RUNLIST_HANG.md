# Post-Recovery Wedged Runlist Hang (`drm_atomic_helper_wait_for_fences`)

## 1. Incident Summary

Observed on `Dell XPS L702X` (`GF106` / `GT 555M`, kernel `6.18.65-x64v2-xanmod1`, `nouveau-dkms` with `0016-drm-nouveau-fifo-kill-channels-on-rc-failure.patch`):

1. **`09:47:23`** — `deqp-vk[77671]` triggered a null-VA `PGRAPH` MMU fault:
   ```text
   nouveau 0000:01:00.0: fifo: fault 00 [READ] at 0000000000000000 engine 00 [PGRAPH] client 05 [HUB/CTXCTL] reason 00 [PT_NOT_PRESENT] on channel 9 [00bf6fd000 deqp-vk[77671]]
   nouveau 0000:01:00.0: fifo:000000: rc scheduled
   nouveau 0000:01:00.0: fifo:000000:0009:0009:[deqp-vk[77671]] errored - disabling channel
   ```
2. **`09:47:33`** — `nvkm_runl_rc()` failed to reset/drain the runlist, and **`0016` fired**:
   ```text
   nouveau 0000:01:00.0: fifo:000000: rc recovery failed - killing remaining channels
   ```
   All existing channels (`deqp-vk`, `qtile[891]`, `Xwayland[1126]`, `wezterm-gui`, `vivaldi-bin`, `swaync`, etc.) were errored and removed, signaling their in-flight `dma_fence`s and keeping the desktop alive initially (DDR3 reclocking `324 <-> 900 MHz` continued working at `09:47:35`, `09:48:13`, `09:49:55`, `09:50:22`).
3. **`09:50:03`** — `deqp-vk` teardown hit `nvkm_runl_preempt_wait+0xe1/0x110` timeout (`nouveau_abi16_chan_fini -> nvkm_chan_cctx_bind -> nvkm_chan_preempt`), leaving `PGRAPH`/runlist hardware wedged.
4. **`~09:54`–`10:14:56`** — A subsequent modeset/atomic commit from `qtile:79856` (`drm_mode_setcrtc -> nv50_disp_atomic_commit -> drm_atomic_helper_wait_for_fences -> dma_fence_wait_timeout -> dma_fence_default_wait`) waited indefinitely on a **newly** submitted `dma_fence` while holding the DRM modeset mutex, blocking `python3:820` (`qtile`) for `>1208 s`:
   ```text
   INFO: task python3:820 is blocked on a mutex likely owned by task qtile:79856.
   ```

---

## 2. Root Cause (`0016` Gap)

[`0016-drm-nouveau-fifo-kill-channels-on-rc-failure.patch`](../../patches/0016-drm-nouveau-fifo-kill-channels-on-rc-failure.patch) solves **in-flight** deadlocks by calling `nvkm_chan_error(chan, false)` and `nvkm_chan_remove_locked(chan)` on all channels currently on the runlist when `nvkm_runl_rc()` fails (`nvkm_engine_reset()` or `runl->func->wait()` fails).

However, `nouveau` does **not** record that the runlist/GPU is permanently wedged:

- Any **new** channel created *after* `09:47:33`, or any **new** `nouveau_fence` emitted before userspace notices its old channel died, is not covered by the one-shot loop in `nvkm_runl_rc()`.
- `drm_atomic_helper_wait_for_fences()` calls `dma_fence_wait(..., MAX_SCHEDULE_TIMEOUT)`. If a newly attached framebuffer carries a `nouveau_fence` emitted against a wedged `PGRAPH`/runlist, `dma_fence_default_wait()` sleeps forever while `drm_mode_setcrtc()` holds `drm_modeset_lock_all()`, deadlocking any subsequent DRM/KMS caller (`python3:820`).

---

## 3. Possible Solutions

### Solution A (Recommended): Persistent `wedged` State + Immediate Fence/Submission Rejection
1. **Mark the runlist/device wedged in `nvkm_runl_rc()`** (`nvkm/engine/fifo/runl.c`):
   - Add `bool wedged;` (or `atomic_t wedged` on `struct nvkm_device` / `struct nvkm_runl`) set when `runl->func->wait(runl) || reset_failed` triggers in `nvkm_runl_rc()`.
2. **Reject new channel binding & pushbufs on a wedged runlist**:
   - In `nvkm_chan_new_()` / `nvkm_runl_add()` (or `nouveau_gem_ioctl_pushbuf()`), return `-ENODEV` / `-ECANCELED` immediately if the target runlist/device is `wedged`.
3. **Immediately error-signal any fence emitted on a wedged device/channel** (`nouveau_fence.c`):
   - In `nouveau_fence_emit()`, if the channel is killed or the device/runlist is wedged, set `dma_fence_set_error(&fence->base, -ENODEV)` and `dma_fence_signal(&fence->base)` immediately (or refuse emission) so `drm_atomic_helper_wait_for_fences()` never blocks on a dead engine.

### Solution B: Bounded Fence Wait in `nv50_disp_atomic_commit()` (`dispnv50/disp.c`)
- Instead of relying on `drm_atomic_helper_wait_for_fences()`'s infinite `MAX_SCHEDULE_TIMEOUT`, wait with a bounded timeout (or poll/check device wedged state) before acquiring/holding modeset locks across display commits. If a GPU render fence times out, mark the fence `-ETIMEDOUT` / `-ENODEV` and proceed or abort the atomic commit cleanly without wedging the DRM modeset mutex.

### Solution C (Long-Term): Full `PGRAPH` Hard-Reset in `nvkm_runl_rc()`
- When `nvkm_engine_reset(engn->engine)` fails on `GF100+`, attempt a `PMC.ENABLE` (`0x000200`) `PGRAPH` reset + `FECS`/`GPCCS` re-init before declaring the runlist wedged.
- Even with Solution C, **Solution A** is still required as the safety net whenever hardware reset itself cannot recover.
