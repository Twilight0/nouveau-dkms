#!/usr/bin/env python3
"""
Generate nvkm/subdev/fb/fexec_interp.inc: standalone resident Falcon v3/v4
DMEM bytecode interpreter for Fermi DDR3/GDDR5 reclocking.

Emits both:
  - fexec_interp_fuc3[] (shifted I/O << 6, for GF100..GF116 + GF108)
  - fexec_interp_fuc4[] (unshifted I/O, for GF119)

DMEM script opcodes (all 32-bit words, little-endian, starting at 0x1000):
    0  FEXEC_OP_END
    1  FEXEC_OP_WR32         <addr> <val>
    2  FEXEC_OP_MASK         <addr> <mask> <data>
    3  FEXEC_OP_WAIT         <addr> <mask> <val>
    4  FEXEC_OP_NSEC         <iters>
    5  FEXEC_OP_BLOCK
    6  FEXEC_OP_UNBLOCK
    7  FEXEC_OP_WAIT_VBLANK  <rgpos_reg> <target_lo> <target_hi>
    8  FEXEC_OP_NSEC_HW      <ns>  (hardware NV_PPWR_TIMER_LOW 0x002c wait)
"""

import re
import subprocess
import sys


def iord_asm(reg: str, port: int, shifted: bool) -> str:
    if shifted:
        return f"    mov {reg} 0x{port:x}\n    shl b32 {reg} 6\n    iord {reg} I[{reg} + 0x0]\n"
    return f"    mov {reg} 0x{port:x}\n    iord {reg} I[{reg} + 0x0]\n"


def iowr_asm(port: int, reg: str, shifted: bool) -> str:
    if shifted:
        return f"    mov $r0 0x{port:x}\n    shl b32 $r0 6\n    iowr I[$r0 + 0x0] {reg}\n    clear b32 $r0\n"
    return f"    mov $r0 0x{port:x}\n    iowr I[$r0 + 0x0] {reg}\n    clear b32 $r0\n"


def build_asm(shifted: bool) -> str:
    # I/O port offsets (matching nvkm/subdev/pmu/fuc/macros.fuc)
    TIMER_LOW = 0x002C
    SCRATCH2 = 0x0080
    SCRATCH3 = 0x0084
    MMIO_ADDR = 0x07A0
    MMIO_DATA = 0x07A4
    MMIO_CTRL = 0x07AC
    OUTPUT = 0x07C0
    OUTPUT_SET = 0x07E0
    OUTPUT_CLR = 0x07E4

    return f"""
start:
    clear b32 $r0
    mov $r1 0x0f00
    mov $sp $r1
    {iord_asm("$r1", SCRATCH3, shifted).strip()}
    cmp b32 $r1 0x0
    bra nz #dispatch
    movw $r1 0x0001
    sethi $r1 0xe1ec0000
    {iowr_asm(SCRATCH2, "$r1", shifted).strip()}
poll:
    {iord_asm("$r1", SCRATCH3, shifted).strip()}
    cmp b32 $r1 0x0
    bra z #poll
dispatch:
    clear b32 $r2
    {iowr_asm(SCRATCH3, "$r2", shifted).strip()}
    cmp b32 $r1 0x1
    bra nz #done_ok
    call #interp
done_ok:
    clear b32 $r2
    {iowr_asm(SCRATCH3, "$r2", shifted).strip()}
    movw $r1 0x0001
    sethi $r1 0xe1ec0000
    {iowr_asm(SCRATCH2, "$r1", shifted).strip()}
    bra #poll

// $r14 = addr, returns $r13
rd32:
    {iowr_asm(MMIO_ADDR, "$r14", shifted).strip()}
    movw $r13 0x0001
    sethi $r13 0x00010000
    {iowr_asm(MMIO_CTRL, "$r13", shifted).strip()}
    mov $r9 0x0000
    sethi $r9 0x20000
rd32_wait:
    {iord_asm("$r13", MMIO_CTRL, shifted).strip()}
    and $r13 0x7000
    bra z #rd32_done
    sub b32 $r9 0x1
    bra nz #rd32_wait
    bra #err_mmio
rd32_done:
    {iord_asm("$r13", MMIO_DATA, shifted).strip()}
    ret

// $r14 = addr, $r13 = data
wr32:
    {iowr_asm(MMIO_ADDR, "$r14", shifted).strip()}
    {iowr_asm(MMIO_DATA, "$r13", shifted).strip()}
    movw $r13 0x00f2
    sethi $r13 0x00010000
    {iowr_asm(MMIO_CTRL, "$r13", shifted).strip()}
    mov $r9 0x0000
    sethi $r9 0x20000
wr32_wait:
    {iord_asm("$r13", MMIO_CTRL, shifted).strip()}
    and $r13 0x7000
    bra z #wr32_done
    sub b32 $r9 0x1
    bra nz #wr32_wait
    bra #err_mmio
wr32_done:
    ret

// Pause FB (matching nvkm/subdev/pmu/fuc/memx.fuc)
fb_block:
    mov $r14 0x1620
    call #rd32
    movw $r6 0xf55d
    sethi $r6 0xffff0000
    and $r13 $r6
    call #wr32

    mov $r14 0x1620
    call #rd32
    movw $r6 0xfffe
    sethi $r6 0xffff0000
    and $r13 $r6
    call #wr32

    mov $r14 0x26f0
    call #rd32
    movw $r6 0xfffe
    sethi $r6 0xffff0000
    and $r13 $r6
    call #wr32

    mov $r6 0x4
    {iowr_asm(OUTPUT_SET, "$r6", shifted).strip()}
    mov $r7 0x0000
    sethi $r7 0x20000
fb_block_wait:
    {iord_asm("$r6", OUTPUT, shifted).strip()}
    and $r6 0x4
    bra nz #fb_block_done
    sub b32 $r7 0x1
    bra nz #fb_block_wait
    bra #err_in
fb_block_done:
    ret

fb_unblock:
    mov $r6 0x4
    {iowr_asm(OUTPUT_CLR, "$r6", shifted).strip()}
    mov $r7 0x0000
    sethi $r7 0x20000
fb_unblock_wait:
    {iord_asm("$r6", OUTPUT, shifted).strip()}
    and $r6 0x4
    bra z #fb_unblock_done
    sub b32 $r7 0x1
    bra nz #fb_unblock_wait
    bra #err_in
fb_unblock_done:
    mov $r14 0x26f0
    call #rd32
    or $r13 0x1
    call #wr32

    mov $r14 0x1620
    call #rd32
    or $r13 0x1
    call #wr32

    mov $r14 0x1620
    call #rd32
    or $r13 0xaa2
    call #wr32
    ret

err_in:
    mov $r6 0x4
    {iowr_asm(OUTPUT_CLR, "$r6", shifted).strip()}
    mov $r14 0x26f0
    call #rd32
    or $r13 0x1
    call #wr32
    mov $r14 0x1620
    call #rd32
    movw $r6 0xaa3
    or $r13 $r6
    call #wr32
    movw $r1 0x0108
    sethi $r1 0xdead0000
    {iowr_asm(SCRATCH2, "$r1", shifted).strip()}
    clear b32 $r2
    {iowr_asm(SCRATCH3, "$r2", shifted).strip()}
    bra #poll

err_pre:
    movw $r1 0x0020
    sethi $r1 0xdead0000
    {iowr_asm(SCRATCH2, "$r1", shifted).strip()}
    clear b32 $r2
    {iowr_asm(SCRATCH3, "$r2", shifted).strip()}
    bra #poll

err_mmio:
    movw $r1 0x07a0
    sethi $r1 0xdead0000
    {iowr_asm(SCRATCH2, "$r1", shifted).strip()}
    clear b32 $r2
    {iowr_asm(SCRATCH3, "$r2", shifted).strip()}
    bra #poll

interp:
    mov $r8 0x1000
    mov $r3 0x0
loop:
    {iowr_asm(SCRATCH3, "$r8", shifted).strip()}
    ld b32 $r1 D[$r8 + 0x0]
    add b32 $r8 0x4
    cmp b32 $r1 0x0
    bra z #op_end
    cmp b32 $r1 0x1
    bra z #op_wr32
    cmp b32 $r1 0x2
    bra z #op_mask
    cmp b32 $r1 0x3
    bra z #op_wait
    cmp b32 $r1 0x4
    bra z #op_nsec
    cmp b32 $r1 0x5
    bra z #op_block
    cmp b32 $r1 0x6
    bra z #op_unblock
    cmp b32 $r1 0x7
    bra z #op_wait_vblank
    cmp b32 $r1 0x8
    bra z #op_nsec_hw
op_end:
    ret
op_wr32:
    ld b32 $r14 D[$r8 + 0x0]
    ld b32 $r13 D[$r8 + 0x4]
    add b32 $r8 0x8
    call #wr32
    bra #loop
op_mask:
    ld b32 $r14 D[$r8 + 0x0]
    ld b32 $r1 D[$r8 + 0x4]
    ld b32 $r2 D[$r8 + 0x8]
    add b32 $r8 0xc
    call #rd32
    not b32 $r1
    and $r13 $r1
    or $r13 $r2
    call #wr32
    bra #loop
op_wait:
    ld b32 $r14 D[$r8 + 0x0]
    ld b32 $r5 D[$r8 + 0x4]
    ld b32 $r4 D[$r8 + 0x8]
    add b32 $r8 0xc
    mov $r7 0x0000
    sethi $r7 0x20000
op_wait_loop:
    call #rd32
    and $r13 $r5
    cmp b32 $r13 $r4
    bra z #loop
    sub b32 $r7 0x1
    bra nz #op_wait_loop
    cmp b32 $r3 0x0
    bra nz #err_in
    bra #err_pre
op_nsec:
    ld b32 $r7 D[$r8 + 0x0]
    add b32 $r8 0x4
    cmp b32 $r7 0x0
    bra z #loop
op_nsec_loop:
    sub b32 $r7 0x1
    bra nz #op_nsec_loop
    bra #loop
op_block:
    call #fb_block
    mov $r3 0x1
    bra #loop
op_unblock:
    call #fb_unblock
    mov $r3 0x0
    bra #loop
op_wait_vblank:
    ld b32 $r14 D[$r8 + 0x0]
    ld b32 $r1 D[$r8 + 0x4]
    ld b32 $r2 D[$r8 + 0x8]
    add b32 $r8 0xc
    mov $r6 0x0000
    sethi $r6 0x40000
wv_loop:
    call #rd32
    and $r13 0xffff
    cmp b32 $r13 $r1
    bra b #wv_next
    cmp b32 $r13 $r2
    bra be #loop
wv_next:
    sub b32 $r6 0x1
    bra nz #wv_loop
    bra #loop
op_nsec_hw:
    ld b32 $r14 D[$r8 + 0x0]
    add b32 $r8 0x4
    cmp b32 $r14 0x0
    bra z #loop
    {iord_asm("$r7", TIMER_LOW, shifted).strip()}
op_nsec_hw_loop:
    {iord_asm("$r6", TIMER_LOW, shifted).strip()}
    sub b32 $r6 $r7
    cmp b32 $r6 $r14
    bra b #op_nsec_hw_loop
    bra #loop
"""


def assemble(asm: str, variant: str) -> list[int]:
    res = subprocess.run(
        ["/usr/bin/envyas", "-m", "falcon", "-V", variant, "-w"],
        input=asm,
        text=True,
        capture_output=True,
        check=True,
    )
    words = [int(w, 16) for w in re.findall(r"0x([0-9a-fA-F]{8})", res.stdout)]
    while len(words) % 64:
        words.append(0)
    return words


def format_array(name: str, words: list[int]) -> list[str]:
    lines = [f"static const u32 {name}[] = {{"]
    for i in range(0, len(words), 4):
        chunk = words[i : i + 4]
        lines.append("\t" + ", ".join(f"0x{w:08x}" for w in chunk) + ",")
    lines.append("};")
    return lines


def main() -> int:
    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} <out_fexec_interp.inc>", file=sys.stderr)
        return 1

    out_path = sys.argv[1]
    w3 = assemble(build_asm(shifted=True), "fuc3")
    w4 = assemble(build_asm(shifted=False), "fuc4")

    lines = [
        "/* Universal resident Falcon v3/v4 DMEM bytecode interpreter",
        " * Generated by tools/build-fexec-interp.py (envyas -m falcon)",
        " */",
    ]
    lines += format_array("fexec_interp_fuc3", w3)
    lines.append("")
    lines += format_array("fexec_interp_fuc4", w4)
    lines.append("")
    with open(out_path, "w") as f:
        f.write("\n".join(lines))
    print(
        f"Generated {out_path}: fuc3={len(w3)} words ({len(w3)//64} pages), "
        f"fuc4={len(w4)} words ({len(w4)//64} pages)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
