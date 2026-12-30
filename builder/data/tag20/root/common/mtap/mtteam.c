/* mtteam.c: TEAM VERSUS (the VERSUS CPU main-menu row) for the Capcom tag hacks.  Design + tests: games/mvc/docs/TEAM_VERSUS.md.
   Built per game by common/mtap/mtbuild.py (src="mtteam.c") with the game's mtgame.h (pad words, select / fight state)
   and mtteam.h (draw hook, panel, marker, pause).  Replaces mtcore.c's menu mode (MT_VSMENU) for that row only: every
   other mode (ARCADE, VERSUS, TRAINING ...) runs the stock pad path (no SIO access, no word written).

   Seats 0 LEFT 1ST, 1 RIGHT 1ST, 2 LEFT 2ND, 3 RIGHT 2ND; each holds a controller 0..3 (JOY1..JOY4) or SEAT_CPU.
   Controllers: no multitap = port 1 (JOY1) + port 2 (JOY2); a multitap in port 1 (probed every 32 frames on the TEAM
   VERSUS select only) = slots A-D (JOY1-JOY4; an empty slot B falls back to the pad in port 2).
   Session start (first select frame after the menu): the confirming pad holds both seats of its side, the other side CPU
   (= the old VERSUS CPU row).  Setup dialog on the select (L2 of any pad, START of a pad without a seat): every pad moves
   its own cursor (d-pad), CROSS takes / leaves the seat under it, L2 / START closes (that press is swallowed until
   released).  Select: each seat's controller picks its character; a CPU seat's by a human of its side, else by the other
   side's human once that side is done; the screens after the picks (mode / speed, MvC's stage) are driven as the first
   pick: the 1ST seat's human, else the side's other human, else the other side's.  Fight: the side's word = the controller of the character on point (tag, KO
   hand-over, counter: the game's own point switch), the waiting human's R1 + R2 calls itself in (the game's own tag
   rules), objects +3 = human / AI per seat, either seated human pauses and only that pad steers the pause menu, a
   1P-4P / CPU marker over the point character at each owner change (only with 2+ humans).
   Watch (CPU vs CPU): the last human may leave too; with every seat CPU the pad that left last (V.dir) picks all four
   characters (LEFT side first) and drives the screens after the picks; in the fight no pad has a character, START of any
   pad pauses (on the menu's side) and that pad steers the pause menu (QUIT leaves the match).  Achievements: TEAM VERSUS never
   counts (each game's runtime has no human side in it), so a watched match cannot unlock anything. */
#include <stdint.h>
#define U8(a)  (*(uint8_t*)(a))
#define S8(a)  (*(int8_t*)(a))
#define U16(a) (*(uint16_t*)(a))
#define S16(a) (*(int16_t*)(a))
#define U32(a) (*(uint32_t*)(a))
typedef int (*f_int)(void);
typedef void (*f_void)(void);
#define MT_VSCPU 1
#define MT_PSFN static inline __attribute__((unused))
#define MT_BSS(n) __attribute__((section(".bss." n)))
#include "mtgame.h"
#include "mtteam.h"

#ifndef MT_START
#define MT_START 0x0800
#endif
#ifndef MT_DIRS
#define MT_DIRS 0xf000
#endif
#ifndef SEL_DELAY
#define SEL_DELAY 100
#endif
#ifndef GAP_DELAY
#define GAP_DELAY 1000
#endif
#ifndef RX_WAIT
#define RX_WAIT 8000
#endif
#ifndef ACK_WAIT
#define ACK_WAIT 6000
#endif
#ifndef MT_OFF_FAILS
#define MT_OFF_FAILS 60
#endif
#define B_L2    0x0001
#define B_UP    0x1000
#define B_RIGHT 0x2000
#define B_DOWN  0x4000
#define B_LEFT  0x8000
#ifndef BTN_OK
#define BTN_OK 0x40                       /* cross; a Japanese disc confirms with circle (tools/regiongame.py) */
#endif
#define B_CROSS BTN_OK
#define SEAT_CPU 5
#define human(v) ((v) < 4)
#define NOBODY 6
#define MK_FRAMES 100
#ifdef MT_TAG_OFF
#define SOLO U8(MT_TAG_OFF)
#else
#define SOLO 0
#endif

struct tv {
	uint8_t act;          /* 1 = a multitap answers (TEAM VERSUS only) */
	uint8_t fails;        /* consecutive failed reads */
	uint8_t cnt;          /* frame counter (probe every 32 frames) */
	uint8_t vsinit;       /* seats set up for this session (0 on the menus) */
	uint8_t open;         /* setup dialog up */
	uint8_t present;      /* bit c = controller c answers */
	uint8_t hm;           /* bit c = controller c holds a seat */
	uint8_t nh;           /* distinct human controllers seated */
	uint8_t src[4];       /* seat -> controller 0..3 / SEAT_CPU */
	uint8_t cur[4];       /* dialog cursor (seat) per controller */
	uint8_t owner[2];     /* controller that drove side s last frame (hand-over mask) */
	uint8_t mk[2];        /* marker: point controller last seen per side, frames left */
	uint8_t mkt[2];
	uint8_t ppad[2];      /* pad that pressed START for side s (pause steering) */
	uint8_t tagreq[2];    /* frames left: the waiting human's tag call while the AI is on point */
	uint16_t mask[2];     /* buttons held by a new driver at the hand-over: ignored until released */
	uint16_t ctl[4];      /* controller words this frame (game format, 1 = held) */
	uint16_t pctl[4];     /* last frame's */
	uint16_t hold[4];     /* swallowed until released (dialog open / close press) */
	uint8_t dir;          /* the pad that left a seat last: with every seat CPU (watch) it picks for them and pauses */
};
struct tv V MT_BSS("tv");
uint8_t mt_rx[36] MT_BSS("mtrx");
uint8_t mt_vsmode __attribute__((section(".bss.vsmbyte")));   /* 0 none, 1 / 2 = TEAM VERSUS confirmed by pad 1 / 2 */
const uint8_t mt_req[38] __attribute__((section(".rodata.mtreq"))) = { 0x01, 0x42, 0x01,
                                 0x01, 0x42, 0x00, 0x42, 0, 0, 0, 0, 0, 0, 0, 0x42, 0, 0, 0, 0, 0, 0, 0,
                                 0x42, 0, 0, 0, 0, 0, 0, 0, 0x42, 0, 0, 0, 0, 0, 0, 0 };
int mt_read(int n);
#define STR_(x) #x
#define STR(x) STR_(x)
#include "mtsio.inc"

#define TEAM() (mt_vsmode && MT_VERSUS())
#ifdef MT_OBJ_RT                                       /* (seat -> object at run time: XvSF mtteam.h) */
#define OBJ(k) MT_OBJ(k)
#else
static const uint32_t objs[4] = { MT_OBJ(0), MT_OBJ(1), MT_OBJ(2), MT_OBJ(3) };
#define OBJ(k) objs[k]
#endif

/* side s's second character on point (select: its second pick; once both are made, the screens after the picks - mode,
   speed, stage - are the 1ST seat's again, as stock VERSUS: MT_SEL_POST) */
static __attribute__((noinline)) int point2(int s, int sc) {
	uint32_t p = OBJ(2 + s);
	if (sc != MT_SC_FIGHT) return MT_SEL_SECOND(s) && !MT_SEL_POST(s);
#ifdef MT_FIGHT_SECOND                                 /* (the game's own rule: MSHvSF mtteam.h) */
	return MT_FIGHT_SECOND(s);
#endif
	return U8(p) && U16(p + 4) == 2 && !U8(p + 0x2a3);
}

/* controller word as the game may see it (swallowed buttons removed) */
static __attribute__((noinline)) uint16_t word(int c) { return human(c) ? V.ctl[c] & ~V.hold[c] : 0; }

/* the human who picks for seat k on the select (CPU seat: own side's human, else the other side's once it is done;
   every seat CPU: V.dir, the LEFT side first) */
static __attribute__((noinline)) int picker(int k) {
	int s = k & 1, v = V.src[k];
	if (human(v) && (V.present >> v & 1)) return v;   /* (a seated pad that is gone: its side's other human picks) */
	v = V.src[k ^ 2];
	if (human(v)) return v;
	if (!V.nh) return s && !MT_SIDE_DONE(0) ? NOBODY : V.dir;
	if (!MT_SIDE_DONE(s ^ 1)) return NOBODY;
	v = V.src[s ^ 1];
	return human(v) ? v : V.src[(s ^ 1) + 2];
}

/* fight: the waiting human's tag call and pause (p = its word, w = its controller) */
static __attribute__((noinline)) uint16_t rfight(int s, uint16_t o, int v, int w, uint16_t p) {
	if ((p & MT_TAGMASK) == MT_TAGMASK) {              /* the waiting human calls itself in */
		o |= MT_TAGMASK;
		if (!human(v)) V.tagreq[s] = 8;                  /* the AI is on point: the object plays the tag as a human */
	}
	if (MT_PAUSE_OWNER() >= 2) {                       /* either seated human of the side may pause; that pad steers */
		if (o & ~V.pctl[v & 3] & MT_START) V.ppad[s] = (uint8_t)v;
		else if (p & ~V.pctl[w & 3] & MT_START) V.ppad[s] = (uint8_t)w;
	}
	return o | (p & MT_START);
}

/* every seat CPU (watch): the first pad holding START (else JOY4) */
static __attribute__((noinline)) int wpad(void) {
	int c;
	for (c = 0; c < 3 && !(V.ctl[c] & MT_START); c++) ;
	return c;
}

/* side s's raw word */
static __attribute__((noinline)) uint16_t route(int s, int sc) {
	int k = point2(s, sc) ? 2 + s : s, v, w = 0;
	uint16_t o, p = 0;
	if (sc == MT_SC_FIGHT) {
		v = V.src[k]; w = V.src[k ^ 2];
		if (human(w) && w != v) p = word(w);
		else if (!V.nh && s == mt_vsmode - 1) p = word(w = wpad()) & MT_START;   /* every seat CPU: any pad's START pauses
		                                                   (on the menu's side); while paused that pad steers (fight()) */
	} else v = picker(k);
	o = word(v);
	if (v != V.owner[s]) { V.mask[s] = o & ~MT_DIRS; V.owner[s] = (uint8_t)v; }
	V.mask[s] &= o;
	o &= ~V.mask[s];
	return sc == MT_SC_FIGHT ? rfight(s, o, v, w, p) : o;
}

/* seat changes: derived state */
static __attribute__((noinline)) void seats(void) {
	int k, v, h = 0, n = 0;
	for (k = 0; k < 4; k++) { v = V.src[k]; if (human(v) && !(h >> v & 1)) { h |= 1 << v; n++; } }
	V.nh = (uint8_t)n; V.hm = (uint8_t)h;
}

/* first seat (0..3) holding v, or -1 */
static __attribute__((noinline)) int seatof(int v) {
	int k;
	for (k = 0; k < 4; k++) if (V.src[k] == v) return k;
	return -1;
}

/* CROSS of pad c on seat k: leave (-> CPU; the last human seat too: every seat CPU = watch, pad c directs) or take (and
   leave the other side) */
static __attribute__((noinline)) void cross(int c, int k) {
	if (V.src[k] == c) {
		V.src[k] = SEAT_CPU; V.dir = (uint8_t)c;
	} else {
		V.src[k] = (uint8_t)c;
		if (V.src[k ^ 1] == c) V.src[k ^ 1] = SEAT_CPU;
		if (V.src[k ^ 3] == c) V.src[k ^ 3] = SEAT_CPU;
	}
}

/* open the dialog; cursors: the pad's first seat, else the first CPU seat */
static __attribute__((noinline)) void dopen(void) {
	int k, q;
	V.open = 1;
	for (k = 0; k < 4; k++) { q = seatof(k); if (q < 0) q = seatof(SEAT_CPU); V.cur[k] = (uint8_t)(q < 0 ? 0 : q); }
}

/* the dialog's input (select scene, TEAM VERSUS) */
/* Keep the dialog within the resident executable spans when the extra row check is compiled. */
#ifdef MT_TAG_OFF
__attribute__((optimize("no-tree-loop-optimize")))
#endif
static __attribute__((noinline)) void dialog(void) {
	int c, k;
	for (c = 0; c < 4; c++) {
		uint16_t nw = V.ctl[c] & ~V.pctl[c];
		if (!(V.present >> c & 1)) continue;
		if (!V.open) {
			if (!((nw & B_L2) || ((nw & MT_START) && seatof(c) < 0 && (V.nh || c != V.dir)))) continue;   /* (watch: V.dir's
			                                                   START reaches the select as a seated pad's does) */
			dopen();
		} else if (nw & (B_L2 | MT_START)) {
			V.open = 0;
			for (k = 0; k < 4; k++) V.hold[k] = V.ctl[k];   /* the closing press never reaches the select */
			return;
		}
		if (nw & (B_LEFT | B_RIGHT)) V.cur[c] ^= 1;
		if (!SOLO && (nw & (B_UP | B_DOWN))) V.cur[c] ^= 2;
		if (nw & B_CROSS) cross(c, V.cur[c]);
	}
	if (V.open) for (c = 0; c < 4; c++) V.hold[c] = V.ctl[c];   /* nothing reaches the select while the dialog is up */
}

/* controller words: libpad's (ports 1 / 2), or the multitap's slots once it answers (probed on the select) */
static void taprd(int sc);
static __attribute__((noinline)) void readpads(int sc) {
	V.ctl[0] = MT_PORT1_WORD(); V.ctl[1] = MT_PORT2_WORD(); V.ctl[2] = V.ctl[3] = 0;
	V.present = (uint8_t)((MT_PORT1_OK() ? 1 : 0) | (MT_PORT2_OK() ? 2 : 0));
	if (!V.act) {
		if ((++V.cnt & 31) != 1 || sc != MT_SC_SELECT || !mt_read(3)) return;
		V.act = 1; V.fails = 0;
	}
	taprd(sc);
}

/* multitap read: slots up to the highest one needed (select: all) */
static __attribute__((noinline)) void taprd(int sc) {
	int s, hi = SOLO ? 1 : 3, k;
	if (sc != MT_SC_SELECT) for (hi = 1, k = 0; k < 4; k++) if (human(V.src[k]) && V.src[k] > hi) hi = V.src[k];
	if (mt_read(3 + 8 * hi + 4)) {
		uint8_t pr = 0;
		V.fails = 0;
		for (s = 0; s <= hi; s++) {
			const uint8_t *r = mt_rx + 3 + 8 * s;
			if (r[1] == 0x5a) { V.ctl[s] = (uint16_t)~(r[2] << 8 | r[3]); pr |= (uint8_t)(1 << s); }
			else if (s != 1) V.ctl[s] = 0;
		}
		V.present = (uint8_t)(pr | (V.present & 2));   /* (an empty slot B: the pad in port 2) */
	} else if (++V.fails >= MT_OFF_FAILS) V.act = 0;    /* (failed read: the libpad words) */
}

/* fight: pause steering, AI / human per object, the waiting human's tag call under the AI, owner markers */
/* fight, side s: the AI's point object plays a pending tag call as a human; the owner marker timer */
static __attribute__((noinline)) uint16_t fside(int s, uint16_t w) {
	int p = point2(s, MT_SC_FIGHT) ? 2 + s : s, v = V.src[p];
	if (V.tagreq[s]) { V.tagreq[s]--; if (!human(v)) { U8(OBJ(p) + 3) = 1; w = MT_TAGMASK; } }
	if (v != V.mk[s]) { V.mk[s] = (uint8_t)v; V.mkt[s] = MK_FRAMES; }
	else if (V.mkt[s] && U16(OBJ(p) + 4) == 2) V.mkt[s]--;   /* (counts once the character is in play) */
	return w;
}

static __attribute__((noinline)) void fight(uint16_t *w) {
	int po = MT_PAUSE_OWNER(), s, k;
	if (po < 2) {                                      /* paused: only the pad that paused steers the owner side */
		k = V.ppad[po];
		if (human(k)) w[po] = word(k);
		w[po ^ 1] = 0;
	}
#ifdef MT_CVC                                          /* TEST builds only (tools/cvcbuild.py, names *_cvc): the AI plays */
	for (k = 0; k < 4; k++) U8(OBJ(k) + 3) = 0;        /* every object, both sides; no tag call by a waiting human */
	(void)s;
#else
	for (k = 0; k < 4; k++) U8(OBJ(k) + 3) = (uint8_t)(human(V.src[k]) && (V.present >> V.src[k] & 1));   /* (gone: AI) */
	for (s = 0; s < 2; s++) w[s] = fside(s, w[s]);
#endif
}

/* session: the confirming pad's side, the other side CPU */
static __attribute__((noinline)) void sess(void) {
	int k, h = mt_vsmode - 1;
	V.vsinit = 1; V.owner[0] = V.owner[1] = 0xff;
	for (k = 0; k < 4; k++) V.src[k] = (uint8_t)((k & 1) == h ? h : SEAT_CPU);
}

/* select frame: session seats, dialog, AI level */
static __attribute__((noinline)) void selframe(void) {
	if (!V.vsinit) sess();
	V.mk[0] = V.mk[1] = V.ppad[0] = V.ppad[1] = 0xff; V.mkt[0] = V.mkt[1] = V.tagreq[0] = V.tagreq[1] = 0;
	dialog();
	/* The router can read either slot during select. Both follow the sole fighter. */
	if (SOLO) __builtin_memcpy(V.src + 2, V.src, 2);
	if (seatof(SEAT_CPU) >= 0) MT_AI_LEVEL();
}

static void body(void) {
	int sc = MT_SCENE_V(), k;
	uint16_t w[2];
	if (sc == MT_SC_MENU) { V.vsinit = 0; V.open = 0; return; }
	if (!TEAM()) return;                               /* ARCADE, VERSUS, ...: stock words, no SIO */
	readpads(sc);
	for (k = 0; k < 4; k++) V.hold[k] &= V.ctl[k];
	if (sc == MT_SC_SELECT) selframe();
	else if (!V.vsinit) return;
	else V.open = 0;
	seats();
	w[0] = route(0, sc); w[1] = route(1, sc);
	if (sc == MT_SC_FIGHT) fight(w);
	MT_WRITE(w[0], w[1]);
	for (k = 0; k < 4; k++) V.pctl[k] = V.ctl[k];
}

void mt_tick(void) { MT_STOCK_UPDATE(); body(); MT_AFTER(); }

/* disconnected-pad mask: TEAM VERSUS counts only the ports with a seated pad */
#ifndef MT_MASK_RAW
int mt_mask_stock(void);
__asm__(".section .text.mt_mask_stock,\"ax\"\n.set noreorder\n.globl mt_mask_stock\nmt_mask_stock:\n"
	"	.word " STR(MT_MASK_W0) "\n	j " STR(MT_MASK_AT) " + 8\n	.word " STR(MT_MASK_W1) "\n.set reorder\n.previous\n");
#define MT_MASK_RAW() mt_mask_stock()
#endif
int mt_mask_v(void) {            /* (multitap: port 1 = the tap; a pad in port 2 standing in for slot B is not watched) */
	int m = MT_MASK_RAW();
	if (V.vsinit && TEAM()) m &= V.act ? 1 : V.hm;
	return m;
}

/* main-menu confirm (mtmenu.h's contract): rows below the TEAM VERSUS row = cursor + 1, the row -> VERSUS + mt_vsmode */
int mt_vsconf(int c) {
	mt_vsmode = 0;
	if (c < 2) return c + 1;
	if (c == 2) { mt_vsmode = (uint8_t)((U8(MT_MENU_PAD) & 1) + 1); return 2; }
	return c;
}

/* ------------------------------------------------------------------ drawing (after the frame begin: MT_DRAW_HOOK) */
static const char jn[6][5] __attribute__((section(".rodata.tvui"))) = { "JOY1", "JOY2", "JOY3", "JOY4", "", "CPU" };
static const uint8_t pcol[6] __attribute__((section(".rodata.tvui"))) = { MT_COL_P1, MT_COL_P2, MT_COL_P3, MT_COL_P4, 0, MT_COL_CPU };
static uint32_t prim[2][8] MT_BSS("tvprim");
static uint8_t pfr MT_BSS("tvpfr");

#define CY(k) (MT_PY + 34 + ((k) >> 1) * 12)
static __attribute__((noinline)) void txt(const char *s, int x, int y, int col) {
#ifdef MT_FILTER_TEXT
	if (SOLO && y == CY(2) && MT_SCENE_V() == MT_SC_SELECT) return;
#endif
	MT_TEXT(s, x, y, col);
}

#define CX(k) (MT_PX + 8 + ((k) & 1) * (MT_PW / 2))
/* labels: x / 2, y, colour, text, NUL; ... 0 */
#define L3(x, y, c) (uint8_t)((x) / 2), (uint8_t)(y), (uint8_t)(c)
/* MvC has room in the text routine. MSHvSF has room only in the select overlay. */
#ifdef MT_FILTER_TEXT
#define HIDE_ROW 0
#else
#define HIDE_ROW SOLO
#endif
static const uint8_t labs[] __attribute__((section(".rodata.tvlabs"))) = {
	L3(MT_PX + (MT_PW - 80) / 2, MT_PY + 6, MT_COL_HEAD), 'T','E','A','M',' ','S','E','T','U','P',0,
	L3(CX(0) + 32, MT_PY + 20, MT_COL_HEAD), 'L','E','F','T',' ','T','E','A','M',0,
	L3(CX(1) + 32, MT_PY + 20, MT_COL_HEAD), 'R','I','G','H','T',' ','T','E','A','M',0,
	L3(CX(0) + 32, CY(0), MT_COL_TEXT), '1','S','T',0, L3(CX(1) + 32, CY(1), MT_COL_TEXT), '1','S','T',0,
	L3(CX(2) + 32, CY(2), MT_COL_TEXT), '2','N','D',0, L3(CX(3) + 32, CY(3), MT_COL_TEXT), '2','N','D',0,
	L3(MT_PX + 8, MT_PY + 64, MT_COL_TEXT), 'F','R','E','E',':',0,
	0 };
static const char help[] __attribute__((section(".rodata.tvhelp"))) = "D-PAD MOVE  "
#if defined(BTN_OK) && BTN_OK == 0x20
	"O"                                /* a Japanese disc confirms with circle (mtvsui.c) */
#else
	"X"
#endif
	" TAKE/LEAVE  L2 DONE";
static const char watch[] __attribute__((section(".rodata.tvhelp"))) = "CPU VS CPU";

/* the panel: two TILEs, the labels */
static __attribute__((noinline)) void frame(void) {
	static const uint32_t tpl[8] __attribute__((section(".rodata.tvtpl"))) = {
		0x03000000, 0x60000000 | MT_RGB_EDGE, (MT_PY - 2) << 16 | (MT_PX - 2), (MT_PH + 4) << 16 | (MT_PW + 4),
		0x03000000, 0x60000000 | MT_RGB_FILL, MT_PY << 16 | MT_PX, MT_PH << 16 | MT_PW };
	uint32_t *p = prim[pfr++ & 1];
	int i;
	for (i = 0; i < 8; i++) p[i] = tpl[i];
	MT_ADDPRIM(p); MT_ADDPRIM(p + 4);
}
static __attribute__((noinline)) void labels(void) {
	const uint8_t *l = labs;
	while (*l) { if (!HIDE_ROW || l[1] != CY(2)) txt((const char *)l + 3, l[0] * 2, l[1], l[2]); for (l += 3; *l++; ) ; }
	txt(help, MT_PX + (MT_PW - 264) / 2, MT_PY + 80, MT_COL_TEXT);
	if (!V.nh) txt(watch, MT_PX + MT_PW - 88, MT_PY + 6, MT_COL_P1);   /* every seat CPU */
}

/* seat holders, the pads' cursors (digit c + 1 at slot c of the seat), the free pads */
static __attribute__((noinline)) void cells(void) {
	static char dg[2] MT_BSS("tvdg");
	int k, c;
	for (k = 0; k < (HIDE_ROW ? 2 : 4); k++) txt(jn[V.src[k]], CX(k) + 64, CY(k), pcol[V.src[k]]);
	for (c = 0; c < 4; c++) if (V.present >> c & 1) { k = V.cur[c]; dg[0] = (char)('1' + c); txt(dg, CX(k) + c * 8, CY(k), pcol[c]); }
}
static __attribute__((noinline)) void freerow(void) {
	int c, x;
	for (c = 0, x = MT_PX + 56; c < 4; c++)
		if ((V.present >> c & 1) && seatof(c) < 0) { txt(jn[c], x, MT_PY + 64, pcol[c]); x += 40; }
}

/* fight: 1P-4P / CPU under the side's HUD (the point character's name / life bar) for MK_FRAMES after each owner change (2+ humans only) */
static __attribute__((noinline)) void mark(int s) {
	static const char mk[6][4] __attribute__((section(".rodata.tvui"))) = { "1P", "2P", "3P", "4P", "", "CPU" };
	int v = V.mk[s];
	if (!V.mkt[s] || v > SEAT_CPU) return;
	txt(mk[v], MT_MARK_X(s), MT_MARK_Y, pcol[v]);
}

void mt_draw(void) {
	int sc;
	MT_DRAW_STOCK();
	if (!V.vsinit || !TEAM()) return;
	sc = MT_SCENE_V();
	if (sc == MT_SC_SELECT && V.open) { frame(); labels(); cells(); freerow(); }
	if (sc == MT_SC_FIGHT && V.nh >= 2 && MT_PAUSE_OWNER() >= 2) { mark(0); mark(1); }
}
