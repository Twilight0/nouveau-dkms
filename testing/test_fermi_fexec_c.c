/*
 * Userspace test harness that compiles and runs the real C DDR3 script
 * generator extracted verbatim from patches/0018 (FEXEC_CORE_BEGIN..END)
 * against real Fermi VBIOS ROMs and captured NVIDIA 390.157 traces.
 */
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;

#include "fexec-core.inc"

struct harness_case {
	struct fexec_ddr3_input in;
	struct gf100_ddr3_phy boot_phy;
	u32 rm_lo_05, rm_lo_09, rm_lo_0a, rm_lo_0b;
	u32 rm_hi_05, rm_hi_09, rm_hi_0a, rm_hi_0b;
	u32 rm_tgt_05, rm_tgt_09, rm_tgt_0a, rm_tgt_0b;
};

static void reset_case(struct harness_case *c)
{
	memset(c, 0, sizeof(*c));
	c->in.rN = 21;
	c->in.rM = 15;
	c->in.rP = 1;
	c->in.timing_10_24 = 0xff;
}

static void dump_script(const struct fexec_script *s)
{
	int pc = 0;

	if (s->nwords <= 0 || s->nwords >= (int)(sizeof(s->buf) / sizeof(s->buf[0]))) {
		printf("ERR overflow %d\n", s->nwords);
		return;
	}
	printf("OK %d\n", s->nwords);
	while (pc < s->nwords) {
		u32 op = s->buf[pc++];

		switch (op) {
		case FEXEC_OP_END:
			printf("END\n");
			return;
		case FEXEC_OP_WR32:
			printf("W %08x %08x\n", s->buf[pc], s->buf[pc + 1]);
			pc += 2;
			break;
		case FEXEC_OP_WAIT:
			printf("WAIT %08x %08x %08x\n", s->buf[pc], s->buf[pc + 1], s->buf[pc + 2]);
			pc += 3;
			break;
		case FEXEC_OP_NSEC:
			printf("NSEC %u\n", s->buf[pc]);
			pc += 1;
			break;
		case FEXEC_OP_BLOCK:
			printf("BLOCK\n");
			break;
		case FEXEC_OP_UNBLOCK:
			printf("UNBLOCK\n");
			break;
		case FEXEC_OP_WAIT_VBLANK:
			printf("VBL %08x %u %u\n", s->buf[pc], s->buf[pc + 1], s->buf[pc + 2]);
			pc += 3;
			break;
		default:
			printf("ERR badop %u\n", op);
			return;
		}
	}
	printf("ERR missing_end\n");
}

static void run_case(struct harness_case *c)
{
	struct gf100_ddr3_phy phy_hi;
	struct fexec_script s;

	gf100_ddr3_phy_unpack_raw(c->rm_tgt_05, (u8)c->rm_tgt_09, (u8)c->rm_tgt_0a,
				  (u8)c->rm_tgt_0b, &c->boot_phy, &c->in.phy_tgt);
	gf100_ddr3_phy_unpack_raw(c->rm_lo_05, (u8)c->rm_lo_09, (u8)c->rm_lo_0a,
				  (u8)c->rm_lo_0b, &c->boot_phy, &c->in.phy_lo);
	gf100_ddr3_phy_unpack_raw(c->rm_hi_05, (u8)c->rm_hi_09, (u8)c->rm_hi_0a,
				  (u8)c->rm_hi_0b, &c->boot_phy, &phy_hi);
	c->in.emit_f440 = (c->in.phy_lo.r440 != phy_hi.r440) ||
			  (c->in.phy_tgt.r440 != c->boot_phy.r440);

	memset(&s, 0, sizeof(s));
	gf100_ddr3_build_script(&c->in, &s, NULL, NULL);
	dump_script(&s);
}

int main(void)
{
	struct harness_case c;
	char key[64];

	reset_case(&c);
	while (scanf("%63s", key) == 1) {
		if (!strcmp(key, "RUN")) {
			run_case(&c);
			reset_case(&c);
		} else if (!strcmp(key, "rm_lo")) {
			if (scanf("%x %x %x %x", &c.rm_lo_05, &c.rm_lo_09,
				  &c.rm_lo_0a, &c.rm_lo_0b) != 4)
				return 2;
		} else if (!strcmp(key, "rm_hi")) {
			if (scanf("%x %x %x %x", &c.rm_hi_05, &c.rm_hi_09,
				  &c.rm_hi_0a, &c.rm_hi_0b) != 4)
				return 2;
		} else if (!strcmp(key, "rm_tgt")) {
			if (scanf("%x %x %x %x", &c.rm_tgt_05, &c.rm_tgt_09,
				  &c.rm_tgt_0a, &c.rm_tgt_0b) != 4)
				return 2;
		} else if (!strcmp(key, "boot_phy")) {
			if (scanf("%x %x %x %x %x %x %x",
				  &c.boot_phy.r468, &c.boot_phy.r420,
				  &c.boot_phy.r430, &c.boot_phy.r400,
				  &c.boot_phy.r410, &c.boot_phy.r440,
				  &c.boot_phy.r444) != 7)
				return 2;
		} else if (!strcmp(key, "p620")) {
			u32 idx, v0, v1, v2;
			if (scanf("%u %x %x %x", &idx, &v0, &v1, &v2) != 4 || idx >= 16)
				return 2;
			c.in.p620[idx] = v0;
			c.in.p628[idx] = v1;
			c.in.p630[idx] = v2;
		} else {
			u32 v;
			if (scanf("%x", &v) != 1)
				return 2;
			if (!strcmp(key, "chipset")) c.in.chipset = (u8)v;
			else if (!strcmp(key, "freq")) c.in.freq = v;
			else if (!strcmp(key, "cur")) c.in.cur = v;
			else if (!strcmp(key, "from_cold_bypass")) c.in.from_cold_bypass = v != 0;
			else if (!strcmp(key, "has_disp")) c.in.has_disp = v != 0;
			else if (!strcmp(key, "is_muxless")) c.in.is_muxless = v != 0;
			else if (!strcmp(key, "has_refpll")) c.in.has_refpll = v != 0;
			else if (!strcmp(key, "en_668")) c.in.en_668 = v != 0;
			else if (!strcmp(key, "fbpa_mask")) c.in.fbpa_mask = v;
			else if (!strcmp(key, "f3f8_bits")) c.in.f3f8_bits = v;
			else if (!strcmp(key, "boot_f658")) c.in.boot_f658 = v;
			else if (!strcmp(key, "ramcfg_timing")) c.in.ramcfg_timing = (u8)v;
			else if (!strcmp(key, "ramcfg_DLLoff")) c.in.ramcfg_DLLoff = (u8)v;
			else if (!strcmp(key, "ramcfg_10_02_01")) c.in.ramcfg_10_02_01 = (u8)v;
			else if (!strcmp(key, "ramcfg_10_02_02")) c.in.ramcfg_10_02_02 = (u8)v;
			else if (!strcmp(key, "ramcfg_10_02_04")) c.in.ramcfg_10_02_04 = (u8)v;
			else if (!strcmp(key, "ramcfg_10_02_08")) c.in.ramcfg_10_02_08 = (u8)v;
			else if (!strcmp(key, "ramcfg_10_02_10")) c.in.ramcfg_10_02_10 = (u8)v;
			else if (!strcmp(key, "ramcfg_10_02_20")) c.in.ramcfg_10_02_20 = (u8)v;
			else if (!strcmp(key, "ramcfg_10_03_0f")) c.in.ramcfg_10_03_0f = (u8)v;
			else if (!strcmp(key, "ramcfg_10_05")) c.in.ramcfg_10_05 = (u8)v;
			else if (!strcmp(key, "ramcfg_10_06")) c.in.ramcfg_10_06 = (u8)v;
			else if (!strcmp(key, "ramcfg_10_07")) c.in.ramcfg_10_07 = (u8)v;
			else if (!strcmp(key, "ramcfg_10_08")) c.in.ramcfg_10_08 = (u8)v;
			else if (!strcmp(key, "ramcfg_10_09_0f")) c.in.ramcfg_10_09_0f = (u8)v;
			else if (!strcmp(key, "ramcfg_10_09_f0")) c.in.ramcfg_10_09_f0 = (u8)v;
			else if (!strcmp(key, "lo_b3")) c.in.lo_b3 = (u8)v;
			else if (!strcmp(key, "hi_b3")) c.in.hi_b3 = (u8)v;
			else if (!strcmp(key, "lo_r0d")) c.in.lo_r0d = (u8)v;
			else if (!strcmp(key, "hi_r0d")) c.in.hi_r0d = (u8)v;
			else if (!strcmp(key, "tgt_r0d")) c.in.tgt_r0d = (u8)v;
			else if (!strcmp(key, "timing_10_CL")) c.in.timing_10_CL = (u8)v;
			else if (!strcmp(key, "timing_10_18")) c.in.timing_10_18 = (u8)v;
			else if (!strcmp(key, "timing_10_RP")) c.in.timing_10_RP = (u8)v;
			else if (!strcmp(key, "timing_10_RAS")) c.in.timing_10_RAS = (u8)v;
			else if (!strcmp(key, "timing_10_RFC")) c.in.timing_10_RFC = (u8)v;
			else if (!strcmp(key, "timing_10_RC")) c.in.timing_10_RC = (u8)v;
			else if (!strcmp(key, "timing_10_RCDWR")) c.in.timing_10_RCDWR = (u8)v;
			else if (!strcmp(key, "timing_10_RCDRD")) c.in.timing_10_RCDRD = (u8)v;
			else if (!strcmp(key, "timing_10_CWL")) c.in.timing_10_CWL = (u8)v;
			else if (!strcmp(key, "timing_10_WR")) c.in.timing_10_WR = (u8)v;
			else if (!strcmp(key, "timing_10_WTR")) c.in.timing_10_WTR = (u8)v;
			else if (!strcmp(key, "timing_10_20")) c.in.timing_10_20 = (u8)v;
			else if (!strcmp(key, "timing_10_21")) c.in.timing_10_21 = (u8)v;
			else if (!strcmp(key, "timing_10_13")) c.in.timing_10_13 = (u8)v;
			else if (!strcmp(key, "timing_10_RRD")) c.in.timing_10_RRD = (u8)v;
			else if (!strcmp(key, "timing_10_24")) c.in.timing_10_24 = (u8)v;
			else if (!strcmp(key, "N1")) c.in.N1 = (int)v;
			else if (!strcmp(key, "M1")) c.in.M1 = (int)v;
			else if (!strcmp(key, "P")) c.in.P = (int)v;
			else if (!strcmp(key, "rN")) c.in.rN = (int)v;
			else if (!strcmp(key, "rM")) c.in.rM = (int)v;
			else if (!strcmp(key, "rP")) c.in.rP = (int)v;
			else if (!strcmp(key, "mr0")) c.in.mr[0] = v;
			else if (!strcmp(key, "mr1")) c.in.mr[1] = v;
			else if (!strcmp(key, "mr2")) c.in.mr[2] = v;
			else if (!strcmp(key, "cur_mr0")) c.in.cur_mr0 = v;
			else if (!strcmp(key, "cur_mr1")) c.in.cur_mr1 = v;
			else if (!strcmp(key, "cur_200")) c.in.cur_200 = v;
			else if (!strcmp(key, "cur_224")) c.in.cur_224 = v;
			else if (!strcmp(key, "cur_290")) c.in.cur_290 = v;
			else if (!strcmp(key, "cur_294")) c.in.cur_294 = v;
			else if (!strcmp(key, "cur_298")) c.in.cur_298 = v;
			else if (!strcmp(key, "cur_29c")) c.in.cur_29c = v;
			else if (!strcmp(key, "cur_2a0")) c.in.cur_2a0 = v;
			else if (!strcmp(key, "cur_604")) c.in.cur_604 = v;
			else if (!strcmp(key, "cur_60c")) c.in.cur_60c = v;
			else if (!strcmp(key, "cur_610")) c.in.cur_610 = v;
			else if (!strcmp(key, "cur_614")) c.in.cur_614 = v;
			else if (!strcmp(key, "cur_668")) c.in.cur_668 = v;
			else if (!strcmp(key, "cur_808")) c.in.cur_808 = v;
			else if (!strcmp(key, "cur_824")) c.in.cur_824 = v;
			else if (!strcmp(key, "cur_3ec")) c.in.cur_3ec = v;
			else if (!strcmp(key, "cur_3f8")) c.in.cur_3f8 = v;
			else if (!strcmp(key, "cur_c00")) c.in.cur_c00 = v;
			else if (!strcmp(key, "cur_2000")) c.in.cur_2000 = v;
			else if (!strcmp(key, "cur_310")) c.in.cur_310 = v;
			else if (!strcmp(key, "cur_fe20")) c.in.cur_fe20 = v;
			else if (!strcmp(key, "cur_2020")) c.in.cur_2020 = v;
			else if (!strcmp(key, "cur_750")) c.in.cur_750 = v;
			else if (!strcmp(key, "cur_62c000")) c.in.cur_62c000 = v;
			else if (!strcmp(key, "cur_61c140")) c.in.cur_61c140 = v;
			else {
				fprintf(stderr, "unknown key: %s\n", key);
				return 3;
			}
		}
	}
	return 0;
}
