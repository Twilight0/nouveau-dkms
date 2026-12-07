# NVIDIA `340.108` Reverse-Engineering Findings (Tesla `G80`–`GT21x` & Early Fermi)

Static inspection of `kernel/nv-kernel.o` (14 MiB ELF64 relocatable `x86-64`: `.text` `0x56da1c`, `.rodata` `0x1a1760`, `.rodata.str1.1` `0x1319a`, `.rodata.str1.8` `0xd1d9`, `.data` `0x22abc0`) and `html/` from `NVIDIA-Linux-x86_64-340.108` (final Tesla legacy Linux driver branch covering `G80`/`G84`/`G86`/`G92`/`G94`/`G96`/`G98`/`GT200`/`GT215`/`GT216`/`GT218`/`MCP77`/`MCP79`/`MCP89` plus Fermi/Kepler).

All findings below are **seen** directly in the shipped binaries unless explicitly marked **inferred**.

---

## 1. Exact `OBJSEQ` VBlank Synchronization Opcodes (`G9x` / `GT21x` / `GF10x`)

- **Seen in `_nv015593rm` (`.text+0x4623e0`):**
  - Emits `OBJSEQ` opcode **`0x14`** (`r8d = 0x14`, `r9d = 0x14`) with argument `edx = head | ((negate & 1) << 16)`.
  - `0x00000000` = wait for Head 0 VBlank active; `0x00010000` = wait for Head 0 **not** in VBlank (independently confirming the `op 0x14` VBlank-end phase behavior documented in `TODO.md` §1).
- **Seen in `_nv015610rm` (`seqInsert_WAIT_VBLANK_ALIGN_GT212`, `.rodata+0x14d140` -> `.text+0x462448`):**
  - Emits `OBJSEQ` opcode **`0x2d`** (`r8d = 0x2d`, `r9d = 0`) for Tesla `GT212`/`GT215`/`GT216`/`GT218` VBlank-aligned sequencer execution.
- **Seen sequencer & HWSQ burst control:**
  - `RMSequencerCtrl` (`.rodata.str1.1+0x5e29` -> `.text+0x461108`)
  - `RmUnrollBurstForFbstop` (`.rodata.str1.1+0x5ddb` -> `.text+0x45b89a`): controls unrolling HWSQ/sequencer burst writes around `FB_STOP` on Tesla (`byte [rbx+0x4f5]`).

---

## 2. Exact `ISOHUB` MCLK Switch FB-Stop Budget (`750 us` vs. `1.2 ms`)

- **Seen in `_nv003106rm` (`.text+0xae080..0xae0b0`, xref `RmIsoHubMCLKSwitch` `.rodata.str1.1+0x638` -> `.text+0xae072`):**
  ```asm
  cmp    al, 0x1            ; [rbx+0xbed]
  sbb    eax, eax           ; al == 0 -> -1, al >= 1 -> 0
  and    eax, 0xfff92230    ; -450,000 ns
  add    eax, 0x124f80      ; +1,200,000 ns
  mov    DWORD PTR [r13+0x6fc], eax
  ...
  or     DWORD PTR [r13+0x6f0], 0x20
  ```
  - **Two-tier default FB-stop ceiling:**
    - Fast path (`al == 0`): **`0xb71b0` = `750,000 ns` (`750 us`)** (identical to the `750 us` default seen in `470.256.02`).
    - Relaxed / legacy path (`al >= 1`): **`0x124f80` = `1,200,000 ns` (`1.2 ms`)** (accommodating longer Tesla `HWSQ` / `MEMX` FB-stop windows).
  - Enables `ISOHUB` MCLK switch (`[r13+0x6f0] |= 0x20`) by default unless overridden by `RmIsoHubMCLKSwitch`.
- **Related MCLK / GPM knobs seen in `340.108`:**
  - `RMMClkSequencer` (`.text+0x73f07`), `GlitchFreeMClk` (`.text+0x7402d`), `RMMaxMclkFbstopTime` (`.text+0x741c5`), `RMFermiMinGpmFifoDepth` (`.text+0x337f3f`), `RMOnDemandVBlank`, `SlideMCLK`, `MCLK_CLONE`.

---

## 3. Tesla `GT21x` SDDR3 Link Training / Shmoo Registers (`_nv006870rm`)

- **Seen strings & xrefs:**
  - `RMFBTraining` (`.text+0x2360a3`), `RMFBTrainingCMOS` (`.text+0xac4d2`), `RMFBTrainingCML` (`.text+0xac4f0`) — separates **CMOS** vs. **CML** receiver training paths for SDDR3/GDDR5.
  - `Failed finding a passing window in sddr3 link training` (`.rodata.str1.8+0xee8` -> `.text+0x289a98`)
  - `Failed switching to lower mclk freq. in sddr3 link training` (`.rodata.str1.8+0xf20` -> `.text+0x289b17`)
- **Seen per-partition MMIO registers programmed in the SDDR3 shmoo loop (`.text+0x289a06..0x289a7a`, stride `part * 4`):**
  - **`0x100720 + part*4`**: SDDR3 partition DQ/DQS receiver timing register
  - **`0x1111e0 + part*4`**: Partition training delay/phase register
  - **`0x111400 + part*4`**: Partition receiver/trim register
- **Relevance to `nouveau-dkms` Phase 4 (Tesla `GT215`/`GT216`/`GT218`):**
  - Directly documents the register trio that NVIDIA shmoos when validating high-clock SDDR3 windows on `GT21x` (such as community-reported `GT216` FX 880M #29) and confirms that training falls back to a lower MCLK frequency if no passing eye window is found.

---

## 4. Clock Slowdown, PowerMizer, PCIe & Clock-Gating Knobs

- **Clock slowdown:** `EnableCoreSlowdown`, `EnableNVClkSlowdown`, `EnableMClkSlowdown`, `RMMemSlowdown` (`.text+0x235b98`), `RMClkSlowDown`, `MaxVideoCoreSlowdown`, `RmOverrideIdleSlowdownSettings`, `RmClkNdivEffLimit`.
- **PCIe link management:** `RmDisableGen2LinkRetraining` (`.text+0x2db3a`), `RMPcieLinkSpeed`, `RmForceEnablePcieGenSwitching`, `RMNativePcieL1WarFlags`, `RMForcePcieConfigSave`, `RMPcieLtrOverride`.
- **Clock gating:** `RMBlkCGStallCGEnable`, `RMBlockLevelClockGatingIdleCGEnable`, `AllowElpgBeforeImp`.
- **Display & PowerMizer:** `DitherAlgo6`, `DitherAlgo8`, `RMBrightnessControlFlags`, `OverrideEdidFlags`, `EnableOverdriveDataFromEdidInfo`, `PowerMizerEnable` / `PowerMizerDefault` / `PowerMizerDefaultAC` / `PowerMizerLevel` / `PowerMizerLevelAC` / `PowerMizerHardLevel`.
- **Operational caveats (`html/knownissues.html`):** Same MSI suspend/resume interrupt caveats and HDMI audio-idle blanking notes as `390.157`/`470.256.02`.
