/* ach_sync.h: the sync view of the ACHIEVEMENTS page: a QR code with the unlock bits, a link to the achievements site
   (format: ach_qr.h).  Included by the code that has the page's menu module (ach.c: MSHvSF, MvC; xvsf/sync.c).

   No VRAM, no texture and no primitive buffer: the code goes to the GPU as plain rectangles on top of the finished
   picture, between the game's DrawSync(0) in present and the buffer swap.  XvSF's page is called right there (SYNC_NOW).
   MSHvSF and MvC call it while the picture is still being built, so each call of the view points present's DrawSync call
   (SYNC_CALL) at sync_present for that one picture; sync_present puts the word back first, so nothing stays patched when
   the page is not called again.

   port.h: SYNC_GAME (number of the game in the site's list), PORT_B_SYNC, SYNC_X / SYNC_Y (left top of the light card in
   the picture), SYNC_CALL (address of present's `jal DrawSync`; not with SYNC_NOW), SYNC_CX (the text routine's x of the
   picture's centre), SYNC_HEAD_Y / SYNC_FOOT_Y (its y of the two lines) */
#pragma once
#include "ach_qr.h"
#ifndef SYNC_W                              /* one QR module in pixels: 6 x 5 is square in a 384 x 240 picture on a 4:3 screen */
#define SYNC_W 6
#define SYNC_H 5
#endif
#define SYNC_MODS (ACH_QR_SIZE + 8)         /* with the light border of 4 the format asks for */
#define SYNC_LIGHT 0xe0e0e0u                /* below full white: less blooming into the dark modules on a tube */
#define SYNC_SAY(s, y, c) PORT_TEXT((s), SYNC_CX - 4 * (int)(sizeof(s) - 1), (y), (c))

#ifndef SYNC_COL
#define SYNC_COL PORT_COL_SEL               /* the line above the code and the hint on the list */
#endif

static uint32_t sync_dark[ACH_QR_SIZE];     /* the code, bit x of word y */
/* The site gives every account a number of eight digits and takes the unlocks only from a code with the number of the
   account that is logged in, so a picture of a code is of no use to anybody else.  The player types it once: it is kept
   in a sector of its own in the achievements file (the unlocks are not written for it, and an older version of the game
   leaves it alone).  The last digit is the check digit of an EAN-8 code, the first one is never 0. */
#define SYNC_ID_OFF   0x300                 /* its place in the file: the unlocks are at 0x200 (MvC: and 0x280) */
struct {                                    /* (tests read it) */
	uint8_t on;                             /* 1 = the code is shown, 2 = the player types the ID, 3 = the card is being written */
	uint8_t at, bad;                        /* the digit that is typed; 1 = the eight are no ID */
	uint8_t dirty;                          /* 1 = typed, not on the card yet */
	uint8_t id[8];
} sync_on;
static int sync_id_ok(const uint8_t* d) {
	uint32_t s = 0, i;
	for (i = 0; i < 8; i++) { if (d[i] > 9) return 0; s += i & 1 ? d[i] : 3u * d[i]; }
	return d[0] && s % 10 == 0;
}
static void sync_id_read(void) {
	int fd;
	if (ach_dbg.card_port < 0 || (fd = bios_open(path[ach_dbg.card_port >> 4], 1)) < 0) return;
	if (bios_lseek(fd, SYNC_ID_OFF, 0) == SYNC_ID_OFF && bios_read(fd, sec, 0x80) == 0x80 && sync_id_ok(sec)) memcpy(sync_on.id, sec, 8);
	bios_close(fd);
}

static __attribute__((noinline)) void sync_rect(uint32_t col, int x, int y, int w, int h) {
	volatile uint32_t* const gp0 = (volatile uint32_t*)0x1F801810u;
	while (!(gp0[1] & 0x04000000u)) ;       /* the GPU takes a command */
	*gp0 = 0x60000000u | col;
	*gp0 = (uint32_t)y << 16 | (uint32_t)x;
	*gp0 = (uint32_t)h << 16 | (uint32_t)w;
}
static void sync_draw(void) {
	int x, y, k;
	*(volatile uint32_t*)0x1F801814u = 0x04000000u; /* GPU DMA off: the words come from the CPU */
	sync_rect(SYNC_LIGHT, SYNC_X, SYNC_Y, SYNC_W * SYNC_MODS, SYNC_H * SYNC_MODS);
	for (y = 0; y < ACH_QR_SIZE; y++)
		for (x = 0; x < ACH_QR_SIZE; x = k + 1) {
			for (k = x; k < ACH_QR_SIZE && (sync_dark[y] >> k & 1); k++) ;
			if (k > x) sync_rect(0, SYNC_X + SYNC_W * (x + 4), SYNC_Y + SYNC_H * (y + 4), SYNC_W * (k - x), SYNC_H);
		}
}
#ifndef SYNC_NOW
void bios_flushcache(void);
static uint32_t sync_word;                  /* present's own call */
static void sync_present(uint32_t a0, uint32_t a1, uint32_t a2, uint32_t a3) {
	*(volatile uint32_t*)SYNC_CALL = sync_word;
	bios_flushcache();
	((f_v4)(0x80000000u | (sync_word & 0x03ffffffu) << 2))(a0, a1, a2, a3);
	sync_draw();
}
static void sync_hook(void) {
	const uint32_t w = 0x0c000000u | ((uint32_t)sync_present >> 2 & 0x03ffffffu);
	volatile uint32_t* const at = (volatile uint32_t*)SYNC_CALL;
	if (*at == w) return;
	sync_word = *at;
	*at = w;
	bios_flushcache();
}
#endif
/* one call of the page while the code or the ID is shown, or with the button that shows them.  -> 1: shown, 0: back to the list */
static int sync_view(uint32_t pad, const uint8_t* unlocks, int count) {
	char s[] = "ID 00000000  SQUARE: CHANGE  TRIANGLE: BACK";
	uint8_t* const d = &sync_on.id[sync_on.at];
	uint32_t i, id = 0;
	int make = 0;
	if (!sync_on.on) { sync_on.on = 3; pad = 0; }
	if (sync_on.on == 3) {
		if (rt_wait) return 1;              /* (new unlocks: a second) */
		if (!sync_on.dirty) sync_id_read();
		goto check;
	}
	if (pad & PORT_B_BACK) { sync_on.on = 0; PORT_SFX_CANCEL(); return 0; }
	if (pad & PORT_B_SYNC) {
		if (sync_on.on == 1) { sync_on.on = 2; PORT_SFX_CONFIRM(); }
		else {
			sync_on.dirty = 1;
check:		make = sync_id_ok(sync_on.id);
			sync_on.bad = (uint8_t)(sync_on.on == 2 && !make);
			sync_on.on = (uint8_t)(2 - make); sync_on.at = 0;
			PORT_SFX_CONFIRM();
		}
	} else if (sync_on.on == 2 && (pad & 0xf000)) {
		if (pad & PORT_B_UP) *d = (uint8_t)(*d < 9 ? *d + 1 : 0);
		else if (pad & PORT_B_DOWN) *d = (uint8_t)(*d ? *d - 1 : 9);
		else sync_on.at = (uint8_t)((sync_on.at + (pad & PORT_B_LEFT ? 7 : 1)) & 7);
		sync_on.bad = 0;
		PORT_SFX_CURSOR();
	}
	if (sync_on.dirty && sync_on.on == 1 && !rt_wait && ach_dbg.card_port >= 0) {
		memset(sec, 0, 0x80);
		memcpy(sec, sync_on.id, 8);
		rt_wait = 60; recheck = 0;          /* the BIOS writes from sec over the next frames: no other card work */
		if (bios_card_write(ach_dbg.card_port, rt_sector + (SYNC_ID_OFF - 0x200) / 0x80, sec) == 1) sync_on.dirty = 0;
	}
	for (i = 0; i < 8; i++) { s[3 + i] = (char)('0' + sync_on.id[i]); id = id * 10 + sync_on.id[i]; }
	if (sync_on.on == 2) {
		SYNC_SAY("YOUR ID FROM PEPASOFT.COM", 0x50, SYNC_COL);
		s[11] = 0;
		PORT_TEXT(s + 3, SYNC_CX - 32, 0x68, PORT_COL_HEAD);
		PORT_TEXT("-", SYNC_CX - 32 + 8 * sync_on.at, 0x72, SYNC_COL);
		if (sync_on.bad) SYNC_SAY("NOT AN ID. CHECK THE DIGITS", 0x84, SYNC_COL);
		SYNC_SAY("SQUARE: OK  TRIANGLE: BACK", 0x98, PORT_COL_HEAD);
		return 1;
	}
	if (make) {
		ach_qr_t q;
		ach_qr_make(&q, SYNC_GAME, id, unlocks, count);
		memcpy(sync_dark, q.dark, sizeof(sync_dark));
	}
	SYNC_SAY("SCAN TO SYNC AT PEPASOFT.COM", SYNC_HEAD_Y, SYNC_COL);
	SYNC_SAY(s, SYNC_FOOT_Y, PORT_COL_HEAD);
#ifdef SYNC_NOW
	((f_v4)IDLE_PREV)(0, 0, 0, 0);          /* DrawSync(0) */
	sync_draw();
#else
	sync_hook();
#endif
	return 1;
}
