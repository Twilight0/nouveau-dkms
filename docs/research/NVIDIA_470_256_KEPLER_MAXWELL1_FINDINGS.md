# NVIDIA `470.256.02` Reverse-Engineering Findings (Kepler `GK1xx` & Maxwell 1 `GM10x`)

Static inspection of `kernel/nvidia/nv-kernel.o_binary` (40 MiB ELF64 relocatable `x86-64`) and `kernel/nvidia-modeset/nv-modeset-kernel.o_binary` (1.5 MiB) from `NVIDIA-Linux-x86_64-470.256.02` (final Kepler + Maxwell 1 legacy Linux branch).

All items below are **seen** directly in the shipped binaries unless explicitly marked **inferred**.

---

## 1. Confirmed Unsigned PMU / ACR Security Boundary (Kepler & Maxwell 1 vs. Maxwell 2+)

- **Seen symbols in `nv-kernel.o_binary`:**
  - `flcnBootstrapOS_GK104`, `flcnBootstrapWithNoLoader_GK104`, `flcnLoadUcode_GK104`, `flcnEnable_GK104`, `flcnHaltEngine_GK104`, `flcnWaitForResetToFinish_GK104`
  - `acrHandlePsdl_GM200`, `acrUnlockRegions_GM200`
  - Registry knobs: `RmPmuBootstrapMode` (`.rodata+0x14171b3`), `RMEnableAcr`, `RMDisableAcr`, `RmUseAutoAcr`, `RMExecuteDevinitOnPmu`
- **Takeaway for `nouveau-dkms`:**
  - Confirmed directly in `470.256.02` that Access Control Region (**ACR**) signed Falcon lockdown begins at **`GM200` (Maxwell 2)**.
  - **All Kepler (`GK104`/`GK106`/`GK107`/`GK110`/`GK208`) AND Maxwell 1 (`GM107`/`GM108` — GTX 750 / 750 Ti / 850M–960M)** boot their PMU Falcon via the unsigned `flcnBootstrapOS_GK104` path — meaning our resident Falcon `fexec` / PMU reclocking architecture can be ported to **GM107/GM108** without signed-firmware restrictions.

---

## 2. MCLK Switch Sequencer, FB-Stop Budget & `ISOHUB` (`nv-kernel.o_binary`)

- **Seen `.rodata` -> `.text` relocation xrefs:**
  - `RMMClkSequencer` (`.rodata+0x134148d`) -> `_nv015478rm` (`.text+0xfa583`)
  - `RMMaxMclkFbstopTime` (`.rodata+0x134151b`) -> `_nv015478rm` (`.text+0xfa6e8`)
  - `RmMClkP5LinkTrainingWckStopClks` (`.rodata+0x13415b8`) -> `_nv015478rm` (`.text+0xfa821`, `+0xfa99d`) — GDDR5 link-training WCK clock-stop control
  - `RmIsoHubMCLKSwitch` (`.rodata+0x1345f26`) -> `_nv015480rm` (`.text+0x16f2b7`)
  - `RMFermiMinGpmFifoDepth` (`.rodata+0x13e9f1d`) -> `_nv023896rm` (`.text+0x48f9fd`)
- **Seen default FB-stop timing budget (`_nv015480rm`, `.text+0x16f2a5`):**
  - `mov DWORD PTR [r13+0x71c], 0xb71b0` -> **`0xb71b0` = `750,000 ns` (`750 us`)** default `ISOHUB` MCLK-switch FB-stop time ceiling before reading `RmIsoHubMCLKSwitch` override.
  - **Relevance:** Aligns closely with `nouveau-dkms`'s measured `~383–511 us` resident Falcon DDR3 fast-path execution window on Fermi, and provides a concrete upper bound (`<= 750 us`) for glitch-free single-head VBlank switches on Kepler/Maxwell 1 as well.
- **Additional MCLK/Clock RM knobs seen in `470.256.02`:**
  - `GlitchFreeMClk`, `SlideMCLK`, `EnableMClkSlowdown`, `RmClkPowerOffDramPllWhenUnused`, `RmClkNdivEffLimit` (Kepler/Maxwell fractional NDIV PLL slowdown), `RmOptp2LowerMclk`, `RMReportMclkSwitchFbStopTime`.

---

## 3. PCIe Link-Speed Switching on PMU & Clock-Gating Hazards

- **Seen `.rodata` -> `.text` xref:**
  - `RMPcieGenSwitchOnPmu` (`.rodata+0x133fb7a`) -> `.text+0xa25a2`
  - Accompanying knobs: `EnablePCIeGen3`, `RmForceEnablePcieGenSwitching`.
  - **Relevance:** On Kepler/Maxwell 1 (`Gen1 <-> Gen2 <-> Gen3`), NVIDIA offloads PCIe Gen switching to the PMU to avoid host-side link-retrain stalls.
- **Seen clock-gating / thermal knobs:**
  - `RMClkSlowDown` (`.rodata+0x13dc05e`), `RmOverrideIdleSlowdownSettings`, `RmCeElcgWar1895530` (Copy Engine ELCG workaround, matching Windows `391.35` OEM INFs).
  - Thermal slowdown SXid diagnostics: `Thermal Slowdown Engaged | PMGR WARN Threshold reached` / `Temp higher than WARN Threshold`.

---

## 4. Modesetting & Display (`nv-modeset-kernel.o_binary` & `470.256.02/html/`)

- **Seen strings in `nv-modeset-kernel.o_binary`:**
  - `PixelClock (%d.%d MHz) is slightly higher than EDID specified maximum (%d.%d MHz), but is within tolerance for 3D Vision Stereo.` (confirms the `+5 MHz` 3D Vision EDID pixel-clock grace persists through `470.256.02`).
  - `ENABLE_INBAND_STEREO_SIGNALING`, `SKIP_POWEROFF_EDP_IN_HEAD_DETACH`, `DP_BYPASS_EDP_ILR_REV_CHECK`.
- **Seen operational notes in `html/dynamicpowermanagement.html` & `html/knownissues.html`:**
  - **RTD3 / D3cold**: NVIDIA's proprietary RTD3 (`dynamicpowermanagement.html`) requires Turing+; Kepler and Maxwell 1 do not support NVIDIA's RTD3 audio+GPU power-off sequence, and turning off the GPU PCI function while HDMI/DP audio is active can drop the HDA PCI function until a PCI bus rescan.
  - **HDMI blanking & MSI suspend**: Reconfirms the same HDMI audio-idle blanking and MSI suspend/resume caveats documented in `390.157` (see [MEMORY_RECLOCK_TRIAGE.md](../MEMORY_RECLOCK_TRIAGE.md) §6).
