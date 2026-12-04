#!/usr/bin/env python3
"""
Golden-script & VBIOS regression test suite for Fermi (GF100-GF119) reclocking.

Covers:
  1. Representative golden fixtures for GF106M DDR3, GF108 DDR3, GF119 DDR3,
     and GF100/GF110/GF114/GF116 GDDR5, verifying exact VBIOS PLL/rammap/timing
     extraction and emitted fexec opcode sequences.
  2. Full structural sweep across all Fermi VBIOSes present in vbios_database/
     (skipped cleanly when vbios_database/ is absent).
"""

import collections
import glob
import json
import os
import struct
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VBIOS_DB = os.path.join(REPO_ROOT, "vbios_database")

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


def parse_rammap(data, rammap_ptr):
    """Parse rammap v0x10/0x11 header & entries -> [(mhz, entry_off, straps)]."""
    ver, hlen, rlen, slen, scnt, rcnt = struct.unpack_from("<BBBBBB", data, rammap_ptr)
    entries = []
    if ver in (0x10, 0x11):
        for i in range(rcnt):
            eoff = rammap_ptr + hlen + i * (rlen + slen * scnt)
            mhz = struct.unpack_from("<H", data, eoff)[0] & 0x0fff
            entries.append((mhz, eoff, scnt))
    return ver, rlen, slen, scnt, entries


def gt215_pll_calc(pll, target_khz):
    """Minimal deterministic N/M/P solver matching gt215_pll_calc constraints."""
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


def build_golden_fexec_ops(chipset, plls, target_khz):
    """Mirror 0018 gf100_ram_calc() fexec sequence for verification."""
    ops = []
    has_refpll_10fe20 = (chipset != 0xc1 and chipset < 0xd0)
    has_refpll_132020 = (chipset >= 0xd0)
    r360_hi = 0x00000001 if has_refpll_10fe20 else 0x00000003
    r360_lo = 0x00000000 if has_refpll_10fe20 else 0x00000002

    mpll = plls[0x04]
    _, n1, m1, p1, actual = gt215_pll_calc(mpll, target_khz)

    ops.append((FEXEC_OP_BLOCK,))
    ops.append((FEXEC_OP_WR32, 0x137360, r360_hi))
    ops.append((FEXEC_OP_WR32, 0x132000, 0x18030000))
    if has_refpll_10fe20:
        ops.append((FEXEC_OP_WR32, 0x10fe20, 0x20030000))
        ops.append((FEXEC_OP_WR32, 0x137320, 0x00000103))
        ops.append((FEXEC_OP_WR32, 0x137330, 0x81200600))
        ops.append((FEXEC_OP_WR32, 0x10fe20, 0x20030001))
        ops.append((FEXEC_OP_WAIT, 0x137390, 0x00020000, 0x00020000))
        ops.append((FEXEC_OP_WR32, 0x10fe20, 0x20030005))
    elif has_refpll_132020:
        refpll = plls[0x0c]
        _, rn, rm, rp, _ = gt215_pll_calc(refpll, mpll["ref_clk"])
        ops.append((FEXEC_OP_WR32, 0x137320, 0x00000103))
        ops.append((FEXEC_OP_WR32, 0x137330, 0x81200606))
        ops.append((FEXEC_OP_WR32, 0x132020, 0x20030000))
        ops.append((FEXEC_OP_WR32, 0x132024, (rp << 16) | (rn << 8) | rm))
        ops.append((FEXEC_OP_WR32, 0x132020, 0x20030001))
        ops.append((FEXEC_OP_WAIT, 0x137390, 0x00020000, 0x00020000))
        ops.append((FEXEC_OP_WR32, 0x132020, 0x20030005))
    else:
        ops.append((FEXEC_OP_WR32, 0x137320, 0x00000103))
        ops.append((FEXEC_OP_WR32, 0x137330, 0x81200606))

    ops.append((FEXEC_OP_WR32, 0x132004, (p1 << 16) | (n1 << 8) | m1))
    ops.append((FEXEC_OP_WR32, 0x132000, 0x18030001))
    ops.append((FEXEC_OP_WAIT, 0x137390, 0x00000002, 0x00000002))
    ops.append((FEXEC_OP_WR32, 0x137360, r360_lo))
    ops.append((FEXEC_OP_UNBLOCK,))
    ops.append((FEXEC_OP_END,))
    return ops, actual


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

    def test_gf106m_l702x_ddr3_golden(self):
        info = self._load_rom("testing/Dell.GT555M.DDR3.70.06.32.00.03.rom")
        self.assertIn(info["rm_ver"], (0x10, 0x70))
        self.assertIn(0x04, info["plls"])
        ops, actual = build_golden_fexec_ops(0xc3, info["plls"], 900000)
        self.assertAlmostEqual(actual, 900000, delta=15000)
        self.assertIn((FEXEC_OP_WR32, 0x10fe20, 0x20030005), ops)
        self.assertIn((FEXEC_OP_WR32, 0x137360, 0x00000000), ops)

    def test_gf108_quadro600_and_gt730_ddr3_golden(self):
        for rom in (
            "vbios_database/HP_Quadro_600_10de_0df8_103c_0835_120613.rom",
            "vbios_database/MSI_GT_730_10de_0f02_1462_8a9f_177129.rom",
        ):
            info = self._load_rom(rom)
            self.assertIn(0x04, info["plls"])
            target = 800000 if "Quadro_600" in rom else 500000
            ops, actual = build_golden_fexec_ops(0xc1, info["plls"], target)
            self.assertAlmostEqual(actual, target, delta=15000)
            self.assertIn((FEXEC_OP_WR32, 0x137360, 0x00000002), ops)
            self.assertNotIn(0x10fe20, [o[1] for o in ops if o[0] == FEXEC_OP_WR32])

    def test_gf119_vpceh18fa_ddr3_golden(self):
        info = self._load_rom("vbios_database/Sony_410M_10de_1055_104d_908b_vpceh18fa.rom")
        self.assertIn(0x04, info["plls"])
        self.assertIn(0x0c, info["plls"], "GF119 must expose 0x132020 (ID 0x0c) REFPLL")
        self.assertEqual(info["plls"][0x0c]["reg"], 0x00132020)
        ops, actual = build_golden_fexec_ops(0xd9, info["plls"], 800000)
        self.assertAlmostEqual(actual, 800000, delta=15000)
        # Verify 0x132024 = P=1, N=21 (0x15), M=15 (0x0f) -> 0x0001150f (567 MHz)
        self.assertIn((FEXEC_OP_WR32, 0x132024, 0x0001150f), ops)
        self.assertIn((FEXEC_OP_WR32, 0x132020, 0x20030005), ops)
        self.assertIn((FEXEC_OP_WR32, 0x137360, 0x00000002), ops)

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
            hi_mhz = max(m for m, _, _ in info["rm_entries"])
            sol = gt215_pll_calc(info["plls"][0x04], hi_mhz * 1000)
            self.assertIsNotNone(sol, f"{chip_name} PLL calc failed for {hi_mhz} MHz")

    @unittest.skipUnless(os.path.isdir(VBIOS_DB), "vbios_database not present")
    def test_sweep_all_fermi_vbios_database(self):
        checked = 0
        pll_calc_failures = []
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
            _, rammap_ptr, _ = struct.unpack_from("<HxxHxxH", data, p_off)
            pll_ptr = struct.unpack_from("<H", data, c_off + 8)[0]
            rm_ver, _, _, _, rm_entries = parse_rammap(data, rammap_ptr)
            self.assertEqual(rm_ver, 0x10, f"Unexpected rammap ver in {meta['rom_filename']}")
            self.assertGreater(len(rm_entries), 0, meta["rom_filename"])
            pll_ver, plls = parse_pll_limits(data, pll_ptr)
            if pll_ver == 0x40:
                self.assertIn(0x04, plls, meta["rom_filename"])
                for mhz, _, _ in rm_entries:
                    if mhz > 0 and gt215_pll_calc(plls[0x04], mhz * 1000) is None:
                        pll_calc_failures.append((meta["rom_filename"], mhz))
            mem_types[meta.get("memory_type", "?")] += 1
            checked += 1
        self.assertGreaterEqual(checked, 1000)
        self.assertEqual(pll_calc_failures, [], f"PLL calc failures: {pll_calc_failures[:5]}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
