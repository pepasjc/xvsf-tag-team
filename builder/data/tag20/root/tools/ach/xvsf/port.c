/* port.c: XvSF side of the built-in achievements (see port.h, tools/ach/ach.c, docs/ACHIEVEMENTS.md) */
#include "port.h"

/* derived bytes, read by the set (set.py names them): the linker puts them at ACH_BASE + 0x20 */
struct vars {
	uint8_t side;        /*  0: human side 1 = P1, 2 = P2 (one human), 3 = two humans (versus), 0 = none (demo) */
	uint8_t team[3];     /*  1: the human team (P1's with two humans), bit (id) per character id 0..23 */
	uint8_t act;         /*  4: on-point human character id * 2 (0xff without a human) */
	uint8_t act_partner; /*  5: 1 while the human team's second pick is on point */
	uint8_t combo;       /*  6: hit count of the human's current combo */
	uint8_t kos;         /*  7: opponents knocked out (counts up, wraps) */
	uint8_t full;        /*  8: 1 while both human characters have full life */
	uint8_t wins;        /*  9: rounds the human side won in this match */
	uint8_t clear;       /* 10: 1 on the frame the human team beats Apocalypse in arcade */
	uint8_t alive;       /* 11: human characters still standing (0..2) */
	uint8_t mode;        /* 12: 1 arcade, 2 versus, 3 training, 4 survival */
	uint8_t run_ok;      /* 13: 1 while this arcade run started at the first fight and lost none */
	uint8_t vs_wins;     /* 14: versus matches won by either player with two humans (counts up, wraps) */
	uint8_t pad;
};
struct vars ach_v __attribute__((section(".vars")));

/* game bytes, as offsets from G = 0x80040000; written as the difference of two addresses, because a Japanese build puts the
   other disc's address in the place of each literal (tools/regioncc.py) and the distances are not the same there */
#define OFF(a) ((a) - 0x80040000u)
#define G       ((const uint8_t*)0x80040000u)
#define G8(o)   G[o]
#define G16(o)  (*(const uint16_t*)(G + (o)))
#define OBJ_P1  OFF(0x80042a10u)         /* objects 0x348 bytes: P1, P2, P1 partner, P2 partner */
#define OBJ_P2  OFF(0x80042d58u)
#define PARTNER 0x0768         /* partner object = main + 0x768 */
#define LIFE    0x224
#define ID      0x54
#define COMBO   0x115
#define IDS     OFF(0x800423b2u)         /* 4 x s16 id * 2: P1, P1 partner, P2, P2 partner (the picks) */
#define HUMANS  OFF(0x80042771u)         /* 1 P1, 2 P2, 3 both, 0 demo */
#define MODE    OFF(0x8004218cu)
#define PHASE   OFF(0x80042348u)         /* match: +0 phase (8 fight, 10 KO), +2 / +3 rounds won P1 / P2 */
#define RESULT  (PHASE + 5)              /* 0: another round follows; else the match is over, set with the round that decides it */
#define LADDER  OFF(0x800423a0u)         /* arcade fight: 0 the first, 6 Apocalypse, 7 the partner (0x80042781 is the background) */
/* TAG OFF = the disc's rules (tools/stockrules.py): several rounds, and a partner who only assists (his life is 0).  What asks for
   a fight won or lost waits for the round that decides the match.  With TAG ON that is the first one, and against Apocalypse
   always, on the disc too. */
#ifdef EX_POP
#define TAGOFF  (*(volatile const uint8_t*)(EX_POP - 3u))
#else
#define TAGOFF  0
#endif
#define APOC    0x10           /* Apocalypse id * 2 */

static uint8_t oalive_op, owin2[2];

static uint32_t alive2(uint32_t o) { return (G16(o + LIFE) != 0) + (G16(o + PARTNER + LIFE) != 0); }

#ifdef ACH_INFMETER
/* --infmeter: EX OPTIONS row INFINITE SUPER METER (the EX module's extra-row hook ex_xrow, tools/expatch.py).  ON = the
   stock hidden EX OPTION "HYPER COMBO GAUGE FULL" (byte 0x800421c4, 0 NORMAL / 1 FULL; read only by the fighter routine
   0x8007693c: lb + beqz, skipped in TRAINING (mode 3) and while the fighter is in a super (+0xad == 0x2a), else meter add
   0x80075144): while the scene is battle, bit 1 of that byte is set, so the game's own FULL rule runs (supers spend the
   meter as usual, it refills every logic frame while the fighter is not in a super: both teams, human and CPU).  Bit 1
   is ours (the stock values 0 / 1 stay in bit 0): cleared on any other frame or with the row OFF (work/x15/NOTES.md) */
uint8_t ach_im;          /* 0 OFF (power-on) / 1 ON, session only */
#define SCENE OFF(0x80042774u)           /* u16: 8 battle */
#define GAUGE OFF(0x800421c4u)           /* stock HYPER COMBO GAUGE (EX OPTION, SELECT + START on OPTION) */
__attribute__((section(".keeptext.imrow"))) void ach_imrow(int y, int sel, uint32_t nw) {
	if (nw & (PORT_B_LEFT | PORT_B_RIGHT | BTN_OK)) { ach_im ^= 1; ((f_1)SFX_FN)(0x84); }
	((f_text)TEXT_FN)("INFINITE SUPER METER", IM_LX, y, 8, sel ? 0x30 : 0x33, 1);
	((f_text)TEXT_FN)("OFF", IM_VX, y, 8, ach_im ? 0x33 : 0x30, 1);
	((f_text)TEXT_FN)("ON", IM_VX + 0x28, y, 8, ach_im ? 0x30 : 0x33, 1);
}
#endif

void port_derive(void) {
	struct vars* v = &ach_v;
#ifdef ACH_INFMETER
	{ volatile uint8_t* gb = (volatile uint8_t*)(0x80040000u + GAUGE);
	  *gb = (uint8_t)((*gb & 0xfd) | (ach_im && G16(SCENE) == 8 ? 2 : 0)); }
#endif
	const uint32_t hum = G8(HUMANS), phase = G8(PHASE);
#if defined(ACH_VSMENU) && defined(ACH_INFMETER)   /* --infmeter: INFINITE SUPER METER ON = a cheat: nothing counts */
	const uint32_t side = hum > 3 || ach_im || (*(volatile const uint8_t*)ACH_VSMODE && G8(MODE) == 2) ? 0 : hum, p2 = side == 2;
#elif defined(ACH_VSMENU)  /* --vsmenu: VERSUS CPU (mt_vsmode, common/mtap) never counts: no human side */
	const uint32_t side = hum > 3 || (*(volatile const uint8_t*)ACH_VSMODE && G8(MODE) == 2) ? 0 : hum, p2 = side == 2;
#else
	const uint32_t side = hum > 3 ? 0 : hum, p2 = side == 2;
#endif
	const uint32_t me = p2 ? OBJ_P2 : OBJ_P1, op = p2 ? OBJ_P1 : OBJ_P2;
	const int fight = phase == 8 || phase == 10;
	uint32_t k, t;
	v->side = (uint8_t)side;
	v->mode = G8(MODE);
	v->team[0] = v->team[1] = v->team[2] = 0;
	v->act = 0xff; v->act_partner = v->combo = v->full = v->wins = v->alive = 0; v->clear = 0;
	if (side) {
		const uint32_t a = (uint16_t)G16(IDS + 4 * p2) >> 1;
		for (k = 0; k < 2; k++) {
			t = (uint16_t)G16(IDS + 4 * p2 + 2 * k) >> 1;
			if (t < 24) v->team[t >> 3] |= (uint8_t)(1u << (t & 7));
		}
		v->act = (uint8_t)G16(me + ID);                 /* the swap moves the characters: the main object is on point */
		v->act_partner = !TAGOFF && (uint32_t)(v->act >> 1) != a;
		v->combo = G8(me + COMBO);
		v->full = G16(me + LIFE) == 144 && G16(me + PARTNER + LIFE) == 144;
		v->wins = G8(PHASE + 2 + p2);
		v->alive = (uint8_t)alive2(me);
	}
	/* opponents knocked out: the number of standing opponents goes down (the swap moves lives between objects) while the fight
	   runs; the end of a lost fight, where they still stand, is no K.O. */
	t = fight ? alive2(op) : 0;
	if (fight && side && side != 3 && t < oalive_op) {
		v->kos += (uint8_t)(oalive_op - t);
		if (t == 0 && v->mode == 1 && v->alive && (G16(op + ID) == APOC || G16(op + PARTNER + ID) == APOC)) v->clear = 1;
	}
	oalive_op = (uint8_t)t;
	/* the arcade run: starts at the first fight with one human, broken by a lost fight or by leaving arcade */
	if (v->mode != 1 || side == 0 || side == 3) v->run_ok = 0;
	else if (G8(LADDER) == 0 && phase == 8) v->run_ok = 1;
	for (k = 0; k < 2; k++) {
		t = G8(PHASE + 2 + k);
		if (t > owin2[k] && G8(RESULT)) {                /* a side has won the match */
			if (k == (side == 1)) v->run_ok = 0;         /* the other side than the player's */
			if (side == 3 && v->mode == 2) v->vs_wins++; /* versus between two humans: either side's */
		}
		owin2[k] = (uint8_t)t;
	}
}

void port_text(const char* s, int x, int y, int col) { ((f_text)TEXT_FN)(s, x, y, 8, col, 1); }


uint16_t port_pad_held(void) { return (uint16_t)(((f_pad)PAD_NOW)(0) | ((f_pad)PAD_NOW)(1)); }

uint16_t port_pad_new(void) {
	uint32_t k, n = 0;
	for (k = 0; k < 2; k++) n |= ((f_pad)PAD_NOW)(k) & ~((f_pad)PAD_OLD)(k);
	return (uint16_t)n;
}

/* ------------------------------------------------------------------------ */
/* main menu (OPDEMO, struct 0x80042180: +0 state, +0x12 cursor).  6 items drawn from our table; ACHIEVEMENTS
   (cursor 4) opens the page here, OPTION moved to cursor 5: the menu sets state = cursor + 1 = 6, put back to 5. */
#define MENU    ((volatile uint8_t*)0x80042180u)
extern const char ach_menutab[6][16];
#ifdef EX_MENUIN       /* 1.4 EX OPTIONS module (tools/expatch.py) owns the menu overlay patch and calls ach_menuin */
#define MENU_LOADED (*(const uint32_t*)0x8009bf54u == (0x0c000000u | ((uint32_t)(EX_MENUIN) >> 2 & 0x03ffffffu)))
#else
#define MENU_LOADED (*(const uint32_t*)0x80098748u == (0x3c110000u | (((uint32_t)ach_menutab + 0x8000u) >> 16)))
#endif
/* the strip's first row: a fight and its K.O. text = right under the HUD (clear of the timer, above READY / K.O.); from the
   winner's names on (phase 12: names, PERFECT, score table) = over the super gauges, below that text; any other scene =
   near the top, under PRESS START.  The scene word keeps its 8 after the attract demo's fight and after a fight left through
   the pause: with the menu overlay in RAM (title, menus) it does not count */
int port_strip_row(void) {
	const uint32_t scene = G16(OFF(0x80042774u));
	if (MENU_LOADED) return 22;
	if (scene == 8 && G8(PHASE) < 12) return 55;
	return scene == 8 || scene == 12 ? 203 : 22;
}

int port_card_safe(void) { return !(MENU[0] == 5 && MENU_LOADED); }
/* x15_tv7 (#24 / #25): MENU[0] == 0 with the overlay loaded is also the title screen, the legal screen and the attract
   intro (menu struct 0, same overlay): the blocking card reads (file read, then a directory read every 240 frames)
   stalled the intro while it streams XS04.XAP.  Card work only on the real main menu: the menu routine ran through
   ach_menuin within the last 3 frames (as PORT_NOTICE_OK; 0 = never yet: the frame counter is still 0-2 at boot).
   tests/test_scenario_introcard.py */
int port_card_idle(void) {
	return MENU[0] == 0 && MENU_LOADED && port_menu_frame && ach_dbg_frames() - port_menu_frame < 3u;
}

#ifdef SYNC_ENTRY
int sync_entry(void);
#define SYM(x) #x
#define ASM_NUM(x) SYM(x)
__asm__(".globl sync_entry\nsync_entry = " ASM_NUM(SYNC_ENTRY));      /* sync.c +8 */
#endif

/* the menu overlay (OPDEMO, at 0x80098000) is patched in RAM, by us, once it is loaded (the disc keeps the stock
   file: without our runtime - boot guard - the game runs stock).  Recognised by the sum of the stock words at the
   patched sites (PORT_OVL_SUM, from the user's disc at build time); afterwards the sum differs, so it is done once
   per load.  FlushCache after the stores (the overlay may already have run from the I-cache). */
#define JAL(t) (0x0c000000u | ((uint32_t)(t) >> 2 & 0x03ffffffu))
#ifndef EX_MENUIN
static const uint32_t ovl_at[7] = { 0x80098748u, 0x8009874cu, 0x80098770u, 0x80098794u, 0x80098948u, 0x8009894cu, 0x8009bf54u };
#endif
void bios_flushcache(void);
__attribute__((section(".keeptext"))) void ach_menuin(void);
#ifdef EX_MENUIN
void port_ovl(void) { }
#else
void port_ovl(void) {
	uint32_t s = 0, i, w[7];
	for (i = 0; i < 7; i++) s += *(volatile uint32_t*)ovl_at[i];
	if (s != (uint32_t)PORT_OVL_SUM) return;
	{
		const uint32_t t = (uint32_t)ach_menutab;
		w[0] = 0x3c110000u | ((t + 0x8000u) >> 16 & 0xffffu); w[1] = 0x26310000u | (t & 0xffffu);   /* lui / addiu s1, our table */
		w[2] = 0x9225000fu;                         /* x = byte 15 of the entry */
		w[3] = 0x2a020006u;                         /* 6 lines */
		w[4] = 0x28420006u; w[5] = 0x34020005u;     /* cursor 0..5 */
		w[6] = JAL(ach_menuin);                     /* the title scene's call of the menu routine */
	}
	for (i = 0; i < 7; i++) *(volatile uint32_t*)ovl_at[i] = w[i];
	bios_flushcache();
}
#endif

int ach_page(void);
static uint8_t page;
uint32_t port_menu_frame;
#ifdef EX_AUTOLOAD
/* The US game loads its option save at power-on (OPDEMO 0x8009dbb4, "AUTO LOADING"), and the EX OPTIONS ride in that save.
   The Japanese game has no such code, only OPTION -> MEMORY CARD -> LOAD (tools/regiongame.py sets EX_AUTOLOAD for it).  The
   same steps here, once, at the first main menu: read the save of slot 1, else of slot 2 (0 = good), take it over, copy
   the options for the fights.  In this module because the EX OPTIONS module is full (tests/test_scenario_ram8mode.py). */
#define OPT_READ ((int (*)(int))0x8009b3ecu)
#define OPT_SET  ((void (*)(void))0x8009a2a4u)
static void autoload(void) {
	uint8_t* o = (uint8_t*)0x80042197u;                                  /* the options; their copy is 13 bytes on, without the 7th */
	uint32_t i;
	if (OPT_READ(0) && OPT_READ(0x10)) return;
	OPT_SET();
	for (i = 0; i < 9; i++) if (i != 6) o[13 + i - (i > 6)] = o[i];
}
#endif
__attribute__((section(".keeptext"))) void ach_menuin(void) {
	uint32_t s, c;
	if (page) return;                        /* the page runs in port_page_idle; the menu waits */
#ifdef EX_AUTOLOAD
	if (!port_menu_frame) autoload();
#endif
	port_menu_frame = ach_dbg_frames();
	s = MENU[0]; c = MENU[0x12];
	((void (*)(void))MENU_FN)();
#ifdef ACH_VSMENU          /* --vsmenu: VERSUS CPU row on cursor 2 -> ACHIEVEMENTS on 5; the row wrapper maps the rest */
	if (s == 0 && MENU[0] == 6 && c == 5) { MENU[0] = 0; page = 1; }
#else
	if (s == 0 && MENU[0] == 5 && c == 4) { MENU[0] = 0; page = 1; }      /* ACHIEVEMENTS chosen */
	else if (s == 0 && MENU[0] == 6) MENU[0] = 5;                        /* OPTION, now on cursor 5 */
#endif
}

#ifndef ACH_NOCOST
uint16_t port_page_cost[2];                                            /* hblanks of the last page call, the most (tests) */
#endif
void port_page_idle(void) {
#ifndef ACH_NOCOST
	uint16_t t = *(volatile uint16_t*)0x1F801110u;
#endif
	if (!page) return;
	*(volatile uint8_t*)0x8003d918u = 1;                                  /* direct mode (as the one-shot screens) */
#ifdef SYNC_ENTRY             /* the sync module, which calls ach_page: the menu overlay's file brings it, so it is there whenever
                                 this page can be open (xvach.sync_module writes both; no test for it, the kernel spans are full) */
	__asm__ volatile(".reloc ., R_MIPS_NONE, ach_page");                  /* (kept by the linker: only the module calls it) */
	page = (uint8_t)sync_entry();
#else
	page = (uint8_t)ach_page();
#endif
	*(volatile uint8_t*)0x8003d918u = 0;
#ifndef ACH_NOCOST
	t = (uint16_t)(*(volatile uint16_t*)0x1F801110u - t);
	port_page_cost[0] = t;
	if (t > port_page_cost[1]) port_page_cost[1] = t;
#endif
	if (!page) { MENU[0] = MENU[1] = MENU[2] = MENU[3] = 0; }              /* back: the menu starts again */
}

#ifndef EX_MENUIN
/* menu strings, 16-byte stride; byte 15 = the x of the line (the draw loop reads it: xvach.py), so that
   ACHIEVEMENTS (12 characters) is centred like the others, which centre with leading spaces */
const char ach_menutab[6][16] __attribute__((section(".keep"))) = {
	" BATTLE MODE\0\0\0\xc8", " VERSUS MODE\0\0\0\xc8", "TRAINING MODE\0\0\xc8", "SURVIVAL MODE\0\0\xc8",
	"ACHIEVEMENTS\0\0\0\xcc", " OPTION MODE\0\0\0\xc8" };
#endif

/* memory card file: title (Shift-JIS "XvSF ACHIEVEMENTS") */
const uint8_t ach_file_title[64] = {
	0x82,0x77, 0x82,0x96, 0x82,0x72, 0x82,0x65, 0x81,0x40,
	0x82,0x60, 0x82,0x62, 0x82,0x67, 0x82,0x68, 0x82,0x64, 0x82,0x75, 0x82,0x64, 0x82,0x6c, 0x82,0x64, 0x82,0x6d,
	0x82,0x73, 0x82,0x72, 0 };
