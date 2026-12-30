/* mtteam.h: XvSF (SLUS-00627) part of common/mtap/mtteam.c (TEAM VERSUS; docs/TEAM_VERSUS.md).
   With mtgame.h (pad words, select / fight state, MT_VSCPU section) and mtmenu.h (the main-menu row: fixed slots MT_MENU_J /
   mt_vsmode, row 3 = TEAM VERSUS).
   Drawing: no extra hook.  mt_tick runs in the present routine 0x80028b58 (pad update 0x8002c960 after VSync(-1)), after
   the frame's logic and before its DrawSync / DrawOTag, so prims appended to the game's text list then are drawn with this
   frame: MT_AFTER = mt_draw.  List B = the text list (tail 0x800411cc, append 0x8002cb1c(prim); reset by the frame begin
   0x8002d1e8); the panel = two TILEs appended there before the text.
   Text: 0x8002d79c(text, x, y, advance, colour, 1) (picture x + 76, y + 9), one sprite slot (DR_MODE + SPRT, 32 B) per
   glyph from the buffer at *0x80042980, count 0x80043980 (<= 68 a frame with --txtcap, the select uses part of it).  The
   panel needs ~100 glyphs: on the select its text goes to our own slot buffer (module bss, set up once by the game's
   0x8002d2ec(buf, n)) by pointing *0x80042980 / the count at it for the call (xv_stxt); the fight marker uses the game's.
   Colours = the text palette indices (work/x15/tv/probe2.py). */
#define MT_DRAW_STOCK() ((void)0)
void mt_draw(void);
#define MT_AFTER()      mt_draw()
#define MT_ADDPRIM(p)   ((void (*)(void *))0x8002cb1cu)(p)
#define MT_GTEXT(s, x, y, c) ((void (*)(const char *, int, int, int, int, int))0x8002d79cu)((s), (x) + 76, (y) + 9, 8, (c), 1)
static void xv_stxt(const char *s, int x, int y, int c);
#define MT_TEXT(s, x, y, c) do { if (MT_SCENE_V() == MT_SC_SELECT) xv_stxt((s), (x), (y), (c)); else MT_GTEXT((s), (x), (y), (c)); } while (0)
/* battle pause (0x8002a358): request byte 0x8004218e = side 0 / 1 (0xff none, rewritten every unpaused frame); 0x800421c1
   != 0 while the pause menu runs (work/x15/tv/probe1.py) */
#define MT_PAUSE_OWNER() (U8(0x800421c1u) ? U8(0x8004218eu) : 0xff)
/* select: both picks of side s made (side state 0x800438d4 + s * 0x24 >= 5): the screens after them follow the 1ST seat */
#define MT_SEL_POST(s)  (U8(0x800438d4u + (s) * 0x24) >= 5)
#define MT_MENU_PAD     0x8004218du                   /* (mt_vsconf, unused here: mtmenu.h's mt_vsmenu sets mt_vsmode) */
#define MT_PORT1_OK()   (!(U16(PADW + 8) & 1))        /* mask bit 0: port 1 status (no port-1 test function in XvSF) */
/* seats -> objects at run time (MT_OBJ: the swap keeps the point character in the MAIN object) */
#define MT_OBJ_RT 1
/* fight: the side's second character on point = main +0x230 (exchanged by the swap with the char id) */
#define MT_FIGHT_SECOND(s) (U8(MT_MAIN(s) + 0x230) != 0)
/* marker under the side's names (below the life bars) */
#define MT_MARK_X(s)    ((s) ? 336 : 8)
#define MT_MARK_Y       56
#define MT_COL_P1   0x32         /* red */
#define MT_COL_P2   0x3d         /* light blue */
#define MT_COL_P3   0x3a         /* yellow */
#define MT_COL_P4   0x31         /* green */
#define MT_COL_CPU  0x28         /* grey */
#define MT_COL_HEAD 0x30         /* orange (EX OPTIONS title colour) */
#define MT_COL_TEXT 0x33         /* white (EX OPTIONS rows) */
#define MT_PX 52
#define MT_PY 70
#define MT_PW 280
#define MT_PH 92
#define MT_RGB_FILL 0x401008     /* (TILE colour word: 0xBBGGRR) dark blue */
#define MT_RGB_EDGE 0xd09050     /* light blue frame */
extern uint8_t mt_vsmode;
/* ---- placement (MT_TIERS; docs/TEAM_VERSUS.md "Space", tools/mtap/xvmtap.py CFG_T):
   * EXE string block (resident): mt_tick, mt_gate, mt_mask_v, mt_read, the main-menu row (mtmenu.h), the vars;
   * select module (".text.vsui" + the select-only data, after SELECT.BIN's end inside the longer SELECT.BIN copy, as
     --vsmenu's mt_select; vs_magic = its first word): dialog, its drawing, seat editing, pickers, the session start, the
     panel's glyph slots, and the source of the copy below;
   * the bottom of libetc's 4 KB interrupt-callback stack (intrEnv: HookEntryInt jmp_buf 0x80021044, SP 0x80022024, set by
     0x80011d54; cleared by startIntr at boot, callbacks never below 0x80021e00 afterwards: work/x15/tv/intrw.py): the
     per-frame code of the select and the fight (".text.kc.*"), copied there from the module by mt_gate on every TEAM
     VERSUS select frame (vs_kc = source, destination, words: filled in by xvmtap.py); kc_magic (in the copy) says it is
     there.
   mt_gate runs before body every frame: TEAM VERSUS select (select initialised, module in RAM) -> copy and continue;
   fight -> continue when the copy is there; anything else -> return (stock words, no SIO). */
#ifdef MT_TIERS
#define SELFN __attribute__((section(".text.vsui")))
#define KCFN(n) __attribute__((section(".text.kc." n)))
__asm__(".section .text.vsui,\"ax\"\n.globl vs_magic\nvs_magic:\n.word 0x55505356\n.previous\n");
extern const uint32_t vs_magic;
uint32_t vs_kc[3] __attribute__((section(".rodata.vsui.kc"))) = { 0, 0, 0 };
static const uint32_t kc_magic __attribute__((used, section(".rodata.kc.magic"))) = 0x4b435356;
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
static void xv_stxt(const char *s, int x, int y, int c) SELFN;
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
static void txt(const char *s, int x, int y, int col) KCFN("txt");
void mt_draw(void) KCFN("mt_draw");
extern uint8_t mt_vb[] __asm__("V");                  /* (struct tv V: +3 vsinit, +4 open) */
static __attribute__((noinline)) int mt_gate(void) {
	int sc = S16(0x80042774u), n;
	if (sc == MT_SC_MENU) { mt_vb[3] = mt_vb[4] = 0; return 0; }   /* (body's menu reset: the copy may not be there) */
	if (!mt_vsmode || !MT_VERSUS() || (sc != MT_SC_SELECT && sc != MT_SC_FIGHT)) return 0;
	if (sc == MT_SC_SELECT) {
		const uint32_t *a; uint32_t *b;
		if (!U8(0x800438c2u) || *(volatile const uint32_t *)&vs_magic != 0x55505356) return 0;   /* select not set up yet */
		a = (const uint32_t *)vs_kc[0]; b = (uint32_t *)vs_kc[1];
		for (n = vs_kc[2]; n > 0; n--) *b++ = *a++;
	}
	return *(volatile const uint32_t *)&kc_magic == 0x4b435356;
}
#undef MT_STOCK_UPDATE
#define MT_STOCK_UPDATE() do { _Static_assert(__builtin_offsetof(struct tv, vsinit) == 3 && __builtin_offsetof(struct tv, open) == 4, \
	"mt_vb"); ((f_void)0x8002c72cu)(); if (!mt_gate()) return; } while (0)

/* the panel's text on the select: the game's text routine into our slot buffer (module bss: zero at each select load) */
#define XV_NG 120
static uint32_t xv_gl[XV_NG * 8] __attribute__((section(".bss.tvglyph")));
static uint16_t xv_gn __attribute__((section(".bss.tvglyph"))), xv_gf __attribute__((section(".bss.tvglyph")));
static uint8_t xv_gi __attribute__((section(".bss.tvglyph")));
static void xv_stxt(const char *s, int x, int y, int c) {
	uint32_t b = U32(0x80042980u);
	int16_t n = S16(0x80043980u), k = 0;
	const char *q;
	if (!xv_gi) { ((void (*)(void *, int))0x8002d2ecu)(xv_gl, XV_NG); xv_gi = 1; }
	if (xv_gf != U16(0x800421b8u)) { xv_gf = U16(0x800421b8u); xv_gn = 0; }   /* (a new frame: the slots from the start) */
	for (q = s; *q; q++) k += *q != ' ';
	if (xv_gn + k > XV_NG) return;
	U32(0x80042980u) = (uint32_t)&xv_gl[xv_gn * 8]; S16(0x80043980u) = 0;
	MT_GTEXT(s, x, y, c);
	xv_gn += U16(0x80043980u);
	U32(0x80042980u) = b; S16(0x80043980u) = n;
}
#endif
/* the main-menu row (fixed slots; the label of row 3) */
#define VM_ROW3 "TEAM VERSUS\0\0\0\0\xd0"
#include "mtmenu.h"
