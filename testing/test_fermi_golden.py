#!/usr/bin/env python3
"""
Ground-truth golden-script & VBIOS regression test suite for Fermi (GF100-GF119).

Verifies:
  1. Static contract checks directly on patches/0018 (PRE_PHY, cold-bypass two-step,
     450 MHz pre-warm threshold, MR1 0x10f304 writes, IDDQ clear, GF108 0x137310,
     chipset register gating, active FBPA base, no broken 0x6100c0).
  2. Register-by-register, bit-for-bit diff of VBIOS-driven script output against
     NVIDIA 390.157 captured PMU memx traces on GF108 Quadro 600 (blocks 20, 28, 54
     in testing/gf108_quadro600_pmu_memx_decoded.txt).
  3. Representative golden checks for GF106M L702X, GF119 Sony 410M (cold-bypass
     two-step + 0x132020 REFPLL + forbidden-register enforcement), MR1 ODT/DLLoff
     boards, and GF100/GF104/GF110/GF114/GF116 GDDR5.
  4. Full 1,220-ROM Fermi VBIOS sweep (including full DDR3 timing + MR0/MR1/MR2 +
     PLL + script word-budget & forbidden-register verification on all 134 DDR3 ROMs).
"""

import collections
import glob
import json
import os
import re
import struct
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VBIOS_DB = os.path.join(REPO_ROOT, "vbios_database")
PATCH_0018 = os.path.join(
    REPO_ROOT, "patches", "0018-drm-nouveau-fermi-generic-vbios-ddr3-fexec.patch"
)
Q600_TRACE = os.path.join(
    REPO_ROOT, "testing", "gf108_quadro600_pmu_memx_decoded.txt"
)

FERMI_PREFIXES = (
    "10de_06c", "10de_06d", "10de_0dc", "10de_0dd", "10de_0de", "10de_0df",
    "10de_0e2", "10de_0e3", "10de_0f0", "10de_104", "10de_105", "10de_107",
    "10de_108", "10de_109", "10de_114", "10de_120", "10de_121", "10de_124", "10de_125",
)

FEXEC_OP_END = 0
FEXEC_OP_WR32 = 1
FEXEC_OP_MASK = 2
FEXEC_OP_WAIT = 3
FEXEC_OP_NSEC = 4
FEXEC_OP_BLOCK = 5
FEXEC_OP_UNBLOCK = 6
FEXEC_OP_WAIT_VBLANK = 7

# Exact nvkm/subdev/fb/sddr3.c JEDEC DDR3 lookup tables
RAMDDR3_CL = {5: 2, 6: 4, 7: 6, 8: 8, 9: 10, 10: 12, 11: 14, 12: 1, 13: 3, 14: 5}
RAMDDR3_WR = {5: 1, 6: 2, 7: 3, 8: 4, 9: 5, 10: 5, 11: 6, 12: 6, 13: 7, 14: 7, 15: 7, 16: 0}
RAMDDR3_CWL = {5: 0, 6: 1, 7: 2, 8: 3, 9: 4, 10: 5}

# Per-chip registers proven invalid / PRIVRING-faulting on specific Fermi chips
FORBIDDEN_REGS = {
    0xc1: {0x10fe20, 0x10fe24, 0x132020, 0x132024},
    0xd9: {0x10fe20, 0x10fe24, 0x100b0c, 0x10f604, 0x611200},
    0xc3: {0x132020, 0x132024},
}


def dev_to_chipset(dev_id: str) -> int:
    d = dev_id.lower()
    if d.startswith(("10de_0de", "10de_0df", "10de_0f0")):
        return 0xc1  # GF108
    if d.startswith(("10de_104", "10de_105")):
        return 0xd9  # GF119
    if d.startswith(("10de_0dc", "10de_0dd")):
        return 0xc3  # GF106
    if d.startswith(("10de_0e2", "10de_0e3")):
        return 0xc4  # GF104
    if d.startswith(("10de_120", "10de_121")):
        return 0xce  # GF114
    if d.startswith(("10de_124", "10de_125")):
        return 0xcf  # GF116
    if d.startswith(("10de_108", "10de_109")):
        return 0xc8  # GF110
    if d.startswith("10de_114"):
        return 0xd7  # GF117
    return 0xc0      # GF100


def parse_bit(data):
    idx = data.find(b"\xff\xb8BIT\x00")
    if idx < 0:
        return None
    ver, hlen, csize, cnt, _ = struct.unpack_from("<HBBBB", data, idx + 6)
    tables = {}
    off = idx + hlen
    for i in range(cnt):
        tid, tver, tlen, toff = struct.unpack_from("<BBHH", data, off + i * csize)
        tables[chr(tid)] = (tver, tlen, toff)
    return tables


def parse_pll_limits(data, pll_ptr):
    """Parse BIT 'C' PLL limits table (v0x40 / v0x30) into {pll_id: dict}."""
    ver = data[pll_ptr]
    out = {}
    if ver == 0x40:
        hlen, rlen, rcnt = data[pll_ptr + 1], data[pll_ptr + 2], data[pll_ptr + 3]
        for i in range(rcnt):
            off = pll_ptr + hlen + i * rlen
            pll_id, rec_ptr, reg = struct.unpack_from("<BHI", data, off)
            ref_clk = struct.unpack_from("<H", data, off + 9)[0] * 1000
            min_vco, max_vco, min_in, max_in = struct.unpack_from("<HHHH", data, rec_ptr)
            min_m, max_m, min_n, max_n, min_p, max_p = struct.unpack_from("<BBBBBB", data, rec_ptr + 8)
            out[pll_id] = {
                "reg": reg,
                "ref_clk": ref_clk,
                "min_m": min_m, "max_m": max_m,
                "min_n": min_n, "max_n": max_n,
                "min_p": min_p, "max_p": max_p,
                "min_vco": min_vco * 1000, "max_vco": max_vco * 1000,
                "min_in": min_in * 1000, "max_in": max_in * 1000,
            }
    return ver, out


def parse_perf_v40_mems(data, perf_ptr):
    ver, hdr, rlen, slen, scnt, rcnt = struct.unpack_from("<BBBBBB", data, perf_ptr)
    if ver != 0x40:
        return []
    mems = []
    for i in range(rcnt):
        eoff = perf_ptr + hdr + i * (rlen + scnt * slen)
        if data[eoff] == 0xff:
            continue
        if 5 < scnt:
            soff = eoff + rlen + 5 * slen
            mhz = struct.unpack_from("<H", data, soff)[0] & 0x3fff
            if mhz > 135:
                mems.append(mhz)
    return sorted(set(mems))


def parse_rammap(data, rammap_ptr):
    """Parse rammap v0x10/0x11 header & entries -> [(rmin, rmax, entry_off, scnt)]."""
    ver, hlen, rlen, slen, scnt, rcnt = struct.unpack_from("<BBBBBB", data, rammap_ptr)
    entries = []
    if ver in (0x10, 0x11):
        for i in range(rcnt):
            eoff = rammap_ptr + hlen + i * (rlen + slen * scnt)
            rmin, rmax = struct.unpack_from("<HH", data, eoff)
            entries.append((rmin, rmax, eoff, scnt))
    return ver, rlen, slen, scnt, entries


def parse_ramcfg_and_timing(data, rammap_ptr, timing_ptr, mhz, strap):
    """Exact mirror of nvbios_rammapEm + nvbios_rammapSp + nvbios_timingEp."""
    ver, rlen, slen, scnt, entries = parse_rammap(data, rammap_ptr)
    if ver != 0x10 or strap >= scnt:
        return None
    eoff = None
    for rmin, rmax, off, _ in entries:
        if rmin <= mhz <= rmax and rmax > 0:
            eoff = off
            break
    if eoff is None:
        return None
    soff = eoff + rlen + strap * slen
    sb = data[soff:soff + slen]
    rm_05 = struct.unpack_from("<I", data, eoff + 5)[0] if rlen >= 9 else 0
    rm_09 = data[eoff + 9] if rlen > 9 else 0
    rm_0a = data[eoff + 10] if rlen > 10 else 0
    rm_0b = data[eoff + 11] if rlen > 11 else 0
    cfg = {
        "rm_05": rm_05, "rm_09": rm_09, "rm_0a": rm_0a, "rm_0b": rm_0b,
        "ramcfg_timing":   sb[1],
        "ramcfg_10_02_01": (sb[2] & 0x01) >> 0,
        "ramcfg_10_02_02": (sb[2] & 0x02) >> 1,
        "ramcfg_10_02_04": (sb[2] & 0x04) >> 2,
        "ramcfg_10_02_08": (sb[2] & 0x08) >> 3,
        "ramcfg_10_02_10": (sb[2] & 0x10) >> 4,
        "ramcfg_10_02_20": (sb[2] & 0x20) >> 5,
        "ramcfg_DLLoff":   (sb[2] & 0x40) >> 6,
        "ramcfg_10_03_0f": sb[3] & 0x0f,
        "ramcfg_10_05":    sb[5],
        "ramcfg_10_06":    sb[6],
        "ramcfg_10_07":    sb[7],
        "ramcfg_10_08":    sb[8],
        "ramcfg_10_09_0f": (sb[9] & 0x0f) if slen > 9 else 0,
        "ramcfg_10_09_f0": (sb[9] >> 4) if slen > 9 else 0,
        "ramcfg_10_0d":    (sb[0x0d] & 0x0f) if slen > 0x0d else 0,
    }
    tidx = cfg["ramcfg_timing"]
    if tidx != 0xff:
        tver, thlen, trcnt, trlen = struct.unpack_from("<BBBB", data, timing_ptr)
        if tver != 0x10 or tidx >= trcnt:
            return None
        toff = timing_ptr + thlen + tidx * trlen
        tb = data[toff:toff + trlen]
        cfg.update({
            "timing_ver": tver,
            "timing_hdr": trlen,
            "timing_10_WR":    tb[0x00],
            "timing_10_WTR":   tb[0x01],
            "timing_10_CL":    tb[0x02],
            "timing_10_RC":    tb[0x03],
            "timing_10_RFC":   tb[0x05],
            "timing_10_RAS":   tb[0x07],
            "timing_10_RP":    tb[0x09],
            "timing_10_RCDRD": tb[0x0a],
            "timing_10_RCDWR": tb[0x0b],
            "timing_10_RRD":   tb[0x0c],
            "timing_10_13":    tb[0x0d],
            "timing_10_ODT":   tb[0x0e] & 0x07,
            "timing_10_18":    tb[0x12] if trlen > 0x12 else 0,
            "timing_10_CWL":   tb[0x13] if trlen > 0x13 else 0,
            "timing_10_20":    tb[0x14] if trlen > 0x14 else 0,
            "timing_10_21":    tb[0x15] if trlen > 0x15 else 0,
            "timing_10_24":    tb[0x18] if trlen >= 25 else 0xff,
        })
    return cfg


def sddr3_calc_mrs(cfg, mr0, mr1, mr2):
    """Exact mirror of nvkm_sddr3_calc() in nvkm/subdev/fb/sddr3.c."""
    cl = RAMDDR3_CL.get(cfg["timing_10_CL"])
    wr = RAMDDR3_WR.get(cfg["timing_10_WR"])
    cwl = RAMDDR3_CWL.get(cfg["timing_10_CWL"])
    if cl is None or wr is None or cwl is None:
        return None
    odt = cfg["timing_10_ODT"]
    dll = 0 if cfg["ramcfg_DLLoff"] else 1

    mr0 = (mr0 & ~0xf74) | ((wr & 0x07) << 9) | ((cl & 0x0e) << 3) | ((cl & 0x01) << 2)
    mr1 = (mr1 & ~0x245) | ((odt & 1) << 2) | ((odt & 2) << 5) | ((odt & 4) << 7) | (0 if dll else 1)
    mr2 = (mr2 & ~0x038) | ((cwl & 0x07) << 3)
    return mr0, mr1, mr2


def gt215_pll_calc(pll, target_khz):
    """Deterministic N/M/P solver matching gt215_pll_calc constraints."""
    ref = pll["ref_clk"]
    best = None
    for p in range(pll["min_p"], pll["max_p"] + 1):
        vco_target = target_khz * p
        if not (pll["min_vco"] <= vco_target <= pll["max_vco"]):
            continue
        for m in range(pll["min_m"], pll["max_m"] + 1):
            in_clk = ref // m
            if not (pll["min_in"] <= in_clk <= pll["max_in"]):
                continue
            n = round(vco_target * m / ref)
            if not (pll["min_n"] <= n <= pll["max_n"]):
                continue
            actual = (ref * n // m) // p
            err = abs(actual - target_khz)
            if best is None or err < best[0]:
                best = (err, n, m, p, actual)
    return best


def script_word_count(ops):
    total = 0
    for op in ops:
        total += len(op)
    return total


def unpack_phy(cfg, boot_phy):
    """Exact mirror of gf100_ddr3_phy_unpack() (_nv015894rm/_nv015895rm)."""
    rm05 = cfg["rm_05"]
    return {
        0x10f468: (boot_phy[0x10f468] & ~0x001ff1ff) | (rm05 & 0x1ff) | (((rm05 & 0x0003fe00) >> 9) << 12),
        0x10f420: (boot_phy[0x10f420] & ~1) | ((rm05 & 0x00040000) >> 18),
        0x10f430: (boot_phy[0x10f430] & ~1) | ((rm05 & 0x00080000) >> 19),
        0x10f400: (boot_phy[0x10f400] & ~0x1f) | ((rm05 & 0x01f00000) >> 20),
        0x10f410: (boot_phy[0x10f410] & ~0x200) | (((rm05 & 0x02000000) >> 25) << 9),
        0x10f440: (boot_phy[0x10f440] & ~0x00ffff00) | (cfg["rm_09"] << 16) | (cfg["rm_0b"] << 8),
        0x10f444: (boot_phy[0x10f444] & ~0x0000ffa0) | (cfg["rm_0a"] << 8) |
                  (((rm05 & 0x08000000) >> 27) << 7) | (((rm05 & 0x04000000) >> 26) << 5),
    }


def simulate_ddr3_step(chipset, plls, cfg, target_khz, live_regs, from_cold_bypass=False, cfg_lo=None, cfg_hi=None, cfg_boot=None, has_disp=True, is_muxless=False):
    """Full simulator of gf100_ram_calc_ddr3_step() in patches/0018."""
    ops = []
    wr = lambda a, v: ops.append((FEXEC_OP_WR32, a, v & 0xffffffff))
    wait = lambda a, m, v: ops.append((FEXEC_OP_WAIT, a, m, v))
    nsec = lambda ns: ops.append((FEXEC_OP_NSEC, max(1, (ns + 9) // 10)))

    cur = live_regs["cur_khz"]
    fbpa_mask = live_regs.get("fbpa_mask", 0x3)
    f3f8_bits = 0
    for i in range(16):
        if fbpa_mask & (1 << i):
            f3f8_bits |= 1 << (2 * i)

    boot_phy = {
        0x10f468: live_regs.get(0x10f468, 0x00001005),
        0x10f420: live_regs.get(0x10f420, 0x00000042),
        0x10f430: live_regs.get(0x10f430, 0x00000040),
        0x10f400: live_regs.get(0x10f400, 0x00001707),
        0x10f410: live_regs.get(0x10f410, 0x00000307),
        0x10f440: live_regs.get(0x10f440, 0x22880010),
        0x10f444: live_regs.get("boot_f444", live_regs.get(0x10f444, 0x04cc881f)),
    }
    phy_tgt = unpack_phy(cfg, boot_phy)
    phy_lo = unpack_phy(cfg_lo if cfg_lo is not None else cfg, boot_phy)
    phy_hi = unpack_phy(cfg_hi if cfg_hi is not None else cfg, boot_phy)
    emit_f440 = (phy_lo[0x10f440] != phy_hi[0x10f440]) or (phy_tgt[0x10f440] != boot_phy[0x10f440])

    tgt_r0d = cfg["ramcfg_10_0d"]
    lo_r0d = cfg_lo["ramcfg_10_0d"] if cfg_lo is not None else tgt_r0d
    hi_r0d = cfg_hi["ramcfg_10_0d"] if cfg_hi is not None else tgt_r0d
    lo_b3 = cfg_lo["ramcfg_10_03_0f"] if cfg_lo is not None else cfg["ramcfg_10_03_0f"]
    hi_b3 = cfg_hi["ramcfg_10_03_0f"] if cfg_hi is not None else cfg["ramcfg_10_03_0f"]

    cur_200 = live_regs.get(0x10f200, 0x00028800)
    cur_224 = live_regs.get(0x10f224, 0x0c040a07)
    cur_290 = live_regs.get(0x10f290, 0x05182411)
    cur_294 = live_regs.get(0x10f294, 0x4c514286)
    cur_298 = live_regs.get(0x10f298, 0x44060411)
    cur_29c = live_regs.get(0x10f29c, 0x00001e6a)
    cur_2a0 = live_regs.get(0x10f2a0, 0x42e20035)
    cur_604 = live_regs.get(0x10f604, 0xf0000000)
    cur_60c = live_regs.get(0x10f60c, 0x10000000)
    cur_610 = live_regs.get(0x10f610, 0x40055f77)
    cur_614 = live_regs.get(0x10f614, 0x40044f77)
    cur_808 = live_regs.get(0x10f808, 0x08020004)
    cur_824 = live_regs.get(0x10f824, 0x004079e7)
    cur_3ec = live_regs.get(0x1373ec, 0x00000707)
    cur_3f8 = live_regs.get(0x1373f8, 0x00002055)
    cur_c00 = live_regs.get(0x100c00, 0x0c090124)
    cur_2000 = live_regs.get(0x132000, 0x18010002)
    cur_2020 = live_regs.get(0x132020, 0x20010000)
    cur_fe20 = live_regs.get(0x10fe20, 0x20030005)
    cur_310 = live_regs.get(0x137310, 0x81200808)
    cur_mr0 = live_regs.get(0x10f300, 0x00001420)
    cur_mr1 = live_regs.get(0x10f304, 0x00000000)
    cur_mr2 = live_regs.get(0x10f320, 0x00200080)
    cur_668 = live_regs.get(0x10f668, 0)
    boot_f658 = live_regs.get("boot_f658", 0x008c8888)
    c_lo_eff = cfg_lo if cfg_lo is not None else cfg
    lo_09 = (c_lo_eff.get("ramcfg_10_09_f0", 0) << 4) | c_lo_eff.get("ramcfg_10_09_0f", 0)
    if cfg_boot is not None:
        lo135_09 = (cfg_boot.get("ramcfg_10_09_f0", 0) << 4) | cfg_boot.get("ramcfg_10_09_0f", 0)
        lo135_b3 = cfg_boot["ramcfg_10_03_0f"]
    else:
        lo135_09 = lo_09
        lo135_b3 = lo_b3
    boot_668 = live_regs.get("boot_668", cur_668)
    en_668 = live_regs.get("en_668", ((boot_668 & 0x80000000) != 0) or (lo135_09 != lo_09) or (lo135_b3 != lo_b3))

    is_high = (not cfg["ramcfg_10_02_01"]) and (not (cfg["ramcfg_10_05"] or cfg["ramcfg_10_06"]))
    from_high = cur > 450000
    f60c_28 = is_high if chipset >= 0xd0 else ((cur_60c & 0x10000000) != 0)
    en_r9 = not cfg["ramcfg_10_02_04"]
    en_cl = not cfg["ramcfg_10_02_08"]
    en_c4 = not cfg["ramcfg_10_02_10"]
    has_refpll = (chipset != 0xc1 and chipset < 0xd0)
    uses_refpll = (chipset != 0xc1)
    r360_hi = 0x00000001 if uses_refpll else 0x00000003
    r360_lo = 0x00000000 if uses_refpll else 0x00000002
    r660 = ((cfg["ramcfg_10_08"] << 8) | cfg["ramcfg_10_07"]) if (cfg["ramcfg_10_07"] or cfg["ramcfg_10_08"]) else 0x00001010
    f200_12 = is_high if chipset >= 0xd0 else en_cl
    do_f440 = emit_f440 and (chipset < 0xd0)
    disp_reg = 0x62c000 if chipset >= 0xd0 else 0x611200
    disp_pause = 0x03030000 if chipset >= 0xd0 else 0x00003300
    disp_unpause = 0x03030300 if chipset >= 0xd0 else 0x00003330
    r830_tgt = 0x00000011 if (chipset >= 0xd0 or target_khz > 500000) else 0x00000017

    new_200 = (cur_200 & ~0x1800) | (0x1000 if f200_12 else 0)
    new_604 = (cur_604 & ~0xf1000000) | (0xf0000000 if cfg["ramcfg_10_02_20"] else 0) | (0x01000000 if en_r9 else 0)
    new_60c = (cur_60c & ~0x10000000) | (0x10000000 if f60c_28 else 0)
    new_614 = (cur_614 | 0x100) if cfg["ramcfg_10_02_01"] else (cur_614 & ~0x100)
    new_610 = (cur_610 | 0x100) if cfg["ramcfg_10_02_02"] else (cur_610 & ~0x100)
    new_c00 = (cur_c00 & ~0x08000000) | (0x08000000 if cfg["ramcfg_10_02_01"] else 0)
    if cfg["ramcfg_timing"] != 0xff and cfg.get("timing_10_24", 0xff) != 0xff:
        t24 = cfg["timing_10_24"] & 0x7
        new_614 = (new_614 & ~0x70000000) | (t24 << 28)
        new_610 = (new_610 & ~0x70000000) | (t24 << 28)
        new_c00 = (new_c00 & ~0x000001c0) | (t24 << 6)

    if chipset >= 0xd0:
        new_808 = (
            (cur_808 & ~0x5ef20024) | 0x00020000 |
            ((0x40000000) if (is_high and not from_high) else (cur_808 & 0x40000000)) |
            (0x12800000 if en_r9 else 0x00000004) |
            (0x04000000 if en_c4 else 0x08000000) |
            (0x00100000 if en_cl else 0) |
            (0x00000020 if not is_high else 0)
        )
    else:
        new_808 = (cur_808 | 0x44000000) if (is_high and not from_high) else cur_808
        if f60c_28:
            new_808 = (new_808 | 0x10000000) if en_r9 else (new_808 & ~0x10000000)
        if en_r9:
            new_808 = (new_808 & ~0x00300000) | (0x00100000 if en_cl else 0)
            new_808 = (new_808 & ~0x03c00000) | (0x02800000 if f60c_28 else 0x01400000)
        else:
            new_808 &= ~0x03f00000
        if en_c4:
            new_808 |= 0x04000000
            if f60c_28:
                if en_r9:
                    new_808 &= ~0x08000024
                else:
                    new_808 = (new_808 & ~0x08000004) | 0x20
        else:
            new_808 &= ~0x04000000
            if f60c_28:
                new_808 = (new_808 & ~0x20) | 0x08000004

    if cfg["ramcfg_timing"] != 0xff:
        mrs = sddr3_calc_mrs(cfg, cur_mr0, cur_mr1, cur_mr2)
        if mrs is None:
            return None, 0
        mr0, mr1, mr2 = mrs
    else:
        mr0, mr1, mr2 = cur_mr0, cur_mr1, cur_mr2

    sol = gt215_pll_calc(plls[0x04], target_khz)
    if sol is None:
        return None, 0
    _, n1, m1, p1, actual = sol

    def emit_phy(phy, pre):
        if not pre:
            wr(0x001548, 0x00000102)
        wr(0x10f468, phy[0x10f468])
        wr(0x10f420, phy[0x10f420])
        wr(0x10f430, phy[0x10f430])
        wr(0x10f400, phy[0x10f400])
        wr(0x10f410, phy[0x10f410])
        if do_f440:
            wr(0x10f440, phy[0x10f440])
        wr(0x10f444, phy[0x10f444])
        if pre:
            wr(0x001548, 0x80000102)
        else:
            wr(0x001548, 0x00000101)
            wr(0x001548, 0x80000101)

    def emit_refpll():
        if has_refpll:
            if cur_fe20 & 2:
                wr(0x10fe20, cur_fe20)
                wr(0x10fe20, cur_fe20 & ~3)
            wr(0x10fe20, 0x20030000)
            wr(0x137320, 0x00000103)
            wr(0x137330, 0x81200600)
            wr(0x10fe20, 0x20030001)
            wait(0x137390, 0x00020000, 0x00020000)
            wr(0x10fe20, 0x20030005)
        elif chipset >= 0xd0:
            r2020_base = (cur_2020 & ~7) | 0x20010000
            rsol = gt215_pll_calc(plls[0x0c], plls[0x04]["ref_clk"]) if 0x0c in plls else None
            rn, rm, rp = (rsol[1], rsol[2], rsol[3]) if rsol else (21, 15, 1)
            wr(0x137320, 0x00000103)
            wr(0x137330, 0x81200606)
            if cur_2020 & 2:
                wr(0x132020, cur_2020)
                wr(0x132020, cur_2020 & ~3)
            wr(0x132020, r2020_base)
            wr(0x132024, (rp << 16) | (rn << 8) | rm)
            wr(0x132020, r2020_base | 1)
            wait(0x137390, 0x00020000, 0x00020000)
            wr(0x132020, r2020_base | 5)
        else:
            wr(0x137320, 0x00000103)
            wr(0x137330, 0x81200606)

    # PRE_PHY (low range; host-written on GF119 >= 0xd0)
    if chipset < 0xd0:
        emit_phy(phy_lo, pre=True)

    if from_cold_bypass and not is_high:
        r2000_base = (cur_2000 & ~7) | 0x18010000
        r808_lo = cur_808 & ~0x40000000
        r830_lo = 0x00000011 if chipset >= 0xd0 else 0x00000017
        if cur_2000 & 2:
            wr(0x132000, cur_2000)
            wr(0x132000, cur_2000 & ~3)
        emit_refpll()
        wr(0x132004, (p1 << 16) | (n1 << 8) | m1)
        wr(0x132000, r2000_base | 1)
        wait(0x137390, 0x00000002, 0x00000002)
        wr(0x132018, 0x10001000)
        wr(0x137370, fbpa_mask)
        wr(0x137380, 0x00000001)
        if chipset < 0xd0:
            wr(0x100b0c, 0x00080012)
            wr(disp_reg, disp_pause)
        ops.append((FEXEC_OP_BLOCK,))
        if chipset >= 0xd0 and has_disp and not is_muxless:
            wr(disp_reg, disp_pause)
        wr(0x10f200, cur_200 & ~0x800)
        wr(0x10f314, 1)
        wr(0x10f210, 0)
        wr(0x10f310, 1)
        wr(0x10f310, 1)
        nsec(1000)
        wr(0x10f090, 0x60)
        wr(0x10f090, 0xc000007e)
        if chipset >= 0xd0:
            wr(0x10f830, 0x17)
        wr(0x10f660, r660)
        if cfg["ramcfg_10_05"] or cfg["ramcfg_10_06"]:
            r658 = (cfg["ramcfg_10_06"] << 16) | (cfg["ramcfg_10_05"] << 8) | cfg["ramcfg_10_05"]
            if r658 != boot_f658:
                wr(0x10f658, r658)
        if en_668:
            r668 = (
                0x80000000 |
                (cfg.get("ramcfg_10_09_f0", 0) << 20) |
                (cfg["ramcfg_10_03_0f"] << 16) |
                cfg.get("ramcfg_10_09_0f", 0)
            )
            if r668 != cur_668:
                wr(0x10f668, r668)
        wr(0x10f824, (cur_824 & 0xffff0000) | 0x79e7)
        if chipset >= 0xd0:
            wr(0x10f830, r830_lo)
        if chipset < 0xd0:
            nsec(13520)
        wr(0x137370, fbpa_mask)
        wr(0x137380, 1)
        wr(0x137360, r360_lo)
        wr(0x10f090, 0x4000007f)
        wr(0x10f210, 0x80000000)
        nsec(2000)
        wr(0x10f300, cur_mr0 | 0x100)
        nsec(1000)
        wr(0x10f300, cur_mr0 & ~0x100)
        nsec(1000)
        wr(0x10f300, cur_mr0 | 0x100)
        nsec(1000)
        wr(0x10f808, r808_lo)
        wr(0x10f300, cur_mr0 | 0x100)
        nsec(1000)
        wr(0x10f300, cur_mr0 & ~0x100)
        nsec(1000)
        nsec(2000)
        wr(0x10f830, r830_lo | 0x01000000)
        wr(0x10f830, r830_lo)
        ops.append((FEXEC_OP_UNBLOCK,))
        if chipset < 0xd0:
            nsec(13520)
            wr(0x100b0c, 0x00080028)
        wr(disp_reg, disp_unpause)
        wr(0x10f200, cur_200 | 0x800)
        wr(0x132018, 0x10001000)
        wr(0x10f824, (cur_824 & 0xffff0000) | 0x79e7)
        wr(0x10f808, r808_lo)
        if chipset < 0xd0:
            emit_phy(phy_lo, pre=False)
            wr(0x10f050, 0xff000450)
        ops.append((FEXEC_OP_END,))
        return ops, actual

    if chipset == 0xc1 and is_high and not from_high:
        wr(0x137310, (cur_310 & 0xffff0000) | 0x0608)
    wr(0x137300, 0x00000103)
    wr(0x137370, fbpa_mask)
    wr(0x137380, 1)
    if is_high and not from_high:
        wr(0x10f808, cur_808 | 0x40000000)
    wr(0x10f824, (cur_824 & 0xffff0000) | (0x1867 if from_high else 0x7867))
    if chipset < 0xd0:
        nsec(6760 if from_high else 13520)
        wr(0x100b0c, 0x00080012)
        wr(disp_reg, disp_pause)
    ops.append((FEXEC_OP_BLOCK,))
    if chipset >= 0xd0 and has_disp and not is_muxless:
        wr(disp_reg, disp_pause)
    wr(0x10f200, cur_200 & ~0x800)
    if is_high and not from_high:
        wr(0x10f808, cur_808 | 0x44000000)
        if chipset < 0xd0:
            nsec(6760)
        if en_c4:
            wr(0x1373ec, (cur_3ec & ~0x00030000) | 0x00020000)
    if cfg["ramcfg_timing"] != 0xff and cfg["timing_10_RFC"] > ((cur_290 >> 8) & 0x1ff):
        wr(0x10f290, (cur_290 & 0xfffe00ff) | (cfg["timing_10_RFC"] << 8))

    wr(0x10f314, 1)
    if cfg["ramcfg_DLLoff"] and not (cur_mr1 & 1):
        wr(0x10f304, cur_mr1 | 1)
        nsec(1000)
    wr(0x10f210, 0)
    wr(0x10f310, 1)
    wr(0x10f310, 1)
    nsec(1000)
    wr(0x10f090, 0x60)
    wr(0x10f090, 0xc000007e)

    wr(0x137360, r360_hi)
    if chipset >= 0xd0 or (not is_high) or cur > 500000:
        wr(0x10f830, 0x17)
        if chipset < 0xd0:
            nsec(6760)
    wr(0x137370, 0)
    wr(0x137380, 0)
    if (not is_high) or from_high:
        wr(0x132018, 0x1000)
    if cur_2000 & 2:
        wr(0x132000, cur_2000)
        wr(0x132000, cur_2000 & ~3)
    wr(0x132000, 0x18030000)
    emit_refpll()
    wr(0x132004, (p1 << 16) | (n1 << 8) | m1)
    wr(0x132000, 0x18030001)
    wait(0x137390, 0x00000002, 0x00000002)

    if is_high:
        wr(0x10f874, 0x04000000 if target_khz <= 750000 else 0)
        wr(0x10f824, (cur_824 & 0xffff0000) | 0x1867)
        if chipset < 0xd0:
            nsec(13520)
        wr(0x132018, 0x10005000 if target_khz <= 750000 else 0x00005000)
        nsec(20000)
        wr(0x10f910, 0x2000)
        wr(0x10f914, 0x2000)
        wr(0x10f658, 0)
        for i in range(16):
            if not (fbpa_mask & (1 << i)):
                continue
            pbase = 0x110000 + (i * 0x1000)
            for off in (0x620, 0x628, 0x630):
                v = live_regs.get(pbase + off, 0)
                if target_khz > 750000:
                    if v & 0x22222222:
                        wr(pbase + off, v & ~0x22222222)
                else:
                    if (v & 0x22222222) != 0x22222222:
                        wr(pbase + off, v | 0x22222222)
        wr(0x10f830, r830_tgt)
        if chipset < 0xd0:
            nsec(13520)
    else:
        r658 = ((cfg["ramcfg_10_06"] << 16) | (cfg["ramcfg_10_05"] << 8) | cfg["ramcfg_10_05"]) if (cfg["ramcfg_10_05"] or cfg["ramcfg_10_06"]) else boot_f658
        wr(0x10f874, 0x04000000)
        wr(0x10f658, r658)
        if chipset < 0xd0:
            nsec(13520)
        wr(0x132018, 0x10001000)
        wr(0x10f660, r660)
        if en_668:
            r668 = (
                0x80000000 |
                (cfg.get("ramcfg_10_09_f0", 0) << 20) |
                (cfg["ramcfg_10_03_0f"] << 16) |
                cfg.get("ramcfg_10_09_0f", 0)
            )
            if r668 != cur_668:
                wr(0x10f668, r668)
        wr(0x10f910, 0)
        wr(0x10f914, 0)
        wr(0x10f824, (cur_824 & 0xffff0000) | 0x7867)
        if chipset >= 0xd0:
            wr(0x10f830, r830_tgt)
        if chipset < 0xd0:
            nsec(13520)

    wr(0x137370, fbpa_mask)
    wr(0x137380, 1)
    wr(0x137360, r360_lo)
    wr(0x10f090, 0x4000007f)
    wr(0x10f210, 0x80000000)
    nsec(1000 if is_high else 2000)

    if chipset >= 0xd0 and new_60c != cur_60c:
        wr(0x10f60c, new_60c)

    if (not cfg["ramcfg_DLLoff"]) and (cur_mr1 & 1):
        wr(0x10f304, cur_mr1 & ~1)
        nsec(1000)
    wr(0x10f300, cur_mr0 | 0x100)
    nsec(1000)
    wr(0x10f300, cur_mr0 & ~0x100)
    nsec(1000)
    wr(0x10f320, (mr2 & 0x38) | 0x00200080)
    nsec(1000)
    if mr1 != cur_mr1:
        wr(0x10f304, mr1)
        nsec(1000)
    wr(0x10f300, mr0 & ~0x100)
    nsec(1000)

    if cfg["ramcfg_timing"] != 0xff:
        cl_val = (cfg["timing_10_CL"] - 1) if cfg["ramcfg_DLLoff"] else cfg["timing_10_CL"]
        wr(0x10f224, (cur_224 & 0xffe0ffff) | ((cfg["timing_10_18"] & 0x1f) << 16))
        wr(0x10f290, (cur_290 & 0x80000000) | ((cfg["timing_10_RP"] & 0x7f) << 24) |
           ((cfg["timing_10_RAS"] & 0x7f) << 17) | ((cfg["timing_10_RFC"] & 0xff) << 8) |
           (cfg["timing_10_RC"] & 0xff))
        wr(0x10f294, (cur_294 & 0xfc000000) | ((cfg["timing_10_RCDWR"] & 0x3f) << 20) |
           ((cfg["timing_10_RCDRD"] & 0x3f) << 14) | ((cfg["timing_10_CWL"] & 0x7f) << 7) |
           (cl_val & 0x7f))
        wr(0x10f298, (cur_298 & 0xff808011) | 0x11 |
           ((cfg["timing_10_WR"] & 0x7f) << 16) | ((cfg["timing_10_WTR"] & 0x7f) << 8))
        wr(0x10f29c, (cur_29c & 0xfffe0000) | ((cfg["timing_10_20"] & 0xff) << 9) |
           ((cfg["timing_10_21"] & 0x0f) << 5) | (cfg["timing_10_13"] & 0x1f))
        wr(0x10f2a0, (cur_2a0 & 0xffe07fff) | ((cfg["timing_10_RRD"] & 0x3f) << 15))

    wr(0x10f200, new_200)
    if chipset < 0xd0:
        wr(0x10f604, new_604)
    wr(0x10f614, new_614)
    wr(0x10f610, new_610)
    wr(0x10f808, new_808)
    if chipset < 0xd0:
        nsec(27040)
    if not en_c4:
        wr(0x1373ec, cur_3ec & ~0x00030000)
    new_3f8 = (cur_3f8 | f3f8_bits) if cfg["ramcfg_10_02_01"] else (cur_3f8 & ~f3f8_bits)
    if chipset >= 0xd0:
        new_3f8 |= 0x00000004
    wr(0x1373f8, new_3f8)
    if lo_r0d != hi_r0d or tgt_r0d != 0:
        wr(0x10f870, 0x11111111 * tgt_r0d)
        if chipset < 0xd0:
            nsec(6760)
    if lo_b3 != hi_b3:
        wr(0x10f618, 0x11111111 * cfg["ramcfg_10_03_0f"])
    wr(0x100c00, new_c00)

    wr(0x10f300, mr0 | 0x100)
    nsec(1000)
    wr(0x10f300, mr0 & ~0x100)
    nsec(2000)
    wr(0x10f830, r830_tgt | 0x01000000)
    wr(0x10f830, r830_tgt)

    ops.append((FEXEC_OP_UNBLOCK,))
    if chipset < 0xd0:
        nsec(13520)
        wr(0x100b0c, 0x00080028)
    wr(disp_reg, disp_unpause)
    wr(0x10f200, new_200 | 0x800)

    if is_high:
        wr(0x10f824, (cur_824 & 0xffff0000) | 0x1e67)
        if chipset < 0xd0:
            emit_phy(phy_tgt, pre=False)
            wr(0x10f050, 0xff001050)
    else:
        wr(0x132018, 0x10001000)
        wr(0x10f824, (cur_824 & 0xffff0000) | 0x79e7)
        wr(0x10f808, new_808 & ~0x40000000)
        if chipset < 0xd0:
            emit_phy(phy_tgt, pre=False)
            wr(0x10f050, 0xff000450)
    ops.append((FEXEC_OP_END,))
    return ops, actual


def parse_nvidia_memx_blocks(path):
    """Parse testing/gf108_quadro600_pmu_memx_decoded.txt into {block_id: [(addr, val), ...]}."""
    blocks = {}
    cur_blk = None
    with open(path) as f:
        for line in f:
            m = re.search(r"block\s+(\d+):", line)
            if m:
                cur_blk = int(m.group(1))
                blocks[cur_blk] = []
                continue
            if cur_blk is None:
                continue
            wm = re.match(r"\s*wr32\s+0x([0-9a-fA-F]+)\s*<=\s*0x([0-9a-fA-F]+)", line)
            if wm:
                blocks[cur_blk].append((int(wm.group(1), 16), int(wm.group(2), 16)))
    return blocks


def ops_wr_map(ops):
    """Return {addr: [vals...]} for every WR32 in an emitted script."""
    out = collections.defaultdict(list)
    for op in ops:
        if op[0] == FEXEC_OP_WR32:
            out[op[1]].append(op[2])
    return out


class TestFermiGoldenScripts(unittest.TestCase):
    def _load_rom(self, rel_path):
        full = os.path.join(REPO_ROOT, rel_path)
        if not os.path.exists(full):
            self.skipTest(f"VBIOS fixture not present: {rel_path}")
        with open(full, "rb") as f:
            data = f.read()
        t = parse_bit(data)
        self.assertIsNotNone(t, f"Missing BIT header in {rel_path}")
        _, _, p_off = t["P"]
        _, _, c_off = t["C"]
        perf_ptr, rammap_ptr, timing_ptr = struct.unpack_from("<HxxHxxH", data, p_off)
        pll_ptr = struct.unpack_from("<H", data, c_off + 8)[0]
        pll_ver, plls = parse_pll_limits(data, pll_ptr)
        rm_ver, _, _, scnt, rm_entries = parse_rammap(data, rammap_ptr)
        return {
            "data": data, "perf_ptr": perf_ptr, "rammap_ptr": rammap_ptr,
            "timing_ptr": timing_ptr, "pll_ver": pll_ver, "plls": plls,
            "rm_ver": rm_ver, "scnt": scnt, "rm_entries": rm_entries,
        }

    def test_patch_0018_ground_truth_contracts(self):
        """Enforce critical hardware contracts directly on patches/0018 source."""
        with open(PATCH_0018) as f:
            added = "".join(l[1:] for l in f if l.startswith("+") and not l.startswith("+++"))
        self.assertIn("/* FEXEC_CORE_BEGIN */", added)
        self.assertIn("/* FEXEC_CORE_END */", added)
        # 1. VBIOS-driven PHY unpacker (incl. 0x10f440) + PRE_PHY & POST_PHY
        self.assertIn("gf100_ddr3_phy_unpack(", added)
        self.assertIn("fexec_emit_phy(s, &in->phy_lo, do_f440, true);", added)
        self.assertIn("fexec_wr32(s, 0x10f440, phy->r440);", added)
        self.assertIn("fexec_wr32(s, 0x001548, 0x80000102);", added)
        # 2. Automatic two-step cold-bypass -> low MPLL -> high MPLL + Step1Only option
        self.assertIn("on_bypass && cur <= 450000 && freq > 450000", added)
        self.assertIn("gf100_ram_calc_ddr3_step(ram, lo, true)", added)
        self.assertIn("NvFermiMemStep1Only", added)
        # 3. 450 MHz pre-warm threshold (covers 405 MHz boards, no 400000 cutoff)
        self.assertIn("(on_bypass || !fexec_resident_running) && cur <= 450000", added)
        self.assertNotIn("cur <= 400000", added)
        # 4. MR1 (0x10f304) programming for ODT / DLLoff changes & CL-1 on DLLoff
        self.assertIn("fexec_wr32(s, 0x10f304, in->mr[1]);", added)
        self.assertIn("in->ramcfg_DLLoff ? (in->timing_10_CL - 1U) : in->timing_10_CL", added)
        # 5. IDDQ bit-1 clear on 0x132000 & 0x132020
        self.assertIn("in->cur_2000 & 0x00000002U", added)
        self.assertIn("cur_2020 & 0x00000002U", added)
        # 6. Per-partition 0x11x620/628/630 bidirectional (& ~0x22222222 >750 MHz, | 0x22222222 <=750 MHz) & 0x10f668
        self.assertIn("bool uses_refpll = (in->chipset != 0xc1);", added)
        self.assertIn("in->p620[i] & ~0x22222222U", added)
        self.assertIn("in->p620[i] | 0x22222222U", added)
        self.assertIn("0x10f668, r668", added)
        # 7. VBIOS-driven ramcfg formulas (0x10f200[12], 0x10f808, 0x10f870, 0x10f618, timing_10_24)
        self.assertIn("bool en_cl = !in->ramcfg_10_02_08;", added)
        self.assertIn("0x11111111U * in->tgt_r0d", added)
        self.assertIn("fexec_wr32(s, 0x10f618, 0x11111111U * in->ramcfg_10_03_0f);", added)
        self.assertIn("in->timing_10_24", added)
        self.assertIn("(((u32)in->timing_10_18 & 0x1fU) << 16)", added)
        self.assertIn("(((u32)in->timing_10_RRD & 0x3fU) << 15)", added)
        # 8. GF108 0x137310 bypass divider, forbidden 0x100b0c guard on GF119, active FBPA
        self.assertIn("fexec_wr32(s, 0x137310, (in->cur_310 & 0xffff0000U) | 0x0608U);", added)
        self.assertIn("if (in->chipset < 0xd0)\n\t\t\tfexec_wr32(s, 0x100b0c, 0x00080012);", added)
        self.assertIn("__ffs(fbpa_mask)", added)
        # 9. No broken 0x6100c0 head register read, and odd WR (9/11/13) supported in sddr3.c
        self.assertNotIn("0x6100c0", added)
        self.assertIn("{ 11, 6 }, { 12, 6 }, { 13, 7 }", added)
        # 10. GF119 NVD0: in-Falcon 0x62c000 pause/unpause, host-side 0x10f4xx/0x10f050
        #     (no in-Falcon 0x001548 or unconditional 0x10f050), skip host VBlank sleep
        #     inside split-pass clocks, no 0x610700 hold, and HUB2/SYS2 post-div before mux
        self.assertIn("0x0062c000U", added)
        self.assertIn("0x03030000U", added)
        self.assertIn("0x03030300U", added)
        self.assertIn("0x640414", added)
        self.assertIn("0x612004", added)
        self.assertIn("0x10f60c, new_60c", added)
        self.assertIn("gf100_ddr3_host_phy_write(", added)
        self.assertIn("if (device->chipset >= 0xd0)\n\t\treturn 0;", added)
        with open(os.path.join(REPO_ROOT, "patches/0010-drm-nouveau-fermi-core-shader-pstates.patch")) as f:
            p0010 = f.read()
        self.assertNotIn("0x610700", p0010)
        self.assertIn("if (chg && (idx == 7 || idx == 8) && !clk->eng[idx].ssel)", p0010)

    def test_0011_gt215_pmu_recv_readinc_preserved(self):
        """gt215_pmu_recv must keep 0x02000000 READINC on 0x10a1c0 so Kepler/Tesla MEMX replies auto-increment."""
        patch_path = os.path.join(REPO_ROOT, "patches/0011-drm-nouveau-fermi-pdaemon-fuc3-bootstrap.patch")
        with open(patch_path, "r") as f:
            p0011 = f.read()
        self.assertNotIn("-	nvkm_wr32(device, 0x10a1c0, 0x02000000", p0011)
        self.assertIn(" 	nvkm_wr32(device, 0x10a1c0, 0x02000000 | (((addr & 0x07) << 4) +", p0011)
        self.assertIn("+	if (device->card_type < NV_C0) {", p0011)

    def test_gf108_quadro600_exact_diff_vs_nvidia_390_157(self):
        """Bit-for-bit verification of blocks 20, 28, 54 vs captured NVIDIA 390.157 trace."""
        if not os.path.exists(Q600_TRACE):
            self.skipTest("Quadro 600 NVIDIA 390.157 trace not present")
        info = self._load_rom("vbios_database/NVIDIA_Quadro_600_10de_0df8_10de_0835_94453.rom")
        nv_blocks = parse_nvidia_memx_blocks(Q600_TRACE)
        self.assertTrue({20, 28, 54}.issubset(nv_blocks.keys()))

        # --- Block 20: cold boot 324 MHz bypass -> 324 MHz MPLL ---
        cfg_lo = parse_ramcfg_and_timing(info["data"], info["rammap_ptr"], info["timing_ptr"], 324, 3)
        self.assertIsNotNone(cfg_lo)
        boot_regs = {
            "cur_khz": 324000, "fbpa_mask": 0x3, "boot_f444": 0x04cc881f, "boot_f658": 0x008c8888,
            0x132000: 0x18010002, 0x137310: 0x81200808,
            0x10f200: 0x00028800, 0x10f824: 0x004079e7, 0x10f300: 0x00001420,
            0x10f304: 0x00000000, 0x10f320: 0x00200080,
        }
        ops20, act20 = simulate_ddr3_step(0xc1, info["plls"], cfg_lo, 324000, boot_regs, from_cold_bypass=True, cfg_lo=cfg_lo, cfg_hi=cfg_lo)
        self.assertAlmostEqual(act20, 324000, delta=5000)
        self.assertLess(script_word_count(ops20), 512)
        w20 = ops_wr_map(ops20)
        nv20 = collections.defaultdict(list)
        for a, v in nv_blocks[20]:
            nv20[a].append(v)
        # Verify PLL lock happens BEFORE BLOCK and exact register values match 390.157 block 20
        blk_idx = ops20.index((FEXEC_OP_BLOCK,))
        mpll_idx = ops20.index((FEXEC_OP_WR32, 0x132004, 0x00051806))
        self.assertLess(mpll_idx, blk_idx, "Block 20 must lock MPLL before FB_BLOCK")
        for reg in (0x137320, 0x137330, 0x132004, 0x132018, 0x137360, 0x10f660, 0x10f824, 0x10f808, 0x10f200, 0x10f300, 0x10f830):
            self.assertEqual(w20[reg][-1], nv20[reg][-1], f"Block 20 mismatch on 0x{reg:06x}")
        # IDDQ bit 1 cleared before MPLL enable
        self.assertIn(0x18010000, w20[0x132000])
        self.assertEqual(w20[0x132000][-1], nv20[0x132000][-1])
        self.assertTrue(set(w20.keys()).isdisjoint(FORBIDDEN_REGS[0xc1]))

        # --- Block 28: 324 MHz MPLL -> 800 MHz MPLL (DLL-ON) ---
        cfg_hi = parse_ramcfg_and_timing(info["data"], info["rammap_ptr"], info["timing_ptr"], 800, 3)
        self.assertIsNotNone(cfg_hi)
        mpll324_regs = dict(boot_regs)
        mpll324_regs.update({
            0x132000: 0x18010001, 0x137310: 0x81200808,
            0x10f224: 0x0c040a07, 0x10f290: 0x05182411, 0x10f294: 0x4c514286,
            0x10f298: 0x44060411, 0x10f29c: 0x00001e6a, 0x10f2a0: 0x42e20035,
            0x10f610: 0x40055f77, 0x10f614: 0x40044f77,
            0x1373ec: 0x00000707, 0x1373f8: 0x00002055, 0x100c00: 0x0c090124,
        })
        ops28, act28 = simulate_ddr3_step(0xc1, info["plls"], cfg_hi, 800000, mpll324_regs, from_cold_bypass=False, cfg_lo=cfg_lo, cfg_hi=cfg_hi)
        self.assertAlmostEqual(act28, 793125, delta=10000)
        self.assertLess(script_word_count(ops28), 512)
        w28 = ops_wr_map(ops28)
        self.assertNotIn(0x10f870, w28, "Quadro 600 ramcfg[+0x0d]=0 must not emit 0x10f870")
        self.assertNotIn(0x10f440, w28, "Quadro 600 unchanged rammap[+0x09/+0x0b] must not emit 0x10f440")
        self.assertNotIn(0x10f618, w28, "Quadro 600 unchanged ramcfg[+0x03] must not emit 0x10f618")
        nv28 = collections.defaultdict(list)
        for a, v in nv_blocks[28]:
            nv28[a].append(v)
        # Every key register in block 28 must match NVIDIA 390.157 BIT-FOR-BIT!
        for reg in (
            0x137310, 0x137300, 0x137320, 0x137330, 0x132004, 0x132000, 0x132018, 0x137360,
            0x10f224, 0x10f290, 0x10f294, 0x10f298, 0x10f29c, 0x10f2a0,
            0x10f300, 0x10f320, 0x10f200, 0x10f604, 0x10f610, 0x10f614, 0x10f658,
            0x10f808, 0x10f830, 0x10f874, 0x1373ec, 0x1373f8, 0x100c00, 0x100b0c, 0x611200,
        ):
            self.assertEqual(
                w28[reg][-1], nv28[reg][-1],
                f"Block 28 final value mismatch on 0x{reg:06x}: ours=0x{w28[reg][-1]:08x} vs nv=0x{nv28[reg][-1]:08x}",
            )
        self.assertTrue(set(w28.keys()).isdisjoint(FORBIDDEN_REGS[0xc1]))

        # --- Block 54: 800 MHz MPLL -> 324 MHz MPLL (DLL-OFF) ---
        mpll800_regs = {
            "cur_khz": 793125, "fbpa_mask": 0x3, "boot_f444": 0x04cc881f, "boot_f658": 0x008c8888,
            0x132000: 0x18030001, 0x137310: 0x81200608,
            0x10f200: 0x00029800, 0x10f224: 0x0c070a07, 0x10f290: 0x0c3c5d2a,
            0x10f294: 0x4cc3040b, 0x10f298: 0x440c0711, 0x10f29c: 0x000048b5,
            0x10f2a0: 0x42e38035, 0x10f604: 0xf1000000, 0x10f610: 0x40055e77, 0x10f614: 0x40044e77,
            0x10f808: 0x56920000, 0x10f824: 0x00401e67, 0x1373ec: 0x00020707, 0x1373f8: 0x00002050,
            0x100c00: 0x04090124, 0x10f300: 0x00001c70, 0x10f304: 0x00000000, 0x10f320: 0x00200098,
        }
        ops54, act54 = simulate_ddr3_step(0xc1, info["plls"], cfg_lo, 324000, mpll800_regs, from_cold_bypass=False, cfg_lo=cfg_lo, cfg_hi=cfg_hi)
        self.assertAlmostEqual(act54, 324000, delta=5000)
        self.assertLess(script_word_count(ops54), 512)
        w54 = ops_wr_map(ops54)
        nv54 = collections.defaultdict(list)
        for a, v in nv_blocks[54]:
            nv54[a].append(v)
        for reg in (
            0x137300, 0x137320, 0x137330, 0x132004, 0x132000, 0x132018, 0x137360,
            0x10f224, 0x10f290, 0x10f294, 0x10f298, 0x10f29c, 0x10f2a0,
            0x10f300, 0x10f320, 0x10f200, 0x10f604, 0x10f610, 0x10f614, 0x10f658, 0x10f660,
            0x10f830, 0x10f874, 0x1373ec, 0x1373f8, 0x100c00, 0x100b0c, 0x611200,
        ):
            self.assertEqual(
                w54[reg][-1], nv54[reg][-1],
                f"Block 54 final value mismatch on 0x{reg:06x}: ours=0x{w54[reg][-1]:08x} vs nv=0x{nv54[reg][-1]:08x}",
            )
        self.assertTrue(set(w54.keys()).isdisjoint(FORBIDDEN_REGS[0xc1]))

    def test_gf106m_l702x_ddr3_golden(self):
        info = self._load_rom("testing/Dell.GT555M.DDR3.70.06.32.00.03.rom")
        self.assertIn(0x04, info["plls"])
        sol_hi = gt215_pll_calc(info["plls"][0x04], 900000)
        sol_lo = gt215_pll_calc(info["plls"][0x04], 324000)
        self.assertIsNotNone(sol_hi)
        self.assertIsNotNone(sol_lo)
        self.assertEqual((sol_hi[3] << 16) | (sol_hi[1] << 8) | sol_hi[2], 0x0002230b)
        self.assertEqual(sol_lo[4], 324000)

    def test_gf106m_l702x_roundtrip_324_900_324_live_boot(self):
        """Dell XPS L702X 324 -> 900 -> 324 round trip from the live untouched boot MMIO
        (NvFermiMemReclock=false, 2026-12-08).  Regression for the black-screen fence hang:
        rc11..rc15 cleared 0x10f668[31] on the upclock and never restored it, leaving
        324 MHz DLL-OFF without numeric DQS delay (NVIDIA 390.157 never touches 0x10f668
        on GF106M and writes 0x100c00 = 0x04000124 on 324 -> 900)."""
        info = self._load_rom("testing/Dell_XPS_L702X_GF106M_70.06.32.00.03_live.rom")
        d, rp, tp = info["data"], info["rammap_ptr"], info["timing_ptr"]
        c135 = parse_ramcfg_and_timing(d, rp, tp, 135, 6)
        c324 = parse_ramcfg_and_timing(d, rp, tp, 324, 6)
        c900 = parse_ramcfg_and_timing(d, rp, tp, 900, 6)
        self.assertIsNotNone(c324)
        self.assertIsNotNone(c900)
        boot = {
            "cur_khz": 324000, "fbpa_mask": 0x7, "boot_f658": 0x00918989,
            0x100c00: 0x0c000124, 0x100b0c: 0x00080028, 0x10f200: 0x00028800,
            0x10f604: 0xf0000000, 0x10f60c: 0x30000000, 0x10f610: 0x40044f77,
            0x10f614: 0x40044f77, 0x10f618: 0x00000000, 0x10f658: 0x00918989,
            0x10f660: 0x00001010, 0x10f668: 0x80000003, 0x10f808: 0x18020024,
            0x10f824: 0x000219e7, 0x10f830: 0x00000017, 0x10f870: 0xaaaaaaaa,
            0x10f874: 0x04000000, 0x132000: 0x18010002, 0x132018: 0x00008000,
            0x137310: 0x81200808, 0x137360: 0x00000003, 0x1373ec: 0x00000909,
            0x1373f8: 0x00002055,
            0x110620: 0x33333333, 0x111620: 0x33333333, 0x112620: 0x33333333,
        }
        # Step 0: cold bypass -> 324 MHz MPLL (pre-warm); must not rewrite the boot 0x10f668.
        ops0, _ = simulate_ddr3_step(0xc3, info["plls"], c324, 324000, boot, from_cold_bypass=True,
                                     cfg_lo=c324, cfg_hi=c900, cfg_boot=c135)
        w0 = ops_wr_map(ops0)
        self.assertNotIn(0x10f668, w0)
        state = dict(boot)
        for op in ops0:
            if op[0] == FEXEC_OP_WR32:
                state[op[1]] = op[2]
        # Step 1: 324 -> 900 (matches NVIDIA 390.157 L702X trace: 0x100c00 = 0x04000124).
        state["cur_khz"] = 324000
        ops_up, _ = simulate_ddr3_step(0xc3, info["plls"], c900, 900000, state, cfg_lo=c324,
                                       cfg_hi=c900, cfg_boot=c135)
        w_up = ops_wr_map(ops_up)
        self.assertNotIn(0x10f668, w_up, "GF106M must keep 0x10f668[31] across the upclock")
        self.assertEqual(w_up[0x100c00][-1], 0x04000124)
        self.assertEqual(w_up[0x10f808][-1], 0x56920000)
        for op in ops_up:
            if op[0] == FEXEC_OP_WR32:
                state[op[1]] = op[2]
        state["cur_khz"] = 902045
        # Step 2: 900 -> 324 (the transition that preceded the wedge).
        ops_dn, _ = simulate_ddr3_step(0xc3, info["plls"], c324, 324000, state, cfg_lo=c324,
                                       cfg_hi=c900, cfg_boot=c135)
        w_dn = ops_wr_map(ops_dn)
        self.assertNotIn(0x10f668, w_dn)
        for op in ops_dn:
            if op[0] == FEXEC_OP_WR32:
                state[op[1]] = op[2]
        self.assertEqual(state[0x10f668], 0x80000003, "numeric DQS delay must survive the round trip")
        self.assertEqual(state[0x100c00], 0x0c000124)
        self.assertEqual(state[0x10f808], 0x08020004, "same 324 MHz value NVIDIA 390.157 reads")

    def test_gf119_vpceh18fa_two_step_and_forbidden_regs(self):
        """GF119 cold-bypass two-step (405 bypass -> 405 MPLL -> 800 MPLL) + no 0x100b0c."""
        info = self._load_rom("vbios_database/Sony_410M_10de_1055_104d_908b_vpceh18fa.rom")
        self.assertIn(0x04, info["plls"])
        self.assertIn(0x0c, info["plls"])
        self.assertEqual(info["plls"][0x0c]["reg"], 0x00132020)

        cfg_lo = parse_ramcfg_and_timing(info["data"], info["rammap_ptr"], info["timing_ptr"], 405, 2)
        cfg_hi = parse_ramcfg_and_timing(info["data"], info["rammap_ptr"], info["timing_ptr"], 800, 2)
        self.assertIsNotNone(cfg_lo)
        self.assertIsNotNone(cfg_hi)

        # Exact live boot regs & Sony 410M VBIOS devinit state (VPCEH18FA, 390.157 mmiotrace):
        # 0x10f60c=0x20000040, 0x10f808=0x08020024, 0x10f830=0x00000011, 0x100c00=0x0c000124,
        # 0x10f668=0x80700002, 0x10f440=0x22f84f10
        cold_regs = {
            "cur_khz": 405000, "fbpa_mask": 0x1, "boot_f444": 0x04cc001f,
            0x10f440: 0x22f84f10, 0x110620: 0x33333333, 0x110630: 0x22222222,
            0x10f60c: 0x20000040, 0x10f668: 0x80700002, 0x10f808: 0x08020024,
            0x100c00: 0x0c000124, 0x62c000: 0x00333333,
            0x132000: 0x18010002, 0x132020: 0x20010000,
        }
        ops1, act1 = simulate_ddr3_step(0xd9, info["plls"], cfg_lo, 405000, cold_regs, from_cold_bypass=True, cfg_lo=cfg_lo, cfg_hi=cfg_hi)
        self.assertAlmostEqual(act1, 405000, delta=10000)
        self.assertLess(script_word_count(ops1), 512)
        w1 = ops_wr_map(ops1)
        # Step 1 locks REFPLL (0x132020) + MPLL (0x132000), uses 0x62c000 NVD0 pause, 0x10f830 0x17->0x11
        self.assertIn(0x18010000, w1[0x132000])
        self.assertIn(0x0001150f, w1[0x132024])
        self.assertEqual(w1[0x132020][-1], 0x20010005)
        self.assertEqual(w1[0x137360][-1], 0x00000000)
        self.assertEqual(w1[0x62c000], [0x03030000, 0x03030300])
        self.assertNotIn(0x001548, w1)
        self.assertNotIn(0x10f050, w1)
        self.assertNotIn(0x10f444, w1)
        self.assertNotIn((FEXEC_OP_NSEC, 13520), ops1)
        self.assertEqual(w1[0x10f830], [0x00000017, 0x00000011, 0x01000011, 0x00000011])
        self.assertNotIn(0x10f440, w1)
        self.assertTrue(set(w1.keys()).isdisjoint(FORBIDDEN_REGS[0xd9]))

        warm_regs = dict(cold_regs)
        warm_regs.update({0x132000: 0x18010001, 0x132020: 0x20010005})
        ops2, act2 = simulate_ddr3_step(0xd9, info["plls"], cfg_hi, 800000, warm_regs, from_cold_bypass=False, cfg_lo=cfg_lo, cfg_hi=cfg_hi)
        self.assertAlmostEqual(act2, 800000, delta=15000)
        self.assertLess(script_word_count(ops2), 512)
        w2 = ops_wr_map(ops2)
        self.assertIn(0x00021f0b, w2[0x132004])
        self.assertIn(0x0001150f, w2[0x132024])
        self.assertNotIn(0x100750, w2)
        self.assertNotIn(0x100710, w2)
        self.assertNotIn(0x61c140, w2)
        self.assertNotIn(0x10f668, w2)
        self.assertEqual(w2[0x137360], [0x00000001, 0x00000000])
        self.assertEqual(w2[0x62c000], [0x03030000, 0x03030300])
        self.assertNotIn((FEXEC_OP_NSEC, 13520), ops2)
        # Matches VAIO 410M 390.157 & nouveau-fix: 0x10f60c=0x30000040, 0x100c00=0x04000124,
        # 0x10f200[12]=1 (0x02029800), 0x10f808=0x56820000, 0x10f830 0x17->0x11->strobe;
        # 0x10f4xx & guarded 0x10f050 are host-written (no in-Falcon 0x001548 or 0x10f050).
        self.assertEqual(w2[0x10f60c][-1], 0x30000040)
        self.assertEqual(w2[0x1373f8][-1] & 0x5, 0x4)
        self.assertEqual(w2[0x100c00][-1], 0x04000124)
        self.assertNotIn(0x10f440, w2)
        self.assertNotIn(0x10f444, w2)
        self.assertNotIn(0x001548, w2)
        self.assertEqual(w2[0x10f200][-1] & 0x1800, 0x1800)
        self.assertEqual(w2[0x10f808][-1], 0x56820000)
        self.assertEqual(w2[0x10f830], [0x00000017, 0x00000011, 0x01000011, 0x00000011])
        self.assertNotIn(0x10f050, w2)
        # Per-partition 0x110620/0x110630 bit-1 mask cleared above 750 MHz
        self.assertEqual(w2[0x110620][-1], 0x11111111)
        self.assertEqual(w2[0x110630][-1], 0x00000000)
        # Distinct timing_10_18 (5) -> 0x10f224[20:16] and timing_10_RRD (6) -> 0x10f2a0[20:15]
        self.assertEqual((w2[0x10f224][-1] >> 16) & 0x1f, 5)
        self.assertEqual((w2[0x10f2a0][-1] >> 15) & 0x3f, 6)
        self.assertTrue(set(w2.keys()).isdisjoint(FORBIDDEN_REGS[0xd9]))

        # Step 3: 800 -> 405 downclock on GF119 clears 0x10f60c[28], restores 0x100c00=0x0c000124,
        # sets 0x10f808=0x08020024, switches 0x10f830 0x17->0x11->strobe, preserves 0x10f668[31]
        hi_regs = dict(warm_regs)
        hi_regs.update({
            "cur_khz": 800000, 0x132000: 0x18030001, 0x10f60c: 0x30000040,
            0x10f808: 0x56820000, 0x100c00: 0x04000124,
        })
        ops3, act3 = simulate_ddr3_step(0xd9, info["plls"], cfg_lo, 405000, hi_regs, from_cold_bypass=False, cfg_lo=cfg_lo, cfg_hi=cfg_hi)
        self.assertAlmostEqual(act3, 405000, delta=10000)
        w3 = ops_wr_map(ops3)
        self.assertEqual(w3[0x10f60c][-1], 0x20000040)
        self.assertEqual(w3[0x100c00][-1], 0x0c000124)
        self.assertEqual(w3[0x10f808][-1], 0x08020024)
        self.assertEqual(w3[0x10f830], [0x00000017, 0x00000011, 0x01000011, 0x00000011])
        self.assertNotIn(0x10f668, w3)
        self.assertNotIn(0x10f050, w3)
        self.assertNotIn(0x001548, w3)
        self.assertEqual(w3[0x62c000], [0x03030000, 0x03030300])
        self.assertNotIn((FEXEC_OP_NSEC, 13520), ops3)
        self.assertTrue(set(w3.keys()).isdisjoint(FORBIDDEN_REGS[0xd9]))

        # Step 4: GF119 mid-band 451..750 MHz (synthetic 650 MHz) & 0x132018[14] clear on 800->650
        cfg_boot = parse_ramcfg_and_timing(info["data"], info["rammap_ptr"], info["timing_ptr"], 135, 2)
        self.assertIsNotNone(cfg_boot)
        cold_no668 = dict(cold_regs)
        cold_no668[0x10f668] = 0
        ops_b, _ = simulate_ddr3_step(0xd9, info["plls"], cfg_lo, 405000, cold_no668, from_cold_bypass=True, cfg_lo=cfg_lo, cfg_hi=cfg_hi, cfg_boot=cfg_boot)
        wb = ops_wr_map(ops_b)
        self.assertEqual(wb[0x10f668][-1], 0x80700002)
        mid_regs = dict(hi_regs)
        mid_regs.update({0x10f668: 0x80700002, 0x110620: 0x11111111, 0x110628: 0x00000000, 0x110630: 0x00000000})
        ops_mid, act_mid = simulate_ddr3_step(0xd9, info["plls"], cfg_hi, 650000, mid_regs, from_cold_bypass=False, cfg_lo=cfg_lo, cfg_hi=cfg_hi, cfg_boot=cfg_boot)
        self.assertAlmostEqual(act_mid, 650000, delta=15000)
        wmid = ops_wr_map(ops_mid)
        self.assertEqual(wmid[0x10f874][-1], 0x04000000)
        self.assertEqual(wmid[0x132018], [0x00001000, 0x10005000])
        self.assertEqual(wmid[0x110620][-1], 0x33333333)
        self.assertEqual(wmid[0x110628][-1], 0x22222222)
        self.assertEqual(wmid[0x110630][-1], 0x22222222)
        self.assertNotIn(0x10f668, wmid)

    def test_midband_451_750_real_gt610_and_500mhz_threshold(self):
        """Real 451..750 MHz DDR3 VBIOS (GF119 GT 610) & GF108 <=500 MHz 0x10f830 threshold."""
        gt610 = self._load_rom("vbios_database/Zotac_GT_610_10de_104a_19da_5215_135817.rom")
        c_lo = parse_ramcfg_and_timing(gt610["data"], gt610["rammap_ptr"], gt610["timing_ptr"], 405, 2)
        c_mid = parse_ramcfg_and_timing(gt610["data"], gt610["rammap_ptr"], gt610["timing_ptr"], 600, 2)
        self.assertIsNotNone(c_lo)
        self.assertIsNotNone(c_mid)
        ops_600, _ = simulate_ddr3_step(
            0xd9, gt610["plls"], c_mid, 600000,
            {"cur_khz": 405000, "fbpa_mask": 0x1, 0x132000: 0x18010001, 0x132020: 0x20010005, 0x110620: 0x11111111},
            cfg_lo=c_lo, cfg_hi=c_mid,
        )
        w600 = ops_wr_map(ops_600)
        self.assertEqual(w600[0x10f874][-1], 0x04000000)
        self.assertEqual(w600[0x132018][-1], 0x10005000)
        self.assertEqual(w600[0x110620][-1], 0x33333333)
        self.assertEqual(w600[0x137360], [0x00000001, 0x00000000])

        q600 = self._load_rom("vbios_database/NVIDIA_Quadro_600_10de_0df8_10de_0835_94453.rom")
        q_lo = parse_ramcfg_and_timing(q600["data"], q600["rammap_ptr"], q600["timing_ptr"], 324, 3)
        q_hi = parse_ramcfg_and_timing(q600["data"], q600["rammap_ptr"], q600["timing_ptr"], 800, 3)
        ops_490, _ = simulate_ddr3_step(
            0xc1, q600["plls"], q_hi, 490000,
            {"cur_khz": 324000, "fbpa_mask": 0x3, 0x132000: 0x18010001},
            cfg_lo=q_lo, cfg_hi=q_hi,
        )
        w490 = ops_wr_map(ops_490)
        self.assertEqual(w490[0x10f830][-1], 0x00000017)
        self.assertEqual(w490[0x10f874][-1], 0x04000000)
        self.assertEqual(w490[0x132018][-1], 0x10005000)

    def test_gf108m_sony_gt540m_vbios_ground_truth(self):
        """GF108M Sony GT 540M (70.08.44.00.29): 0x11x620/630 clear, 0x10f870=0xaaaaaaaa, b2=0x28, CL=12, strap 7 DLLoff."""
        info = self._load_rom("vbios_database/Sony_GT_540M_10de_0df4_104d_9089_vpcf22l1e.rom")
        for strap in (2, 3, 6, 7):
            c_lo = parse_ramcfg_and_timing(info["data"], info["rammap_ptr"], info["timing_ptr"], 324, strap)
            c_hi = parse_ramcfg_and_timing(info["data"], info["rammap_ptr"], info["timing_ptr"], 900, strap)
            self.assertIsNotNone(c_lo)
            self.assertIsNotNone(c_hi)
            live = {
                "cur_khz": 324000, "fbpa_mask": 0x3, "boot_f444": 0x04cc881f,
                0x132000: 0x18010001, 0x137310: 0x81200808,
                0x110620: 0x33333333, 0x110630: 0x22222222,
                0x111620: 0x33333333, 0x111630: 0x22222222,
                0x10f304: 0x00000001 if c_lo["ramcfg_DLLoff"] else 0x00000000,
            }
            ops, act = simulate_ddr3_step(0xc1, info["plls"], c_hi, 900000, live, from_cold_bypass=False, cfg_lo=c_lo, cfg_hi=c_hi)
            self.assertAlmostEqual(act, 900000, delta=5000)
            self.assertLess(script_word_count(ops), 512)
            w = ops_wr_map(ops)
            # 1. Per-partition 0x11x620/630 & ~0x22222222 cleared on both FBPAs above 750 MHz
            self.assertEqual(w[0x110620][-1], 0x11111111)
            self.assertEqual(w[0x111620][-1], 0x11111111)
            self.assertEqual(w[0x110630][-1], 0x00000000)
            self.assertEqual(w[0x111630][-1], 0x00000000)
            # 2. ramcfg[+0x0d]=0x0a MUST emit 0x10f870 = 0xaaaaaaaa on GF108M
            self.assertEqual(w[0x10f870][-1], 0xaaaaaaaa)
            # 3. ramcfg[+0x02]=0x28 MUST keep 0x10f200[12]=0 & 0x10f808=0x56820000
            self.assertEqual(w[0x10f200][-1] & 0x1000, 0)
            self.assertEqual(w[0x10f808][-1], 0x56820000)
            # 4. CL=12, WR=14 -> MR0 = 0x1e04; strap 7 clears MR1 DLLoff bit 0
            self.assertEqual(w[0x10f300][-1], 0x00001e04)
            if strap == 7:
                self.assertIn(0x10f304, w)
                self.assertEqual(w[0x10f304][-1] & 1, 0)
                # Downclock back to strap 7 (DLLoff=1) uses CL-1=5 in 0x10f294[6:0]
                ops_dn, _ = simulate_ddr3_step(0xc1, info["plls"], c_lo, 324000, {"cur_khz": 900000, 0x132000: 0x18030001, 0x10f808: 0x56820000}, cfg_lo=c_lo, cfg_hi=c_hi)
                wdn = ops_wr_map(ops_dn)
                self.assertEqual(wdn[0x10f294][-1] & 0x7f, 5)
                self.assertEqual(wdn[0x10f870][-1], 0x00000000)
            self.assertTrue(set(w.keys()).isdisjoint(FORBIDDEN_REGS[0xc1]))

    def test_mr1_odt_and_dlloff_emission_on_real_vbioses(self):
        """Boards whose ODT or DLLoff changes between lo and hi must emit 0x10f304 (MR1)."""
        # 1. ODT change on GF108 GT 440 (324 -> 900 MHz)
        info_odt = self._load_rom("vbios_database/Asus_GT_440_10de_0de0_1043_83b0_112146.rom")
        found_odt = False
        for s in range(info_odt["scnt"]):
            c_lo = parse_ramcfg_and_timing(info_odt["data"], info_odt["rammap_ptr"], info_odt["timing_ptr"], 324, s)
            c_hi = parse_ramcfg_and_timing(info_odt["data"], info_odt["rammap_ptr"], info_odt["timing_ptr"], 900, s)
            if not c_lo or not c_hi or c_lo["ramcfg_timing"] == 0xff or c_hi["ramcfg_timing"] == 0xff:
                continue
            if c_lo["timing_10_ODT"] != c_hi["timing_10_ODT"]:
                mr0_lo, mr1_lo, mr2_lo = sddr3_calc_mrs(c_lo, 0x1420, 0, 0x200080)
                ops, _ = simulate_ddr3_step(
                    0xc1, info_odt["plls"], c_hi, 900000,
                    {"cur_khz": 324000, 0x10f300: mr0_lo, 0x10f304: mr1_lo, 0x10f320: mr2_lo, 0x132000: 0x18010001},
                )
                w = ops_wr_map(ops)
                self.assertIn(0x10f304, w, "0x10f304 (MR1) must be emitted when ODT changes")
                _, mr1_hi, _ = sddr3_calc_mrs(c_hi, mr0_lo, mr1_lo, mr2_lo)
                self.assertEqual(w[0x10f304][-1], mr1_hi)
                found_odt = True
                break
        self.assertTrue(found_odt, "Expected an ODT-changing strap in GT 440 fixture")

        # 2. DLLoff change on GF106M Quadro 2000M (324 -> 900 MHz)
        info_dll = self._load_rom("vbios_database/Dell_Quadro_2000M_10de_0dda_1028_04a3_146056.rom")
        found_dll = False
        for s in range(info_dll["scnt"]):
            c_lo = parse_ramcfg_and_timing(info_dll["data"], info_dll["rammap_ptr"], info_dll["timing_ptr"], 324, s)
            c_hi = parse_ramcfg_and_timing(info_dll["data"], info_dll["rammap_ptr"], info_dll["timing_ptr"], 900, s)
            if not c_lo or not c_hi or c_lo["ramcfg_timing"] == 0xff or c_hi["ramcfg_timing"] == 0xff:
                continue
            if c_lo["ramcfg_DLLoff"] != c_hi["ramcfg_DLLoff"]:
                mr0_lo, mr1_lo, mr2_lo = sddr3_calc_mrs(c_lo, 0x1420, 0, 0x200080)
                ops, _ = simulate_ddr3_step(
                    0xc3, info_dll["plls"], c_hi, 900000,
                    {"cur_khz": 324000, 0x10f300: mr0_lo, 0x10f304: mr1_lo, 0x10f320: mr2_lo, 0x132000: 0x18010001},
                )
                w = ops_wr_map(ops)
                self.assertIn(0x10f304, w, "0x10f304 (MR1) must be emitted when DLLoff changes")
                self.assertEqual(w[0x10f304][0] & 1, 0, "MR1 bit 0 (DLL disable) must be cleared before DLL-ON")
                found_dll = True
                break
        self.assertTrue(found_dll, "Expected a DLLoff-changing strap in Quadro 2000M fixture")

    def test_fermi_gddr5_representatives(self):
        gddr5_roms = [
            ("GF100", 0xc0, "vbios_database/Asus_GTX_480_10de_06c0_1043_8349_153358.rom"),
            ("GF104", 0xc4, "vbios_database/Asus_GTX_460_10de_0e22_1043_835b_79668.rom"),
            ("GF110", 0xc8, "vbios_database/Asus_GTX_580_10de_1080_1043_8379_86132.rom"),
            ("GF114", 0xce, "vbios_database/Asus_GTX_560_Ti_10de_1200_1043_838b_101472.rom"),
            ("GF116", 0xcf, "vbios_database/Asus_GTX_550_Ti_10de_1244_1043_838c_103586.rom"),
        ]
        for chip_name, chipset, rom in gddr5_roms:
            info = self._load_rom(rom)
            self.assertEqual(info["rm_ver"], 0x10, f"{chip_name} GDDR5 rammap must be v0x10")
            self.assertGreaterEqual(len(info["rm_entries"]), 2, f"{chip_name} needs >=2 rammap entries")
            self.assertIn(0x04, info["plls"], f"{chip_name} missing 0x132000 MPLL")
            hi_mhz = max(rmax for _, rmax, _, _ in info["rm_entries"] if rmax < 3000)
            sol = gt215_pll_calc(info["plls"][0x04], hi_mhz * 1000)
            self.assertIsNotNone(sol, f"{chip_name} PLL calc failed for {hi_mhz} MHz")

    @unittest.skipUnless(os.path.isdir(VBIOS_DB), "vbios_database not present")
    def test_sweep_all_fermi_vbios_database(self):
        checked = 0
        ddr3_simulated = 0
        pll_calc_failures = []
        script_failures = []
        mem_types = collections.Counter()

        for jpath in sorted(glob.glob(os.path.join(VBIOS_DB, "*.json"))):
            with open(jpath) as jf:
                meta = json.load(jf)
            dev = meta.get("device_id_normalized", "").lower()
            if not dev.startswith(FERMI_PREFIXES):
                continue
            rom_path = os.path.join(VBIOS_DB, meta["rom_filename"])
            with open(rom_path, "rb") as rf:
                data = rf.read()
            t = parse_bit(data)
            self.assertIsNotNone(t, meta["rom_filename"])
            self.assertIn("P", t, meta["rom_filename"])
            self.assertIn("C", t, meta["rom_filename"])
            _, _, p_off = t["P"]
            _, _, c_off = t["C"]
            perf_ptr, rammap_ptr, timing_ptr = struct.unpack_from("<HxxHxxH", data, p_off)
            pll_ptr = struct.unpack_from("<H", data, c_off + 8)[0]
            rm_ver, _, _, scnt, rm_entries = parse_rammap(data, rammap_ptr)
            chipset = dev_to_chipset(dev)
            expected_rm = (0x11,) if chipset == 0xd7 else (0x10,)
            self.assertIn(rm_ver, expected_rm, f"Unexpected rammap ver in {meta['rom_filename']}")
            self.assertGreater(len(rm_entries), 0, meta["rom_filename"])
            pll_ver, plls = parse_pll_limits(data, pll_ptr)
            if pll_ver == 0x40 and 0x04 in plls:
                if gt215_pll_calc(plls[0x04], 800000) is None:
                    pll_calc_failures.append(meta["rom_filename"])

                # Full end-to-end DDR3 script simulation on every multi-pstate DDR3 ROM
                mtype = meta.get("memory_type", "unknown")
                if "DDR3" in mtype.upper():
                    chipset = dev_to_chipset(dev)
                    mems = parse_perf_v40_mems(data, perf_ptr)
                    if len(mems) >= 2 and chipset != 0xd7:
                        lo, hi = mems[0], mems[-1]
                        for s in range(scnt):
                            c_lo = parse_ramcfg_and_timing(data, rammap_ptr, timing_ptr, lo, s)
                            c_hi = parse_ramcfg_and_timing(data, rammap_ptr, timing_ptr, hi, s)
                            if not c_lo or not c_hi or c_lo["ramcfg_timing"] == 0xff or c_hi["ramcfg_timing"] == 0xff:
                                continue
                            res1 = simulate_ddr3_step(chipset, plls, c_lo, lo * 1000, {"cur_khz": lo * 1000}, from_cold_bypass=True, cfg_lo=c_lo, cfg_hi=c_hi)
                            res2 = simulate_ddr3_step(chipset, plls, c_hi, hi * 1000, {"cur_khz": lo * 1000, 0x132000: 0x18010001, 0x110620: 0x33333333, 0x110630: 0x22222222}, from_cold_bypass=False, cfg_lo=c_lo, cfg_hi=c_hi)
                            res3 = simulate_ddr3_step(chipset, plls, c_lo, lo * 1000, {"cur_khz": hi * 1000, 0x132000: 0x18030001, 0x10f808: 0x56920000}, from_cold_bypass=False, cfg_lo=c_lo, cfg_hi=c_hi)
                            for label, res in (("block20", res1), ("lo->hi", res2), ("hi->lo", res3)):
                                ops, _ = res
                                if ops is None or script_word_count(ops) >= 512:
                                    script_failures.append(f"{meta['rom_filename']} s{s} {label}: fail/overflow")
                                else:
                                    bad = set(ops_wr_map(ops).keys()) & FORBIDDEN_REGS.get(chipset, set())
                                    if bad:
                                        script_failures.append(f"{meta['rom_filename']} s{s} {label}: forbidden {bad}")
                            ddr3_simulated += 1
                            break

            mem_types[meta.get("memory_type", "unknown")] += 1
            checked += 1

        self.assertGreaterEqual(checked, 1000, f"Expected >=1000 Fermi ROMs, got {checked}")
        self.assertGreaterEqual(ddr3_simulated, 120, f"Expected >=120 DDR3 ROMs simulated, got {ddr3_simulated}")
        self.assertEqual(pll_calc_failures, [], f"PLL calc failures: {pll_calc_failures[:5]}")
        self.assertEqual(script_failures, [], f"DDR3 script failures: {script_failures[:5]}")
        print(f"\n[VBIOS sweep] verified {checked} Fermi ROMs ({dict(mem_types)}), full 3-way DDR3 script sim on {ddr3_simulated} ROMs")

    def test_compiled_real_c_emitter_parity(self):
        """Extract FEXEC_CORE_BEGIN..END from patches/0018, compile with gcc -Werror, and verify 1:1 parity."""
        import shutil
        import subprocess
        import tempfile

        gcc = shutil.which("gcc")
        if not gcc:
            self.skipTest("gcc not installed")
        harness = os.path.join(REPO_ROOT, "testing", "test_fermi_fexec_c.c")
        self.assertTrue(os.path.exists(harness))

        core_lines = []
        in_core = False
        with open(PATCH_0018) as f:
            for line in f:
                if line.startswith("+") and not line.startswith("+++"):
                    sline = line[1:]
                elif line.startswith(" "):
                    sline = line[1:]
                else:
                    continue
                if "FEXEC_CORE_BEGIN" in sline:
                    in_core = True
                if in_core:
                    core_lines.append(sline)
                if in_core and "FEXEC_CORE_END" in sline:
                    break
        self.assertTrue(core_lines and "FEXEC_CORE_END" in core_lines[-1],
                        "Missing FEXEC_CORE_BEGIN..END markers in patches/0018")

        def format_case(chipset, plls, cfg, freq_khz, live_regs,
                        from_cold_bypass=False, cfg_lo=None, cfg_hi=None,
                        has_disp=True, is_muxless=False, cfg_boot=None):
            cfg_lo = cfg_lo or cfg
            cfg_hi = cfg_hi or cfg
            cur_khz = live_regs.get("cur_khz", 324000)
            has_refpll = (chipset != 0xc1 and chipset < 0xd0)
            sol = gt215_pll_calc(plls[0x04], freq_khz)
            self.assertIsNotNone(sol)
            N1, M1, P = sol[1], sol[2], sol[3]
            rN, rM, rP = 21, 15, 1
            if not has_refpll and chipset >= 0xd0 and 0x0c in plls:
                rsol = gt215_pll_calc(plls[0x0c], plls[0x04]["ref_clk"])
                if rsol:
                    rN, rM, rP = rsol[1], rsol[2], rsol[3]
            cur_668 = live_regs.get(0x10f668, 0)
            lo_09 = (cfg_lo.get("ramcfg_10_09_f0", 0) << 4) | cfg_lo.get("ramcfg_10_09_0f", 0)
            if cfg_boot is not None:
                lo135_09 = (cfg_boot.get("ramcfg_10_09_f0", 0) << 4) | cfg_boot.get("ramcfg_10_09_0f", 0)
                lo135_b3 = cfg_boot["ramcfg_10_03_0f"]
            else:
                lo135_09 = lo_09
                lo135_b3 = cfg_lo["ramcfg_10_03_0f"]
            boot_668 = live_regs.get("boot_668", cur_668)
            en_668 = live_regs.get("en_668", ((boot_668 & 0x80000000) != 0) or (lo135_09 != lo_09) or (lo135_b3 != cfg_lo["ramcfg_10_03_0f"]))
            mr0 = live_regs.get(0x10f300, 0x00001420)
            mr1 = live_regs.get(0x10f304, 0x00000000)
            mr2 = live_regs.get(0x10f320, 0x00200080)
            if cfg["ramcfg_timing"] != 0xff:
                mrs = sddr3_calc_mrs(cfg, mr0, mr1, mr2)
                self.assertIsNotNone(mrs)
                mr0_new, mr1_new, mr2_new = mrs
            else:
                mr0_new, mr1_new, mr2_new = mr0, mr1, mr2
            fbpa_mask = live_regs.get("fbpa_mask", 0x3)
            f3f8_bits = sum(1 << (2 * i) for i in range(16) if fbpa_mask & (1 << i))
            fields = [
                f"chipset {chipset:x}", f"freq {freq_khz:x}", f"cur {cur_khz:x}",
                f"from_cold_bypass {int(from_cold_bypass):x}",
                f"has_disp {int(has_disp):x}", f"is_muxless {int(is_muxless):x}",
                f"has_refpll {int(has_refpll):x}",
                f"en_668 {int(en_668):x}",
                f"fbpa_mask {fbpa_mask:x}", f"f3f8_bits {f3f8_bits:x}",
                f"boot_phy {live_regs.get(0x10f468, 0x00001005):x} {live_regs.get(0x10f420, 0x00000042):x} "
                f"{live_regs.get(0x10f430, 0x00000040):x} {live_regs.get(0x10f400, 0x00001707):x} "
                f"{live_regs.get(0x10f410, 0x00000307):x} {live_regs.get(0x10f440, 0x22880010):x} "
                f"{live_regs.get('boot_f444', live_regs.get(0x10f444, 0x04cc881f)):x}",
                f"rm_lo {cfg_lo['rm_05']:x} {cfg_lo['rm_09']:x} {cfg_lo['rm_0a']:x} {cfg_lo['rm_0b']:x}",
                f"rm_hi {cfg_hi['rm_05']:x} {cfg_hi['rm_09']:x} {cfg_hi['rm_0a']:x} {cfg_hi['rm_0b']:x}",
                f"rm_tgt {cfg['rm_05']:x} {cfg['rm_09']:x} {cfg['rm_0a']:x} {cfg['rm_0b']:x}",
                f"boot_f658 {live_regs.get('boot_f658', 0x008c8888):x}",
                f"ramcfg_timing {cfg['ramcfg_timing']:x}",
                f"ramcfg_DLLoff {cfg['ramcfg_DLLoff']:x}",
                f"ramcfg_10_02_01 {cfg['ramcfg_10_02_01']:x}",
                f"ramcfg_10_02_02 {cfg['ramcfg_10_02_02']:x}",
                f"ramcfg_10_02_04 {cfg['ramcfg_10_02_04']:x}",
                f"ramcfg_10_02_08 {cfg['ramcfg_10_02_08']:x}",
                f"ramcfg_10_02_10 {cfg['ramcfg_10_02_10']:x}",
                f"ramcfg_10_02_20 {cfg['ramcfg_10_02_20']:x}",
                f"ramcfg_10_03_0f {cfg['ramcfg_10_03_0f']:x}",
                f"ramcfg_10_05 {cfg['ramcfg_10_05']:x}",
                f"ramcfg_10_06 {cfg['ramcfg_10_06']:x}",
                f"ramcfg_10_07 {cfg['ramcfg_10_07']:x}",
                f"ramcfg_10_08 {cfg['ramcfg_10_08']:x}",
                f"ramcfg_10_09_0f {cfg.get('ramcfg_10_09_0f', 0):x}",
                f"ramcfg_10_09_f0 {cfg.get('ramcfg_10_09_f0', 0):x}",
                f"lo_b3 {cfg_lo['ramcfg_10_03_0f']:x}",
                f"hi_b3 {cfg_hi['ramcfg_10_03_0f']:x}",
                f"lo_r0d {cfg_lo['ramcfg_10_0d']:x}",
                f"hi_r0d {cfg_hi['ramcfg_10_0d']:x}",
                f"tgt_r0d {cfg['ramcfg_10_0d']:x}",
                f"timing_10_CL {cfg.get('timing_10_CL', 0):x}",
                f"timing_10_18 {cfg.get('timing_10_18', 0):x}",
                f"timing_10_RP {cfg.get('timing_10_RP', 0):x}",
                f"timing_10_RAS {cfg.get('timing_10_RAS', 0):x}",
                f"timing_10_RFC {cfg.get('timing_10_RFC', 0):x}",
                f"timing_10_RC {cfg.get('timing_10_RC', 0):x}",
                f"timing_10_RCDWR {cfg.get('timing_10_RCDWR', 0):x}",
                f"timing_10_RCDRD {cfg.get('timing_10_RCDRD', 0):x}",
                f"timing_10_CWL {cfg.get('timing_10_CWL', 0):x}",
                f"timing_10_WR {cfg.get('timing_10_WR', 0):x}",
                f"timing_10_WTR {cfg.get('timing_10_WTR', 0):x}",
                f"timing_10_20 {cfg.get('timing_10_20', 0):x}",
                f"timing_10_21 {cfg.get('timing_10_21', 0):x}",
                f"timing_10_13 {cfg.get('timing_10_13', 0):x}",
                f"timing_10_RRD {cfg.get('timing_10_RRD', 0):x}",
                f"timing_10_24 {cfg.get('timing_10_24', 0xff):x}",
                f"N1 {N1:x}", f"M1 {M1:x}", f"P {P:x}",
                f"rN {rN:x}", f"rM {rM:x}", f"rP {rP:x}",
                f"mr0 {mr0_new:x}", f"mr1 {mr1_new:x}", f"mr2 {mr2_new:x}",
                f"cur_mr0 {mr0:x}", f"cur_mr1 {mr1:x}",
                f"cur_200 {live_regs.get(0x10f200, 0x00028800):x}",
                f"cur_224 {live_regs.get(0x10f224, 0x0c040a07):x}",
                f"cur_290 {live_regs.get(0x10f290, 0x05182411):x}",
                f"cur_294 {live_regs.get(0x10f294, 0x4c514286):x}",
                f"cur_298 {live_regs.get(0x10f298, 0x44060411):x}",
                f"cur_29c {live_regs.get(0x10f29c, 0x00001e6a):x}",
                f"cur_2a0 {live_regs.get(0x10f2a0, 0x42e20035):x}",
                f"cur_604 {live_regs.get(0x10f604, 0xf0000000):x}",
                f"cur_60c {live_regs.get(0x10f60c, 0x10000000):x}",
                f"cur_610 {live_regs.get(0x10f610, 0x40055f77):x}",
                f"cur_614 {live_regs.get(0x10f614, 0x40044f77):x}",
                f"cur_668 {cur_668:x}",
                f"cur_808 {live_regs.get(0x10f808, 0x08020004):x}",
                f"cur_824 {live_regs.get(0x10f824, 0x004079e7):x}",
                f"cur_3ec {live_regs.get(0x1373ec, 0x00000707):x}",
                f"cur_3f8 {live_regs.get(0x1373f8, 0x00002055):x}",
                f"cur_c00 {live_regs.get(0x100c00, 0x0c090124):x}",
                f"cur_2000 {live_regs.get(0x132000, 0x18010002):x}",
                f"cur_310 {live_regs.get(0x137310, 0x81200808):x}",
                f"cur_fe20 {live_regs.get(0x10fe20, 0x20030005):x}",
                f"cur_2020 {live_regs.get(0x132020, 0x20010000):x}",
                f"cur_750 {live_regs.get(0x100750, 0):x}",
                f"cur_62c000 {live_regs.get(0x62c000, 0):x}",
                f"cur_61c140 {live_regs.get(0x61c140, 0):x}",
            ]
            for idx in range(16):
                if fbpa_mask & (1 << idx):
                    pbase = 0x110000 + idx * 0x1000
                    v0 = live_regs.get(pbase + 0x620, 0)
                    v1 = live_regs.get(pbase + 0x628, 0)
                    v2 = live_regs.get(pbase + 0x630, 0)
                    fields.append(f"p620 {idx} {v0:x} {v1:x} {v2:x}")
            fields.append("RUN")
            return "\n".join(fields) + "\n"

        cases = []
        # 1. Quadro 600 vs NVIDIA 390.157
        q600 = self._load_rom("vbios_database/NVIDIA_Quadro_600_10de_0df8_10de_0835_94453.rom")
        c135 = parse_ramcfg_and_timing(q600["data"], q600["rammap_ptr"], q600["timing_ptr"], 135, 3)
        c324 = parse_ramcfg_and_timing(q600["data"], q600["rammap_ptr"], q600["timing_ptr"], 324, 3)
        c800 = parse_ramcfg_and_timing(q600["data"], q600["rammap_ptr"], q600["timing_ptr"], 800, 3)
        q_live20 = {
            "cur_khz": 324000, 0x10f200: 0x0f025812, 0x10f604: 0x01001865,
            0x10f60c: 0x000083c5, 0x10f610: 0x00000105, 0x10f614: 0x00000105,
            0x10f808: 0x45692004, 0x10f824: 0x010179e7, 0x10f468: 0x000c2010,
            0x10f440: 0x00001000, 0x10f444: 0x00008020, 0x10f300: 0x00400831,
            0x10f304: 0x00400001, 0x10f320: 0x00200080, 0x137310: 0x81200808,
            0x132000: 0x18010002, 0x100c00: 0x08090001, 0x10f658: 0x00010101,
        }
        q_live28 = {
            "cur_khz": 324000, 0x10f200: 0x0f025812, 0x10f224: 0x02070e07,
            0x10f290: 0x121e281d, 0x10f294: 0x0a070b06, 0x10f298: 0x060b1b11,
            0x10f29c: 0x0610104c, 0x10f2a0: 0x06030b80, 0x10f604: 0x01001865,
            0x10f60c: 0x000083c5, 0x10f610: 0x00000105, 0x10f614: 0x00000105,
            0x10f808: 0x05692004, 0x10f824: 0x010179e7, 0x10f468: 0x000c2010,
            0x10f440: 0x00001000, 0x10f444: 0x00008020, 0x10f300: 0x00400831,
            0x10f304: 0x00400001, 0x10f320: 0x00200080, 0x137310: 0x81200808,
            0x132000: 0x18010001, 0x100c00: 0x08090001, 0x10f658: 0x00010101,
        }
        q_live54 = dict(q_live28)
        q_live54.update({"cur_khz": 800000, 0x10f200: 0x0f024812, 0x10f808: 0x56920000, 0x10f824: 0x01011e67, 0x137310: 0x81200608, 0x132000: 0x18030001, 0x100c00: 0x00090001})
        cases.append(("Q600 block20", 0xc1, q600["plls"], c324, 324000, q_live20, True, c324, c800, True, False, c135))
        cases.append(("Q600 block28", 0xc1, q600["plls"], c800, 800000, q_live28, False, c324, c800, True, False, c135))
        cases.append(("Q600 block54", 0xc1, q600["plls"], c324, 324000, q_live54, False, c324, c800, True, False, c135))

        # 2. All multi-pstate DDR3 ROMs in vbios_database
        if os.path.isdir(VBIOS_DB):
            for jpath in sorted(glob.glob(os.path.join(VBIOS_DB, "*.json"))):
                with open(jpath) as jf:
                    meta = json.load(jf)
                dev = meta.get("device_id_normalized", "").lower()
                if not dev.startswith(FERMI_PREFIXES) or "DDR3" not in meta.get("memory_type", "").upper():
                    continue
                with open(os.path.join(VBIOS_DB, meta["rom_filename"]), "rb") as rf:
                    data = rf.read()
                t = parse_bit(data)
                _, _, p_off = t["P"]
                _, _, c_off = t["C"]
                perf_ptr, rammap_ptr, timing_ptr = struct.unpack_from("<HxxHxxH", data, p_off)
                pll_ptr = struct.unpack_from("<H", data, c_off + 8)[0]
                _, _, _, scnt, _ = parse_rammap(data, rammap_ptr)
                pll_ver, plls = parse_pll_limits(data, pll_ptr)
                chipset = dev_to_chipset(dev)
                mems = parse_perf_v40_mems(data, perf_ptr)
                if pll_ver != 0x40 or 0x04 not in plls or len(mems) < 2 or chipset == 0xd7:
                    continue
                lo, hi = mems[0], mems[-1]
                for s in range(scnt):
                    c_lo = parse_ramcfg_and_timing(data, rammap_ptr, timing_ptr, lo, s)
                    c_hi = parse_ramcfg_and_timing(data, rammap_ptr, timing_ptr, hi, s)
                    if not c_lo or not c_hi or c_lo["ramcfg_timing"] == 0xff or c_hi["ramcfg_timing"] == 0xff:
                        continue
                    c_boot = parse_ramcfg_and_timing(data, rammap_ptr, timing_ptr, 135, s)
                    cases.append((f"{meta['rom_filename']} block20", chipset, plls, c_lo, lo * 1000, {"cur_khz": lo * 1000}, True, c_lo, c_hi, True, False, c_boot))
                    cases.append((f"{meta['rom_filename']} lo->hi", chipset, plls, c_hi, hi * 1000, {"cur_khz": lo * 1000, 0x132000: 0x18010001, 0x110620: 0x33333333, 0x110630: 0x22222222}, False, c_lo, c_hi, True, False, c_boot))
                    cases.append((f"{meta['rom_filename']} hi->lo", chipset, plls, c_lo, lo * 1000, {"cur_khz": hi * 1000, 0x132000: 0x18030001, 0x10f808: 0x56920000, 0x10f668: 0x80000000}, False, c_lo, c_hi, True, False, c_boot))
                    break

        with tempfile.TemporaryDirectory() as tmpd:
            inc = os.path.join(tmpd, "fexec-core.inc")
            binp = os.path.join(tmpd, "test_fermi_fexec_c")
            with open(inc, "w") as f:
                f.writelines(core_lines)
            subprocess.run(
                [gcc, "-O2", "-Wall", "-Wextra", "-Werror", f"-I{tmpd}", harness, "-o", binp],
                check=True,
            )
            stdin_data = "".join(format_case(*c[1:]) for c in cases)
            proc = subprocess.run([binp], input=stdin_data, text=True, capture_output=True, check=True)
            lines = proc.stdout.splitlines()

        pos = 0
        for idx, (label, chipset, plls, cfg, freq_khz, live_regs, from_cold_bypass, cfg_lo, cfg_hi, has_disp, is_muxless, cfg_boot) in enumerate(cases):
            self.assertLess(pos, len(lines), f"Truncated C harness output at case {idx} ({label})")
            hdr = lines[pos].split()
            self.assertEqual(hdr[0], "OK", f"C emitter failed for {label}: {lines[pos]}")
            c_nwords = int(hdr[1])
            pos += 1
            c_ops = []
            while pos < len(lines):
                parts = lines[pos].split()
                pos += 1
                if parts[0] == "END":
                    c_ops.append((FEXEC_OP_END,))
                    break
                elif parts[0] == "W":
                    c_ops.append((FEXEC_OP_WR32, int(parts[1], 16), int(parts[2], 16)))
                elif parts[0] == "WAIT":
                    c_ops.append((FEXEC_OP_WAIT, int(parts[1], 16), int(parts[2], 16), int(parts[3], 16)))
                elif parts[0] == "NSEC":
                    c_ops.append((FEXEC_OP_NSEC, int(parts[1])))
                elif parts[0] == "BLOCK":
                    c_ops.append((FEXEC_OP_BLOCK,))
                elif parts[0] == "UNBLOCK":
                    c_ops.append((FEXEC_OP_UNBLOCK,))
                else:
                    self.fail(f"Unexpected C output line in {label}: {' '.join(parts)}")

            py_ops, _ = simulate_ddr3_step(chipset, plls, cfg, freq_khz, live_regs,
                                           from_cold_bypass=from_cold_bypass,
                                           cfg_lo=cfg_lo, cfg_hi=cfg_hi, cfg_boot=cfg_boot,
                                           has_disp=has_disp, is_muxless=is_muxless)
            self.assertEqual(c_nwords, script_word_count(py_ops), f"{label}: nwords mismatch")
            self.assertEqual(c_ops, py_ops, f"{label}: real C bytecode differs from golden model")

        print(f"\n[Real C emitter parity] compiled patches/0018 FEXEC_CORE with gcc -Werror and verified exact bytecode parity across {len(cases)} transitions")


if __name__ == "__main__":
    unittest.main()
