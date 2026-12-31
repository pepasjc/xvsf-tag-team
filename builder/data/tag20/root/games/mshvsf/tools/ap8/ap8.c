/* 8 MB battle loader of the MSHvSF tag hack ("ap8"), linked into the same blob as the 2 MB loader (tools/tagload).
 *
 * The resident glue (tools/tagload/glue.S, unchanged) reads the blob into the sprite decode arena each battle and
 * calls its entry with the stock loader's list; the ap8 build links the entry to ap8_main instead of tl_main:
 *
 *   ap8_main(list):  no 8 MB (probe, once per boot) or not a tag fight  ->  tl_main(list): exactly the 2 MB path.
 *                    8 MB: every listed character FULL from upper RAM, stock RLE sprites, nothing in the 2 MB area.
 *
 * Upper RAM (0x80200000-0x80800000):
 *   UP + 0          cache header (magic, tick, NCS slot records)
 *   WORK + s * WA   per list slot s: header + sec1 (code/data, relocated) + sec2 (kind-6 set) of PLxx_10.A0
 *   CACHE + k * CS  cache slot k: [PLxx_10.A0 + relocation table][SP_PLxx.DSP][HLPxx.SE], pristine disc bytes.
 *                   The sprite file is registered IN PLACE (the game only reads it); sound comes from the slot too.
 * A cache slot is reused when its key (character, disc position + size of the A0 file and of the sprite file)
 * matches and the word sum of each part still matches the sum taken when it was read; else the part is read again.
 * The first call of a boot (tl_dbg[12] == 0: the EXE image was just loaded) wipes the header: upper RAM survives a
 * reset / core reload on some machines (MiSTer) and may hold another build's data.
 *
 * Sound: every character gets its own character bank as in the 2 MB build (tools/snd/snd.c); level files are read
 * into SND_SCRATCH.  The cached helper bank (HLPxx.SE) is only the fallback when the sound module is absent.
 *
 * tl_dbg (glue.S): [0] 1 loaded, [1] [2] 0x99 (stock RLE everywhere), [3] probe 0 not yet / 1 no 8 MB / 2 8 MB,
 *   [4..7] UPEND marker = end of the used cache, [12] boot flag, [13] OPTION "ARCADE FRAMES" (1 = on, set with
 *   [15] = 8 MB present by the probe; ap8menu.S probes at the first main-menu frame).  Cache hits / reads: header.
 */
typedef unsigned int u32;
typedef unsigned short u16;
typedef short s16;
typedef unsigned char u8;

/* ---- shared with tagload.c (same layout; mkap8.py passes NT from tagload.c, mktag.py checks the record size) ---- */
struct fent { u32 msf, size; };
#ifndef NT
#error "NT (tagload.c sprite tiers) not given"
#endif
struct chr {
    struct fent a0;
    u32 a0size;
    u32 codefp[2];
    u16 forb_lo, forb_hi;
    struct fent t[NT - 1];
    u16 cost[NT + (NT & 1)];
};
_Static_assert(sizeof(struct chr) == 24 + 8 * (NT - 1) + 2 * (NT + (NT & 1)), "struct chr differs from tagload.c");
struct dir {
    u32 magic;
    u32 strong_size;
    struct chr c[0x17];
};
extern struct dir tl_dir;
extern u8 tl_dbg[16];
extern void flushcache(void);
extern int tl_main(signed char *list);
extern void snd_reset(void);                    /* tools/snd/snd.c: full sound bank for every character */
extern void snd_plan(signed char *list);
extern u32 snd_stash(int s, u32 dflt);
extern int snd_load(int s, int c, u8 *sec3, u8 *scratch);
/* 8 MB voice streaming (tools/ap8/s8: engine + battle sound, a binary read from the disc into upper RAM) */
#include "s8/s8.h"
#include "s8/list8.h"                           /* (2.0 load time) the battle's files as one list of reads */
#include "../tagload/defer.h"
#include "../tagload/rdz.h"
#ifndef SND_NL
#define SND_NL 36
#endif
struct schr_ { u8 lv[10 * SND_NL]; u16 stash; u16 pad; };          /* tools/snd/snd.c struct schr (SND_NL: mkap8.py) */
extern struct { u32 magic; u32 hook[30]; struct schr_ c[0x18]; } snd_dir;
struct s8dir tl8_snd __attribute__((section(".dir8"))) = { 0x44384e53 };
#define SND_SCRATCH ((u8 *)0x800f0000u)         /* level files (< 0x18000): the 2 MB character area is unused in 8 MB fights */

#define SLOT0_BASE   0x800bc000u
#define FTAB         ((u32 *)0x800247dcu)
#ifndef FT_SPARE
#define FT_SPARE 0x10f
#endif
#define SPARE        FT_SPARE
#define INIT_TAB     ((u32 *)0x800650e4u)
#define SPU_STASH    ((u32 *)0x800650d4u)
typedef int  (*rd_t)(int idx, void *dst);
typedef void (*snd_t)(int bank, void *src, int size);
typedef int  (*stash_t)(int set, void *src, int kind, int size, u32 spu);
typedef void (*reg_t)(int slot, void *dsp, int zero);
typedef void (*init_t)(int delta, u32 base0);
#define RD    ((rd_t)0x80024554)
#define SND   ((snd_t)0x8007ae24)
#define STASH ((stash_t)0x8008006c)
#define REG   ((reg_t)0x8007fddc)
#define KANJI ((void (*)(void *))0x8002a244)     /* char 0: KANJI.TEX after its sprites (stock 0x8002a564) */
#define POOLRESET ((void (*)(void))0x80020fbc)
#define POOLINIT  ((void (*)(void *, u32))0x80020fe4)
#define POOL_END  0x800bbfd8u
#define POOL_CAP  16384u

/* ---- upper RAM layout.  The cache slot geometry comes from tl8_dir (mkap8.py sizes it for the files on the disc and
 * checks every file against it); the defaults are the stock-file geometry. ---- */
#define UP        0x80200000u
#define WA        0x1c000u                      /* header + sec1 + sec2 of the biggest A0 is 0x19dc4, + frame-id table */
#ifdef UPPER                                    /* mkap8.py --l2g: this file is at CODE8, after the WORK slots (up8.S) */
#define CACHE     (CODE8 + 0x3000u)
_Static_assert(CODE8 == UP + 0x1000u + 4 * WA, "CODE8 is not behind the WORK slots");
#else
#define CACHE     (UP + 0x1000u + 4 * WA)
#endif
#define WORK      (UP + 0x1000u)
#ifdef WORK2
/* (GitHub #23, mkap8 --work2) Emulators that cache recompiled blocks (SwanStation / DuckStation Recompiler and
 * CachedInterpreter) do not see writes above 2 MB as code changes: a character copied into an upper-RAM WORK slot that
 * ran ANOTHER character's code earlier in the boot executed the old blocks (its init registered the old character ->
 * NULL routine in the game's table 0x80078d70 -> CPU exception at the next battle).  Real hardware flushes its I-cache.
 * So a WORK slot keeps one character per boot: the slot's owner (UPOWN, upper RAM, wiped with the cache header at the
 * first battle of a boot) is reused as before; any other character goes to a slot in the 2 MB character area (W2),
 * where the emulators see the writes.  Upper slots stay first choice because the post-boss scene is loaded by the stock
 * loader into the 2 MB character area while the human team's code still runs (ARCADE keeps the human team in upper
 * RAM from its first battle).  The game does not write 0x800bc000-0x80200000 between a battle load and the battle's
 * end in 8 MB mode (work/regress/msh8/map10.py); the W2 slots avoid KANJI_AT (0x800c0000-0x800e8000) and SND_SCRATCH
 * (0x800f0000-0x80108000).
 * After the last fight of BATTLE / HERO BATTLE the game loads the winner's partner whole over the other side's 2 MB slot
 * (0x801448e4 when side 1 wins, 0x800bbfe4 when side 2 wins, up to 0x91000 bytes) and a file at 0x801cd1e4-0x801f7e6c, while
 * the winner's code runs on, whichever of the two he is.  So side 1 (s = 0, 1: the fighter, the partner) lies below the first
 * place, side 2 (s = 2, 3) behind the second.  Until 2.0 the winner's code could be overwritten and the game stopped. */
#define UPOWN     ((u32 *)(UP + 0x800u))        /* char + 1 last copied to upper WORK slot s this boot (0 = never) */
#define W2(s)     (0x8010c000u + (s) * WA + ((s) & 2) * 0x8000u)
_Static_assert((u32)SND_SCRATCH + 0x18000u <= W2(0) && W2(1) + WA <= 0x801448e4u, "W2, side 1");
_Static_assert(0x800bbfe4u + 0x91000u <= W2(2) && W2(3) + WA <= 0x801cd1e4u, "W2, side 2");
#endif
#define C_A0      0u                            /* cap 0x32000: A0 + table (max 202672 B) */
#define NCSMAX    16
#define KANJI_AT  0x800c0000u                   /* char 0's KANJI.TEX: the 2 MB character area is free in this mode */
#define MAGIC     0x4143534du                   /* 'MSCA' */
#define RAM_SIZE  (*(volatile u32 *)0x1f801060)

/* restored content (games/mshvsf/tools/ap/build8.py): per file character a sprite file and an animation patch */
struct a8ent { struct fent dsp, ap8; };
struct dir8 {
    u32 magic;                                  /* 'AP8D' */
    u32 cs, c_dsp, c_hlp, c_ap8, ncs;           /* cache slot size, part offsets in a slot, slot count */
    u32 on;                                     /* restored content used (0: stock files everywhere) */
    struct a8ent c[0x17];
    struct fent a0[0x17];                       /* tl_dir's A0 entries: the VS sequence cannot see the blob */
    struct fent blk[0x17];                      /* (1.2) per character: one block = its cache record (mkap8.py add_content) */
    struct pk8 {                                /* (2.0) the block: see take() */
        u16 n1, n2, soff1, soff2;               /* sectors of the two streams, where they start in them */
        u16 head, tail;                         /* the sprite file's sectors in the first stream, in the second */
        u32 dlen1, dlen2;                       /* bytes they decode to */
        u32 a0sum, dspsum, headsum, ap8sum, sn8sum;     /* word sums of the parts */
    } pk[0x17];
};
_Static_assert(sizeof(struct dir8) == 28 + 0x17 * 72, "struct dir8 != mkap8.py add_content");
struct dir8 tl8_dir __attribute__((section(".dir8"))) = { 0x44385041, 0xb1000, 0x32000, 0xab000, 0xb0000, 8, 0 };
#define CS     (tl8_dir.cs)
#define C_DSP  (tl8_dir.c_dsp)
#define C_HLP  (tl8_dir.c_hlp)
#define C_AP8  (tl8_dir.c_ap8)
#define NCS    ((int)tl8_dir.ncs)
#define UPEND  (CACHE + NCS * CS)

struct cslot {
    u32 c;                                      /* char id + 1 (0 = empty) */
    u32 a0msf, a0n, dspmsf, dspn, hlpmsf, hlpn; /* key: disc positions + sizes (hlpn 0: no sound part; enum below) */
    u32 a0sum, dspsum, hlpsum;
    u32 used;                                   /* tick of the last battle that used it */
    u32 ap8msf, ap8n, ap8sum;                   /* animation patch (ap8n 0: none) */
    u32 sn8msf, sn8n, sn8sum;                   /* voice streaming file (.SN8, snd8.c; sn8n 0: none) */
    u32 base, size, odsp, ohlp, oap8, osn8;     /* where the record is, its part offsets (layout()) */
};
struct chdr {
    u32 magic, tick;
    u32 hits, reads;                            /* parts reused / read in the last battle (tests) */
    struct cslot s[NCSMAX];
};
#define H ((struct chdr *)UP)
/* (1.2 load time) compressed stock files kept in the arena (rdz8 below): the copies as read from the disc (FACE.TEX,
 * the stage), lowest priority: a character record that needs room evicts them first.  Header page, after UPOWN. */
struct sslot { u32 msf, size, sum, base, used; };
#define NST    4
#define ST     ((struct sslot *)(UP + 0x900u))
#define FIRST  (*(u32 *)(UP + 0x8fcu))         /* the cache was wiped since the last load8 (first battle of a boot) */
#ifdef WORK2
_Static_assert(sizeof(struct chdr) <= 0x800, "cache header overlaps UPOWN");
#endif

/* TAG OFF: a partner who only assists is the game's own cut-down file with its helper bank, as in 2 MB battles (tagload.c
 * cut_load).  In the lists of this file he is character | CUT, with a record of his own: [PLxx_11.A0 without its sprites, then
 * the relocation table][its sprites][HLPxx.SE as a .SN8].  mkap8.py cut_file() */
#ifdef TAGOPT
#define CUT      0x20
#define TAGOFF   (*(volatile u8 *)0x800243ca)
#define CUT_BASE 0x801cd200u
#define CUT_INIT ((u32 *)0x8006514cu)           /* char init entry (linked for CUT_BASE) */
struct cut8 { struct fent a0[0x17], dsp[0x17], blk[0x17], sn[0x17]; struct pk8 pk[0x17]; };
#define CUTD     ((const struct cut8 *)S8_CUT)  /* (in the engine's file: engine_ok) */
_Static_assert(S8_CUT + sizeof(struct cut8) == S8_CODE + S8_CODEMAX, "struct cut8 != mkap8.py");
#else
#define CUT      0
#define TAGOFF   0
#endif

static int filechar(int c)
{
    c &= 0x1f;
    if (c == 0x17) return 2;
    if (c == 0x18) return 8;
    if (c == 0x19) return 7;
    return c;
}

#define snd8_on() 1                             /* (mkap8.py asserts it: every disc has the voice streaming files) */
static u32 snd8_top(void) { return tl8_snd.comat; }

static u32 a8(u32 x) { return (x + 7) & ~7u; }

static u32 place(u32 cur, const struct chr *h)
{
    u32 p = a8(cur + 0x1c);
    if (h->forb_lo != h->forb_hi) {
        u32 r = (p - SLOT0_BASE) & 0xffff;
        if (r >= h->forb_lo && r < h->forb_hi) p += a8(h->forb_hi - r);
    }
    return p;
}

static void reloc(u32 *W, const u16 *T, int d)
{
    u32 i;
    while ((i = *T++) != 0xffff) W[i] += d;
    while ((i = *T++) != 0xffff) W[i] = (W[i] & 0xfc000000u) | ((W[i] + (d >> 2)) & 0x03ffffffu);
    while ((i = *T++) != 0xffff) W[i] = (W[i] & 0xffff0000u) | ((W[i] + d) & 0xffff);
    while ((i = *T++) != 0xffff) {
        s16 lo = (s16)*T++;
        u32 t = (W[i] << 16) + lo + d;
        W[i] = (W[i] & 0xffff0000u) | (((t + 0x8000u) >> 16) & 0xffff);
    }
}

static u32 wsum(const u32 *p, u32 n)
{
    u32 s = 0x5a17u;
    n = (n + 3) >> 2;
    while (n--) s += *p++;
    return s;
}

static void spare(u32 msf, u32 size);

/* engine binary into S8_CODE (when its word sum differs: first battle, or someone wrote over it), then its plan */
static int engine_ok(void) { return wsum((u32 *)S8_CODE, tl8_snd.code.size) == tl8_snd.codesum; }

static int engine(void)
{
    if (tl8_snd.code.size > S8_CODEMAX) return 0;
    if (!engine_ok()) {
        spare(tl8_snd.code.msf, tl8_snd.code.size);
        RD(SPARE, (void *)S8_CODE);
        flushcache();
    }
    return engine_ok();
}

static int snd8_begin(signed char *list, u8 *const *sp, int first)
{
    u32 st[4];
    int s;
    if (!engine()) return 0;
    for (s = 0; s < 4; s++) st[s] = list[s] < 0 ? 0 : (u32)snd_dir.c[filechar(list[s])].stash << 4;
    return ((int (*)(signed char *, u8 *const *, const struct s8dir *, const u32 *, int))S8_BEGIN)(list, sp, &tl8_snd, st, first);
}

static void wcopy(u32 *d, const u32 *s, u32 n)
{
    n = (n + 3) >> 2;
    while (n--) *d++ = *s++;
}

/* ---- 8 MB probe (once per boot).  Real consoles: the CPU write buffer can answer a read from a just-written
 * address before the write reached RAM, so a write-then-read test alone can see "8 MB" on a 2 MB console
 * (XvSF 1.0 froze there).  First a test that writes nothing: on 2 MB hardware the window mirrors the low 2 MB,
 * so game code reads the same 2 MB higher.  Then write / read-back with the low word checked, one uncached
 * dummy read between write and read-back (drains the write buffer), everything restored. ---- */
#ifndef UPPER                                    /* (ap8menu.S probes, up8.S reads the result) */
static volatile u32 pw;

static int probe(void)
{
    const volatile u32 *c = (const volatile u32 *)0x80024554u;     /* game code (CD read), never patched */
    volatile u32 *lo = &pw, *hi;
    u32 l, keep;
    int k, i, ok = 1;
    RAM_SIZE = 0xb88;                   /* what the BIOS writes at boot: 8 MB address window */
    for (i = 0; i < 32 && c[i] == ((const volatile u32 *)((u32)c + 0x200000u))[i]; i++) ;
    if (i == 32) return 0;
    pw = 0x13579bdfu;
    l = *lo;
    for (k = 1; k < 4 && ok; k++) {
        hi = (volatile u32 *)((u32)lo + k * 0x200000u);
        keep = *hi;
        *hi = l ^ 0x5aa5c33cu;
        (void)*(volatile u32 *)0xbfc00000u;         /* BIOS ROM read: waits for the write buffer */
        if (*hi != (l ^ 0x5aa5c33cu) || *lo != l) ok = 0;
        *lo = l;
        *hi = keep;
    }
    return ok;
}
#endif

static void spare(u32 msf, u32 size)
{
    FTAB[SPARE * 2] = msf;
    FTAB[SPARE * 2 + 1] = size;
}

static u32 r2k(u32 x) { return (x + 2047) & ~2047u; }

/* Cache record placement.  Fixed slots (discs without voice streaming): slot k at CACHE + k * CS, parts at the
 * tl8_dir offsets.  Voice streaming discs (snd8_on): one arena from CACHE to COMMON.SN8 (snd8_top), each record
 * exactly as big as its character's files ([A0 + table][sprites][animation patch][.SN8], 2 KB steps, no helper bank:
 * the .SN8 has the bank); a miss takes the first gap that fits, evicting least recently used records not in this
 * battle (mkap8.py checks that the four biggest characters fit together). */
static void layout(struct cslot *e, int k, u32 apn, u32 snn)
{
    if (!snd8_on()) {
        e->base = CACHE + k * CS; e->odsp = C_DSP; e->ohlp = C_HLP; e->oap8 = C_AP8; e->osn8 = 0; e->size = CS;
        return;
    }
    e->oap8 = r2k(e->a0n);                      /* the sprites last: their tail may come later than the rest (take()) */
    e->ohlp = e->odsp = e->oap8 + r2k(apn);
    e->osn8 = e->odsp + r2k(e->dspn);
    e->size = e->osn8 + r2k(snn);
}

static int fits(u32 a, u32 size, int self)
{
    int j;
    if (a < CACHE || a + size > snd8_top()) return 0;
    for (j = 0; j < NCSMAX; j++) {
        const struct cslot *o = &H->s[j];
        if (j != self && o->c && a < o->base + o->size && a + size > o->base) return 0;
    }
    for (j = 0; j < NST; j++)
        if (ST[j].size && a < ST[j].base + ST[j].size && a + size > ST[j].base) return 0;
    return 1;
}

static u32 gap(u32 size, int self)
{
    int j;
    if (fits(CACHE, size, self)) return CACHE;
    for (j = 0; j < NCSMAX; j++) {
        const struct cslot *o = &H->s[j];
        if (j != self && o->c && fits(r2k(o->base + o->size), size, self)) return r2k(o->base + o->size);
    }
    for (j = 0; j < NST; j++)
        if (ST[j].size && fits(r2k(ST[j].base + ST[j].size), size, self)) return r2k(ST[j].base + ST[j].size);
    return 0;
}

/* the highest place for a stage-cache copy (2 KB steps): records fill the arena from its start (gap), so the copies
 * leave every character record where it would be without them */
static u32 gap_top(u32 size)
{
    u32 a, b = 0;
    int j;
    a = (snd8_top() - size) & ~2047u;
    if (fits(a, size, -1)) return a;
    for (j = 0; j < NCSMAX; j++)
        if (H->s[j].c && (a = (H->s[j].base - size) & ~2047u) > b && fits(a, size, -1)) b = a;
    for (j = 0; j < NST; j++)
        if (ST[j].size && (a = (ST[j].base - size) & ~2047u) > b && fits(a, size, -1)) b = a;
    return b;
}

/* drop the least recently used stage-cache copy -> 0 when there was none */
static int st_evict(void)
{
    int j, v = -1;
    for (j = 0; j < NST; j++)
        if (ST[j].size && (v < 0 || ST[j].used < ST[v].used)) v = j;
    if (v < 0) return 0;
    ST[v].size = 0;
    return 1;
}

static const struct pk8 *pk_of(int c) { return (c & CUT ? CUTD->pk : tl8_dir.pk) + filechar(c); }
static const struct fent *blk_of(int c) { return (c & CUT ? CUTD->blk : tl8_dir.blk) + filechar(c); }
static const struct fent *sn_of(int c) { return (c & CUT ? CUTD->sn : (const struct fent *)tl8_snd.c) + filechar(c); }

static int restored(int c)                      /* the restored files of a character are used */
{
    const struct a8ent *r = &tl8_dir.c[filechar(c)];
    if (c & CUT) return 0;
#ifdef AFOPT
    if (*(volatile u8 *)AFOPT) return 0;                       /* EX OPTIONS ARCADE FRAMES OFF (OPTB + 9, 1 = OFF): stock frames */
#endif
    return tl8_dir.on && r->dsp.size && tl_dbg[13];            /* OPTION ARCADE FRAMES (1 = on) */
}

enum { OLDREC, NEWREC, LATEREC };               /* cslot.hlpn: its data still comes; all but the sprites' tail is there */

/* the cache record of char c: found, or a new one (hlpn = NEWREC) in place of the least recently used that is not in this
 * battle (busy); -1: no room (arena) */
static int rec(int c, u32 busy)
{
    const struct fent *h = (c & CUT ? CUTD->a0 : tl8_dir.a0) + filechar(c);
    const struct a8ent *r = &tl8_dir.c[filechar(c)];
    int rest = restored(c), nrec = snd8_on() ? NCSMAX : NCS, k, best = -1;
    const struct fent *d = c & CUT ? CUTD->dsp + filechar(c) : rest ? &r->dsp : (const struct fent *)FTAB + c + 4;
    u32 dmsf = d->msf, dn = d->size;
    struct cslot *e;
    c = (c & CUT) | filechar(c);                /* (0x17-0x19 share the record of 2, 8, 7) */
    for (k = 0; k < nrec; k++) {
        e = &H->s[k];
        if (e->c == (u32)c + 1 && e->a0msf == h->msf && e->a0n == h->size && e->dspmsf == dmsf && e->dspn == dn) return k;
    }
    for (k = 0; k < nrec; k++) {
        if (busy & (1u << k)) continue;
        if (!H->s[k].c) { best = k; break; }
        if (best < 0 || H->s[k].used < H->s[best].used) best = k;
    }
    if (best < 0) return -1;
    k = best;
    e = &H->s[k];
    e->c = 0;
    e->a0msf = h->msf; e->a0n = h->size; e->dspmsf = dmsf; e->dspn = dn;
    e->ap8n = 0; e->sn8n = 0;
    layout(e, k, rest ? r->ap8.size : 0, snd8_on() ? sn_of(c)->size : 0);
    if (snd8_on()) {
        u32 a;
        while (!(a = gap(e->size, k))) {        /* evict the least recently used record not in this battle */
            int j, v = -1;
            if (st_evict()) continue;           /* (stage-cache copies first) */
            for (j = 0; j < NCSMAX; j++)
                if (j != k && H->s[j].c && !(busy & (1u << j)) && (v < 0 || H->s[j].used < H->s[v].used)) v = j;
            if (v < 0) return -1;
            H->s[v].c = 0;
        }
        e->base = a;
    }
    e->c = c + 1;
    e->hlpn = NEWREC;
    return k;
}

static void l_drop(void)                        /* no list; a record that is not whole goes */
{
    u32 i;
    if (L->st != L_OFF) L_STOP();
    for (i = 0; i < L->nj; i++) if (L->j[i].k >= 0 && H->s[L->j[i].k].hlpn != OLDREC) H->s[L->j[i].k].c = 0;
    L->nj = L->cur = L->left = L->com = 0;
}

/* the records of a battle's list (-1: none) */
static void recs(const signed char *list, int *slot)
{
    u32 busy = 0;
    int s, k;
    for (s = 0; s < 4; s++) {
        slot[s] = -1;
        if (list[s] < 0) continue;
        slot[s] = rec(list[s], busy);
        if (slot[s] < 0) {                      /* arena: records of this battle in the way -> empty it, fill in order */
            l_drop();
            for (k = 0; k < NCSMAX; k++) H->s[k].c = 0;
            for (k = 0; k < NST; k++) ST[k].size = 0;
            busy = 0; s = -1;
            continue;
        }
        busy |= 1u << slot[s];
    }
}

/* ---- (2.0 load time, docs/LOADTIME.md 25) one list of reads for the battle ----
 * blk[c] on the disc = [.SN8][stream 1][stream 2], whole sectors.  Stream 1 (raw deflate, zeros in front) decodes to the
 * record's A0, animation patch and the head of the sprite file, stream 2 to the sprite file's tail (all but its last 8
 * bytes, zeros).  They are read so that they end where the .SN8 begins in the record, and are decoded forwards IN PLACE
 * while the sectors arrive (mkap8.py proves for every block that the output never passes the input still to be read).
 * A partner who is not on point too is not on the screen before the fight phase: his tail comes from the plain sprite file
 * while the fight intro runs (common/tagload/defer.c, as in 2 MB battles). */
#define TEAM    ((volatile u16 *)0x800707eau)   /* 2 x character: P1 main, partner, P2 main, partner */
#define VSMODE  (*(volatile u8 *)0x800100f0u)   /* TEAM VERSUS: all four are on the screen from the start */
#define LATER   ((struct djob *)(UP + 0xf80u))  /* the tails' reads (no variables in here: its word sum has to stay) */
#define blk_on(x) (((x) & CUT || (restored(x) && tl8_dir.c[filechar(x)].ap8.size)) && blk_of(x)->size)
/* the first battle of a boot: COMMON.SN8 can wait for the fight intro with TAG OFF, when no partner's 200 sectors are read there */
#define COMLATE  (TAGOFF && !VSMODE)

/* the battle's list -> v: with TAG OFF the partners who only assist as their cut-down files (engine_ok) */
static void cuts(const signed char *list, signed char *v, int on)
{
    int s;
    for (s = 0; s < 4; s++) {
        v[s] = list[s];
        if (on && TAGOFF && s & 1 && v[s] > 0 && filechar(v[s]) != filechar(list[0]) && filechar(v[s]) != filechar(list[2])) v[s] |= CUT;
    }
}

static u32 lba_of(u32 msf) { return ((int (*)(u8 *))0x80015098u)((u8 *)&msf); }      /* CdPosToInt */

static void l_add(u32 lba, u32 dst, u32 n, int k, int late)
{
    struct ljob *q = &L->j[L->nj];
    if (!n) return;
    q->lba = lba; q->dst = (u8 *)dst; q->n = n; q->k = k; q->late = late;
    L->nj++;
}

/* the first battle of a boot: the main menu's reader (pre8.c) has COMMON.SN8 and its far part here already */
#define com_here() (((int (*)(const struct s8dir *))S8_COMOK)(&tl8_snd))

/* the list for this battle: what the cache does not have, in the order of the disc.  (engine_ok) */
static void l_plan(const signed char *list)
{
    int slot[4], s;
    u32 done = 0;
    l_drop();
    recs(list, slot);
    if (FIRST && !(L->com = com_here()) && !COMLATE) {          /* COMMON.SN8, once per boot (snd8e.c) */
        l_add(lba_of(tl8_snd.com.msf), tl8_snd.comat, r2k(tl8_snd.com.size) >> 11, -1, 0);
        l_add(lba_of(tl8_snd.far.msf), S8_FAR, r2k(tl8_snd.far.size) >> 11, -1, 0);
        L->com = 1;
    }
    for (;;) {
        u32 at = ~0u, x, nv;
        int b = 0, late;
        const struct cslot *e;
        const struct pk8 *p;
        for (s = 0; s < 4; s++)
            if (slot[s] >= 0 && !(done >> s & 1) && H->s[slot[s]].hlpn == NEWREC && blk_on(list[s])
                && (x = lba_of(blk_of(list[s])->msf)) < at) { at = x; b = s; }
        if (at == ~0u) break;
        for (s = 0; s < 4; s++) if (slot[s] == slot[b]) done |= 1u << s;
        e = &H->s[slot[b]];
        p = pk_of(list[b]);
        late = (b & 1) && p->tail && !VSMODE && slot[b] != slot[0] && slot[b] != slot[2];
        nv = (e->size - e->osn8) >> 11;
        l_add(at, e->base + e->osn8, nv, -1, 0);
        l_add(at + nv, e->base + e->osn8 - ((u32)(p->n1 + p->n2) << 11), late ? p->n1 : p->n1 + p->n2, slot[b], late);
    }
}

/* the packed parts of job n: decode them, the record is complete (but for a late tail) */
static void take(int n)
{
    struct cslot *e = &H->s[(int)L->j[n].k];
    int c = e->c - 1;
    const struct pk8 *p = pk_of(c);
    u8 *P = (u8 *)e->base, *in = L->j[n].dst;
    int ok = L_UNPACK(P, in + p->soff1, n) == (int)p->dlen1;
    if (p->n2 && !L->j[n].late) {
        ok &= L_UNPACK(P + p->dlen1, in + (p->n1 << 11) + p->soff2, n) == (int)p->dlen2;
        ((u32 *)(P + p->dlen1 + p->dlen2))[0] = ((u32 *)(P + p->dlen1 + p->dlen2))[1] = 0;     /* (over the stream's end) */
    }
    L_WAIT(n);
    if (!ok) return;                            /* (the plain files) */
    e->a0sum = p->a0sum; e->dspsum = p->dspsum;
    if (!(c & CUT)) { e->ap8msf = tl8_dir.c[filechar(c)].ap8.msf; e->ap8n = tl8_dir.c[filechar(c)].ap8.size; e->ap8sum = p->ap8sum; }
    e->sn8msf = sn_of(c)->msf; e->sn8n = sn_of(c)->size; e->sn8sum = p->sn8sum;
    e->hlpn = L->j[n].late ? LATEREC : OLDREC;
    H->reads += 4;
}

/* the tails still to come: defer.c to its place (the blob's payload, around the speed meter's part) and its hooks, as
 * tagload.c dfr_start */
extern u32 tl_strong[];
#ifdef CALLS_ON
#define METER_END 0x6d8                         /* defer.ld .stock is behind it */
static void last8(struct dfr *d)                /* a file is there; the calls' code is not in RAM on 8 MB (interrupt) */
{
    d->st = D_PAUSE;
    ((int (*)(int, u8 *, u8 *))A_CDCONTROLF)(9, 0, 0);
    ((void *(*)(void *))A_CDREADYCB)(d->cb);
}
#else
#define METER_END 0x700
#endif
static void late_start(void)
{
    struct dfr *d = DFR;
    u32 i, n = tl_dir.strong_size >> 2;
    if (!L->nlater) return;
#ifdef CALLS_ON
    /* the driver's own tick comes back.  In the blob: the meter's installer copies its part and what is behind it once more */
    tl_strong[(DFR_STOCK - DEFER_AT) / 4 + 1] = 0x0c000000u | (A_XATICK >> 2 & 0x3ffffff);
#endif
    for (i = 0; i < n; i++) if (i < 0x440 / 4 || i >= METER_END / 4) ((u32 *)DEFER_AT)[i] = tl_strong[i];
    LATER[L->nlater].words = LATER[L->nlater].msf = 0;
    d->j = LATER; d->words = 0; d->t0 = 0; d->st = D_ARMED;
#ifdef CALLS_ON
    d->last = last8;
#endif
    *(u32 *)0x80020c94u = 0x0c000000u | (DFR_TICK >> 2 & 0x3ffffff);
    *(u32 *)0x8007c380u = 0x08000000u | (DFR_CMD >> 2 & 0x3ffffff);
    *(u32 *)0x8007c384u = 0;
    *(u32 *)0x8007ccecu = 0x08000000u | (DFR_ASK >> 2 & 0x3ffffff);
    *(u32 *)0x8007ccf0u = 0;
    flushcache();
}

/* one more read for the fight intro (room for 7 and the end) */
static void later(u32 lba, u32 n, u8 *dst)
{
    struct djob *j = &LATER[L->nlater++];
    ((u8 *(*)(int, u8 *))0x80014f94u)(lba, (u8 *)&j->msf);                               /* CdIntToPos */
    j->words = (n + 3) >> 2; j->dst = dst; j->ov = 0;
}

/* record k of char c, list slot s: what is not there, or not as it was read, comes from the plain files */
static void fill(int c, int s, int k)
{
    const struct a8ent *r = &tl8_dir.c[filechar(c)];
    int rest = restored(c), need = 0;
    u32 snn = snd8_on() ? sn_of(c)->size : 0;
    struct cslot *e = &H->s[k];
    u8 *P = (u8 *)e->base;
    int st = e->hlpn;
    e->hlpn = OLDREC;
    if (st == NEWREC) need = 3;
    else if (st == LATEREC) {
        const struct pk8 *p = pk_of(c);
        u32 m = (u32)p->head << 11, n = e->dspn - m, t = lba_of(e->dspmsf) + p->head;
        if (wsum((u32 *)P, e->a0n) != e->a0sum) need = 1;
        if (wsum((u32 *)(P + e->odsp), m) != p->headsum) need |= 2;
        else if (s & 1) later(t, n, P + e->odsp + m);
        else need |= 2;
    } else {
        if (wsum((u32 *)(P + C_A0), e->a0n) != e->a0sum) need |= 1;
        if (wsum((u32 *)(P + e->odsp), e->dspn) != e->dspsum) need |= 2;
        H->hits += 2 - (need & 1) - (need >> 1);
    }
    if (need & 1) {
        spare(e->a0msf, e->a0n);
        RD(SPARE, P + C_A0);
        e->a0sum = wsum((u32 *)(P + C_A0), e->a0n);
        H->reads++;
    }
    if (need & 2) {
        if (rest || c & CUT) { spare(e->dspmsf, e->dspn); RD(SPARE, P + e->odsp); }
        else RD(c + 4, P + e->odsp);
        e->dspsum = wsum((u32 *)(P + e->odsp), e->dspn);
        H->reads++;
    }
    if (rest && r->ap8.size) {
        if (e->ap8msf != r->ap8.msf || e->ap8n != r->ap8.size || wsum((u32 *)(P + e->oap8), r->ap8.size) != e->ap8sum) {
            e->ap8n = 0;
            spare(r->ap8.msf, r->ap8.size);
            RD(SPARE, P + e->oap8);
            e->ap8msf = r->ap8.msf; e->ap8n = r->ap8.size;
            e->ap8sum = wsum((u32 *)(P + e->oap8), r->ap8.size);
            H->reads++;
        } else H->hits++;
    } else e->ap8n = 0;
    if (snn) {
        const struct fent *f = sn_of(c);
        u8 *Q = P + e->osn8;
        if (e->sn8msf != f->msf || e->sn8n != f->size || wsum((u32 *)Q, f->size) != e->sn8sum) {
            e->sn8n = 0;
            spare(f->msf, f->size);
            RD(SPARE, Q);
            e->sn8msf = f->msf; e->sn8n = f->size;
            e->sn8sum = wsum((u32 *)Q, f->size);
            H->reads++;
        } else H->hits++;
    } else e->sn8n = 0;
    e->used = H->tick;
}

/* record k once, for every list slot that shows it -> busy with their bits */
static u32 fills(const signed char *list, const int *slot, int k, u32 busy)
{
    int s, got = 0;
    for (s = 0; s < 4; s++) {
        if (slot[s] != k || busy >> s & 1) continue;
        if (!got) fill(list[s], s, k);
        got = 1; busy |= 1u << s;
    }
    return busy;
}

/* first use of the cache in this boot (the battle load, or rdz8 before it), or no header: empty cache */
static void boot_wipe(void)
{
    int k;
    if (tl_dbg[12] && H->magic == MAGIC && NCS <= NCSMAX) return;
    for (k = 0; k < NCSMAX; k++) H->s[k].c = 0;
#ifdef WORK2
    for (k = 0; k < 4; k++) UPOWN[k] = 0;
#endif
    for (k = 0; k < NST; k++) ST[k].size = 0;
    H->tick = 0;
    L->st = L_OFF; L->nj = 0;
    H->magic = MAGIC;
    FIRST = 1;
    tl_dbg[12] = 1;
}

static int load8(const signed char *game)
{
    int s, k, slot[4], st8 = 0, i, on = snd8_on() && engine();
    signed char list[4];
    u32 busy = 0, poolend;                      /* busy: slots whose records are done */
    u8 *sp[4];
    int first;
    boot_wipe();
    H->tick++;
    H->hits = H->reads = L->nlater = 0;
    cuts(game, list, on);
    recs(list, slot);                           /* (a list from the VS sequence: its records) */
    for (k = 0, s = 0; s < 4; s++) if (slot[s] >= 0 && H->s[slot[s]].hlpn == NEWREC) k = 1;
    if (on) {
        for (s = 0; s < (int)L->nj; s++) if (L->j[s].k >= 0) k = 0;
        if (k) { l_plan(list); recs(list, slot); }              /* no VS sequence (or for another team): now */
        if (FIRST && !L->com) {     /* COMMON.SN8 and its far part, then the engine's routine for them */
            later(lba_of(tl8_snd.com.msf), tl8_snd.com.size, (u8 *)tl8_snd.comat);
            later(lba_of(tl8_snd.far.msf), tl8_snd.far.size, (u8 *)S8_FAR);
            LATER[2].words = 0; LATER[2].msf = S8_COM;
            L->nlater = 3;
        }
        L_PUMP();
        for (s = 0; s < 4; s++) if (slot[s] >= 0 && !H->s[slot[s]].hlpn) busy = fills(list, slot, slot[s], busy);
        for (k = 0; k < (int)L->nj; k++) {                      /* (sums and decoding while the drive reads the next) */
            if (L->j[k].k < 0) continue;
            take(k);
            L_PUMP();
            busy = fills(list, slot, L->j[k].k, busy);
        }
        L_WAIT(L->nj - 1);
        L_STOP();
    }
    first = FIRST ? L->nlater > 2 && LATER[2].msf == S8_COM ? 3 : 1 + L->com : 0;
    FIRST = 0;
    for (s = 0; s < 4; s++) if (slot[s] >= 0) busy = fills(list, slot, slot[s], busy);
    l_drop();
    if (snd8_on()) {
        for (s = 0; s < 4; s++) sp[s] = list[s] >= 0 && H->s[slot[s]].sn8n ? (u8 *)H->s[slot[s]].base + H->s[slot[s]].osn8 : 0;
        for (s = 0; s < 4; s++) if (list[s] >= 0 && !sp[s]) break;
        st8 = s == 4 && snd8_begin(list, sp, first);
        if (!st8) snd_plan((signed char *)game);               /* no streaming files for someone / no fit: the full-bank plan */
    }
    for (i = 0; i < 4; i++) {
        const struct chr *h;
        u8 *F, *C;
        const u16 *tab;
        u32 *hdr, p, w, *init = INIT_TAB, at = SLOT0_BASE;
        int c;
        /* TAG OFF: the partners first, as the 2 MB loader's cut-down files.  What both fighters' code sets (0x17-0x19 have the files
         * of 2, 8, 7) stays as the point fighter's sets it */
        s = (TAGOFF ? 0x2031 : 0x3210) >> 4 * i & 3;
        c = list[s];
        if (c < 0) continue;
        h = &tl_dir.c[filechar(c)];
        C = (u8 *)H->s[slot[s]].base;
#ifdef WORK2
        if (!UPOWN[s] || UPOWN[s] == (u32)c + 1) { UPOWN[s] = (u32)c + 1; w = WORK + s * WA; }
        else w = W2(s);
#else
        w = WORK + s * WA;
#endif
        hdr = (u32 *)(C + C_A0);                                /* u32 3, (off, size) x 3 */
        p = place(w, h);
        tab = (const u16 *)(C + C_A0 + ((h->a0size + 3) & ~3u));
#ifdef TAGOPT
        if (c & CUT) {
            c &= 0x1f;
            p = (w + 0x1c + 127) & ~127u;
            tab = (const u16 *)(C + C_A0 + hdr[3] + hdr[4]);
            init = CUT_INIT; at = CUT_BASE;
            *(volatile u32 *)0x800250c0 |= 1u << c;             /* (tagload.c tl_main) */
        }
#endif
        F = (u8 *)(p - 0x1c);
        wcopy((u32 *)F, (u32 *)(C + C_A0), hdr[3] + hdr[4]);
        reloc((u32 *)F, tab, (int)(p - at));
        if (H->s[slot[s]].ap8n && on)
            ((void (*)(u8 *, const u32 *, u32 *))S8_ANIM)(F, (const u32 *)(C + H->s[slot[s]].oap8), (u32 *)(((u32)F + hdr[3] + hdr[4] + 7) & ~3u));
        flushcache();
        ((init_t)(init[c] + (p - at)))((int)(p - at), at);
        if (s & 1)
            REG(s + 8, F + hdr[3], 0);
        else
            STASH(s + 8, F + hdr[3], 4, hdr[4], st8 ? ((u32 (*)(int))S8_STASH)(s) : snd_stash(s, SPU_STASH[s]));
        if (st8) ((void (*)(int))S8_LOAD)(s);
        else if (!snd_load(s, c, C + C_A0 + hdr[5], SND_SCRATCH)) {      /* the cache copy stays pristine (level files: scratch) */
            if (!(s & 1)) SND(s + 1, C + C_A0 + hdr[5], hdr[6]);
        }
        REG(s, C + H->s[slot[s]].odsp, 0);
        if (c == 0) KANJI((void *)KANJI_AT);
    }
    if (st8) { ((void (*)(void))S8_END)(); flushcache(); }
    late_start();
    /* the GPU primitive pool back to its stock size (heapcap capped it for the 2 MB area, unused in this mode) */
    poolend = *(u32 *)(tl_dbg + 8);
    if (poolend - POOL_CAP >= 0x80094800u && poolend < POOL_END) {
        POOLRESET();
        POOLINIT((void *)(poolend - POOL_CAP), POOL_END - (poolend - POOL_CAP));
        *(u32 *)(tl_dbg + 8) = POOL_END;
    }
    *(u32 *)(tl_dbg + 4) = snd8_on() ? snd8_top() : UPEND;
    tl_dbg[1] = tl_dbg[2] = (NT - 1) * 0x11;                   /* stock RLE everywhere (speed meter: 9) */
    tl_dbg[0] = 1;
    return 1;
}

static int is8(void)
{
#ifndef UPPER
    if (!tl_dbg[3]) {                           /* normally done at the first main-menu frame (ap8menu.S) */
        tl_dbg[3] = probe() ? 2 : 1;
        tl_dbg[13] = tl_dbg[15] = tl_dbg[3] == 2;
    }
#endif
#ifdef RAM8OPT
    if (*(u8 *)RAM8OPT) return 0;               /* EX OPTIONS 8MB MODE OFF: the 2 MB loader and its data */
#endif
    return tl_dbg[3] == 2;
}

#ifdef RAM8OPT
/* the EXE hooks of an 8 MB battle (s8/snd8e.c hooks) back to the game's own words: 8MB MODE switched OFF since.  Their
 * code lies above 2 MB.  (COMMON's entries: the main menu, where the row is, has loaded the stock bank again.) */
#define SK 0x5ec7a11du                          /* stock words stored masked */
static void s8_unhook(void)
{
    static const u32 play[9] = { 0xcce4a10cu, 0x7a856c55u, 0x5ec4b99du, 0x5ea5b93cu, 0xc8e5a119u,
                                 0xd2a4a11du, 0x5ec5b1ddu, 0x5ea5b93cu, 0xf164a129u };
    u32 *w = (u32 *)0x8007ad08u;
    int i;
    if (w[0] == (play[0] ^ SK)) return;           /* never hooked, or done */
    for (i = 0; i < 9; i++) w[i] = play[i] ^ SK;
    w = (u32 *)0x8001bca8u;
    w[0] = 0x27bdffe8u; w[1] = 0xafb00010u;
    *(u32 *)0x80020c84u = 0x0c0051fcu;
    flushcache();
}
#endif

/* the same fights as the 2 MB loader: arcade / versus / training (1.2 --hero: and HERO BATTLE, 5) with a human */
static int tagfight(void)
{
    u32 m = *(u8 *)0x800250ac;
#ifdef HERO
    return m <= 5 && (0x27 >> m & 1) && *(u8 *)0x80070a91;
#else
    return m <= 2 && *(u8 *)0x80070a91;
#endif
}

int ap8_main(signed char *list)
{
    int s, bad;
#ifdef RAM8OPT
    if (*(u8 *)RAM8OPT) s8_unhook();
#endif
    if (!is8()) return tl_main(list);
    bad = tl_dir.magic != 0x4c474154 || !tagfight();                          /* (tl_main declines: stock) */
#ifdef TAGOPT
    if (!bad && *(volatile u8 *)0x800243ca) *(volatile u32 *)0x800250c0 |= 0x80000000u;      /* TAG OFF, as tl_main: the stock rules */
#endif
    for (s = 0; s < 4; s++) bad |= list[s] > 0x19;
    if (bad) {
        boot_wipe();
        l_drop();
        return tl_main(list);
    }
    tl_dbg[1] = tl_dbg[2] = 0;
    snd_reset();
    if (!snd8_on()) snd_plan(list);             /* streaming builds plan after the cache fill (load8) */
    return load8(list);
}

/* the VS sequence (tools/jingle/mshjg.c), once a frame.  start: the drive is free from now on -> 1: the list is on */
int ap8_vs(int start)
{
    signed char game[4], list[4];
    int s;
    if (start) {
        /* (tl_dir, snd_dir: the blob is not at its place yet) */
        if (!is8() || !tagfight() || !snd8_on() || !engine_ok()) return 0;
        for (s = 0; s < 4; s++) {
            u32 c = TEAM[s] >> 1;
            if (c > 0x19) return 0;
            game[s] = c;
        }
        cuts(game, list, 1);
        boot_wipe();
        l_plan(list);
    }
    L_PUMP();
    return 1;
}

/* (1.2 load time, docs/LOADTIME12.md) a compressed stock file (tools/tagload/rdz.c), blob entry + 8.  8 MB: the copy
 * as read from the disc is kept in the cache arena (store on miss, while it streams in), so a battle with the same
 * stage reads neither FACE.TEX nor the stage: decoded from upper RAM.  Checked by its word sum like the records. */
extern u8 *vs_take(u32 msf);                    /* tagload.c */
int rdz8(int idx, u8 *dst)
{
    const struct rzent *e;
    u8 *F = rz_where(idx, dst, &e);
    const u8 *in;
    u32 a;
    int k, v = -1;
    if (!F || !is8() || !snd8_on()) return rdz(idx, dst);
    boot_wipe();
    if (L->nj) L_PUMP();                        /* (the list from the VS sequence goes on meanwhile) */
    for (k = 0; k < NST; k++)
        if (ST[k].size && ST[k].msf == e->msf && ST[k].size == e->size) {
            if (wsum((u32 *)ST[k].base, e->size) == ST[k].sum) {
                ST[k].used = H->tick + 1;
                rz_from(e, (const u8 *)ST[k].base, dst, rz_rsize(idx));
                return FTAB[idx * 2 + 1];
            }
            ST[k].size = 0;                     /* overwritten: read again */
        }
    in = vs_take(e->msf);                       /* read in the VS sequence: it is in RAM */
    for (k = 0; k < NST; k++)
        if (!ST[k].size) { v = k; break; }
    if (v < 0) { st_evict(); for (k = 0; k < NST; k++) if (!ST[k].size) { v = k; break; } }
    while (!(a = gap_top(e->size)) && st_evict()) ;
    if (in) {
        if (a) wcopy((u32 *)a, (const u32 *)in, e->size);
        rz_from(e, in, dst, rz_rsize(idx));
    } else {
        if (L->st != L_OFF) L_STOP();
        rz_read(e, F, dst, a ? (u32 *)a : 0);
    }
    if (a && v >= 0) {
        ST[v].msf = e->msf; ST[v].base = a; ST[v].used = H->tick + 1;
        ST[v].sum = wsum((u32 *)a, e->size);
        ST[v].size = e->size;
    }
    return FTAB[idx * 2 + 1];
}
