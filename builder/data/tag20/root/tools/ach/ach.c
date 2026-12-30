/*
	ach.c: built-in achievements runtime shared by the tag hacks (XvSF, MSHvSF, MvC).

	The set is compiled on the PC (tools/ach/setc.py) into the tables of eval.h; eval.c tests
	them once per game frame like rcheevos.  The game's port (games/<g>/tools/ach/port.h + port.c,
	included / linked in) supplies the text routine, sounds, pad, the derived bytes and when the
	memory card may be used.  Nothing is sent anywhere.

	  - every frame (ach_frame, from the game's present routine): derived bytes, evaluation,
	    card write; the unlock strip (cup, title, points: popup.S, POP_FRAMES frames, unlock sound);
	  - the ACHIEVEMENTS page (ach_page, from the main menu): list, count, points, description;
	  - memory card: its own file (PORT_FILE), read from both slots (unlocks merged) the first time
	    the card may be used, made in slot 1 (slot 2 if that fails) when neither has it; an unlock
	    rewrites the sector of our block with the BIOS's queued sector write.
*/
#include <stdint.h>
#include "eval.h"
#include "meta.h"
#include "port.h"

/* ACH_SPLIT (MSHvSF 1.2, games/mshvsf/tools/ach/mshach.py): the runtime in two parts.  1 = the resident core (the
   evaluation, unlocks, popup, the queued card write; the kernel spans), 2 = the menu module (the ACHIEVEMENTS page, the
   card's directory / read / create at the main menu, the descriptions; linked at MOD_AT against the core's symbols and
   loaded with the main menu, module.c).  The core calls the module only while its header sum is right (mod_ok).
   Without ACH_SPLIT nothing below changes (XvSF, MvC, MSHvSF 1.0 / 1.1). */
#ifndef ACH_SPLIT
#define ACH_SPLIT 0
#endif
#if ACH_SPLIT
#define SHR                       /* shared by the two parts: global */
extern const uint8_t ra_desc[];   /* (setc.py split: descriptions with their own dictionary, in the module) */
extern const char ra_ddict[];
#else
#define SHR static
#endif

#if ACH_SPLIT == 2
void* memset(void* d, int c, unsigned n);
void* memcpy(void* d, const void* s, unsigned n);
#else
void* memset(void* d, int c, unsigned n) { uint8_t* p = d; while (n--) *p++ = (uint8_t)c; return d; }
void* memcpy(void* d, const void* s, unsigned n) { uint8_t* p = d; const uint8_t* q = s; while (n--) *p++ = *q++; return d; }
#endif

/* debug block (start.S +0x18): struct ach_dbg in meta.h */
#if ACH_SPLIT == 2
extern struct ach_dbg ach_dbg;
#else
struct ach_dbg ach_dbg = { .card_port = -1 };      /* -1 not located yet, -2 no card / no room */
uint32_t ach_dbg_frames(void) { return ach_dbg.frames; }
#endif

#ifndef ACH_NOWD
/* watchdog: our read-only code and data (achbuild build_spans: one range per span, ach_wd_tab) are summed WD_STEP
   words a frame; a full pass that differs from the builder's sum at entry +0x1c means something else writes our
   kernel-RAM spans: the runtime stops (hooks pass straight to the game, no evaluation, no card writes, no page) */
#define WD_STEP 16
extern const uint32_t ach_wd_tab[][2];
extern const uint32_t ach_wd_n;
uint8_t ach_off;
static uint32_t wd_sum, wd_i;
static const uint32_t* wd_p;
static void wd_step(void) {
	int k;
	for (k = 0; k < WD_STEP; k++) {
		if (wd_p && wd_p < (const uint32_t*)ach_wd_tab[wd_i][1]) { wd_sum += *wd_p++; continue; }
		if (wd_p && ++wd_i >= ach_wd_n) {
			wd_i = 0;
			if (wd_sum != *(volatile uint32_t*)(ACH_BASE + 0x1c)) ach_off = 1;
			wd_sum = 0;
		}
		wd_p = (const uint32_t*)ach_wd_tab[wd_i][0];
	}
}
#define WD_OFF() ach_off
#else
#define WD_OFF() 0
#endif

#define NACH_MAX 128
#define NBYTES   (NACH_MAX / 8)
#if ACH_SPLIT == 2
extern uint8_t ach_bits[NBYTES];
#define bits ach_bits
int bit(uint32_t i);
char* fmt_num(char* p, uint32_t v);
char* cat(char* d, const char* s);
#else
uint8_t ach_bits[NBYTES];
#define bits ach_bits
SHR int bit(uint32_t i) { return bits[i >> 3] >> (i & 7) & 1; }

SHR char* fmt_num(char* p, uint32_t v) {
	char t[10]; int n = 0;
	do { t[n++] = (char)('0' + v % 10); v /= 10; } while (v);
	while (n) *p++ = t[--n];
	*p = 0;
	return p;
}
SHR char* cat(char* d, const char* s) { while (*s) *d++ = *s++; *d = 0; return d; }
#endif
#ifdef ACH_GDIAG
/* guard diagnostic build: the boot copy (achbuild.copy_stub_spans gd) records per segment the first non-zero
   address, the last, the count of non-zero words and of words neither 0 nor FFFFFFFF (X0 = a plain FF fill), then
   copies anyway; records 10, 11 probe F000-FFFF and E500-E5FF (P lines); drawn every frame */
uint32_t ach_gd[ACH_GDIAG * 4];
static char* hx(char* p, uint32_t v, int n) { while (n--) *p++ = "0123456789ABCDEF"[v >> (n * 4) & 15]; *p = 0; return p; }
static void gdiag_draw(void) {         /* two failed spans per page (the text routines drop long frames), page every 3 s */
	char l[40], *p; int i, k = 0, y = 12, bad = 0, pg;
	for (i = 0; i < ACH_GDIAG; i++) if (ach_gd[i * 4]) bad++;
	pg = bad ? (int)(ach_dbg.frames / 180 % (uint32_t)((bad + 1) / 2)) : 0;
	p = cat(l, "GUARD "); p = bad ? fmt_num(cat(p, "FAIL "), (uint32_t)bad) : cat(p, "CLEAN");
	if (bad > 2) { p = fmt_num(cat(p, " P"), (uint32_t)pg + 1); p = fmt_num(cat(p, "/"), (uint32_t)(bad + 1) / 2); }
	PORT_TEXT(l, PAGE_X, PAGE_Y + PAGE_LINE * 11, PORT_COL_HEAD);         /* lower half: clear of the logos */
	for (i = 0; i < ACH_GDIAG; i++) {
		const uint32_t* r = &ach_gd[i * 4];
		if (!r[0] || k++ / 2 != pg) continue;
		p = cat(l, i >= ACH_GDIAG - 2 ? "P" : "S"); p = fmt_num(p, (uint32_t)i); p = cat(p, " "); p = hx(p, r[0], 5);
		p = cat(p, "-"); p = hx(p, r[1], 5); p = cat(p, " N"); p = fmt_num(p, r[2]); p = cat(p, " X"); fmt_num(p, r[3]);
		PORT_TEXT(l, PAGE_X, PAGE_Y + PAGE_LINE * y++, PORT_COL_OFF);
	}
}
#endif
#if ACH_SPLIT                     /* titles (ra_text, ra_dict: core) and descriptions (ra_desc, ra_ddict: module) apart */
#if ACH_SPLIT == 2
const uint8_t* nth(const uint8_t* p, uint32_t n);
char* unpackd(char* d, const uint8_t* s, const char* dict);
#else
SHR const uint8_t* nth(const uint8_t* p, uint32_t n) { while (n--) while (*p++) ; return p; }
SHR char* unpackd(char* d, const uint8_t* s, const char* dict) {
	for (; *s; s++)
		d = *s >= 0x80 ? cat(d, (const char*)nth((const uint8_t*)dict, *s - 0x80)) : (*d++ = (char)*s, d);
	*d = 0;
	return d;
}
#endif
#define unpack(d, s, nl)      unpackd((d), (s), ra_dict)
#define unpack_desc(d, s, nl) unpackd((d), (s), ra_ddict)
#define RA_TITLE(i) nth(ra_text, (i))
#define RA_DESC(i)  nth(ra_desc, (i))
#else
static const uint8_t* nth(const uint8_t* p, uint32_t n) { while (n--) while (*p++) ; return p; }
static char* unpack(char* d, const uint8_t* s, int stop_nl) {
	for (; *s && !(stop_nl && *s == '\n'); s++)
#ifdef TIGHT_TEXT                         /* setc.py pack_tight: the entries are coded with shorter ones */
		if (*s >= 0x80) d = unpack(d, nth((const uint8_t*)ra_dict, *s - 0x80), 0); else *d++ = (char)*s;
#else
		d = *s >= 0x80 ? cat(d, (const char*)nth((const uint8_t*)ra_dict, *s - 0x80)) : (*d++ = (char)*s, d);
#endif
	*d = 0;
	return d;
}
#define unpack_desc unpack
#define RA_TITLE(i) nth(ra_text, 2 * (i))
#define RA_DESC(i)  nth(ra_text, 2 * (i) + 1)
#endif
#if ACH_SPLIT != 1
static uint32_t unlocked(uint32_t* pts) {
	uint32_t i, n = 0, p = 0;
	for (i = 0; i < ra_nach; i++) if (bit(i)) { n++; p += ra_points[i]; }
	*pts = p;
	return n;
}
#endif

/* ------------------------------------------------------------------------ */
/* memory card */
#define BLK_MAGIC 0x56484341u     /* "ACHV" */
#define BLK_OFF   0x200           /* our block: the file's 5th sector */
struct ra_block { uint32_t magic; uint16_t n, version; uint8_t bits[NBYTES]; uint32_t sum; };
#if ACH_SPLIT != 1
static const char* const path[2] = { "bu00:" PORT_FILE, "bu10:" PORT_FILE };
#endif
extern const uint8_t ach_icon[];  /* palette (32 bytes) + 16x16 4-bit icon (128) */
extern const uint8_t ach_file_title[];

struct ps_dirent { char name[20]; int attr; int size; void* next; int head; char sys[4]; };
int bios_open(const char* name, int mode);
int bios_lseek(int fd, int off, int whence);
int bios_read(int fd, void* buf, int n);
int bios_write(int fd, const void* buf, int n);
int bios_close(int fd);
void* bios_firstfile(const char* name, struct ps_dirent* d);
int bios_card_write(int port, int sector, const void* buf);

#if ACH_SPLIT == 2
extern uint8_t sec[0x80];
extern int rt_sector, rt_wait;
extern uint8_t reading;
uint32_t block_sum(const struct ra_block* b);
void make_block(void* buf);
#else
SHR uint8_t sec[0x80] __attribute__((aligned(4)));
SHR int rt_sector, rt_wait;
#ifndef CARD_SAFE
SHR uint8_t reading;                /* 1: the BIOS reads our sector into sec (card_tick) */
#endif

SHR uint32_t block_sum(const struct ra_block* b) {
	const uint8_t* p = (const uint8_t*)b;
	uint32_t s = 0x1234567u, i;
	for (i = 0; i < sizeof(*b) - 4; i++) s = (s << 5 | s >> 27) + p[i];
	return s;
}
SHR void make_block(void* buf) {
	struct ra_block* b = buf;
	memset(buf, 0, 0x80);
	b->magic = BLK_MAGIC; b->n = ra_nach; b->version = 1;
	memcpy(b->bits, bits, NBYTES);
	b->sum = block_sum(b);
}
#endif
#if ACH_SPLIT != 2
static int block_ok(const struct ra_block* b) {
#ifdef ACH_GROW                   /* (MSHvSF 1.2 --achhero) a set that appends achievements: a block of an older build (fewer,
                                     the same bit positions) is read too; the next write stores the new count */
	return b->magic == BLK_MAGIC && b->n && b->n <= ra_nach && b->version == 1 && b->sum == block_sum(b);
#else
	return b->magic == BLK_MAGIC && b->n == ra_nach && b->version == 1 && b->sum == block_sum(b);
#endif
}
#endif
#ifndef CARD_SAFE
#if ACH_SPLIT == 2
int block_merge(void);
#else
/* the unlocks of the block in sec join ours -> 0 no valid block, 1 it has all of ours, 2 we have some it has not */
SHR int block_merge(void) {
	uint32_t i;
	int r = 1;
	if (!block_ok((const struct ra_block*)sec)) return 0;
	for (i = 0; i < ra_nach; i++) {
		const uint32_t m = 1u << (i & 7);
		if (((const struct ra_block*)sec)->bits[i >> 3] & m) { bits[i >> 3] |= (uint8_t)m; ra_st[i] = ST_OFF; }
		else if (bits[i >> 3] & m) r = 2;
	}
	return r;
}
#endif
#endif
#if ACH_SPLIT != 1

/* the sector of our block, from the directory (the name is checked: firstfile's return value
   is not reliable on every BIOS) */
static void locate(void) {
	struct ps_dirent d;
	int k, i;
	ach_dbg.card_port = -1;
	for (k = 0; k < 2; k++) {
		memset(&d, 0, sizeof(d));
		bios_firstfile(path[k], &d);
		for (i = 0; PORT_FILE[i] && d.name[i] == PORT_FILE[i]; i++) ;
		if (PORT_FILE[i] || d.name[i] || d.head < 64 || d.head >= 1024 || (d.head & 63)) continue;
		ach_dbg.card_port = k ? 0x10 : 0x00; rt_sector = d.head + BLK_OFF / 0x80;
		return;
	}
}

/* no file on either card: make one */
#ifdef SYNC_ENTRY                 /* in XvSF's menu module, which is there when the main menu is */
void create(void);
#define SYM(x) #x
#define ASM_NUM(x) SYM(x)
__asm__(".globl create\ncreate = " ASM_NUM(SYNC_ENTRY) " + 8");      /* sync.c +0x10 */
const void* const ach_syncimp[] __attribute__((section(".keep.syncimp"))) = { ach_icon, ach_file_title };      /* what only the module uses */
#else
#define CREATE static
#include "ach_create.h"
#endif
#endif

/* what the player is told about saving: 1 saved (card_port 0 / 0x10), 2 no usable card (none, or not formatted),
   3 a card is there but our file could not be made (full).  On every main-menu visit; the first time it is not 1, a
   notice is queued (once per session).  Unsaved unlocks stay pending, so a card inserted later gets them. */
#if ACH_SPLIT == 2
extern uint8_t card_state, card_told;
void queue_card(void);
extern const char* const card_word[];
#else
SHR uint8_t card_state, card_told;
SHR void queue_card(void);
#endif
#if ACH_SPLIT != 1
static void card_status(void) {
	uint32_t i;
	if (ach_dbg.card_port >= 0) { card_state = 1; return; }
	card_state = 2;
#ifndef CARD_SIMPLE
	for (i = 0; i < 2; i++) {
		struct ps_dirent d;
		memset(&d, 0, sizeof(d));
		if (bios_firstfile(i ? "bu10:*" : "bu00:*", &d)) card_state = 3;   /* files there, ours could not be made */
	}
#endif
	for (i = 0; i < NBYTES; i++) if (bits[i]) ach_dbg.pending = 1;
	if (!card_told) { card_told = 1; queue_card(); }
}
static char card_saved[] = "SAVED ON MEMORY CARD 1";
#endif
#if ACH_SPLIT != 2
#ifdef CARD_SIMPLE                     /* (MSHvSF: no room to tell "full" from "none") */
SHR const char* const card_word[] = { "NO MEMORY CARD / CARD FULL" };
#else
SHR const char* const card_word[] = { "NO MEMORY CARD", "MEMORY CARD FULL" };
#endif
#endif
#if ACH_SPLIT != 1
static const char* card_text(void) {
	if (card_state == 1) { card_saved[21] = ach_dbg.card_port ? '2' : '1'; return card_saved; }
	return card_state >= 2 ? card_word[card_state - 2] : "";
}

#ifdef CARD_SAFE
/* CARD_SAFE (a port whose card work all runs where the game waits: MvC's menu module): unlocks on a card are never
   lost to a failed read, a cut write or a changed card.
     - two copies of the block: BLK_OFF and the sector after it, written one after the other;
     - the file is read and merged again before every write;
     - a file that is there but cannot be read is left alone and tried again (no write, no second file);
     - the BIOS finds files in the directory it read last: it reads it again (card_dir) for the next look when there is no
       file or it could not be read, and before a block that is not ours is written over (another card may be in). */
#define BLK_COPIES 2
void bios_new_card(void);           /* _new_card: the next access works on a card that was put in since the last one */
void bios_card_load(int port);      /* _card_load: the BIOS reads the directory of the card, queued */
static uint8_t dir_new;             /* card_tick had the directory read again: what is found now is what is on the card */
static void card_dir(int port) {
	bios_new_card();
	bios_card_load(port);
	rt_wait = 90;
}
static void card_again(int stale) {         /* after a look; no file: the slots in turn */
	static uint8_t slot = 0x10;
	if (ach_dbg.card_port < 0) card_dir(slot ^= 0x10);
	else if (stale) card_dir(ach_dbg.card_port);
}
enum { CARD_NONE, CARD_UNREAD, CARD_EMPTY, CARD_READ };   /* no file / read failed / no valid block / merged into bits */
static int card_merge(int k) {
	int t, c, r = CARD_NONE;
	for (t = 0; t < 3 && r <= CARD_UNREAD; t++) {
		const int fd = bios_open(path[k], 1);
		if (fd < 0) continue;
		r = CARD_EMPTY;
		for (c = 0; c < BLK_COPIES; c++) {
			const int at = BLK_OFF + 0x80 * c;
			const struct ra_block* b = (const struct ra_block*)sec;
			uint32_t i;
			bios_new_card();
			if (bios_lseek(fd, at, 0) != at || bios_read(fd, sec, 0x80) != 0x80) { if (r == CARD_EMPTY) r = CARD_UNREAD; continue; }
			if (!block_ok(b)) continue;
			for (i = 0; i < NBYTES; i++) bits[i] |= b->bits[i];
			r = CARD_READ;
		}
		bios_close(fd);
	}
	return r;
}
static int copy_next;               /* the copy the next write goes to */
static uint8_t copy_bits[NBYTES];   /* what the first copy was written with */
static void card_have(void) { uint32_t i; for (i = 0; i < ra_nach; i++) if (bit(i)) ra_st[i] = ST_OFF; }
/* where the file is now: read it if it was not there at the last look; make one only if neither card has it */
static void card_look(void) {
	const int was = ach_dbg.card_port, stale = ach_dbg.tries >= 3;
	locate();
	if (ach_dbg.card_port < 0 && ach_dbg.pending && card_merge(0) == CARD_NONE && card_merge(1) == CARD_NONE) { create(); locate(); }
	else if (ach_dbg.card_port >= 0 && ach_dbg.card_port != was) {
		if (card_merge(ach_dbg.card_port >> 4) != CARD_READ) ach_dbg.pending = 1;
		card_have(); copy_next = 0;
	}
	card_status();
	card_again(stale);
}
static void card_load(void) {
	static uint8_t had[NBYTES];         /* unlocks from before: those the cards do not have are still to be written (the
	                                       menu may have been left, and its module read anew, before that was done) */
	int r[2], k;
	uint32_t i;
	memcpy(had, bits, NBYTES);
	memset(bits, 0, NBYTES);
	for (k = 0; k < 2; k++) r[k] = card_merge(k);
	for (i = 0; i < NBYTES; i++) { if (had[i] & ~bits[i]) ach_dbg.pending = 1; bits[i] |= had[i]; }
	locate();
	if (ach_dbg.card_port < 0) {
		if (r[0] != CARD_NONE || r[1] != CARD_NONE) { card_again(0); return; }       /* read, but not in the directory: again later */
		create();
		locate();
	} else if (r[ach_dbg.card_port >> 4] <= CARD_UNREAD) { card_dir(ach_dbg.card_port); ach_dbg.card_port = -1; return; }
	if (ach_dbg.card_port < 0) ach_dbg.card_port = -2;
	card_status();
	card_have();
	ach_dbg.loaded = 1;
	card_again(0);
}
#else
/* the main menu (visit: it was not on the screen a frame ago).  The first time the card may be used: read the file of both
   slots, make one if none, and write a block that cannot be read (a cut write) anew.  Then: where is the file now; unlocks not
   saved yet get one.  What a card has that was not there at the last look is read by card_tick, as before every write (pending).
   The BIOS finds files in the directory it read last: it reads it again for the next look when there is no file, or when
   card_tick did not find our block where the file should be (another card) */
void bios_new_card(void);
void bios_card_load(int port);
static void card_look(int visit) {
	const int was = visit ? -1 : ach_dbg.card_port, stale = ach_dbg.tries >= 3;
	int k, found = 0;
	if (!ach_dbg.loaded) {
		for (k = 0; k < 2; k++) {
			const int fd = bios_open(path[k], 3);
			if (fd < 0) continue;
			found = 1;
			bios_lseek(fd, BLK_OFF, 0);
			if (bios_read(fd, sec, 0x80) == 0x80 && !block_merge()) {
				make_block(sec);
				bios_lseek(fd, BLK_OFF, 0);
				bios_write(fd, sec, 0x80);
			}
			bios_close(fd);
		}
		if (!found) create();
		ach_dbg.loaded = 1;
	}
	locate();
	if (ach_dbg.card_port < 0 && ach_dbg.pending) { create(); locate(); }
	if (ach_dbg.card_port >= 0 && ach_dbg.card_port != was) ach_dbg.pending = 1;
	ach_dbg.tries = reading = 0;
	card_status();
	k = ach_dbg.card_port;
	if (stale || k < 0) {
		if (k < 0) k = ach_dbg.frames >> 4 & 0x10;      /* the slots in turn */
		bios_new_card();
		bios_card_load(k);
		rt_wait = 90;
	}
}
#endif
#endif

/* once per frame: card work.  The blocking BIOS calls (directory, open, read, create) run only where the port
   says the game is idle (main menu): there the file is read once, and located again on every visit (a card may have
   been swapped).  An unlock elsewhere is written with the BIOS's queued sector write (returns at once) to the sector
   located at the last visit, unless the game itself may be using the card. */
#ifdef CARD_SAFE
#define CARD_RETRY() if (!ach_dbg.loaded && ++recheck >= 240 && !rt_wait) { recheck = 0; card_load(); ach_dbg.tries = 0; } else
#define CARD_LOOK() card_look()
#define CARD_IDLE() do {                                                                                                 \
		if (!idle_seen) {                                                                                                \
			if (rt_wait) break;                 /* (not while the BIOS is at the card) */                                \
			idle_seen = 1;                                                                                               \
			if (!ach_dbg.loaded) card_load();                                                                            \
			else CARD_LOOK();                                                                         \
			ach_dbg.tries = 0;                                                                                           \
		} else CARD_RETRY() if (ach_dbg.loaded && ++recheck >= 240 && !rt_wait) {     /* every 4 s at the main menu: a card inserted / pulled */ \
			recheck = 0;                                                                                                 \
			CARD_LOOK(); ach_dbg.tries = 0;                                                                              \
		}                                                                                                                \
	} while (0)
#else                                       /* a look on every visit and every 4 s: a card inserted / pulled (not while the BIOS has sec) */
#define CARD_IDLE() do {                                                          \
		const int visit = !idle_seen;                                             \
		idle_seen = 1;                                                            \
		if (visit || (++recheck >= 240 && !rt_wait)) { recheck = 0; card_look(visit); } \
	} while (0)
#endif
#if ACH_SPLIT == 2
extern int idle_seen;
extern uint16_t recheck;
void mod_idle(void) { CARD_IDLE(); }      /* module +0x18: the core calls it at the main menu (PORT_CARD_IDLE) */
#else
SHR int idle_seen;
SHR uint16_t recheck;
#if ACH_SPLIT == 1
/* the menu module (module.c, MOD_AT): +0 'ACHM', +4 words summed (from +0x10), +8 their sum, +0x10 page, +0x18 card idle.
   It is loaded with the main menu and overwritten by fights (and while the menu archive streams in it is incomplete):
   called only while the sum is right */
#define MOD_MAGIC 0x4d484341u
SHR int mod_ok(void) {
	const uint32_t* m = (const uint32_t*)MOD_AT;
	uint32_t s = 0, i;
	const uint32_t n = m[1];
	if (m[0] != MOD_MAGIC || n < 8 || n > MOD_WORDS) return 0;
	for (i = 4; i < n; i++) s += m[i];
	return s == m[2];
}
#endif
#ifndef CARD_SAFE
int bios_card_read(int port, int sector, void* buf);     /* _card_read: queued, returns at once */
void bios_new_card(void);           /* _new_card: the next access works on a card that was put in since the last one */
void bios_card_load(int port);      /* _card_load: the BIOS reads the directory of the card, queued */
__asm__(".section .text.cardread,\"ax\"\n.balign 4\n.set push\n.set noreorder\n.globl bios_card_read, bios_new_card, bios_card_load\n"
	"bios_card_load: addiu $t1, $zero, 0xAC\n	b 1f\n	addiu $t2, $zero, 0xA0\n"
	"bios_card_read: b 2f\n	addiu $t1, $zero, 0x4F\n"
	"bios_new_card: addiu $t1, $zero, 0x50\n2:	addiu $t2, $zero, 0xB0\n1:	jr $t2\n	nop\n.set pop\n.text\n");
#endif
static void card_tick(void) {
#ifndef CARD_SAFE
	int i;
#endif
	if (PORT_CARD_IDLE()) {
#if ACH_SPLIT
		if (mod_ok()) ((void (*)(void))(MOD_AT + 0x18))();
#else
		CARD_IDLE();
#endif
	} else idle_seen = 0;
#ifdef CARD_SAFE
	if (rt_wait) { rt_wait--; return; }
	if (!ach_dbg.pending || ach_dbg.card_port < 0 || rt_sector < 64 || ach_dbg.tries >= 3 || !PORT_CARD_SAFE()) return;
	if (!ach_dbg.loaded) return;
	{
		const int again = dir_new;
		int r;
		dir_new = 0;
		if (again) { locate(); copy_next = 0; if (ach_dbg.card_port < 0) return; }       /* (card_look makes a file) */
		r = card_merge(ach_dbg.card_port >> 4);
		if (r <= CARD_UNREAD) { rt_wait = 60; ach_dbg.tries++; return; }
		if (r == CARD_EMPTY && !again) { dir_new = 1; card_dir(ach_dbg.card_port); return; }
	}
	card_have();
	{ uint32_t i; for (i = 0; i < NBYTES; i++) if (copy_bits[i] != bits[i]) copy_next = 0; }      /* unlocked since the first copy: both again */
	memcpy(copy_bits, bits, NBYTES);
	make_block(sec);
	bios_new_card();
	ach_dbg.card_res = (int16_t)bios_card_write(ach_dbg.card_port, rt_sector + copy_next, sec);
	if (ach_dbg.card_res != 1) { rt_wait = 60; ach_dbg.tries++; return; }
	rt_wait = 60;                       /* the BIOS writes from sec over the next frames */
	if (++copy_next >= BLK_COPIES) { copy_next = 0; ach_dbg.pending = 0; }
#else
	/* A card may have been put in or changed since the last look.  So the card's block is read and merged on every visit of the
	   main menu, when the file turns up later (card_look), and before every write.  A sector that is not our block is not
	   written */
	if (rt_wait && --rt_wait) return;       /* (what was read is used in the frame the wait ends: the page shares sec) */
	if (!ach_dbg.pending || ach_dbg.card_port < 0 || ach_dbg.tries >= 3 || !PORT_CARD_SAFE()) return;
	if (!reading) {
		reading = 1;
		sec[0] = 0;                         /* no block of ours, unless the BIOS reads one */
		rt_wait = 30;                       /* frames for the BIOS to read the sector */
		bios_new_card();
		bios_card_read(ach_dbg.card_port, rt_sector, sec);
		return;
	}
	reading = 0;
	i = block_merge();
	if (i == 1) { ach_dbg.pending = 0; return; }        /* nothing the card does not have */
	if (!i) { ach_dbg.tries++; return; }
	make_block(sec);
	bios_new_card();
	ach_dbg.card_res = (int16_t)bios_card_write(ach_dbg.card_port, rt_sector, sec);
	rt_wait = 60;
	if (ach_dbg.card_res == 1) ach_dbg.pending = 0; else ach_dbg.tries++;
#endif
}
#endif

/* ------------------------------------------------------------------------ */
/* the unlock strip (popup.S; docs/ACHIEVEMENTS.md "Popup"): one at a time, straight into the finished picture.
   PORT_DISP_NEXT / PORT_DISP_NOW: the display areas (DISPENV) shown next and on screen; PORT_STRIP_ROW: its first row */
#define POP_FRAMES 120
#if ACH_SPLIT == 2
extern int page_open;
#else
#if ACH_SPLIT
SHR int page_open;
#else
static int page_open;
#endif
#ifndef PORT_DISP_NEXT                   /* (MvC: its resident core has the strip; this file is its menu module) */
#define PORT_DISP_NEXT() 0
#define PORT_DISP_NOW()  0
#define PORT_STRIP_ROW() 0
#endif
#define NQUEUE 8
static struct {
	uint8_t len, left, ch[42];              /* popup.S: 41 characters at most, "* " + 31 + " 100 PTS"; len 0 = no strip */
	uint8_t row, n, queue[NQUEUE];
#ifdef PORT_VCOUNT
	uint16_t t0;                            /* (XvSF: its menus show a new picture every second vblank) */
#else
	uint8_t frames;
#endif
} pop;
void popup_blit(const void* next, const void* now, int row, void* strip);
static void enqueue(uint32_t i) { if (pop.n < NQUEUE) pop.queue[pop.n++] = (uint8_t)i; }

SHR void queue_card(void) { enqueue(0xfe); }
static void popup_tick(void) {
	uint32_t r, k;
	k = PORT_POPUP_OK();
	if (!k) pop.n = 0;                       /* popups switched off: unlocks recorded as usual, their strips dropped */
	if (page_open || !k) { pop.len = 0; return; }
	if (!pop.len) {
		const uint32_t i = pop.queue[0];
		char *const l = (char*)pop.ch, *p, *e;
		if (!pop.n) return;
#ifdef PORT_NOTICE_OK
		if (i == 0xfe && !PORT_NOTICE_OK()) return;      /* the card notice: where the port can show it */
#endif
		pop.n--;
		for (k = 1; k < NQUEUE; k++) pop.queue[k - 1] = pop.queue[k];
		if (i >= 0xfe) {                         /* the memory-card notice: at the main menu (card_status), after an unlock */
#ifdef CARD_SIMPLE
			e = p = cat(l, "ACHIEVEMENTS NOT SAVED NO CARD OR FULL");
#else
			e = p = cat(cat(l, "ACHIEVEMENTS NOT SAVED "), card_word[card_state - 2]);
#endif
		} else {
			l[0] = (char)('Z' + 1 + 0x80); l[1] = ' ';
			e = unpack(l + 2, RA_TITLE(i), 0);
			*e = ' ';
			p = cat(fmt_num(e + 1, ra_points[i]), " PTS");
#ifndef CARD_SIMPLE
			if (card_state >= 2 && !pop.n) enqueue(0xff);      /* not on a card: said once after the last strip */
#endif
		}
		pop.len = (uint8_t)(p - l);
		for (; p > l; ) {                        /* popfont.py: 0-9, A-Z, the cup, a space; 0x80 = gold */
			uint32_t c = (uint8_t)*--p;
			if (c == ' ') c = 'Z' + 2;
			if (c <= '9') c += 'A' - '0' - 10;
			*p = (char)((c - 'A' + 10) | (p >= e) << 7);
		}
		pop.row = 0xff;
#ifdef PORT_VCOUNT
		pop.t0 = PORT_VCOUNT();
#else
		pop.frames = POP_FRAMES;
#endif
		PORT_SFX_UNLOCK();
	}
#ifdef PORT_VCOUNT
	if ((uint16_t)(PORT_VCOUNT() - pop.t0) >= POP_FRAMES) { pop.len = 0; return; }
#else
	if (!pop.frames--) { pop.len = 0; return; }
#endif
	r = PORT_STRIP_ROW();
	if (r != pop.row) { pop.row = (uint8_t)r; pop.left = pop.len; }  /* new, or the HUD changed under it: written again */
	popup_blit(PORT_DISP_NEXT(), PORT_DISP_NOW(), (int)r, &pop);
}

/* ------------------------------------------------------------------------ */
#ifndef NACH_SET                         /* achbuild.py: the set's size */
#define NACH_SET NACH_MAX
#endif
static uint8_t out[NACH_SET + 1];
/* the evaluation, where the game waits anyway (port: before its GPU / vblank wait) */
void ach_idle(ACH_IDLE_ARGS) {
	uint32_t n, k;
#ifndef ACH_NOCOST
	uint16_t t = *(volatile uint16_t*)0x1F801110u;
#endif
	if (WD_OFF()) { PORT_IDLE_PREV(); return; }
#ifndef ACH_NOWD
	wd_step();
#endif
#ifdef ACH_COSTX
	{ int r; for (r = 1; r < ACH_COSTX; r++) { port_derive(); ra_eval_frame(out); } }
#endif
	ach_dbg.frames++;
#if defined(ACH_DIAG) && ACH_DIAG == 1
	(void)k; PORT_IDLE_PREV(); return;      /* bisect 1: runtime copied, hooks in, nothing runs (no card code at all) */
#endif
	port_derive();
	n = ra_eval_frame(out);
	if (ach_dbg.force) { out[n++] = ach_dbg.force - 1; ach_dbg.force = 0; }    /* test aid: unlock one */
	for (k = 0; k < n; k++) {
		const uint32_t i = out[k];
		bits[i >> 3] |= (uint8_t)(1u << (i & 7)); ra_st[i] = ST_OFF;
		enqueue(i);
		ach_dbg.pending = 1; ach_dbg.tries = 0; ach_dbg.last = (uint8_t)i;
	}
#if !defined(ACH_DIAG) || ACH_DIAG >= 3
	card_tick();
#endif
#ifndef ACH_NOCOST
	t = (uint16_t)(*(volatile uint16_t*)0x1F801110u - t);
	ach_dbg.cost = t;
	if (t > ach_dbg.cost_max) ach_dbg.cost_max = t;
#endif
#ifdef PORT_IDLE_EXTRA
	PORT_IDLE_EXTRA();                  /* port: work that needs this point of the frame (XvSF: the page) */
#endif
	PORT_IDLE_PREV();
	/* the GPU is done with the picture that is shown next: the strip goes on top of it */
#ifndef ACH_NOCOST
	t = *(volatile uint16_t*)0x1F801110u;
#endif
#if !defined(ACH_DIAG) || ACH_DIAG >= 2
	popup_tick();
#endif
#ifndef ACH_NOCOST
	t = (uint16_t)(*(volatile uint16_t*)0x1F801110u - t);
	ach_dbg.pcost = t;
	if (t > ach_dbg.pcost_max) ach_dbg.pcost_max = t;
#endif
}

/* where the game starts building a frame (port: after its OT clear) */
void ach_frame(ACH_FRAME_ARGS) {
	if (WD_OFF()) { PORT_FRAME_PREV(); return; }
#ifdef PORT_FRAME_EXTRA
	PORT_FRAME_EXTRA();                 /* port: per-frame work before the game's (XvSF: patch the menu overlay in RAM) */
#endif
	PORT_FRAME_PREV();
#ifdef ACH_GDIAG
	gdiag_draw();
#endif
#ifdef ACH_DIAG
	{	/* bisect builds: status line top left: build, our frame count, card port + 3 */
		char l[40], *p = cat(l, "ACH D"); p = fmt_num(p, ACH_DIAG); p = cat(p, " F"); p = fmt_num(p, ach_dbg.frames);
		p = cat(p, " C"); p = fmt_num(p, (uint32_t)(ach_dbg.card_port + 3)); (void)p;
		PORT_TEXT(l, PAGE_X, PAGE_Y, PORT_COL_HEAD);
	}
#endif
}
#endif

/* ------------------------------------------------------------------------ */
/* the page: header, PAGE_ROWS titles, the selected one's state, points and description */
#if ACH_SPLIT == 1
/* (core) the module's page (+0x10) while the module is whole; else the page closes (the port goes back to its menu) */
int ach_page(void) {
	if (!mod_ok()) { page_open = 0; return 0; }
	return ((int (*)(void))(MOD_AT + 0x10))();
}
/* what only the module uses from the core (kept through the core's --gc-sections; mshach.py links the module to them) */
const void* const ach_modimp[] __attribute__((section(".keep.modimp"))) = {
	bit, &card_state, &card_told, card_word, port_text, queue_card, &ra_total_points, &recheck };
#else
#if ACH_SPLIT == 2
#define ach_page mod_page                   /* (module +0x10; the core's ach_page calls it) */
#endif
#ifdef PAGE_CACHE
/* cached variant (XvSF: its page is drawn in the text routine's direct mode, so a frame costs more than a
   vblank): the lines are composed only when the selection, the scroll position or the count change; the pad is
   read on every call with our own edge detection (no press is lost however long the frame takes) and held
   directions repeat by the vblank counter (PORT_VCOUNT): PAGE_REP_FIRST, then every PAGE_REP_NEXT vblanks. */
static int sel, top;
static struct {
	int16_t sel, top, n, ok;
	uint16_t held, rep_at;
	char head[48], rows[PAGE_ROWS][PAGE_COLS + 1], title[72], stat[24], desc[PAGE_DESC][72];
	uint8_t col[PAGE_ROWS];
} pc __attribute__((section(".bdat")));       /* image B (region A is full) */
#define PC_DIRS (PORT_B_UP | PORT_B_DOWN | PORT_B_LEFT | PORT_B_RIGHT)
static uint16_t page_input(void) {
	const uint16_t held = PORT_PAD_HELD(), now = PORT_VCOUNT();
	const uint16_t nw = (uint16_t)(held & ~pc.held);
	pc.held = held;
	if (nw & PC_DIRS) { pc.rep_at = (uint16_t)(now + PAGE_REP_FIRST); return nw; }
	if ((held & PC_DIRS) && (int16_t)(now - pc.rep_at) >= 0) {
		pc.rep_at = (uint16_t)(now + PAGE_REP_NEXT);
		return (uint16_t)(nw | (held & (held & (PORT_B_UP | PORT_B_DOWN) ? (PORT_B_UP | PORT_B_DOWN) : PC_DIRS)));
	}
	return nw;
}
static void page_compose(uint32_t n, uint32_t pts) {
	char desc[200];
	const char* d;
	uint32_t i;
	char* p = cat(pc.head, "ACHIEVEMENTS "); p = fmt_num(p, n); p = cat(p, "/"); p = fmt_num(p, ra_nach);
	p = cat(p, "  "); p = fmt_num(p, pts); p = cat(p, "/"); p = fmt_num(p, ra_total_points); cat(p, " PTS");
	for (i = 0; i < PAGE_ROWS; i++) {
		const uint32_t j = top + i;
		pc.rows[i][0] = 0;
		if (j >= ra_nach) continue;
		p = cat(pc.rows[i], j == (uint32_t)sel ? ">" : " ");
		p = cat(p, bit(j) ? "+" : " ");
		unpack(desc, RA_TITLE(j), 0);
		desc[PAGE_COLS - 2] = 0;
		cat(p, desc);
		pc.col[i] = (uint8_t)(j == (uint32_t)sel ? PORT_COL_SEL : bit(j) ? PORT_COL_ON : PORT_COL_OFF);
	}
	unpack(pc.title, RA_TITLE(sel), 0);
	p = cat(pc.stat, bit(sel) ? "UNLOCKED  " : "LOCKED  ");
	p = fmt_num(p, ra_points[sel]); cat(p, ra_points[sel] == 1 ? " PT" : " PTS");
	unpack_desc(desc, RA_DESC(sel), 0);
	d = desc;
	for (i = 0; i < PAGE_DESC; i++) {
		char* q = pc.desc[i];
		while (*d && *d != '\n') *q++ = *d++;
		*q = 0;
		if (*d == '\n') d++;
	}
	pc.sel = (int16_t)sel; pc.top = (int16_t)top; pc.n = (int16_t)n; pc.ok = 1;
}
int ach_page(void) {
	uint32_t pts, n, i;
	uint16_t pad;
	if (WD_OFF()) return 0;
	if (!page_open) { page_open = 1; sel = top = 0; pc.ok = 0; pc.held = PORT_PAD_HELD(); PORT_SFX_CONFIRM(); }
	pad = page_input();
	if (pad & PORT_B_BACK) { page_open = 0; PORT_SFX_CANCEL(); return 0; }
	{
		int s = sel;
		if (pad & PORT_B_UP) s = s > 0 ? s - 1 : ra_nach - 1;
		if (pad & PORT_B_DOWN) s = s < ra_nach - 1 ? s + 1 : 0;
		if (pad & PORT_B_LEFT) s = s >= PAGE_ROWS ? s - PAGE_ROWS : 0;
		if (pad & PORT_B_RIGHT) s = s + PAGE_ROWS < ra_nach ? s + PAGE_ROWS : ra_nach - 1;
		if (s != sel) {
			sel = s;
			if (sel < top) top = sel;
			if (sel >= top + PAGE_ROWS) top = sel - PAGE_ROWS + 1;
			PORT_SFX_CURSOR();
		}
	}
	n = unlocked(&pts);
	if (!pc.ok || pc.sel != sel || pc.top != top || pc.n != (int16_t)n) page_compose(n, pts);
	PORT_TEXT(pc.head, PAGE_X, PAGE_Y, PORT_COL_HEAD);
	PORT_TEXT(card_text(), PAGE_X, PAGE_Y + PAGE_LINE, card_state >= 2 ? PORT_COL_OFF : PORT_COL_ON);
	for (i = 0; i < PAGE_ROWS; i++)
		if (pc.rows[i][0]) PORT_TEXT(pc.rows[i], PAGE_X, PAGE_Y + PAGE_LINE * (2 + i), pc.col[i]);
	PORT_TEXT(pc.title, PAGE_X, PAGE_Y + PAGE_LINE * (3 + PAGE_ROWS), PORT_COL_SEL);
	PORT_TEXT(pc.stat, PAGE_X, PAGE_Y + PAGE_LINE * (4 + PAGE_ROWS), bit(sel) ? PORT_COL_ON : PORT_COL_OFF);
	for (i = 0; i < PAGE_DESC && pc.desc[i][0]; i++)
		PORT_TEXT(pc.desc[i], PAGE_X, PAGE_Y + PAGE_LINE * (5 + PAGE_ROWS + i), PORT_COL_HEAD);
	return 1;
}
#else
static int sel, top;
#ifdef PORT_B_SYNC
#include "ach_sync.h"
#endif
/* returns 1 while open, 0 when the player leaves (the port goes back to its menu) */
int ach_page(void) {
	char line[64], desc[200];
	uint32_t pts, n, i;
	if (WD_OFF()) return 0;
#ifdef ACH_GDIAG_NOPAGE
	return 0;                           /* guard diagnostic build without room for the page (MSHvSF) */
#endif
#ifdef PORT_PAD_HELD
	/* our own edge detection, read on every call, held directions repeat by the vblank counter (PAGE_REP_FIRST, then
	   every PAGE_REP_NEXT): no press is lost however slow the frame */
	static uint16_t held, rep_at;
	uint16_t pad;
	{
		const uint16_t h = PORT_PAD_HELD(), now = PORT_VCOUNT(), dirs = PORT_B_UP | PORT_B_DOWN | PORT_B_LEFT | PORT_B_RIGHT;
		if (!page_open) held = h;
		pad = (uint16_t)(h & ~held); held = h;
		if (pad & dirs) rep_at = (uint16_t)(now + PAGE_REP_FIRST);
		else if ((h & dirs) && (int16_t)(now - rep_at) >= 0) {
			rep_at = (uint16_t)(now + PAGE_REP_NEXT);
			pad |= (uint16_t)(h & ((h & (PORT_B_UP | PORT_B_DOWN)) ? (PORT_B_UP | PORT_B_DOWN) : dirs));
		}
	}
#else
	uint16_t pad = PORT_PAD_NEW();
#endif
	const char* d;
	if (!page_open) { page_open = 1; sel = top = 0; PORT_SFX_CONFIRM(); }
#ifdef PORT_B_SYNC
	if (sync_on.on || (pad & PORT_B_SYNC)) {
		if (sync_view(pad, bits, ra_nach)) return 1;
		pad = 0;                            /* the press that closed the code does not close the page */
	}
#endif
	if (pad & PORT_B_BACK) { page_open = 0; PORT_SFX_CANCEL(); return 0; }
	{
		int s = sel;
		if (pad & PORT_B_UP) s = s > 0 ? s - 1 : ra_nach - 1;
		if (pad & PORT_B_DOWN) s = s < ra_nach - 1 ? s + 1 : 0;
		if (pad & PORT_B_LEFT) s = s >= PAGE_ROWS ? s - PAGE_ROWS : 0;
		if (pad & PORT_B_RIGHT) s = s + PAGE_ROWS < ra_nach ? s + PAGE_ROWS : ra_nach - 1;
		if (s != sel) {
			sel = s;
			if (sel < top) top = sel;
			if (sel >= top + PAGE_ROWS) top = sel - PAGE_ROWS + 1;
			PORT_SFX_CURSOR();
		}
	}
	n = unlocked(&pts);
#ifndef PAGE_COLS
#define PAGE_COLS 64
#endif
#ifndef PORT_COL_SEL
#define PORT_COL_SEL 0xffff                 /* (none: the row's own colour) */
#endif
	{
		char* p = cat(line, "ACHIEVEMENTS "); p = fmt_num(p, n); p = cat(p, "/"); p = fmt_num(p, ra_nach);
		p = cat(p, "  "); p = fmt_num(p, pts); p = cat(p, "/"); p = fmt_num(p, ra_total_points); cat(p, " PTS");
		PORT_TEXT(line, PAGE_X, PAGE_Y, PORT_COL_HEAD);
#ifdef PORT_B_SYNC
		PORT_TEXT("SQUARE: SYNC", SYNC_HINT_X, PAGE_Y + PAGE_LINE, SYNC_COL);
#endif
		PORT_TEXT(card_text(), PAGE_X, PAGE_Y + PAGE_LINE, card_state >= 2 ? PORT_COL_OFF : PORT_COL_ON);
	}
	for (i = 0; i < PAGE_ROWS && top + i < ra_nach; i++) {
		const uint32_t j = top + i;
		int col = bit(j) ? PORT_COL_ON : PORT_COL_OFF;
		char* p = cat(line, j == (uint32_t)sel ? ">" : " ");
		p = cat(p, bit(j) ? "+" : " ");
		unpack(desc, RA_TITLE(j), 0);
		desc[PAGE_COLS - 2] = 0;                   /* the list shows what fits; the info part the whole title */
		cat(p, desc);
		if (j == (uint32_t)sel && PORT_COL_SEL != 0xffff) col = PORT_COL_SEL;
		PORT_TEXT(line, PAGE_X, PAGE_Y + PAGE_LINE * (2 + i), col);
	}
#ifdef PAGE_INFO_TITLE
	unpack(line, RA_TITLE(sel), 0);
	PORT_TEXT(line, PAGE_X, PAGE_Y + PAGE_LINE * (3 + PAGE_ROWS), PORT_COL_SEL != 0xffff ? PORT_COL_SEL : PORT_COL_HEAD);
#define INFO_K (4 + PAGE_ROWS)
#else
#define INFO_K (3 + PAGE_ROWS)
#endif
	{
		char* p = cat(line, bit(sel) ? "UNLOCKED  " : "LOCKED  ");
		p = fmt_num(p, ra_points[sel]); cat(p, ra_points[sel] == 1 ? " PT" : " PTS");
		PORT_TEXT(line, PAGE_X, PAGE_Y + PAGE_LINE * INFO_K, bit(sel) ? PORT_COL_ON : PORT_COL_OFF);
	}
	unpack_desc(desc, RA_DESC(sel), 0);
	d = desc;
	for (i = 0; i < PAGE_DESC && *d; i++) {
		char* q = line;
		while (*d && *d != '\n') *q++ = *d++;
		*q = 0;
		if (*d == '\n') d++;
		PORT_TEXT(line, PAGE_X, PAGE_Y + PAGE_LINE * (INFO_K + 1 + i), PORT_COL_HEAD);
	}
	return 1;
}

#endif
#endif

#if ACH_SPLIT != 2
int ach_is_open(void) { return page_open; }
#endif
