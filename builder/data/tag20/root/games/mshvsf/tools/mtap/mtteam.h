/* mtteam.h: MSHvSF (SLUS-00793) part of common/mtap/mtteam.c (TEAM VERSUS; games/mshvsf/docs/TEAM_VERSUS.md).
   With mtgame.h (pad words, select / fight state, MT_VSCPU section) and mtmenu.h (the main-menu row: fixed EXE slots
   vm_tab9 / vm_tab8 / mt_sel_j / mt_vsmode named by gameplay/menus.py and the achievements runtime).
   Drawing: no extra hook.  mt_tick runs at 0x80020c8c, after the frame begin 0x80022864 (0x80020c64: OT layer tails and
   the sprite pool reset), so prims added there are drawn with the frame the game builds next: MT_AFTER = mt_draw.
   Text: 0x80022e20(text, x << 16 | y, advance << 24 | colour << 16 | layer), screen = (x - 0x40, y - 8), kind 0 = the
   8x8 ASCII font.  Panel: two TILEs added with the game's addprim 0x800226fc(prim, layer) (3 layer lists, struct
   0x80027c00) before the text; no DrawSync / DrawOTag of ours. */
#define MT_DRAW_STOCK() ((void)0)
void mt_draw(void);
#define MT_AFTER()      mt_draw()
#ifndef MT_LAYER
#define MT_LAYER        1                             /* (layer 1: over the select and the fight) */
#endif
#define MT_ADDPRIM(p)   ((void (*)(void *, int))0x800226fcu)((p), MT_LAYER)
#define MT_TEXT(s, x, y, c) ((void (*)(const char *, uint32_t, uint32_t))0x80022e20u)((s), (uint32_t)((x) + 0x40) << 16 | (uint32_t)((y) + 8), 8u << 24 | (uint32_t)(c) << 16 | MT_LAYER)
/* battle pause (0x80029294): request byte 0x800250ae = side 0 / 1 (0xff none, rewritten every unpaused frame); 0x800250c5
   != 0 while the pause menu runs */
#define MT_PAUSE_OWNER() (U8(0x800250c5u) ? U8(0x800250aeu) : 0xff)
/* select: both picks of side s made (side state 0x80071af4 + s * 0x2c + 2 >= 2): the screens after them follow the 1ST seat */
#define MT_SEL_POST(s)  (S8(0x80071af4u + (s) * 0x2c + 2) >= 2)
#define MT_MENU_PAD     0x800250adu                   /* (mt_vsconf, unused here: mtmenu.h's mt_mshsel sets mt_vsmode) */
/* fight: the side's second character on point = partner object active (+0, +4 == 2) and not (main active and partner
   benched +0x263) (mtgame.h MT_POINT_SECOND) */
#define MT_FIGHT_SECOND(s) (U8(objs[2 + (s)]) && U16(objs[2 + (s)] + 4) == 2 && \
                            !(U8(objs[s]) && U16(objs[s] + 4) == 2 && U8(objs[2 + (s)] + 0x263)))
/* marker under the side's HUD block */
#define MT_MARK_X(s)    ((s) ? 344 : 24)
#define MT_MARK_Y       56
#define MT_COL_P1   12           /* red      (text colour indices: work/teamvs/out/d3_zoom.png) */
#define MT_COL_P2   21           /* cyan */
#define MT_COL_P3   20           /* yellow */
#define MT_COL_P4   49           /* green */
#define MT_COL_CPU  37           /* grey */
#define MT_COL_HEAD 34           /* blue */
#define MT_COL_TEXT 0            /* white */
#define MT_PX 52
#define MT_PY 60
#define MT_PW 280
#define MT_PH 92
#define MT_RGB_FILL 0x401008     /* (TILE colour word: 0xBBGGRR) dark blue */
#define MT_RGB_EDGE 0xd09050     /* light blue frame */
extern uint8_t mt_vsmode;
/* ---- placement (MT_TIERS; games/mshvsf/docs/TEAM_VERSUS.md "Space").  The EXE has no dead code to spare, so three places:
   * EXE (resident): the block after the fixed slots + the SDK copyright string: mt_tick, mt_gate, mt_mask_v, mt_read, the
     main-menu row (mtmenu.h), the vars;
   * SEL.ARC module (".text.vsui" + the select-only data; RAM never read by the VERSUS select; vs_magic = its first word):
     the code that only runs on the select (dialog, its drawing, seats editing, pickers, the session start), and the source
     of the copy below;
   * the per-frame code of the select and the fight (".text.kc.*": body, pads + multitap, routing, fight, pause, marker,
     mt_draw), copied from the module by mt_gate on every select frame to its home:
     - PS1 / emulators / MiSTer: the bottom of libetc's 4 KB interrupt-callback stack (0x8001d2d4-0x8001e2b4, SP = 0x8001e2b4
       at every callback; zeroed once at boot, then only its top ~340 B are ever used);
     - PS2 POPS (COP0 PRid 0x200, as the tag loader's on_pops): the same home, but only the words that differ are written
       (in practice once per session), and the multitap is never probed (V.cnt held at 2: pads in ports 1 / 2 only).
       m12_a3 (full copy every frame + the probe) hung on POPS; a4d2 (differing words) and a4d1 (no probe) each worked;
       m12_a6 does both (docs/TEAM_VERSUS.md "PS2 POPS"; m12_a5, differing words coded as a separate kc_copy, hung).
     vs_kc = (source, destination, words, header offset) x 2 (filled in by mtap4.py).  The second entry is the same code linked
     at mtap4.KC2_AT (m12_a4's POPS home): no longer copied, kept so the EXE and SEL.ARC bytes stay those of m12_a4d2, the
     build proven on the PS2.  The copy's header kc_hdr = magic word + kc_run (body, mt_draw); kc_at = the header in use
     (0 = none yet).  Nothing outside the copy refers into it (mt_tick calls kc_at + 4; txt is resident; asserted by mtap4).
   mt_gate runs before body every frame: TEAM VERSUS select -> copy (module in RAM) and continue; fight -> continue when the
   copy is there; anything else -> return (stock words, no SIO; as body's own !TEAM() return, which follows anyway). */
#ifdef MT_TIERS
#define SELFN __attribute__((section(".text.vsui")))
#define KCFN(n) __attribute__((section(".text.kc." n)))
__asm__(".section .text.vsui,\"ax\"\n.globl vs_magic\nvs_magic:\n.word 0x55505356\n.previous\n");
extern const uint32_t vs_magic;
uint32_t vs_kc[8] __attribute__((section(".rodata.vsui.kc"))) = { 0, 0, 0, 0, 0, 0, 0, 0 };
/* select only: the module */
static void dialog(void) SELFN;
static void cells(void) SELFN;
static void freerow(void) SELFN;
static void labels(void) SELFN;
static void frame(void) SELFN;
static void cross(int c, int k) SELFN;
static void selframe(void) SELFN;
static void dopen(void) SELFN;
static int picker(int k) SELFN;
static int seatof(int v) SELFN;
static void sess(void) SELFN;
/* select and fight: the copy */
static void body(void) KCFN("body");
static void readpads(int sc) KCFN("readpads");
static void taprd(int sc) KCFN("taprd");
static uint16_t route(int s, int sc) KCFN("route");
static uint16_t rfight(int s, uint16_t o, int v, int w, uint16_t p) KCFN("rfight");
static void fight(uint16_t *w) KCFN("fight");
static uint16_t fside(int s, uint16_t w) KCFN("fside");
static int point2(int s, int sc) KCFN("point2");
static uint16_t word(int c) KCFN("word");
static int wpad(void) KCFN("wpad");
static void seats(void) KCFN("seats");
static void mark(int s) KCFN("mark");
static void txt(const char *s, int x, int y, int col);          /* (resident: the module calls it too) */
void mt_draw(void) KCFN("mt_draw");
/* the copy's header: magic, then the entry (-fno-toplevel-reorder keeps this order in the section) */
__asm__(".section .text.kc.hdr,\"ax\",@progbits\n.globl kc_hdr\nkc_hdr:\n.word 0x4b435356\n.previous\n");
static __attribute__((used, noinline, section(".text.kc.hdr"))) void kc_run(void) { body(); mt_draw(); }
uint32_t kc_at __attribute__((section(".bss.cpat")));
extern uint8_t mt_vb[] __asm__("V");                  /* (struct tv V: +2 cnt, +3 vsinit, +4 open) */
static __attribute__((noinline)) int mt_gate(void) {
	int sc = S16(0x80070a94u), n;
	uint32_t p;
	if (sc == MT_SC_MENU) { mt_vb[3] = mt_vb[4] = 0; return 0; }   /* (body's menu reset: the copy may not be there) */
	if (!mt_vsmode || U8(0x800250acu) != 1 || (sc != MT_SC_SELECT && sc != MT_SC_FIGHT)) return 0;
#ifdef MT_POPS_FORCE
	p = 0x200;                                          /* (TEST builds: act as on PS2 POPS) */
#else
	__asm__ volatile ("mfc0 %0, $15" : "=r" (p));      /* COP0 PRid: 0x200 PS2 POPS, 2 PS1 / emulators / MiSTer */
#endif
	if (sc == MT_SC_SELECT) {
		const uint32_t *a, *t = vs_kc; uint32_t *b;
		if (*(volatile const uint32_t *)&vs_magic != 0x55505356) return 0;       /* the module is not (yet) in RAM */
		a = (const uint32_t *)t[0]; b = (uint32_t *)t[1]; kc_at = t[1] + t[3];
		if (p == 0x200) {                                  /* PS2 POPS (m12_a6): no multitap probe (a4d1) + differing words only (a4d2) */
			mt_vb[2] = 2;                                    /* (V.cnt: readpads never probes the SIO) */
			for (n = t[2]; n > 0; n--, a++, b++) if (*b != *a) *b = *a;
		}
		else
		for (n = t[2]; n > 0; n--) *b++ = *a++;
	}
	return kc_at && *(volatile const uint32_t *)kc_at == 0x4b435356;
}
#undef MT_STOCK_UPDATE
#define MT_STOCK_UPDATE() do { _Static_assert(__builtin_offsetof(struct tv, vsinit) == 3 && __builtin_offsetof(struct tv, open) == 4 && \
	__builtin_offsetof(struct tv, cnt) == 2, "mt_vb"); ((f_void)0x80023b88)(); if (mt_gate()) ((f_void)(kc_at + 4))(); return; } while (0)
#endif
/* the main-menu row (fixed slots; the label of row 3) */
#define VM_ROW3 "TEAM VERSUS"
extern uint8_t mt_vsmode;
#include "mtmenu.h"

