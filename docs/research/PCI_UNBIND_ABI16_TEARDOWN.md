# PCI unbind with a live ABI16 channel oopses nouveau teardown

## Context

Testing `NvPmEnableGating` requires a module reload because the option is
read once in `nvkm_therm_ctor()`.  `modprobe -r nouveau` refused to unload
the module (`refcnt = 5`) on the Lenovo 940M (`10de:1347`, GM108), so a test
helper unbound the PCI device instead:

```text
echo 0000:06:00.0 > /sys/bus/pci/drivers/nouveau/unbind
```

That is not a safe substitute for a module reload.  The dGPU was still
runtime-suspended and had an open ABI16 channel from a graphical client
(`kwin_wayland`/Xwayland on the i915 card through PRIME).  The unbind ran
the nouveau remove path with that channel still alive and the machine
froze; a hard reboot was required.

## Kernel log

Previous boot, `2026-12-11 01:35:16` (`journalctl -b -1 -k`):

```text
WARNING: include/drm/ttm/ttm_resource.h:407 at nouveau_ttm_fini+0x1d1/0x210 [nouveau]
WARNING: include/drm/ttm/ttm_resource.h:407 at ttm_device_fini+0x1c3/0x2a0 [ttm]

BUG: kernel NULL pointer dereference, address: 0000000000000028
Oops: 0000 [#1] SMP PTI
RIP: 0010:nouveau_fence_emit+0x48/0x170 [nouveau]
Call Trace:
 nouveau_fence_new+0x47/0xb0 [nouveau]
 nouveau_channel_idle+0x58/0xe0 [nouveau]
 nouveau_abi16_chan_fini+0x65/0x1a0 [nouveau]
 nouveau_abi16_fini+0x9b/0xd0 [nouveau]
 nouveau_drm_device_fini+0x1c4/0x210 [nouveau]
 nouveau_drm_device_remove+0x39/0xb0 [nouveau]
 nouveau_drm_remove+0x2a/0x40 [nouveau]
 pci_device_remove+0x45/0xb0
 device_release_driver_internal+0x1c2/0x320
 unbind_store+0xc9/0xf0
```

The first WARN reports TTM resources that were still allocated when
`nouveau_ttm_fini()` ran.  The fatal fault is later: `nouveau_abi16_fini()`
calls `nouveau_abi16_chan_fini()` for the still-open channel, which calls
`nouveau_channel_idle()` and then `nouveau_fence_new()`/`nouveau_fence_emit()`
after the channel and fence state have already been released.  The null
dereference kills the unbinding process with IRQs disabled; a second fault
in `ttm_resource_free()` from `nouveau_gem_object_del()` (triggered when
`kwin_wayland` died) ends with:

```text
Fixing recursive fault but reboot is needed!
```

There was no `pstore` entry after the hard reboot; the journal from the
previous boot is the only record.

## Safe procedure

1. Do not unbind a live nouveau PCI device to force a reload.
2. If `modprobe -r nouveau` refuses, log out of the graphical session (or
   boot to a TTY), then run `modprobe -r nouveau`.
3. For the `NvPmEnableGating` A/B, the safe path is a reboot with the option
   in the module configuration, not an in-place unbind:
   - add `config=NvPmEnableGating=true` (combined with the existing
     `config=` values, comma-separated) to the modprobe options,
   - reboot, run the benchmark,
   - remove the option, reboot, run the baseline.
4. `scratch/gm108-validate.sh blcg` now refuses to unbind and only uses
   `modprobe -r`; it tells the caller to log out or reboot when that fails.

## Possible driver hardening (not implemented)

The remove path should be robust against an open ABI16 channel:

- skip `nouveau_channel_idle()`/fence emission once the device is being
  removed, or make `nouveau_fence_emit()` tolerate a torn-down channel;
- drain or reject outstanding TTM resources before `nouveau_ttm_fini()`
  instead of only warning at `ttm_resource.h:407`;
- make the ABI16 fini path drop channels without kicking the GPU.

This is outside the current Maxwell 1 changes; the immediate fix is to make
the test procedure never unbind the device.
