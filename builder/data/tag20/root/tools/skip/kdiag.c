/* kdiag.c: diagnostic build (mktagdisc --kdiag, in place of the START skip): which kernel RAM does the boot path
   (BIOS, PSIO MidBoot, ...) use?  Range 0x80007600-0x80010000 (minus our own code at BASE..0x80008000), in 256-byte
   blocks.
     at pc0 (kdiag_boot, called by the boot copy before the game starts): blocks with any nonzero word are noted
     ("N"); all-zero blocks are filled with a pattern (address ^ 0x5a5aa5a5).
     in the game (hook on the per-frame dispatch, 0x800421ad == 1: select screen, fights): every second the filled
     blocks are compared ("W" = a filled block was written since), and two lines are drawn at the top of the screen,
     paging through the spans every three seconds:  N k/n aaaa-bbbb aaaa-bbbb  /  W k/n aaaa-bbbb aaaa-bbbb
     (addresses are the low 16 bits of 0x8000xxxx; "W 0/0" = nothing written). */
#include <stdint.h>
#define LO      0x80007600u
#define HI      0x80010000u
#define NBLK    ((HI - LO) / 256)
#define GAME_FN 0x80028dc8u
#define TEXT_FN 0x8002d79cu
#define VCOUNT  0x800220c8u
typedef void (*f_text)(const char*, int, int, int, int, int);

struct dv { uint8_t nz[(NBLK + 7) / 8], filled[(NBLK + 7) / 8], wr[(NBLK + 7) / 8]; uint16_t t; };
struct dv D;
extern char __base[];                                 /* our own code starts here (linker) */

static int get(const uint8_t* m, int i) { return m[i >> 3] >> (i & 7) & 1; }
static void set(uint8_t* m, int i) { m[i >> 3] |= (uint8_t)(1 << (i & 7)); }
static uint32_t pat(uint32_t a) { return a ^ 0x5a5aa5a5u; }

void kdiag_boot(void) {
	int i, k;
	for (i = 0; i < (int)NBLK; i++) {
		volatile uint32_t* p = (volatile uint32_t*)(LO + 256 * i);
		uint32_t any = 0;
		if ((uint32_t)p >= (uint32_t)__base && (uint32_t)p < 0x80008000u) continue;   /* ours */
		for (k = 0; k < 64; k++) any |= p[k];
		if (any) { set(D.nz, i); continue; }
		for (k = 0; k < 64; k++) p[k] = pat((uint32_t)&p[k]);
		set(D.filled, i);
	}
}

static char* hex4(char* p, uint32_t v) {
	int s;
	for (s = 12; s >= 0; s -= 4) { const uint32_t d = v >> s & 15; *p++ = (char)(d < 10 ? '0' + d : 'A' + d - 10); }
	return p;
}
/* line: tag k/n then up to two spans of the map starting at span index first */
static void line(char* out, char tag, const uint8_t* m, int page) {
	int i = 0, n = 0, shown = 0, s;
	char* p = out;
	int spans[2][2];
	while (i < (int)NBLK) {                              /* count spans, keep the two of this page */
		if (!get(m, i)) { i++; continue; }
		s = i; while (i < (int)NBLK && get(m, i)) i++;
		if (n >= 2 * page && shown < 2) { spans[shown][0] = s; spans[shown][1] = i; shown++; }
		n++;
	}
	*p++ = tag; *p++ = ' ';
	*p++ = (char)('0' + (n ? page + 1 : 0) % 10); *p++ = '/'; *p++ = (char)('0' + ((n + 1) / 2) % 10);
	for (s = 0; s < shown; s++) {
		*p++ = ' '; p = hex4(p, (LO + 256 * spans[s][0]) & 0xffff); *p++ = '-'; p = hex4(p, (LO + 256 * spans[s][1] - 1) & 0xffff);
	}
	*p = 0;
}
static int pages(const uint8_t* m) {
	int i = 0, n = 0;
	while (i < (int)NBLK) { if (!get(m, i)) { i++; continue; } while (i < (int)NBLK && get(m, i)) i++; n++; }
	return (n + 1) / 2;
}

static void tick(void) {
	char a[40], b[40];
	const uint32_t vc = *(volatile uint16_t*)VCOUNT;
	int pa, pb;
	if ((uint16_t)(vc - D.t) >= 60) {
		int i, k;
		D.t = (uint16_t)vc;
		for (i = 0; i < (int)NBLK; i++) {
			const volatile uint32_t* p = (const volatile uint32_t*)(LO + 256 * i);
			if (!get(D.filled, i) || get(D.wr, i)) continue;
			for (k = 0; k < 64; k++) if (p[k] != pat((uint32_t)&p[k])) { set(D.wr, i); break; }
		}
	}
	pa = pages(D.nz); pb = pages(D.wr);
	line(a, 'N', D.nz, pa ? (int)(vc / 180 % pa) : 0);
	line(b, 'W', D.wr, pb ? (int)(vc / 180 % pb) : 0);
	((f_text)TEXT_FN)(a, 0x60, 0x70, 8, 0x10, 1);
	((f_text)TEXT_FN)(b, 0x60, 0x7c, 8, 0x10, 1);
}

void skip_entry(void) {
	tick();
	((void (*)(void))GAME_FN)();
}
