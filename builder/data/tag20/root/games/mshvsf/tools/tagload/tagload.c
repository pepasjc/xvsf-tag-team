/* Four-full-character battle loader for Marvel Super Heroes vs. Street Fighter (USA, SLUS-00793).
 *
 * Runs from the sprite decode arena (0x80087e10), which is idle for the whole battle load (measured:
 * games/mshvsf/work/loader/arena_idle.py).  The resident glue (glue.S) reads this blob there each
 * battle, checks it, flushes the I-cache and calls tl_main(list) in place of the slot loop of the
 * stock battle loader (0x8002af50..0x8002afdc).
 *
 * list = the four deduplicated entries of the stock loader (P1 main, P1 partner, P2 main, P2 partner):
 * >= 0 char id to load, < 0 shares the data of slot ~entry (done by the stock code after the loop).
 *
 * Every listed character is loaded FULL, packed upwards from 0x800bbfe4, in slot order:
 *     [A0 file: header + code/data (relocated at load) + kind-6 set] [sprite file]
 * The A0 file on the disc is PLxx_10.A0 followed by its relocation table (tools/reloc.py).  The sprite
 * file is the stock RLE one (fast tier) or the DSM1 one (common/dsp, ~57% of the size).
 * Mains keep the stock kind-6 handling (pixels stashed in SPU, at the address tools/snd/snd.c chose); full
 * partners keep their kind-6 set in RAM like the stock cut-down partner.  Every character, partners included,
 * gets its own character sound bank (tools/snd/snd.c: SPU layout, level, upload).
 *
 * Region: from the end of the GPU primitive pool to 0x801fea00 - 2048.  The pool normally takes all
 * the space between the stage data and 0x800bbfd8 (16-54 KB by stage); heapcap (glue.S, hook in
 * 0x8002a9b4) caps it at 16 KB, the smallest stock pool (stage 8), and leaves its end in tl_dbg+8.
 *
 * Sprite tiers: 0 strong (DSH1), 1 DSM1, 2 stock RLE.  Policy: everybody DSM1; while it does not fit,
 * characters go strong in the order P2 partner, P1 partner, P2 main, P1 main; if it still does not
 * fit, return 0 = stock loop (cut-down partners, stock rules).  Then each DSM1 character in the order
 * P1 main, P2 main, P1 partner, P2 partner goes to the stock RLE file if the total still fits.
 * After the last CD read the strong decoder is copied to STRONG_AT (the sector-spill zone).
 *
 * Arcade / versus / training with a human only (else stock, tl_dbg 0xf9).
 *
 * Returns 1 when it loaded everything (the reduced-partner mask stays 0 -> tagmode.py switches the
 * fight to the arcade tag rules).
 */
typedef unsigned int u32;
typedef unsigned short u16;
typedef short s16;
typedef unsigned char u8;
#ifdef DEFER
#include "defer.h"
#endif
#ifdef CALLS_ON                                 /* (mktag --calls) the announcer's hyper-finish calls, tools/calls */
#ifndef DEFER
#error "the calls are read by defer.c"
#endif
#include "../calls/calls.h"
extern struct cplan snd_calls;
u32 tl_calla[(CALLS_A_N - CALLS_TAB) / 4] = { 1 }, tl_callb[CALLS_B_N / 4] = { 1 };      /* calls.c, filled by mktag.py */
#endif

#define REGION_START 0x800bbfe4u            /* stock: pool ends 0x800bbfd8 */
#define STRONG_AT    0x801fe200u
#ifndef MRAM_AT
#define MRAM_AT      0x801fe640u                /* the speed meter's RAM part (tools/speed/meter.py MRAM) */
#endif
#ifndef REGION_SHRINK
#define REGION_SHRINK 0                         /* test builds only (mktag --testshrink=N): pretend N bytes less room */
#endif
#ifndef PSTALL
#define PSTALL 0                                /* (mshvsf 1.1, mshspeed) mktag --pstall: partners' kind-6 sets in SPU in every
                                                   battle (the pst floor as the start): ~16-18 KB more sprite RAM, effect
                                                   sound one or more sample-rate levels lower (tools/snd/sndfit.py) */
#endif
#ifdef L2G
/* (mshvsf 1.1, mshspeed) mktag --l2g: the g2get image + RAM block (games/mshvsf/tools/l2) live at G2AT, right below
 * the strong decoder: the region ends there.  The packed sec1 of the tier files makes the characters smaller. */
/* (mshvsf 1.2) PS2 POPS (OPL / POPStarter) freezes in the fight intro while g2get runs (games/mvc/work/pops_a3/NOTES.md:
 * a build without --l2g plays).  On POPS (COP0 PRid 0x200; a PS1, MiSTer, Beetle, SwanStation: 2) the loader installs no
 * image, puts the stock words back at the EXE sites (tl_l2rs: the code of a build without --l2g runs), unpacks every
 * packed sec1 at load time (l2unpack, sizes tl_l2pu) and takes the region of a build without --l2g. */
#define REGION_END0  (0x801fea00u - 2048u - REGION_SHRINK)
static int pops;
#ifdef DSR
/* (1.3 test, mktag --dsr1=VARIANT; common/dsp/dsrpatch.py) DSR1 tiers NEXT TO the 1.2 tiers.  The DSR1 decoder + the
 * game's global model are resident from DSR_AT to G2AT in battles whose plan uses a DSR1 tier (dsr_on): the region
 * ends at the block.  Never on POPS (the 1.2 plan there).
 * The loader blob is full (16 sectors, mktag.py), so: the L2 tables have no column for the stock file (never
 * packed), and the POPS-only tables (tl_l2rs, tl_l2pu: one sector) are a disc item of their own, read on POPS over
 * the g2get image in the blob (tl_l2img, not used on POPS). */
static int dsr_on;
static u32 rend;                            /* the region end of the plan being tried / chosen (dsr_plan1) */
#define REGION_END   rend
#define L2NT (NT - 1)
#define L2RSN L2RS
#define tl_l2rs tl_l2img
#define tl_l2pu (tl_l2img + 1 + 2 * L2RSN)
_Static_assert(L2WORDS >= 512, "the POPS tables' sector does not fit in tl_l2img");
#else
#define L2NT NT
#define L2RSN 32
#ifdef TAGFRAMES
static u32 shrink;                          /* plan_frames */
#define REGION_END   (pops ? REGION_END0 : G2AT - REGION_SHRINK - shrink)
#else
#define REGION_END   (pops ? REGION_END0 : G2AT - REGION_SHRINK)
#endif
#endif
u32 tl_l2img[L2WORDS] = { 1 };              /* the image (filled by mktag.py), copied to G2AT after the last read */
#ifndef DSR
u32 tl_l2rs[1 + 2 * L2RSN] = { 1 };            /* POPS: count, (address, stock word) x count */
#endif
#else
#define REGION_END   (0x801fea00u - 2048u - REGION_SHRINK)      /* CD reads write whole sectors: keep one sector of spill */
#endif
#define SLOT0_BASE   0x800bc000u
#define FTAB         ((u32 *)0x800247dcu)       /* game file table: 8-byte entries (BCD MSF, size) */
#ifndef FT_SPARE
#define FT_SPARE 0x10f
#endif
#define SPARE        FT_SPARE                      /* unused file-table entry: our reads */
#define INIT_TAB     ((u32 *)0x800650e4u)       /* char init entry (linked for slot 0) */
#define SPU_STASH    ((u32 *)0x800650d4u)       /* kind-6 pixel stash in SPU per slot */

typedef int  (*rd_t)(int idx, void *dst);
typedef void (*snd_t)(int bank, void *src, int size);
typedef int  (*stash_t)(int set, void *src, int kind, int size, u32 spu);
typedef void (*reg_t)(int slot, void *dsp, int zero);
typedef void (*init_t)(int delta, u32 base0);
#define RD    ((rd_t)0x80024554)
#define SND   ((snd_t)0x8007ae24)
#define STASH ((stash_t)0x8008006c)
#define REG   ((reg_t)0x8007fddc)

extern void flushcache(void);
extern u8 tl_dbg[16];
/* full sound banks for every character (tools/snd/snd.c) */
extern void snd_reset(void);
extern void snd_plan(signed char *list);
extern u32 snd_stash(int s, u32 dflt);
extern u8 snd_pst;                          /* partners' kind-6 sets stashed in SPU too (snd_plan reserves them) */
extern int snd_load(int s, int c, u8 *sec3, u8 *scratch);
extern u32 snd_lvbytes(int c);
#ifdef TAGOPT
extern u8 snd_cut;                          /* slots of cut-down partners: their helper bank HLPxx.SE */
extern void snd_help(int s, const u8 *bank);
#endif

/* directory, filled by the disc builder (tools/tagload/mkdisc.py).  Indexed by FILE character
 * (variants 0x17-0x19 use the files of 02 / 08 / 07). */
struct fent { u32 msf, size; };
#define NT 11               /* sprite tiers, smallest first: 0 DSH1 with cut tiles (last resort, tools/tagload/cuttier.py),
                               1 DSH1 (strong), 2-5 DSH1 + hottest 4/8/16/32 KB of tiles kept RLE, 6 DSM1, 7-9 DSM1 +
                               hottest 16/32/64 KB kept RLE, 10 the stock RLE file (idx char + 4) */
#define DSMT 6              /* plain DSM1 (present for every character) */
#define DSHT 1              /* plain DSH1 */
struct chr {
    struct fent a0;         /* PLxx_10.A0 + relocation table */
    u32 a0size;             /* bytes of the A0 part (table follows, 4-aligned) */
    u32 codefp[2];          /* DSP offset from the file start, rounded like the stock loader: [0] main
                               (kind-6 pixels stashed in SPU), [1] partner (whole kind-6 set in RAM) */
    u16 forb_lo, forb_hi;   /* forbidden (P - 0x800bc000) & 0xffff residues [lo, hi), lo == hi: none */
    struct fent t[NT - 1];  /* sprite files of tiers 0..NT-2 (size 0: tier missing) */
    u16 cost[NT + (NT & 1)];  /* expected decode cost per tier (+ a pad entry when NT is odd: 4-byte record size) (tools/tagload/tiercost.py: play volume x codec cycles);
                                 (1.2) the pad entry cost[NT]: bit t = an A0 copy precedes tier file t (mktag.py a0copy.json) */
};
_Static_assert(sizeof(struct chr) == 24 + 8 * (NT - 1) + 2 * (NT + (NT & 1)), "struct chr != mktag.py record");
struct dir {
    u32 magic;
    u32 strong_size;        /* bytes of the strong decoder at tl_strong */
    struct chr c[0x17];
};
extern u32 tl_strong[];
#ifdef DSR
#ifndef L2G
#error "-DDSR needs -DL2G (the block sits below G2AT)"
#endif
/* filled by mktag.py --dsr1: the block's disc entry (decoder + hole + model = the bytes of DSR_AT..) */
struct fent tl_dsrd = { 0x44525344, 0 };    /* 'DSRD' until mktag fills it */
struct fent tl_popsd = { 0x53504f50, 0 };   /* 'POPS': the POPS tables' sector */
/* the DSR1 tiers: NT .. NT + NX - 1 = DSR1, DSR1 + hottest 16 / 32 / 64 KB kept RLE (tiers 0 .. NT - 1 are the 1.2
 * ones, tl_dir).  A0 copies: bits NT.. of the mask cost[NT]. */
#define NX 4
struct xchr { struct fent t[NX]; u32 o1[NX]; u16 cost[NX]; };
struct xchr tl_dsrx[0x17] = { { { { 0x58525344, 0 } } } };  /* 'DSRX' until mktag fills it */
#endif
struct dir tl_dir __attribute__((section(".dir"))) = { 0x4c474154, 0 };    /* 'TAGL' */

static int filechar(int c)
{
    if (c < 0x17) return c;                                     /* (asked a thousand times in a load) */
    if (c == 0x17) return 2;
    if (c == 0x18) return 8;
    if (c == 0x19) return 7;
    return c;
}

static u32 stock_size(int idx) { return FTAB[idx * 2 + 1]; }
#ifdef DSR
/* tier n of character c (h = its tl_dir record): the file's entry, its expected decode cost */
static __attribute__((noinline)) const struct fent *TF(int c, const struct chr *h, int n)
{
    return n < NT ? &h->t[n] : &tl_dsrx[filechar(c)].t[n - NT];
}
static __attribute__((noinline)) u32 TCOST(int c, const struct chr *h, int n)
{
    return n < NT ? h->cost[n] : tl_dsrx[filechar(c)].cost[n - NT];
}
#endif

static u32 a8(u32 x) { return (x + 7) & ~7u; }

#if defined(A0COPY) || defined(TAGFRAMES)
/* (1.2 load time, docs/LOADTIME12.md) mktag.py puts a copy of the character's A0 file (+ relocation table, whole
 * sectors) right in front of every tier file: when the region has room for both (and the level file after them),
 * A0 + sprites come in one read, the sprites are moved down to their place (the bytes of the stock-order reads). */
static u32 r2k(u32 x) { return (x + 2047) & ~2047u; }
static u32 bcd2(u32 b) { return (b >> 4) * 10 + (b & 15); }
static u32 tobcd(u32 x) { return (x / 10) << 4 | x % 10; }
static u32 msf_add(u32 m, int d)
{
    u32 l = bcd2(m & 0xff) * 4500 + bcd2(m >> 8 & 0xff) * 75 + bcd2(m >> 16 & 0xff) + d;
    return tobcd(l / 4500) | tobcd(l / 75 % 60) << 8 | tobcd(l % 75) << 16;
}
#endif

#ifdef L2G
/* (mshvsf 1.1, mshspeed) the after-match quote / continue overlay writes GPU primitives at 0x801f5000-0x801f5300
 * while the characters are still drawn (regress gameover2): a packed sec1's head (header, tables, anchors) must not
 * lie there, or every group of that character is lost.  sec1 offset per character and tier: tl_l2o1 (mktag). */
#define L2HL 0x801f4f00u
#define L2HH 0x801f5300u
#define L2PROT 1024u
#ifndef TAGFRAMES
#define AFCOST DSMT
#endif
#if defined(DSR) || !defined(SETROOM)   /* without --setroom: the released loader, byte for byte */
#define O1T(x) (x)
u32 tl_l2o1[0x17 * L2NT] = { 1 };
#else
#define O1T(x) ((u32)(x) << 3)
u16 tl_l2o1[0x17 * L2NT] = { 1 };             /* / 8, rounded down (the window below has 256 bytes to spare) */
#endif
#ifdef TAGFRAMES
/* (1.3 --tag-frames) tiers AF1 .. AF1 + NAF - 1: the plain DSM file plus part of the restored arcade animations, a bigger
 * part per tier (tools/ap/afparts.py), in the layout of solo_files.  One run of files on the disc, character by
 * character, whole sectors.  size / 8 (0: this tier restores nothing more), packed sec1 offset / 8 */
#define NAF 3
#define AF1 (NT + 1)
#define AFCOST (DSMT + 1)          /* their decode cost: these files keep the hottest 16 KB of tiles RLE too */
struct { u32 msf; u16 size[0x17][NAF], o1[0x17][NAF]; } tl_af = { 0x31524641 };
#endif
#ifdef CALLS_ON                                 /* (room in the blob: only the tiers that have files, with --g4 --dsm5) */
#define L2P0 DSMT
#define L2PN (NT - 1 - DSMT)
#else
#define L2P0 0
#define L2PN L2NT
#endif
#ifndef DSR
u32 tl_l2pu[0x17 * L2PN * 2] = { 1 };         /* POPS, per file char x tier (mktag, l2.pops_info): unpacked file size;
                                               D | (RAM the load takes - unpacked size) << 16 | (o1 packed - o1) << 30 */
#endif
#endif
static u32 place(u32 cur, const struct chr *h)
{
    u32 p = a8(cur + 0x1c);                     /* P = data base (8-aligned), file at P - 0x1c */
    if (h->forb_lo != h->forb_hi) {
        u32 r = (p - SLOT0_BASE) & 0xffff;
        if (r >= h->forb_lo && r < h->forb_hi) p += a8(h->forb_hi - r);
    }
    return p;
}

static void spare(const struct fent *f)
{
    FTAB[SPARE * 2] = f->msf;
    FTAB[SPARE * 2 + 1] = f->size;
}

static void __attribute__((optimize("O2"))) mmove_down(u8 *d, const u8 *s, u32 n)  /* d < s, word-aligned */
{
    u32 *D = (u32 *)d; const u32 *S = (const u32 *)s;
    for (n = (n + 3) >> 2; n > 3; n -= 4, D += 4, S += 4) {     /* (up to 900 KB in a load) */
        u32 a = S[0], b = S[1], c = S[2], e = S[3];
        D[0] = a; D[1] = b; D[2] = c; D[3] = e;
    }
    while (n--) *D++ = *S++;
}

static void __attribute__((optimize("O2"))) reloc(u32 *W, const u16 *T, int d)      /* d: a multiple of 4; no jump leaves its 256 MB */
{
    u16 __attribute__((may_alias)) *H = (void *)W;
    u32 i;
    if (!d) return;
    while ((i = *T++) != 0xffff) W[i] += d;
    while ((i = *T++) != 0xffff) W[i] += d >> 2;
    while ((i = *T++) != 0xffff) H[2 * i] += d;
    while ((i = *T++) != 0xffff) H[2 * i] = ((H[2 * i] << 16) + (s16)*T++ + d + 0x8000) >> 16;
}

#ifdef SOLO_FRAMES
/* Per fighter SOLON files, each with more of the tiles that large frames use left in RLE, which decodes twice as fast
 * (soloframes.py SOLO_RLE).  One run of files on the disc, character by character; sizes in sectors. */
#define SOLON 3
struct { u32 msf; u16 size[0x17][SOLON]; } solo_files = { 0x32464153 };
static u8 solo_k[0x17];
#ifdef TCACHE_AT
/* The rest of the free RAM keeps decoded tiles (common/dsp/tilecache.S).  Its code comes with the sprite file, right in
 * front of the frame table.  TCROOM: what the faster files leave to it, more for the second step. */
#define TCACHE ((u32 *)TCACHE_AT)
#define TCTABLE (TCACHE_AT - 8u - 4096u)
#define TCROOM (pops ? 0 : 0x4000u + ((u32)(s & 2) << TCSTEP))
static const u8 *tc_src;                /* 0 (the blob is copied for every battle): neither fighter on point has his whole set */
#else
#define TCROOM 0
#endif

/* A complete frame table follows the sprite file. Only the table pointer
 * and the frame bits in the animation records change in the relocated A0. */
static void solo_anim(u8 *a0, u8 *sprites, u32 size, int whole)
{
    const u32 *tail = (const u32 *)(sprites + size - 12);
    u32 *blob = (u32 *)(a0 + tail[0]);
    const u32 *rp = tail - 2 * tail[2];
    blob[2] = (u32)(sprites + tail[1]) - (u32)blob;
#ifdef TCACHE_AT
    if (whole) tc_src = sprites + tail[1] - 4 * TCACHE_N;
#endif
    for (; rp < tail; rp += 2) {
        u8 *record = a0 + rp[0];
        record[0] = (u8)rp[1];
        record[3] = (record[3] & 0x8f) | ((rp[1] >> 4) & 0x70);
    }
}
#endif

#ifdef TAGOPT
/* TAG OFF: an assist partner plays from the game's own cut-down file (PLxx_11), in front of the two point fighters.
 * One run on the disc, character by character: [file + relocation table: n sectors] [HLPxx.SE].  mktag.py cut_run() */
#define CUT_BASE 0x801cd200u
#define CUT_INIT ((u32 *)0x8006514cu)           /* char init entry (linked for CUT_BASE) */
#define HLPN 10
struct { u32 msf; u8 n[0x18]; } cut_files = { 0x31545543 };
static signed char cut[4];
/* The last fight of BATTLE: after it the game loads the winner's partner whole (0x8002a270) over the loser's place in the
 * stock layout, 0x800bbfe4 or 0x801448e4 up to 0x801cd1e4, and code from there on.  So its two sides lie as in the stock
 * layout: the first below LAST2, the second between LAST2 and LASTEND, the partner behind them. */
#define LAST2   0x801448e4u
#define LASTEND 0x801cd1e4u
static u8 last;

/* the partners behind cur -> their end; load 0: only that */
static __attribute__((noinline)) u32 cut_load(u32 cur, int load)
{
    int s, k, c, f, n, at;
    u32 *F;
    for (s = 1; s < 4; s += 2) {
        c = cut[s];
        if (c < 0) continue;
        f = filechar(c); n = cut_files.n[f] << 11; at = 0;
        F = (u32 *)(((cur + 0x1c + 127) & ~127u) - 0x1c);       /* (no residue of the relocation is in the way) */
        cur = (u32)F + n;
        if (!load) continue;
        for (k = 0; k < f; k++) at += cut_files.n[k] + HLPN;
        FTAB[SPARE * 2] = msf_add(cut_files.msf, at);
        FTAB[SPARE * 2 + 1] = n + (HLPN << 11);
        RD(SPARE, F);
        k = (int)((u32)F + 0x1c - CUT_BASE);
        reloc(F, (const u16 *)((u32)F + ((F[5] + F[6] + 3) & ~3u)), k);
        flushcache();
        ((init_t)(CUT_INIT[c] + k))(k, CUT_BASE);
        REG(s + 8, (u8 *)F + F[3], 0);
        REG(s, (u8 *)F + F[5], 0);
        snd_help(s, (u8 *)cur);
    }
    return cur;
}
#endif

static u32 dspsize(int c, const struct chr *h, int t)
{
#ifdef SOLO_FRAMES
    if (t == NT) return (u32)solo_files.size[filechar(c)][solo_k[filechar(c)]] << 11;
#endif
#ifdef TAGFRAMES
    if (t >= AF1) return tl_af.size[filechar(c)][t - AF1] << 3;
#endif
#if defined(L2G) && !defined(G4)
    if (pops && t < NT - 1 && h->t[t].size) {                  /* unpacked at load time: the RAM the load takes */
        const u32 *u = tl_l2pu + 2 * (filechar(c) * L2NT + t);
        return u[0] + ((u[1] >> 16) & 0x3fff);
    }
#endif
#ifdef DSR
    return t == NT - 1 ? stock_size(c + 4) : TF(c, h, t)->size;
#else
    return t == NT - 1 ? stock_size(c + 4) : h->t[t].size;
#endif
}

#define KANJI_IDX 0x65                          /* file KANJI.TEX: char 0's texture data, read behind its sprites */
#define KANJI ((void (*)(void *))0x8002a244)  /* the stock reader: RD(0x65, a), *0x80070530 = a */
static u32 kanji_at(u32 dsp_end) { return ((dsp_end >> 3) + 1) << 3; }   /* the stock rounding (+8 when aligned) */
static int pst;     /* 1: the partners' kind-6 sets go to SPU like the mains' (only when nothing else fits) */
#ifdef SETROOM
/* (1.3 setroom) pst is a mask here: bit s set = the kind-6 set of slot s is in SPU, clear = it stays in RAM behind the
 * character's code, where the stock game keeps a partner's.  Every set in RAM leaves 7-12 KB of SPU to the banks. */
#define INSPU(s) (pst >> (s) & 1)
#define SETS_MAINS 5
#else
#define INSPU(s) (!((s) & 1) || pst)
#endif
#ifdef L2G
static u32 placet(u32 cur, const struct chr *h, int s, int c, int t)
{
    int k;
    u32 p = place(cur, h), o, a;
    for (k = 0; k < 4; k++) {
#ifdef DSR
        o = pops || t == NT - 1 ? 0 : t < NT ? tl_l2o1[filechar(c) * L2NT + t] : tl_dsrx[filechar(c)].o1[t - NT];
#else
#ifdef TAGFRAMES
        if (t >= AF1) o = O1T(tl_af.o1[filechar(c)][t - AF1]);
        else
#endif
        o = t < NT - 1 && !pops ? O1T(tl_l2o1[filechar(c) * L2NT + t]) : 0;     /* POPS: sec1 unpacked, as without L2 */
#endif
        if (!o) break;
        a = p - 0x1c + h->codefp[!INSPU(s)] + o;
        if (a >= L2HH || a + L2PROT <= L2HL) break;
        cur += a8(L2HH - a);                    /* move the character up until its sec1 head is past the overlay */
        p = place(cur, h);
    }
    return p;
}
#else
#define placet(cur, h, s, c, t) place(cur, h)
#endif

#ifdef L2G
/* PS2 POPS: COP0 PRid 0x200 (work/popsid/NOTES.md).  POPS_FORCE: TEST builds (mktag env POPS_FORCE=1; emulators: 2) */
static int on_pops(void)
{
    u32 p;
#ifdef POPS_FORCE
    return 1;
#endif
    __asm__ volatile ("mfc0 %0, $15" : "=r" (p));
    return p == 0x200u;
}

#ifndef G4
static void mcopy(u8 *d, const u8 *s, u32 n)   /* overlapping: d < s forwards, d > s backwards */
{
    if (d == s || !n) return;
    if (!(((u32)d | (u32)s | n) & 3)) {
        u32 *D = (u32 *)d; const u32 *S = (const u32 *)s; n >>= 2;
        if (d < s) while (n--) *D++ = *S++;
        else while (n--) D[n] = S[n];
    } else if (d < s) while (n--) *d++ = *s++;
    else while (n--) d[n] = s[n];
}

static const u8 *l2bs;
static u32 l2bp;
static u32 l2get(int nb)                        /* the G2 bit stream, LSB first (tools/l2/g2pack.py) */
{
    u32 r = 0;
    int k;
    for (k = 0; k < nb; k++, l2bp++) r |= ((l2bs[l2bp >> 3] >> (l2bp & 7)) & 1u) << k;
    return r;
}

/* POPS: the packed tier file just read to F (psize bytes) -> the unpacked tier file (= the file of a build without
 * --l2g, header offsets included; cut tiers: the bytes between groups are not rebuilt, the game never reads them).
 * sec1.. moves up by D, the groups are decoded down to their stock offsets (D, from mktag l2.pops_info, keeps every
 * group's output below its record), sec2.. moves down behind sec1.  -> RAM the load took (= the planner's dspsize). */
static u32 l2unpack(u8 *F, u32 psize, const u32 *u)
{
    u32 *hd = (u32 *)F;
    u32 o1p = hd[2], o2p = hd[3], o3p = hd[4], D = u[1] & 0xffffu, o1u = o1p - (u[1] >> 30);
    u32 ng, tl, out, p, o2u, i, k;
    u8 A[14], T[93], *g, *o;
    s16 DT[7];
    mcopy(F + o1p + D, F + o1p, psize - o1p);
    g = F + o1p + D;
    o2u = o1u + (g[4] | g[5] << 8);
    ng = g[6] | g[7] << 8;
    p = g[10] | g[11] << 8;                     /* group streams */
    tl = g[12] | g[13] << 8;
    for (k = 0; k < 14; k++) A[k] = g[16 + k];
    for (k = 0; k < 7; k++) DT[k] = (s16)(g[30 + 2 * k] | g[31 + 2 * k] << 8);
    for (k = 0; k < 93; k++) T[k] = g[44 + k];  /* B3[31], X[31], Y[31] */
    k = g[8] | g[9] << 8;                       /* anchor 0: stock offset of group 0 */
    out = g[k] | g[k + 1] << 8;
    o = F + o1u;
    for (i = 0; i < ng; i++) {
        u32 L, S, n, pt = 0, fl, xm, ym, tile, j, v, b3, xr, yr;
        const u8 *b;
        u8 *w = o + out;
        L = g[p++]; if (L == 255) { L = g[p] | g[p + 1] << 8; p += 2; }
        S = g[p++]; if (S == 255) { S = g[p] | g[p + 1] << 8; p += 2; } else S += 6;
        b = g + p; p += L;
        n = b[0]; j = 1;
        if (n == 127) { n = b[1]; j = 2; }
        w[0] = (u8)n; w[1] = 0;
        for (k = 0; k < 4; k++) w[2 + k] = b[j + k];
        w += 6;
        l2bs = b + j + 4; l2bp = 0;
        while (n--) {
            j = l2get(3);
            if (j < 7) { fl = A[2 * j]; xm = A[2 * j + 1] & 3; ym = A[2 * j + 1] >> 2; }
            else { fl = l2get(8); xm = l2get(2); ym = l2get(2); }
            if (!l2get(1)) tile = pt + 1;
            else { j = l2get(3); tile = j == 7 ? l2get(12) : pt + DT[j]; }
            tile &= 0xfff; pt = tile;
            j = l2get(5); b3 = j == 31 ? l2get(8) : T[j];
            if (xm == 3) xr = l2get(16); else { j = l2get(5); xr = j == 31 ? l2get(8) : T[31 + j]; }
            if (ym == 3) yr = l2get(16); else { j = l2get(5); yr = j == 31 ? l2get(8) : T[62 + j]; }
            v = tile | xm << 12 | ym << 14;
            *w++ = (u8)fl; *w++ = (u8)v; *w++ = (u8)(v >> 8); *w++ = (u8)b3;
            *w++ = (u8)xr; if (xm == 3) *w++ = (u8)(xr >> 8);
            *w++ = (u8)yr; if (ym == 3) *w++ = (u8)(yr >> 8);
        }
        out += S;
    }
    mcopy(o + out, g + p, tl);                  /* the stock tail */
    mcopy(F + o2u, g + (o2p - o1p), psize - o2p);
    hd[2] = o1u; hd[3] = o2u; hd[4] = o3p - (o2p - o2u);
    return u[0] + ((u[1] >> 16) & 0x3fff);
}
#endif
#endif

#define NOFIT 0x80400000u
static u32 total(signed char *list, int *tier, u32 start)
{
    int s;
    u32 cur = start;
    for (s = 0; s < 4; s++) {
        const struct chr *h;
        int c = list[s];
#ifdef TAGOPT
        if (last && s == 2) {
            if (cur > LAST2) return NOFIT;
            cur = LAST2;
        }
#endif
        if (c < 0) continue;
        h = &tl_dir.c[filechar(c)];
        cur = placet(cur, h, s, c, tier[s]) - 0x1c + h->codefp[!INSPU(s)] + dspsize(c, h, tier[s]);
        if (c == 0) cur = kanji_at(cur) + stock_size(KANJI_IDX);   /* Apocalypse: KANJI.TEX behind his sprites */
    }
#ifdef TAGOPT
    if (last && cur > LASTEND) return NOFIT;
#endif
    return cur;
}

#ifdef DSR
/* Tier policy with DSR1: two plans, the cheaper one (expected decode cost, mains x 3, partners x 2) is loaded.
 *   plan 0 = the 1.2 plan, to the letter: no block, tiers 0 .. NT - 1 (DSH1, DSM1, stock), the 1.2 floors and greedy
 *            step.  A tie keeps it: a team the block does not help loads exactly as on 1.2.
 *   plan 1 = the block resident (the region ends at DSR_AT), the same code with the DSR1 tiers where plan 0 has the
 *            DSM1 ones (xt): floors everybody DSR1; (DSRPST) the same with the partners' kind-6 sets in SPU; DSH1;
 *            DSH1 + pst.  No cut floor (plan 0 has it).  Not on POPS. */
static int fits(signed char *list, int *tier, u32 start) { return total(list, tier, start) <= REGION_END; }
static void setall(int *tier, int t) { tier[0] = tier[1] = tier[2] = tier[3] = t; }
static int xt(int v) { return dsr_on && v >= DSMT && v < NT - 1 ? v + (NT - DSMT) : v; }

static u32 dsr_plan1(signed char *list, int *tier, u32 start, int b)
{
    int s;
    u32 c = 0;
    dsr_on = b; pst = PSTALL;
    rend = (b ? DSR_AT : pops ? 0x801fea00u - 2048u : G2AT) - REGION_SHRINK;
    setall(tier, xt(DSMT));
    if (!fits(list, tier, start)) {
#ifdef DSRPST
        if (b) {
            pst = 1;
            if (fits(list, tier, start)) goto up;
            pst = PSTALL;
        }
#endif
        setall(tier, DSHT);
        if (!fits(list, tier, start)) pst = 1;
        if (!fits(list, tier, start)) {
            if (b) return ~0u;
            setall(tier, 0);
            if (!fits(list, tier, start)) return ~0u;
        }
    }
up:
    for (;;) {
        int bs = -1, bt = 0;
        u32 bg = 0, bd = 1;
        for (s = 0; s < 4; s++) {
            const struct chr *h;
            int v, old = tier[s];
            if (list[s] < 0) continue;
            h = &tl_dir.c[filechar(list[s])];
            for (v = (old >= NT ? old - (NT - DSMT) : old) + 1; v < NT; v++) {
                u32 g, d, a_, b_;
                int t = xt(v);
                if (t != NT - 1 && !TF(list[s], h, t)->size) continue;
                g = TCOST(list[s], h, old); d = TCOST(list[s], h, t);
                if (d >= g) continue;
                g = (g - d) * ((s & 1) ? 2 : 3);
                a_ = dspsize(list[s], h, t); b_ = dspsize(list[s], h, old);
                d = a_ > b_ ? ((a_ - b_) >> 8) + 1 : 1;
                if (g * bd <= bg * d) continue;
                tier[s] = t;
                if (fits(list, tier, start)) { bs = s; bt = t; bg = g; bd = d; }
                tier[s] = old;
            }
        }
        if (bs < 0) break;
        tier[bs] = bt;
    }
    for (s = 0; s < 4; s++)
        if (list[s] >= 0)
            c += (u32)TCOST(list[s], &tl_dir.c[filechar(list[s])], tier[s]) * ((s & 1) ? 2 : 3);
    return c;
}

static void dsr_plan(signed char *list, int *tier, u32 start)
{
    int tb[4], pb;
    u32 cb = ~0u;
    if (!pops) cb = dsr_plan1(list, tb, start, 1);
    pb = pst;
    if (cb >= dsr_plan1(list, tier, start, 0)) return;      /* leaves dsr_on 0, plan 0's pst and region end */
    tier[0] = tb[0]; tier[1] = tb[1]; tier[2] = tb[2]; tier[3] = tb[3];
    pst = pb; dsr_on = 1; rend = DSR_AT - REGION_SHRINK;
}
#endif

#ifndef DSR
/* the greedy step: while anything fits, the upgrade (any slot, any higher tier) with the largest saving of expected
 * decode cost per extra byte.  A macro: the released loader has it inside tl_main() */
#define GREEDY \
    for (;;) { \
        int bs = -1, bt = 0; \
        u32 bg = 0, bd = 1; \
        for (s = 0; s < 4; s++) { \
            const struct chr *h; \
            int t, old = tier[s]; \
            if (list[s] < 0) continue; \
            h = &tl_dir.c[filechar(list[s])]; \
            for (t = old + 1; t < NT; t++) { \
                u32 g, d, a, b; \
                if (t < NT - 1 && !h->t[t].size) continue; \
                if (h->cost[t] >= h->cost[old]) continue; \
                g = (u32)(h->cost[old] - h->cost[t]) * ((s & 1) ? 2 : 3); \
                a = dspsize(list[s], h, t); b = dspsize(list[s], h, old); \
                d = a > b ? ((a - b) >> 8) + 1 : 1; \
                if (g * bd <= bg * d) continue; \
                tier[s] = t; \
                if (total(list, tier, start) <= REGION_END) { bs = s; bt = t; bg = g; bd = d; } \
                tier[s] = old; \
            } \
        } \
        if (bs < 0) break; \
        tier[bs] = bt; \
    }

#ifdef SETROOM
/* -> the plan's cost */
static u32 greedy(signed char *list, int *tier, u32 start)
{
    int s;
    u32 c = 0;
    GREEDY
    for (s = 0; s < 4; s++)
        if (list[s] >= 0) c += (u32)tl_dir.c[filechar(list[s])].cost[tier[s] > NT ? AFCOST : tier[s]] * ((s & 1) ? 2 : 3);
    return c;
}

/* every character at least plain DSM with the sets of mask m in SPU, then the greedy step.  ~0: does not fit */
static u32 plan_sets(signed char *list, int *tier, u32 start, int m)
{
    pst = m;
    tier[0] = tier[1] = tier[2] = tier[3] = DSMT;
    return total(list, tier, start) > REGION_END ? ~0u : greedy(list, tier, start);
}

/* The mains' sets stay in RAM (both, else one) when every character still gets a DSM tier and the plan costs at most
 * SETROOM percent of the one with both sets in SPU.  When that one does not fit, partners' sets go to SPU too, one before
 * both, before anybody gets a DSH1 tier.  -> 0: no plan without DSH1 */
static int plan_room(signed char *list, int *tier, u32 start)
{
    static const u8 ram[3] = { 0, 4, 1 }, spu[3] = { 13, 7, 15 };
    u32 c = plan_sets(list, tier, start, SETS_MAINS), d;
    int k;
    for (k = 0; k < 3; k++) {
        d = plan_sets(list, tier, start, c == ~0u ? spu[k] : ram[k]);
        if (d != ~0u && (c == ~0u || d * 100 <= c * SETROOM)) return 1;
    }
    return plan_sets(list, tier, start, SETS_MAINS) != ~0u;
}
#endif
#endif

#ifdef TAGFRAMES
/* What is left after the plan goes to arcade frames: every character one step, mains first, then the next step.  The
 * hot tiers of the others give way, but the plan never costs more than the 1.2 plan of the team (lim: the same tables
 * with the bytes the 1.2 files took more; no DSM plan there: any DSM plan is cheaper). */
static void plan_frames(signed char *list, int *tier, u32 start)
{
    static const u8 order[4] = { 0, 2, 1, 3 };
    int m = pst, k, s, i, t[4], af[4];
    u32 lim;
    for (s = 0; s < 4; s++) t[s] = af[s] = DSMT;
    shrink = OLDSIZE;
    pst = SETS_MAINS;
    lim = total(list, t, start) > REGION_END ? ~0u : greedy(list, t, start);
    shrink = 0;
    pst = m;
    for (k = AF1; k < AF1 + NAF; k++)
        for (i = 0; i < 4; i++) {
            int o = order[i], old = af[o];
            if (list[o] < 0 || !tl_af.size[filechar(list[o])][k - AF1]) continue;
            af[o] = k;
            for (s = 0; s < 4; s++) t[s] = af[s];
            if (total(list, t, start) > REGION_END || greedy(list, t, start) > lim) af[o] = old;
            else for (s = 0; s < 4; s++) tier[s] = t[s];
        }
}
#endif

#ifdef DEFER
/* (defer.c) a partner's sprite file is read in the fight intro: the note for it.  hdr: its words 1..4, which mktag.py puts
 * at the end of the A0 file for the tiers from DSMT on. */
static struct djob later[3];
static int nlater;

static void note(u32 *F, const u32 *hdr, u32 msf, u32 size, u8 *ov)
{
    struct djob *j = &later[nlater++];
    int k;
    F[0] = 6;
    for (k = 0; k < 4; k++) F[k + 1] = hdr[k];
    j->msf = msf; j->words = (size + 3) >> 2; j->dst = (u8 *)F; j->ov = ov;
}

#ifdef CALLS_ON
static struct djob cjob;                        /* COMMON's calls; ov: they go to sound RAM */
static u32 creg[4][2];
struct { u32 lba, raw; u16 words[NCALLCH]; u8 order[CALLS_COPIES][NCALLCH]; } tl_callf = { 0x464c4143 };  /* mktag.py */

/* what to read when slot s is out first: the calls of the other three and COMMON's, as far as they have none in sound RAM
 * and as they fit into s's sprites, from the copy where they lie closest together */
static void calls_list(struct calls *a, int s)
{
    struct { u32 use; int n; } f[NCALLCH], *e;                  /* per file: for whom, sectors */
    struct { int c, at; } h[6];                                 /* those of a copy that are asked for: COMMON's three times */
    u32 w, room = creg[s][1] - a->reg[s], best = ~0u, *rd = CTAB->rd[s];
    int k, c, i, q, at, end, cost, n, copy = 0;
    for (c = 0; c < NCALLCH; c++) { f[c].use = 0; f[c].n = (tl_callf.words[c] + 511) >> 9; }
    for (q = 0; q < 5; q++) {                                   /* (three fighters: COMMON's first) */
        k = a->need & 15 ? q : 4 - q;
        if (k == s || !(a->need >> k & 1 || (k < 4 && CTAB->over[k]))) continue;
        c = k == 4 ? NCALLCH - 1 : filechar(a->ch[k]);
        w = 4 * tl_callf.words[c];
        if (!w || (!f[c].use && w > room)) continue;
        if (!f[c].use) room -= w;
        f[c].use |= 1 << k;
    }
    for (i = 0; i < CALLS_COPIES; i++) {                        /* (the load waits for this: one look at each copy) */
        const u8 *o = tl_callf.order[i];
        for (at = copy, n = 0, k = NCALLCH; k--; at += e->n) {
            e = &f[c = *o++];
            if (e->use) { h[n].c = c; h[n++].at = at; }
        }
        copy = at;
        for (s = 0; s < (f[NCALLCH - 1].use ? 3 : 1); s++) {
            u32 l[4] = { 0, 0, 0, 0 };
            q = s; end = -1; cost = 0; c = 0;
            for (k = 0; k < n && (u32)cost < best; k++) {
                if (h[k].c == NCALLCH - 1 && q--) continue;
                at = h[k].at; e = &f[h[k].c];
                if (end >= 0) cost += at - end < CALLS_NEAR ? at - end : CALLS_NEAR;
                l[c++] = at | tl_callf.words[h[k].c] << 12 | e->use << 26;
                end = at + e->n;
            }
            if ((u32)cost < best) { best = cost; for (k = 0; k < 4; k++) rd[k] = l[k]; }
        }
    }
}

/* after the last read: calls.c to its two places, what the loader knows about this fight to it, and its hooks */
static void calls_start(signed char *list, u32 cur)
{
    struct calls *a = CALLS;
    u32 w, at = 0, end = REGION_END;
    int s, k;
    mmove_down((u8 *)CALLS_LAST, (const u8 *)tl_calla, CALLS_A_N - CALLS_TAB);
    CTAB->lba = tl_callf.lba; CTAB->raw = tl_callf.raw;
    mmove_down((u8 *)CALLS_B, (const u8 *)tl_callb, CALLS_B_N);
    cjob.words = 0;
    for (s = 0; s < 4; s++) {
        k = list[s] < 0 ? ~list[s] : s;
        a->ch[s] = list[k];
        a->reg[s] = list[s] < 0 ? 0 : creg[s][0];
    }
    a->cs = snd_calls.cs; a->dst = snd_calls.dst;
    if (snd_calls.on && !pops) {
        a->need = snd_calls.need;
        w = tl_callf.words[NCALLCH - 1];
        cur = a8(cur);
#ifdef TCACHE_AT
        if (TCACHE[-1] == TCACHE_AT) end = TCTABLE;
#endif
        k = CTAB->raw;
        if (a->cs) {                            /* to sound RAM, through a partner's place or what is left of RAM */
            u32 n = CALLS_SECTORS, b = 2048;
            if (nlater) cur = (u32)later[0].dst + 4096;
            else if (cur + CALLS_COMMON > end) {
                n = (end - cur) >> 11;
                if (!n) { n = 1; b = CALLS_BIT; k += CALLS_SECTORS; }
            }
            a->at = a->cs;
            CTAB->k = k; CTAB->n = n; CTAB->size = b; CTAB->buf = (u8 *)cur; CTAB->rem = CALLS_COMMON;
            w = n * b < CALLS_COMMON ? n * b >> 2 : CALLS_COMMON >> 2;
            if (nlater || cur + 4 * w <= end) at = cur;
#ifdef TCACHE_AT
            if (at && TCACHE[-1] == TCACHE_AT) { a->tc = 1; TCACHE[-1] = 0; }
#endif
        } else if ((a->need & 15) != 15 && cur + 4 * w <= end) {
            at = cur; a->lib = (u32 *)at; a->end = a->lib + w;
            for (k = s = 0; tl_callf.order[0][s] != NCALLCH - 1; s++) k += (tl_callf.words[tl_callf.order[0][s]] + 511) >> 9;
        }
        if (at) {
            cjob.msf = msf_add(0x000200, CALLS_LBA(k));
            cjob.words = w; cjob.dst = (u8 *)at; cjob.ov = (u8 *)a->cs;
        }
        a->need = at ? a->need & ~16u : a->need | 16;
        if (!at) a->cs = 0;
        for (s = 0; s < 4; s++) CTAB->over[s] = list[s] < 0 || a->need != 16 || cur + CALLS_BIT > end ? 0 : snd_calls.over[s];
        if (a->need == 16) {                    /* COMMON's on their way to sound RAM: calls.c hand() */
            u32 n = (end - cur) >> 11, b = 2048;
            k = CTAB->raw;
            if (!n) { n = 1; b = CALLS_BIT; k += CALLS_SECTORS; }
            CTAB->k = k; CTAB->n = n; CTAB->size = b; CTAB->buf = (u8 *)cur;
        }
        for (s = 0; s < 4; s++) if (a->reg[s]) calls_list(a, s);
    }
    *(u32 *)0x80020c94u = 0x0c000000u | (CALLS_GATE >> 2 & 0x3ffffff);
    *(u32 *)0x80063164u = 0x0c000000u | (CALLS_ASK >> 2 & 0x3ffffff);
    flushcache();
}
#endif

static void dfr_start(void)                     /* after the last read: defer.c is at its place */
{
    struct dfr *d = DFR;
#ifdef CALLS_ON
    struct djob *j = d->job;
    d->last = (void (*)(struct dfr *))DFR_LAST;                 /* (the hand-over at the KO reads with it too) */
    if (!nlater && !cjob.words) return;
    if (cjob.words) {                           /* COMMON's calls first: a partner's place can be on their way */
        mmove_down((u8 *)j++, (const u8 *)&cjob, sizeof cjob);
        if (cjob.ov) { j->words = 0; j->msf = CALLS_UP; j++; }
        d->job[0].ov = 0;
    }
    later[nlater].words = 0; later[nlater].msf = 0;
    mmove_down((u8 *)j, (const u8 *)later, sizeof later);
#else
    if (!nlater) return;
    later[nlater].words = 0;
    mmove_down((u8 *)d->job, (const u8 *)later, sizeof later);
#endif
    d->j = d->job; d->words = d->t0 = 0; d->st = D_ARMED;
    *(u32 *)0x80020c94u = 0x0c000000u | (DFR_TICK >> 2 & 0x3ffffff);
    *(u32 *)0x8007c380u = 0x08000000u | (DFR_CMD >> 2 & 0x3ffffff);
    *(u32 *)0x8007c384u = 0;
    *(u32 *)0x8007ccecu = 0x08000000u | (DFR_ASK >> 2 & 0x3ffffff);
    *(u32 *)0x8007ccf0u = 0;
    flushcache();
}
#endif

#ifdef VSPRE
#include "vstake.h"

/* the A0 file of h to T, if the VS screen's reader has it in RAM */
static __attribute__((noinline)) int a0_here(const struct chr *h, u8 *T)
{
    u8 *a = vs_take(h->a0.msf);
    if (a <= T) return 0;
    mmove_down(T, a, r2k(h->a0.size));
    return 1;
}
#else
#define a0_here(h, T) 0
#endif

int tl_main(signed char *list)
{
    int s, k, tier[4];
    u32 cur, p, start;
#ifdef TAGOPT
    u32 cutat;
#endif
#ifdef DEFER
    u32 dh[4];
    int defer;
    nlater = 0;
#endif

    tl_dbg[0] = 0; tl_dbg[1] = 0; tl_dbg[2] = 0;
#ifdef L2G
    *(volatile u32 *)G2AT = 0;                  /* every battle load: the EXE gate sees no image until it is copied */
#ifdef TCACHE_AT
    TCACHE[-1] = 0;                         /* off until everything is loaded */
#endif
    pops = on_pops();
    if (pops) {                                 /* POPS: the EXE sites back to their stock words (no gate call ever) */
#ifdef DSR
        spare(&tl_popsd);                       /* the POPS tables first: one sector, over the image */
        RD(SPARE, tl_l2img);
#endif
#ifdef G4
        for (s = 0; s < 0x17; ++s) {
            struct chr *h = &tl_dir.c[s];
            h->cost[NT] = 0;  /* native tiers have no preceding A0 copy */
            for (k = L2P0; k < NT - 1; ++k) {
                const u32 *entry = tl_l2pu + 2 * (s * L2PN + k - L2P0);
                h->t[k].msf = entry[0];
                h->t[k].size = entry[1];
            }
        }
#endif
        for (k = 0; k < (int)tl_l2rs[0]; k++) *(u32 *)tl_l2rs[1 + 2 * k] = tl_l2rs[2 + 2 * k];
        flushcache();
    }
#endif
    snd_reset();                                                /* every battle, also when declining: stock tables */
    if (tl_dir.magic != 0x4c474154) { tl_dbg[0] = 0xfd; return 0; }
    /* only where tools/gameplay/tagmode.py switches the tag rules on: BATTLE (arcade, 0), VERSUS (1) and TRAINING
     * (2; one dummy without a partner, tools/gameplay/training.py) with a human player.  Elsewhere (hero battle,
     * attract demo) partners are assist-only, and the assist code exists only in the cut-down partner files: stock
     * loading.  (CROSS OVER loads full partners itself.) */
#ifdef HERO
    /* (1.2 --hero) and HERO BATTLE (5): its teams of two play by the tag rules too (tagmode.py build_hero) */
    if ((unsigned)*(signed char *)0x800250ac > 5 || !((0x27 >> *(signed char *)0x800250ac) & 1) || !*(u8 *)0x80070a91) { tl_dbg[0] = 0xf9; return 0; }
#else
    if (*(signed char *)0x800250ac < 0 || *(signed char *)0x800250ac > 2 || !*(u8 *)0x80070a91) { tl_dbg[0] = 0xf9; return 0; }
#endif
#ifdef TAGOPT
    /* TAG OFF: the stock rules, assist partners (one unused high bit of the mask selects them in the battle-init hook).
     * A partner who is nobody's point fighter gets his cut-down file, as from the stock loader. */
    cut[1] = cut[3] = -1;
    last = 0;
    if (*(volatile u8 *)0x800243ca) {
        last = !*(volatile u8 *)0x800250ac && *(volatile u8 *)0x800707c4 == 7;
        u32 m = 0x80000000u;
        for (s = 1; s < 4; s += 2)
            if (list[s] > 0) { cut[s] = list[s]; list[s] = -1; m |= 1u << cut[s]; snd_cut |= 1 << s; }
        *(volatile u32 *)0x800250c0 |= m;
    }
#endif
    for (s = 0; s < 4; s++) {
        tier[s] = 0;
        if (list[s] < 0) continue;
        if (list[s] > 0x19) { tl_dbg[0] = 0xfc; return 0; }                    /* no such id */
    }
    /* entries < 0 share the data of another slot (the stock dedup: mirror characters and the solo characters'
     * dummy partner, e.g. Cyber-Akuma's team word 0x26 in both slots of a side): nothing to load, tier nibble 15
     * (the meter shows it blank) */
#ifdef FDEDUP
    /* (dsm2) U.S. Agent / Mephisto / Armored Spider-Man (0x17-0x19) use the files of 02 / 08 / 07, and one character
     * init sets the tables of both ids (PL07 init 0x800bc53c = 0x800bc564: 0x800bc004 id 7, 0x800bc298 id 0x19): with
     * the base character in an earlier slot the second copy only repeated the first.  Share it like the stock mirror
     * dedup (entry = ~slot: the stock code after the loop copies the sprite registrations). */
    for (s = 1; s < 4; s++) {
        if (list[s] < 0) continue;
        for (k = 0; k < s; k++)
            if (list[k] >= 0 && filechar(list[k]) == filechar(list[s])) { list[s] = ~k; break; }
    }
#endif
    for (s = 0; s < 4; s++)
        if (list[s] < 0) tl_dbg[1 + (s >> 1)] |= 15 << (4 * (s & 1));
    start = *(u32 *)(tl_dbg + 8);
    if (start < 0x80094800u || start > REGION_START) start = REGION_START;
#ifdef TAGOPT
    /* A TRAINING fight has three fighters.  The training mode sits where its stage keeps the work area of the super move
     * backgrounds, and gives them this one (tools/training/training.c work_area). */
    if (*(volatile signed char *)0x800250ac == 2) start += 0x5800u;
    cutat = start;
    if (!last) start = cut_load(start, 0);
#endif
    /* plan: everybody DSM1, or if that does not fit everybody on the smallest tier (else stock).  Then, while anything fits, the upgrade (any
     * slot, any higher tier) with the largest saving of expected decode cost per extra byte; mains weigh 3,
     * partners 2 (tag battles: both play, team supers draw both). */
    /* floors, each only when the previous one does not fit: everybody DSM1; everybody DSH1; + the partners' kind-6
     * sets in SPU (like the mains'; the sound level drops to make room); everybody on the cut tier (the greedy step
     * below upgrades cut characters back to DSH1 first, so only as many as needed stay cut).  tools/tagload/fitall.py
     * proves the last floor fits every team on every stage. */
#ifdef DSR
    dsr_plan(list, tier, start);
    snd_pst = pst;
    if (!fits(list, tier, start)) { tl_dbg[0] = 0xfe; return 0; }   /* never (fitall.py: plan 0 = the 1.2 floors) */
    tl_dbg[3] = dsr_on | pst << 1;           /* (tests) bit 0: the DSR1 block is resident, bit 1: pst */
#else
    pst = PSTALL;
#ifdef SOLO_FRAMES
    if (*(volatile u8 *)0x800243ca && !*(volatile u8 *)0x800243c9) {
        for (s = 0; s < 4; s++) tier[s] = NT;
        for (s = 0; s < 0x17; s++) solo_k[s] = 0;
#ifdef SETROOM
        pst = 0;
        snd_pst = pst;
#endif
        if (total(list, tier, start) > REGION_END)         /* one of the two gives way: parts of his frames, or none */
            for (s = 2 * (AF1 + NAF) - 1; s >= 2 * DSMT; s--) {
                k = s & 1 ? 2 : 0;
                if (s >> 1 == NT || list[k] < 0 || (s >> 1 != NT - 1 && !dspsize(list[k], &tl_dir.c[filechar(list[k])], s >> 1))) continue;
                tier[k] = s >> 1;
                if (total(list, tier, start) <= REGION_END) break;
                tier[k] = NT;
            }
        if (total(list, tier, start) <= REGION_END) {
            for (s = 0; s < 2 * (SOLON - 1); s++) {        /* the free RAM, P1 and P2 in turn */
                u8 *k = &solo_k[filechar(list[s & 1 && list[2] >= 0 ? 2 : 0])];
                if (*k < SOLON - 1 && (++*k, total(list, tier, start) + TCROOM > REGION_END)) --*k;
            }
            goto planned;
        }
    }                                                       /* (a team too big for that: parts of the frames, below) */
#endif
#ifdef SETROOM
    if (plan_room(list, tier, start)) {
#ifdef TAGFRAMES
        /* EX OPTIONS, ARCADE FRAMES OFF: only where the row is on the screen (8 MB console; on 2 MB it comes with TAG OFF) */
        if (!pops && !(*(volatile u8 *)0x800243c9 && (tl_dbg[15] || *(volatile u8 *)0x800243ca))) plan_frames(list, tier, start);
#endif
        snd_pst = pst;
        goto planned;
    }
#ifdef NOSLOW                                    /* mktag --dsm5: no tier below the plain one (fit5.py: every team fits) */
    tl_dbg[0] = 0xfe;
    return 0;
#endif
    pst = SETS_MAINS;
#define PST_ALL 15
#else
#define PST_ALL 1
#endif
    for (s = 0; s < 4; s++) tier[s] = DSMT;
#ifdef C13
    /* (1.3 c13fit, mktag --c13cut: never the DSH1 decoder) tiers 0-5 are trimmed DSM1 files (tools/tagload/dsmcut.py,
     * most cut first).  Floors: everybody DSM1; + the partners' kind-6 sets in SPU; everybody on the most-cut tier.  The
     * greedy step below gives the bytes back (a cut tier costs 800 units per KB cut: mains, then partners, uncut first). */
    if (total(list, tier, start) > REGION_END) pst = PST_ALL;
    if (total(list, tier, start) > REGION_END)
        for (s = 0; s < 4; s++) tier[s] = 0;
#else
    if (total(list, tier, start) > REGION_END)
        for (s = 0; s < 4; s++) tier[s] = DSHT;
    if (total(list, tier, start) > REGION_END) pst = PST_ALL;
    if (total(list, tier, start) > REGION_END)
        for (s = 0; s < 4; s++) tier[s] = 0;
#endif
    snd_pst = pst;
    if (total(list, tier, start) > REGION_END) { tl_dbg[0] = 0xfe; return 0; }   /* never (fitall.py) */
#ifndef PLANOPT
#ifdef SETROOM
    greedy(list, tier, start);
#else
    GREEDY
#endif
#else
    /* (1.3 test, mktag --dsm2) the greedy step above is not always the cheapest plan: with other file sizes it can end
     * on a plan that costs more than the one it finds with the 1.2 sizes.  Here every tier combination is tried
     * instead, cheapest tiers first: the plan is the one with the lowest expected decode cost (mains 3, partners 2)
     * that fits; the floor plan stays when nothing is cheaper.  Floors and pst are as chosen above, and when the
     * everybody-DSM floor fits no tier below DSM is tried (the greedy step never went below its floor either).  A combination is
     * laid out (total) only when its cost beats the best so far and its plain byte sum fits (total() is never below
     * start + the sum of code offsets and sizes). */
    {
        int t4[4], lo = tier[0] == DSMT ? DSMT : 0;     /* everybody DSM fits: nobody below it (no slow codec) */
        u32 best = 0, c, lb;
        const struct chr *h;
        for (s = 0; s < 4; s++) {
            t4[s] = NT - 1;
            if (list[s] >= 0) best += (u32)tl_dir.c[filechar(list[s])].cost[tier[s]] * (3 - (s & 1));
        }
        do {
            c = 0; lb = start;
            for (s = 0; s < 4; s++) {
                if (list[s] < 0) continue;
                h = &tl_dir.c[filechar(list[s])];
                if (t4[s] < NT - 1 && !h->t[t4[s]].size) break;
                c += (u32)h->cost[t4[s]] * (3 - (s & 1));
                lb += h->codefp[!INSPU(s)] + dspsize(list[s], h, t4[s]);
            }
            if (s == 4 && c < best && lb <= REGION_END && total(list, t4, start) <= REGION_END) {
                best = c;
                for (s = 0; s < 4; s++) if (list[s] >= 0) tier[s] = t4[s];
            }
            for (s = 0; s < 4; s++) {
                if (list[s] >= 0 && --t4[s] >= lo) break;
                t4[s] = NT - 1;
            }
        } while (s < 4);
    }
#endif
#endif /* DSR */
#if defined(SOLO_FRAMES) || defined(SETROOM)
planned:
#endif
#ifdef CALLS_ON
    snd_calls.on = *(signed char *)0x800250ac != 2;             /* not in TRAINING; the game has none with Apocalypse */
    for (s = 0; s < 4; s++) if (!list[s]) snd_calls.on = 0;
    snd_calls.room = tier[0] == NT || tier[2] == NT ? 0x7fff0000 : (int)(REGION_END - total(list, tier, start));
#endif
    snd_plan(list);
#ifdef TAGOPT
    if (!last) cut_load(cutat, 1);
#endif
    /* load, in slot order */
    cur = start;
    for (s = 0; s < 4; s++) {
        const struct chr *h;
        u8 *F, *T;
        u32 *hdr, need, dsz;
        int c = list[s];
        if (c < 0) continue;
        h = &tl_dir.c[filechar(c)];
#ifdef TAGOPT
        if (last && s == 2) cur = LAST2;
#endif
        p = placet(cur, h, s, c, tier[s]);
        F = (u8 *)(p - 0x1c);
#ifdef DEFER                                    /* not in TEAM VERSUS (mt_vsmode: all four are on the screen from the start) */
        defer = (s & 1) && c && !pops && tier[s] >= DSMT && tier[s] != NT - 1 && tier[s] != NT && !*(volatile u8 *)0x800100f0u;
#define DHDR(at) do { for (k = 0; k < 4; k++) dh[k] = ((u32 *)((at) + h->a0.size))[4 * (tier[s] - DSMT) + k - 4 * (NT + NAF + 1 - DSMT)]; } while (0)
#else
#define defer 0
#endif
#ifdef DSR
#define TFS TF(c, h, tier[s])
#else
#define TFS (&h->t[tier[s]])
#endif
#ifdef A0COPY
#ifdef DSR
        if (tier[s] != NT - 1 && (h->cost[NT] >> tier[s] & 1)) {            /* cost[NT] (pad): tiers with a copy */
#else
        if (tier[s] < NT - 1 && (h->cost[NT] >> tier[s] & 1)) {             /* cost[NT] (pad): tiers with a copy */
#endif
            u32 a0p = r2k(h->a0.size), tr = r2k(TFS->size);
            if ((u32)F + a0p + tr + r2k(snd_lvbytes(c)) <= REGION_END + 2048) {
                FTAB[SPARE * 2] = msf_add(TFS->msf, -(int)(a0p >> 11));
                if (defer) tr = 0;
                FTAB[SPARE * 2 + 1] = a0p + (defer ? 0 : TFS->size);
                if (!a0_here(h, F)) RD(SPARE, F);
                else if (!defer) {                              /* the sprites behind it */
                    spare(TFS);
                    RD(SPARE, F + a0p);
                }
                hdr = (u32 *)F;
#ifdef DEFER
                if (defer) DHDR(F);
#endif
                reloc((u32 *)F, (const u16 *)(F + ((h->a0size + 3) & ~3u)), (int)(p - SLOT0_BASE));
                flushcache();
                ((init_t)(INIT_TAB[c] + (p - SLOT0_BASE)))((int)(p - SLOT0_BASE), SLOT0_BASE);
                if (!INSPU(s))
                    REG(s + 8, F + hdr[3], 0);
                else
                    STASH(s + 8, F + hdr[3], 4, hdr[4], snd_stash(s, SPU_STASH[s]));
                if (!snd_load(s, c, F + hdr[5], F + a0p + tr) && !(s & 1))     /* a level file: after the sprites */
                    SND(s + 1, F + hdr[5], hdr[6]);
                T = F + a0p;
                F = (u8 *)(p - 0x1c + h->codefp[!INSPU(s)]);
                dsz = TFS->size;
#ifdef DEFER
                if (defer) note((u32 *)F, dh, TFS->msf, dsz, 0);
                else
#endif
                mmove_down(F, T, tr);
#ifdef L2G
#ifndef G4
                if (pops) dsz = l2unpack(F, dsz, tl_l2pu + 2 * (filechar(c) * L2NT + tier[s]));
#endif
#endif
                goto loaded;
            }
        }
#endif
        need = a8(h->a0.size) + 2048;
        T = F;
        if ((u32)F + need > REGION_END + 2048)                 /* no room for the whole file here: read it */
            T = (u8 *)((REGION_END + 2048 - need) & ~7u);      /*  higher up, keep sound, move code down   */
        spare(&h->a0);
        if (!a0_here(h, T)) RD(SPARE, T);
        hdr = (u32 *)T;                                         /* u32 3, (off, size) x 3 */
#ifdef DEFER
        if (defer) DHDR(T);
#endif
        if (T != F)                                             /* header + sec1 + sec2 (sec2 ends the moved part) */
            mmove_down(F, T, hdr[3] + hdr[4]);
        reloc((u32 *)F, (const u16 *)(T + ((h->a0size + 3) & ~3u)), (int)(p - SLOT0_BASE));
        flushcache();
        ((init_t)(INIT_TAB[c] + (p - SLOT0_BASE)))((int)(p - SLOT0_BASE), SLOT0_BASE);
        hdr = (u32 *)F;
        if (!INSPU(s))
            REG(s + 8, F + hdr[3], 0);
        else
            STASH(s + 8, F + hdr[3], 4, hdr[4], snd_stash(s, SPU_STASH[s]));
        /* sec3 = sound bank, still intact at T; a level file (smaller) is read over it */
        if (!snd_load(s, c, T + hdr[5], T + hdr[5]) && !(s & 1))
            SND(s + 1, T + hdr[5], hdr[6]);
        F = (u8 *)(p - 0x1c + h->codefp[!INSPU(s)]);
#ifdef SOLO_FRAMES
        if (tier[s] >= NT) {
#ifdef TAGFRAMES
            if (tier[s] > NT) {
                u32 n = 0;
                const u16 *z = tl_af.size[0], *e = &tl_af.size[filechar(c)][tier[s] - AF1];
                while (z < e) n += (*z++ + 255) >> 8;
                FTAB[SPARE * 2] = msf_add(tl_af.msf, n);
                FTAB[SPARE * 2 + 1] = *e << 3;
            } else
#endif
            {
                u32 n = 0;
                const u16 *z = solo_files.size[0], *e = &solo_files.size[filechar(c)][solo_k[filechar(c)]];
                while (z < e) n += *z++;
                FTAB[SPARE * 2] = msf_add(solo_files.msf, n);
                FTAB[SPARE * 2 + 1] = (u32)*e << 11;
            }
#ifdef DEFER
            if (defer) {
                dsz = FTAB[SPARE * 2 + 1];
                note((u32 *)F, dh, FTAB[SPARE * 2], dsz, (u8 *)(p - 0x1c));
                goto loaded;
            }
#endif
            dsz = RD(SPARE, F);
            solo_anim((u8 *)(p - 0x1c), F, dsz, tier[s] == NT);
        } else
#endif
        if (tier[s] == NT - 1) dsz = RD(c + 4, F);
        else {
            spare(TFS);
#ifdef DEFER
            if (defer) {
                dsz = TFS->size;
                note((u32 *)F, dh, TFS->msf, dsz, 0);
                goto loaded;
            }
#endif
            dsz = RD(SPARE, F);
#ifdef L2G
#ifndef G4
            if (pops) dsz = l2unpack(F, dsz, tl_l2pu + 2 * (filechar(c) * L2NT + tier[s]));
#endif
#endif
        }
#ifdef A0COPY
    loaded:
#endif
        REG(s, F, 0);
        cur = (u32)F + dsz;
#ifdef CALLS_ON
        creg[s][0] = (u32)F + CALLS_FRONT; creg[s][1] = (u32)F + ((u32 *)F)[2] - CALLS_BACK;
        if (tier[s] == NT - 1) { creg[s][0] = (u32)F + CALLS_RAW_AT(filechar(c)); creg[s][1] = creg[s][0] + CALLS_RAW_N; }
#endif
        if (c == 0) {                                           /* Apocalypse (the stock 0x8002a564 does the same) */
            cur = kanji_at((u32)F + dsz);
            KANJI((void *)cur);
            cur += stock_size(KANJI_IDX);
        }
        tl_dbg[1 + (s >> 1)] |= tier[s] << (4 * (s & 1));        /* [1] tiers P1 main | P1 partner << 4, [2] P2 */
    }
#ifdef TAGOPT
    if (last) cur = cut_load(cur, 1);
#endif
    if (tl_dir.strong_size) {                                    /* after the last read: spill zone is ours */
        u32 n = tl_dir.strong_size >> 2;
        mmove_down((u8 *)STRONG_AT, (const u8 *)tl_strong, 4 * n);
        flushcache();
#ifdef MCFIX
        /* --mcfix (MvC rc1 lesson): the meter part is installed now; kill the arena copy's magic so the battle-init
         * MCOPY (tools/speed/meter.S chunk C) cannot re-copy it from arena bytes the game may have reused meanwhile.
         * Declined (stock-loader) battles keep MCOPY: the glue re-reads the blob into the arena right before. */
        if (n > (MRAM_AT - STRONG_AT) >> 2) tl_strong[(MRAM_AT - STRONG_AT) >> 2] = 0;
#endif
    }
#ifdef DSR
    if (dsr_on) {                               /* the last read: decoder + global model, in place (whole sectors: */
        spare(&tl_dsrd);                        /* the spill lands in the G2 area, written below)                  */
        RD(SPARE, (void *)DSR_AT);
        flushcache();
    }
#endif
#ifdef L2G
    if (!pops) {                                                 /* after the last read: image, RAM block zeroed, */
        u32 *d = (u32 *)G2AT;                                    /* magic word last (the gate's key) */
#ifdef TCACHE_AT
        if (tc_src) {
            mmove_down((u8 *)TCACHE, tc_src, 4 * TCACHE_N);
            if (a8(cur) + 16384 < TCTABLE) { TCACHE[-2] = a8(cur); TCACHE[-1] = TCACHE_AT; }
        }
#endif
        mmove_down((u8 *)(d + 1), (const u8 *)(tl_l2img + 1), 4 * (L2WORDS - 1));
        for (k = L2WORDS; k < (int)((0x801fe200u - G2AT) >> 2); k++) d[k] = 0;
        flushcache();
        d[0] = tl_l2img[0];
    }
#endif
#ifdef CALLS_ON
    calls_start(list, cur);
#endif
#ifdef DEFER
    dfr_start();
#endif
#ifdef TAGOPT
    for (s = 1; s < 4; s += 2) if (cut[s] > 0) list[s] = cut[s];        /* (loaded: the stock code shares nothing for it) */
#endif
    *(u32 *)(tl_dbg + 4) = cur;
    tl_dbg[0] = 1;
    return 1;
}
