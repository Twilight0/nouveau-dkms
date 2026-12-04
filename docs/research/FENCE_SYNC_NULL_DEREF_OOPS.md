# Kernel NULL Pointer Dereference in `nouveau_fence_sync` & Compositor `D`-State Deadlock (2026-12-04)

## 1. Incident Summary

- **Machine:** Dell XPS L702X, NVIDIA GeForce GT 555M (`GF106M` / Fermi)
- **Kernel:** `6.18.65-x64v2-xanmod1`
- **Driver:** `nouveau-dkms 3.1.0` (`nouveau(OE)`)
- **Compositor:** Qtile (Wayland), PID `754`
- **Symptom:** Desktop froze completely; `qtile` IPC timed out and its main thread (`754`) was permanently stuck in uninterruptible sleep (`Dsl+`, `wchan: nouveau_gem_object_close`).
- **Ruled Out:**
  - **Not a PCIe link drop:** `01:00.0` `COMMAND=0407` and `BAR0=d4000000` remained intact, and DDR3 VBIOS reclocking continued operating normally after the freeze.
  - **Not a wedged Fermi runlist:** No `nv50_runl_wait` / `SCHED_ERROR` timeouts occurred.

---

## 2. Kernel Oops & Disassembly Proof

At `19:21:14`, `vivaldi-bin` (PID `1742`) triggered a kernel Oops inside `nouveau_gem_ioctl_pushbuf()` → `nouveau_fence_sync()`:

```text
BUG: kernel NULL pointer dereference, address: 0000000000000040
#PF: supervisor read access in kernel mode
#PF: error_code(0x0000) - not-present page
Oops: Oops: 0000 [#1] SMP NOPTI
CPU: 1 UID: 1000 PID: 1742 Comm: vivaldi-bin Tainted: G           OE       6.18.65-x64v2-xanmod1
RIP: 0010:nouveau_fence_sync+0x1db/0x270 [nouveau]
Code: a8 53 d5 c0 0f 95 c1 48 3d 70 53 d5 c0 0f 95 c0 84 c1 75 2c e8 06 cb 25 c3
      49 8b 74 24 50 48 85 f6 74 18 48 8b 86 f0 00 00 00 <48> 8b 40 40
      48 8b 8b f0 00 00 00 48 3b 41 40 74 35 e8 ff ca 25 c3
RAX: 0000000000000000  RBX: ffff89a148211400  RSI: ffff89a3afd7bc00
R12: ffff89a2a8b5b5a0  CR2: 0000000000000040
Call Trace:
 nouveau_gem_ioctl_pushbuf+0x9f7/0x18c0 [nouveau]
 drm_ioctl_kernel+0xbe/0x100
 drm_ioctl+0x37b/0x510
 nouveau_drm_ioctl+0x76/0xc0 [nouveau]
```

### Mapping Machine Code to `nouveau_fence.c`

In `/usr/src/nouveau-dkms-3.1.0/nouveau_fence.c` lines 378–383:

```c
rcu_read_lock();
prev = rcu_dereference(f->channel);
local = prev && prev->cli->drm == chan->cli->drm;
if (local && (prev == chan ||
              fctx->sync(f, prev, chan) == 0))
    must_wait = false;
rcu_read_unlock();
```

Exact instruction decode:

```asm
49 8b 74 24 50        mov  rsi, [r12 + 0x50]   ; prev = rcu_dereference(f->channel)  (RSI = ffff89a3afd7bc00)
48 85 f6              test rsi, rsi            ; prev != NULL
74 18                 jz   ...
48 8b 86 f0 00 00 00  mov  rax, [rsi + 0xf0]   ; rax = prev->cli  (RAX = 0x0000000000000000!)
48 8b 40 40           mov  rax, [rax + 0x40]   ; <-- FAULT! prev->cli->drm -> CR2 = 0x40
48 8b 8b f0 00 00 00  mov  rcx, [rbx + 0xf0]   ; rcx = chan->cli
48 3b 41 40           cmp  rax, [rcx + 0x40]   ; prev->cli->drm == chan->cli->drm
```

`f->channel` (`prev`) was non-NULL, but `prev->cli` was `NULL`, causing a NULL pointer dereference at offset `0x40` (`struct nouveau_cli::drm`).

---

## 3. Root Cause: Use-After-Free in `nouveau_fence_no_signaling()`

In `nouveau_fence.c`, there are only **two** places where a fence is removed from `fctx->pending`:

1. **`nouveau_fence_signal()` (lines 52–59) — CORRECT:**
   ```c
   dma_fence_signal_locked(&fence->base);
   list_del(&fence->head);
   rcu_assign_pointer(fence->channel, NULL);
   ```

2. **`nouveau_fence_no_signaling()` (lines 477–500) — BUGGY:**
   Used as `.enable_signaling` by both `nouveau_fence_ops_legacy` and `nouveau_fence_ops_uevent` (via `nouveau_fence_enable_signaling()`):
   ```c
   if (nouveau_fence_is_signaled(f)) {
       list_del(&fence->head);

       dma_fence_put(&fence->base);
       return false;
   }
   ```

### Exact Failure Sequence

1. A fence `f` on some channel `prev` has already completed in hardware when `dma_fence_enable_sw_signaling()` / `dma_fence_add_callback()` runs.
2. `nouveau_fence_no_signaling()` sees `nouveau_fence_is_signaled(f) == true`, removes `f` from `fctx->pending` via `list_del(&fence->head)`, drops the pending-list ref, and returns `false` **without setting `rcu_assign_pointer(fence->channel, NULL)`**.
3. Because `.enable_signaling` returns `false`, `dma_fence` core marks `f` signaled directly without calling `nouveau_fence_signal()`.
4. Later, channel `prev` is closed (`nouveau_channel_del()` → `nouveau_fence_context_del()` → `nouveau_fence_context_kill()` → `synchronize_rcu()` → `kfree(prev)`). Because `f` was already unlinked from `fctx->pending`, `nouveau_fence_context_kill()` **never clears `f->channel`**.
5. `f` remains attached to a shared GEM BO's `dma_resv` object until pruned, holding a **dangling `f->channel` pointer** into freed/reused slab memory.
6. `vivaldi-bin` submits a pushbuffer referencing that BO (`nouveau_gem_ioctl_pushbuf()`). After acquiring `ttm_bo_reserve()` (`dma_resv` lock) on the BO, it enters `nouveau_fence_sync()`.
7. `nouveau_fence_sync()` reads `prev = rcu_dereference(f->channel)` (dangling/zeroed slab), loads `prev->cli == NULL`, and crashes dereferencing `prev->cli->drm` (`CR2 = 0x40`).

---

## 4. Why `qtile` Froze Permanently (`D` State)

- Because `vivaldi-bin` (PID `1742`) died with a kernel Oops inside `nouveau_gem_ioctl_pushbuf()` **after** reserving its GEM BOs, the kernel aborted the task without running `ttm_bo_unreserve()`, permanently leaking the BO's `dma_resv` (`ww_mutex`) lock.
- When `qtile` (PID `754`) subsequently closed that shared buffer via `nouveau_gem_object_close()` (`nouveau_gem.c:199`):
  ```c
  ret = ttm_bo_reserve(&nvbo->bo, false, false, NULL);
  ```
  its main compositor thread entered uninterruptible sleep (`interruptible = false`, `Dsl+`, `wchan: nouveau_gem_object_close`) waiting on the permanently leaked lock.
- Qtile's last log entry was at `19:21:32` (18 seconds after the Oops), and `qtile cmd-obj` IPC timed out completely.
- Because `qtile` is stuck in `D` state on a lock leaked by a kernel Oops, **a reboot is required** to recover the session.

*(Note: A secondary load factor was also present during investigation—`llama-cli` PID `54322` running `gpt-oss-20b-Q4_K_M.gguf` on `CLBlast0` was using ~101% CPU and 33% RAM with `8.1 GiB` swap used and `kswapd0` active—but the desktop freeze itself was caused strictly by the `19:21:14` Oops and `qtile` `D`-state deadlock.)*

---

## 5. Recommended Fix for `nouveau-dkms`

Patch `nouveau_fence.c` in two places:

1. **Primary fix — clear `fence->channel` in `nouveau_fence_no_signaling()`** (fixes the UAF for `nouveau_fence_sync()`, `nouveau_fence_is_signaled()`, and `nouveau_fence_done()`):
   ```c
   if (nouveau_fence_is_signaled(f)) {
       list_del(&fence->head);
       rcu_assign_pointer(fence->channel, NULL);

       dma_fence_put(&fence->base);
       return false;
   }
   ```

2. **Defensive guard in `nouveau_fence_sync()`** (skip already-signaled fences and verify `prev->cli`):
   ```c
   if (dma_fence_is_signaled(fence))
       continue;
   ```
   and:
   ```c
   rcu_read_lock();
   prev = rcu_dereference(f->channel);
   local = prev && prev->cli && prev->cli->drm == chan->cli->drm;
   ```
