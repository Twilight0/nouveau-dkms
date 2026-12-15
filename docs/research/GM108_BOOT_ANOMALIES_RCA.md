# GM108 Boot Anomalies: RCA

Status: hardware analysis on the `GM108` (`GeForce 940M`, `10de:1347`,
Lenovo `17aa:504d`), kernel `7.3.8-1-cachyos`, command line
`nouveau.config=NvClkMode=auto,NvForcePost=1,NvBoost=1,NvPmEnableGating=true,NvMaxwell1GrTuning={true,false},NvFecsHaltPipeline=true iomem=relaxed`.
Both `0045` and `0046` work on the hardware.  Every error line is traced to
its source; the causes and the fixes are below.  `0050` carries the kernel
fixes for the three `PRIVRING` reads; the Mesa and machine fixes are
separate.

---

## 1. Hardware results for `0045` and `0046`

- `NvMaxwell1GrTuning`: `gr: applying RM 580.196.07 GR tuning` logs once
  per GR initialisation when enabled.  The option-off/on offscreen matrix on
  `NVK GM108` shows no measurable difference outside the noise of the short
  `dynamic-1` test; every readback hash matches.
- `NvFecsHaltPipeline`: the HUB image with `0x0004`/`0x0005` passes three GR
  initialisations and all NVK rendering without a `FECS watchdog timeout`,
  an `rc scheduled` or a `pipeline halt` line, proving the dispatch loop and
  context switches.  Idle and under-load `0x04`/`0x05` pass (no error/IRQ,
  NVK workload completes with its normal FPS and hash).  Fault-injected
  reset logs `pipeline halt failed (-110), resetting anyway` with no
  `WARNING:`/stack dump, resets cleanly and passes the NVK smoke test; the
  `pipeline halted for reset` success path is unverified.

Offscreen NVK matrix (`vk-gr-stress64`, `VK_ICD_FILENAMES` pinned to
`/usr/share/vulkan/icd.d/nouveau_icd.json`, `1600x900`, three rounds after a
warm-up, median FPS, one readback hash per test over all rounds):

| Test | On FPS | Off FPS | Hash |
| :--- | --: | --: | :--- |
| vertex-200000 | 402.9 | 404.2 | `6990dc5615a093af` |
| texture-rgba8-1024 | 10.9 | 10.9 | `8ef45037fb25ef6b` |
| texture-bc1-1024 | 292.3 | 294.3 | `61ada431830a307c` |
| texture-bc3-1024 | 268.5 | 266.5 | `9a1058deef14f98e` |
| texture-bc1-mip-2048 | 305.3 | 289.7 | `b3d3a1b622ca00be` |
| dynamic-1 / -4 / -16 | 988.3 / 296.7 / 79.0 | 558.8 / 294.7 / 79.1 | `ae9f611a899f0b83` |

PPWR utilization during the offscreen tests (`gpu_busy_detail`): GPU-bound,
GR-dominant, with GR at `74..99 %` and FB at `12..21 %` (`dynamic-16` GR
`97 %` / FB `21 %`, vertex GR `86 %` / FB `15 %`, textures GR `86..99 %` /
FB `12..20 %`).  The test invocations differ from the audit table in
[`GM108_GR_RM580_AUDIT.md`](GM108_GR_RM580_AUDIT.md) (warm-up, keep-alive
and frame count), and the short tests spend part of their run at the idle
clock.

Windowed, stock `vkmark` (13 scenes): `1740`, `1759`, `1759`; `glmark2` on
zink (16 scenes, 5 s each): `1392`.  All exit `0`.

---

## 2. Anomaly inventory

Error-like log lines and their counts:

| Message | Count | Source | Class |
| :--- | --: | :--- | :--- |
| `bus: MMIO read of 00000000 FAULT at 619444 [ PRIVRING ]` | 3 | `gm107_gr_init_bios_2()` | upstream code, register missing on this chip |
| `bus: MMIO read of 00000000 FAULT at 6013d4 [ PRIVRING ]` | 1 | `nvkm_lockvgac()` from devinit | upstream code, legacy VGA port does not answer |
| `bus: MMIO read of 00000000 FAULT at 022554 [ PRIVRING ]` | 1 | `gk104_ram_new_()` FBPA mask read | upstream code, Fermi/Kepler register moved on Maxwell |
| `vk-stress64`: `vulkan error -13` at `vkBindImageMemory` | every run | NVK bind request | Mesa |
| `NVRM: GPU 0000:06:00.0 is already bound to nouveau` and 8 more `NVRM`/`nvidia` lines | 232 | `nvidia_icd.json`, `10_nvidia.json`, `nvidia-modprobe` | machine setup |
| `pci 0000:06:00.0: ROM [mem size 0x... pref]: failed to assign` | 1 | firmware | not ours |
| `rtw88_8822ce ...: firmware failed to leave lps state` | 10 | Wi-Fi | not ours |

Nothing else: no FIFO fault, no `PAGE_NOT_PRESENT`, no timeout.

How to read the `PRIVRING` lines, because both addresses in the table are
misleading.  `gf100_bus_intr()` takes the address from `0x009084` and prints
`addr & 0x00fffffc`: the low two bits are dropped, and bit 1 of the original
value says write.  The data is read from `0x009088`, and the message goes
through `nvkm_error_ratelimited()`.  So `6013d4` is a **read** of `0x6013d5`,
and one line is one interrupt, not one access.

---

## 3. Read fault at `0x619444`

`gm107_gr_init_bios_2()` (`nvkm/engine/gr/gm107.c`), called from
`gf100_gr_init()`:

```c
if (!bit_entry(bios, 'P', &bit_P) &&
    bit_P.version == 2 && bit_P.length >= 0x2c) {
	u32 data = nvbios_rd32(bios, bit_P.offset + 0x28);
	if (data) {
		u8 ver = nvbios_rd08(bios, data + 0x00);
		u8 hdr = nvbios_rd08(bios, data + 0x01);
		if (ver == 0x20 && hdr >= 8) {
			data = nvbios_rd32(bios, data + 0x04);
			if (data) {
				u32 save = nvkm_rd32(device, 0x619444);
				nvbios_init(subdev, data);
				nvkm_wr32(device, 0x619444, save);
			}
		}
	}
}
```

`BIT_P + 0x28` is the ICCSENSE table (`nvkm/subdev/bios/iccsense.c`); its
header is version (`0`), header length (`1`), entry length (`2`) and entry
count (`3`).  The GR code takes bytes `+4..+7` of a version `0x20` header as
the offset of a VBIOS init script, runs it, and puts `0x619444` back
afterwards.  There is no comment upstream.

Facts:

- The read faults; the write of the saved value does not log.  The saved
  value is the fault result, so the restore writes `0`.
- One fault per GR initialisation, `0.5 ms` after the tuning line, so also
  long after the display engine is up.  It is not a unit-power case.
- The `580.196.07` `mmiotrace` of this board has no access to
  `0x619000..0x619fff`, and neither the in-tree PMU nor the GR firmware
  images contain a `9444` immediate.  Only host code reads it.
- nouveau touches nothing else in that block except `0x6194e8` (display
  init) and `0x619f04` (shadow RAMIN).
- The code is in the base tarball unchanged, and the message is reported on
  many machines: [kernel.org bug 205517](https://bugzilla.kernel.org/show_bug.cgi?id=205517)
  (open since 2019), [Red Hat Bugzilla 1576896](https://bugzilla.redhat.com/show_bug.cgi?id=1576896),
  [Arch forums](https://bbs.archlinux.org/viewtopic.php?id=245420).

Unknown: what the script writes on this board, and whether `0x619444` exists
on GM107.  The first needs an intact VBIOS image
(`sudo cp /sys/kernel/debug/dri/1/vbios.rom ...`; the local probe dumps are
garbled).

Fix: on GM108, skip the save and the restore and keep running the script.
The pair reads a register that does not answer and writes `0` back to it, so
nothing is lost.  GM107 stays as it is until the fault is reported there
too.

---

## 4. Read fault at `0x6013d4` (really `0x6013d5`)

`nvkm/engine/disp/vga.c` maps the legacy VGA ports to `0x601000 + port`:

```c
u8
nvkm_rdvgac(struct nvkm_device *device, int head, u8 index)
{
	nvkm_wrport(device, head, 0x03d4, index);
	return nvkm_rdport(device, head, 0x03d5);
}

bool
nvkm_lockvgac(struct nvkm_device *device, bool lock)
{
	bool locked = !nvkm_rdvgac(device, 0, 0x1f);
	...
```

The read of the CRTC data port is the access that faults.  Two callers:

- `nvkm_devinit_preinit()` in `nvkm/subdev/devinit/base.c` calls
  `nvkm_lockvgac(device, false)` unconditionally ("unlock the extended vga
  crtc regs"), and `nvkm_devinit_dtor()` locks them again.  This is the
  fault observed right after `fb: 2048 MiB DDR3`.
- `nv50_devinit_preinit()` reads `CR00` and `CR1A` to find out whether the
  firmware ran the init tables, but only when `post` is not already set.
  `NvForcePost=1` is on this machine's command line, so the probe is
  skipped.  Without it the two reads return `0`, the driver concludes
  "adaptor not initialised", POSTs, and logs the fault twice more.

The proprietary driver never touches `0x6013xx`, on this board or in the
trace.  The message is common on hybrid NVIDIA laptops at boot and at
resume, on many generations: [Fedora Discuss](https://discussion.fedoraproject.org/t/lenovo-laptop-problem-with-resume/134541)
(`PRIVRING`), [Ask Ubuntu](https://askubuntu.com/questions/1090312/resume-from-blank-screen-nouveau-00000100-0-bus-mmio-read-of-00000000-fault),
[Manjaro forum](https://forum.manjaro.org/t/kernel-nouveau-000000-0-bus-mmio-write-of-0000001f-fault-at-6013d4-ibus/100591)
(the write variant), [Arch forums](https://bbs.archlinux.org/viewtopic.php?id=255926).

Open: whether the ports answer once the display engine is running.  A root
MMIO read of `0x6013d5` after boot decides between "not decoded on this chip"
and "off until POST".  For this board it makes no difference: nothing needs
the unlock.

Fix: on GM108, do not call `nvkm_lockvgac()` from preinit or dtor, and do
not run the VGA probe: treat the board like the missing-display case and
POST.  That matches the probe outcome as well (zeros, then POST), so the
behaviour stays and the faults go.  A gate on `post` alone is wrong: on
a board the firmware did initialise, a forced POST is exactly when the
unlock can matter.

Both `0x619444` and `0x6013d4` are absent from the kernel log with `0050`.

---

## 4.1 Read fault at `0x022554`

A third `PRIVRING` fault appears once per boot right after
`fb: 2048 MiB DDR3`.  `gk104_ram_new_()` (`nvkm/subdev/fb/ramgk104.c`) reads
the FBPA disable mask for the partition configuration comparison:

```c
ram->parts = nvkm_rd32(device, 0x022438);
ram->pmask = nvkm_rd32(device, 0x022554);
```

`0x022554` is the Fermi/Kepler register (used by `ltc/gf100.c` and
`ramgf100.c`).  Maxwell moved the FBPA disable mask to `0x021c14`:
`gm107_ltc_oneinit()` and `gm107_ram_probe_fbp()` already read it, and the
proprietary `580.196.07` `mmiotrace` (`load.raw`) reads `0xd3021c14` seven
times and never `0xd3022554`.  On GM108 the old read faults, the bus handler
returns `0`, and `ram->pmask` becomes `0` (every partition treated as
enabled).  Fix in `0050`: on `GM100` (`GM107`/`GM108` and `GM200`/`GM204`)
read `0x021c14`; Kepler keeps `0x022554`.  The `0x022554` fault is only
visible when the VGA access in the same early-init window is skipped.

---

## 5. `vk-stress64` fails at `vkBindImageMemory`

`VK_ERROR_UNKNOWN` (`-13`) with the kernel returning `EINVAL` from
`DRM_IOCTL_NOUVEAU_VM_BIND`.  The ioctls were captured with an `LD_PRELOAD`
shim that prints the bind ops; the PTE kind travels in the low byte of an
op's `flags`.  The image is the test's `VK_FORMAT_D24_UNORM_S8_UINT` depth
buffer (`1600x900`), bound to ordinary (not dedicated) memory:

| Bind | Address | Range | Buffer offset | Kind | Result |
| :--- | :--- | --: | --: | --: | :--- |
| whole buffer | `0x3efcc41000` | `0x6dd000` | `0` | `0` | ok |
| depth plane | `0x3efc600000` | `0x640000` | `0` | `0x11` | ok |
| stencil plane | `0x3efc560000` | `0x9c620` | `0x640000` | `0` | `EINVAL` |

The rejected range is not a multiple of `4096`.  That breaks the rule in
`nouveau_uvmm_validate_range()`:

```c
	if (range & ~PAGE_MASK)
		return -EINVAL;
```

It is in the base tarball and no patch of this queue touches it.  The request
is built by NVK (`nvk_image.c`): a plane of an image in non-dedicated memory
gets a VA of its own, sized `align64(plane->nil.size_B, plane->plane_align_B)`,
and that size is passed as the range.  The stencil plane's size ends in
`0x620`, `0xc20` or `0x4a0` at almost every image size:

| Image | Range of the last plane | Page-aligned |
| :--- | --: | :--- |
| `640x480` | `0x10000` | yes, passes |
| `800x600` | `0x40620` | no |
| `1024x1024` | `0x84620` | no |
| `1280x720` | `0x7a620` | no |
| `1600x900` | `0x9c620` | no |
| `1600x1024` | `0x9fc20` | no |
| `1920x1080` | `0xa0620` | no |
| `2560x1440` | `0x994a0` | no |
| `3840x2160` | `0x9fc20` | no |

The compressed-page check of `0036` is not involved (the rejected op carries
kind `0`), and neither is the GPU clock state.  `vkmark` and `glmark2` pass
because they do not bind a depth/stencil image this way.  The same binary
also passes some runs; the binds of those runs are not logged, so the
difference is unknown.

The kernel must not accept the request.  NVK hands out its VA with
`plane_align_B`, so a later allocation can start inside the page that a
rounded-up mapping would cover; two mappings would share a PTE.  The fix is
in Mesa: page-align the VA size in `nvk_image_plane_alloc_va()`.

---

## 6. `NVRM: GPU ... is already bound to nouveau`

Not log noise.  Every process that creates a Vulkan instance or an EGL
display makes the proprietary user space load `nvidia.ko`, three times per
process:

1. The loader picks NVIDIA's vendor manifests although the driver is
   blacklisted: `/usr/share/vulkan/icd.d/nvidia_icd.json`
   (`libGLX_nvidia.so.0`) and `/usr/share/glvnd/egl_vendor.d/10_nvidia.json`
   (`libEGL_nvidia.so.0`).
2. Opening `/dev/nvidiactl` fails, and the library runs
   `/usr/bin/nvidia-modprobe`, which is setuid root.
3. `nvidia-modprobe` loads the module itself when `modprobe` refuses
   because of the blacklist.  The module taints the kernel, finds no device,
   and is unloaded: `nvidia: module license taints kernel`,
   `nvidia-nvlink: Nvlink Core is being initialized` and
   `Unregistered Nvlink Core`, and the `NVRM` lines.

This happens 232 times in 27 minutes (about 105 of them from the test runs);
the counter increases from 232 to 244 across three `vkmark` and one `glmark2`
start.  The blacklist in the switch script cannot stop it, by design of the
helper.

Verified fix for one process: with the NVIDIA manifests hidden from the
loaders, `vkcube` renders on `NVK GM108` and the counter does not move.

```
VK_DRIVER_FILES=/usr/share/vulkan/icd.d/nouveau_icd.json
__EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json
__GLX_VENDOR_LIBRARY_NAME=mesa
```

Fix for the machine: in nouveau mode the switch script renames the two
manifests (and restores them in nvidia mode), with a pacman hook that applies
the rename again after an `nvidia-*-utils` upgrade.  Then nothing reaches
`nvidia-modprobe`; tools that ask for the driver by name, such as
`nvidia-smi`, try once.

---

## 7. Status

| Anomaly | Fix | Where | State |
| :--- | :--- | :--- | :--- |
| `0x619444` read | GM108 skips the save/restore | `0050` | absent from dmesg |
| `0x6013d5` read | GM108 skips the VGA unlock and probe | `0050` | absent from dmesg; the post-boot read is unverified |
| `0x022554` read | GM100 reads the FBPA mask `0x021c14` | `0050` | absent from dmesg |
| `vk-stress64` `EINVAL` | page-align the plane VA | Mesa, `nvk_image.c` | fix identified, reported here |
| `nvidia.ko` load loop | hide the NVIDIA manifests in nouveau mode | driver switch script | implemented; requires a nouveau-mode switch and reboot |
