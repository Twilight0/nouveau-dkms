#!/usr/bin/env python3
"""
Generate nvkm/subdev/fb/fexec_interp.inc: a universal resident Falcon v3 (fuc3)
DMEM bytecode interpreter for Fermi DDR3/GDDR5 reclocking.

Reuses the proven boot loop, SCRATCH0/2/3 mailbox, and MMIO/FB_PAUSE helpers
from fexec_code.inc, and replaces cmd 1 with a generic DMEM script interpreter
reading 32-bit words starting at DMEM offset 0x1000.

DMEM script opcodes (all 32-bit words, little-endian):
    0  FEXEC_OP_END
    1  FEXEC_OP_WR32     <addr> <val>
    2  FEXEC_OP_MASK     <addr> <mask> <data>
    3  FEXEC_OP_WAIT     <addr> <mask> <val>
    4  FEXEC_OP_NSEC     <iters>          (delay_iters = max(1, (ns + 9) / 10))
    5  FEXEC_OP_BLOCK
    6  FEXEC_OP_UNBLOCK
    7  FEXEC_OP_WAIT_VBLANK <rgpos_reg> <target_lo> <target_hi>

Commands (SCRATCH3 = 0x10a084):
    0  probe (returns 0xE1EC0001 in SCRATCH2 without touching hardware)
    1  execute DMEM script at 0x1000 (returns 0xE1EC0001 or 0xDEADxxxx)
"""

import os
import re
import subprocess
import sys

H_WR32, H_RD32, H_WAIT, H_DELAY = 0x0E35, 0x0DDE, 0x0CD0, 0x0CEC
H_BLOCK, H_UNBLOCK, H_ERR, H_POLL = 0x0D06, 0x0D7D, 0x00F7, 0x00D1
CALL_CMD1 = 0x009C
WAIT_BOUND = 0x00020000
RET = bytes([0xF8, 0x00])


def call_abs16(addr: int) -> bytes:
    return bytes([0xF5, 0x21, addr & 0xFF, (addr >> 8) & 0xFF])


def bra16(pc: int, target: int) -> bytes:
    rel = (target - pc) & 0xFFFF
    return bytes([0xF5, 0x0E, rel & 0xFF, (rel >> 8) & 0xFF])


def assemble_fuc(asm: str) -> bytes:
    res = subprocess.run(
        ["/usr/bin/envyas", "-m", "falcon", "-V", "fuc3", "-w"],
        input=asm,
        text=True,
        capture_output=True,
        check=True,
    )
    words = [int(w, 16) for w in re.findall(r"0x([0-9a-fA-F]{8})", res.stdout)]
    # envyas -w pads output to 4-byte words; strip trailing 0-padding only if needed,
    # or keep exact byte length via -b? Actually -w outputs little-endian u32 words.
    raw = bytearray()
    for w in words:
        raw += w.to_bytes(4, "little")
    return bytes(raw)


def main() -> int:
    if len(sys.argv) != 3:
        print(f"Usage: {sys.argv[0]} <base_fexec_code.inc> <out_fexec_interp.inc>", file=sys.stderr)
        return 1

    base_path, out_path = sys.argv[1], sys.argv[2]
    words = [int(w, 16) for w in re.findall(r"0x([0-9a-fA-F]{8})", open(base_path).read())]
    img = bytearray(b"".join(w.to_bytes(4, "little") for w in words))

    # Truncate right after final helper ret (0x0e8e)
    assert img[0x0E8C:0x0E8E] == RET, "Unexpected base fexec_code.inc layout"
    del img[0x0E8E:]
    while len(img) % 16:
        img.append(0)

    # Error handler inside FB block: release FB_PAUSE, restore 0x26f0/0x1620, report 0xDEAD0108
    err_in = len(img)
    unblock = bytes(img[H_UNBLOCK : H_UNBLOCK + 0x61])
    part1 = bytearray(unblock[0:0x2F])
    part1 += bra16(err_in + 0x2F, err_in + 0x33)
    part2 = unblock[0x33:0x5F]
    part3 = bytes.fromhex("f1978000b69406f1b70801f1b3added09b00bd04")
    img += part1 + part2 + part3
    img += bra16(len(img), H_POLL)

    # Error handler before FB block: report 0xDEAD0020
    err_pre = len(img)
    img += bytes.fromhex("f1978000b69406f1b72000f1b3added09b00bd04")
    img += bra16(len(img), H_POLL)

    # Wait helpers pointing to err_in / err_pre
    def make_wait(target: int) -> int:
        at = len(img)
        w = bytearray(img[H_WAIT : H_WAIT + 0x1C])
        w[0x16:0x1A] = bra16(at + 0x16, target)
        img.extend(w)
        return at

    wait_in = make_wait(err_in)
    wait_pre = make_wait(err_pre)

    # Patch FB_PAUSE ack timeouts inside H_BLOCK / H_UNBLOCK to err_in
    img[0x0D77:0x0D7B] = bra16(0x0D77, err_in)
    img[0x0DAC:0x0DB0] = bra16(0x0DAC, err_in)

    while len(img) % 4:
        img.append(0)

    interp_base = len(img)

    # Assemble the interpreter with envyas, then patch placeholder call targets
    # Placeholder markers: call 0x1111..0x7777
    asm = f"""
    mov $r8 0x1000
    mov $r3 0x0
loop:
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
op_end:
    ret
op_wr32:
    ld b32 $r14 D[$r8 + 0x0]
    ld b32 $r13 D[$r8 + 0x4]
    add b32 $r8 0x8
    call 0x1111
    bra #loop
op_mask:
    ld b32 $r14 D[$r8 + 0x0]
    ld b32 $r1 D[$r8 + 0x4]
    ld b32 $r2 D[$r8 + 0x8]
    add b32 $r8 0xc
    call 0x2222
    not b32 $r1
    and $r13 $r1
    or $r13 $r2
    call 0x1111
    bra #loop
op_wait:
    ld b32 $r14 D[$r8 + 0x0]
    ld b32 $r5 D[$r8 + 0x4]
    ld b32 $r4 D[$r8 + 0x8]
    add b32 $r8 0xc
    mov $r7 0x0000
    sethi $r7 0x20000
    cmp b32 $r3 0x0
    bra nz #wait_blocked
    call 0x3333
    bra #loop
wait_blocked:
    call 0x4444
    bra #loop
op_nsec:
    ld b32 $r7 D[$r8 + 0x0]
    add b32 $r8 0x4
    call 0x5555
    bra #loop
op_block:
    call 0x6666
    mov $r3 0x1
    bra #loop
op_unblock:
    call 0x7777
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
    call 0x2222
    and $r13 0xffff
    cmp b32 $r13 $r1
    bra b #wv_next
    cmp b32 $r13 $r2
    bra be #loop
wv_next:
    sub b32 $r6 0x1
    bra nz #wv_loop
    bra #loop
"""
    code = bytearray(assemble_fuc(asm))
    replacements = {
        call_abs16(0x1111): call_abs16(H_WR32),
        call_abs16(0x2222): call_abs16(H_RD32),
        call_abs16(0x3333): call_abs16(wait_pre),
        call_abs16(0x4444): call_abs16(wait_in),
        call_abs16(0x5555): call_abs16(H_DELAY),
        call_abs16(0x6666): call_abs16(H_BLOCK),
        call_abs16(0x7777): call_abs16(H_UNBLOCK),
    }
    for marker, real in replacements.items():
        idx = code.find(marker)
        while idx != -1:
            code[idx : idx + 4] = real
            idx = code.find(marker, idx + 4)

    img += code

    # Point cmd 1 to interp_base
    img[CALL_CMD1 : CALL_CMD1 + 4] = call_abs16(interp_base)

    # Pad to 256-byte (64-word) Falcon v3 VTLB IMEM page boundary
    while len(img) % 256:
        img.append(0)

    out_words = [int.from_bytes(img[i : i + 4], "little") for i in range(0, len(img), 4)]
    lines = [
        "/* Universal resident Falcon v3 (fuc3) DMEM bytecode interpreter for Fermi.",
        " * Generated by tools/build-fexec-interp.py (envyas -m falcon -V fuc3).",
        f" * Total: {len(out_words)} words ({len(out_words) // 64} IMEM pages), interp @ 0x{interp_base:04x}.",
        " */",
        "static const u32 fexec_interp[] = {",
    ]
    for i in range(0, len(out_words), 4):
        chunk = out_words[i : i + 4]
        lines.append("\t" + ", ".join(f"0x{w:08x}" for w in chunk) + ",")
    lines.append("};")
    lines.append("")

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w") as f:
        f.write("\n".join(lines))
    print(f"Generated {out_path}: {len(out_words)} words ({len(out_words) // 64} IMEM pages), interp @ 0x{interp_base:04x}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
