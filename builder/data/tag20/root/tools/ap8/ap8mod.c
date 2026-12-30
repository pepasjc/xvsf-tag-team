/* 8 MB battle loader module for the X-Men vs. Street Fighter tag hack (SLUS-00627), "ap8" build.
 *
 * Read by the boot stub (ap8boot.c, in the EXE) to MOD = 0x80200000 once per battle load, only after
 * the stub has PROVEN that there is distinct RAM above 2 MB.  On a 2 MB machine none of this is ever
 * read or run: the stub jumps to the normal loader of the 2 MB hack (same disc).
 *
 * Memory above 2 MB:
 *      0x80200000  this module (MODSECT sectors: vectors, file tables, code; magic + checksum at the end)
 *      STATEA      struct state: resident-block records + debug info (survives between battles)  (0x80206000)
 *      STATEA+0x400  undo list of the restored effects (SPEC 17.5)
 *      STATEA+0x1000 raw_dec (the tile decoder hook, copied from the module), +0x11f0 the decoder's own first words
 *      STATEA+0x1800 effects file, shared-slot tables, then the arena up to ARENA_END: one block per loaded character
 *                      [code file = P0 overlay + relocation table][sprite file][PLxx.AP8][PLxx.AD8][PLxx.HT8]
 *                  each part starts on a 2048-byte step (a CD read spills up to the end of its last sector)
 * Below 2 MB, as in the 2 MB hack but only the code:  heap | pool (POOL) | relocated overlay copies, 8-aligned.
 *
 * Per battle (hook): the pool, then for every listed character (ascending id = disc order)
 *      - a block from the previous battles is reused when it is the same character with the same files
 *        (disc positions and sizes) and its checksum (32-bit sum of all words of the block) still holds;
 *        otherwise the three files are read.  First fit; when a needed block does not fit between the kept
 *        ones, everything is dropped and read again (four blocks always fit an empty arena).
 *      - the code is copied below 2 MB, relocated (same table format as tools/tagload), the AP8 animation
 *        patch is applied to that copy (work/ap/SPEC.md section 3; the frame-id table is used in place, in the
 *        block), FlushCache, the character's init routine, then the four sprite section pointers are stored.
 * All sprite files are stock RLE (restored or original); the effects file is the stock RLE one.
 *
 * Boss: only the configuration the 2 MB hack runs on its new loader (boss = P2 main, normal player side) is
 * taken; tl_dbg.dropped = 0xF9 then (bossfin() skips the extra file).  Any other boss team: eff() declines and
 * the normal 2 MB code runs (it only uses memory below 2 MB, so it also works here).
 */
typedef unsigned int u32;
typedef unsigned short u16;
typedef short s16;
typedef unsigned char u8;

#define FTABLE      0x8003d91cu
#define FT_SIZE(i)  (((struct xent *)(FTABLE + 8 * (i)))->size)
#define POOLSIZE    (*(u32 *)0x8004382c)
#define IDS         ((s16 *)0x800423b2)
#define INITTAB     ((u32 *)0x8003d83c)
#define LOADFILE    ((int (*)(int, u8 *))0x8002de3c)
#define SETLOAD     ((u32 (*)(int, u32))0x80054054)
#define POOLINIT    ((void (*)(int, int, int, u8 *, u32))0x80054fe4)
#define SEC0        ((u32 *)0x8006a358)
#define SEC1        ((u32 *)0x8005ce80)
#define SEC2        ((u32 *)0x8005c830)
#define SEC3        ((u32 *)0x80069de0)
#define LINKBASE    0x800d1000u
#define POOL        19296u
#define FAKE(p)     ((int)((u32)(p) - FTABLE) >> 3)
#ifndef STATEA
#define STATEA      0x80206000u
#endif
#define STATE       ((struct state *)STATEA)
#define SLOTPTR     ((u32 *)0x8005c65c)         /* per sprite set: its shared-slot table, 8 bytes per slot, ends with 0xffff */
/* fixed areas above 2 MB (addresses from the disc builder, -D):
 *   EFFAREA   .. SLOTAREA   the effects sprite file (set 0x26, SP_EFF1), resident like a character block
 *   SLOTAREA  .. ARENA      extended shared-VRAM-slot tables (see slots()), rebuilt at every battle load
 *   ARENA     .. ARENA_END  character blocks
 *   SCRATCH = ARENA_END     battle load: the packed stream being decoded.  SELECT SCREEN: its sprite file (set 0x27,
 *                           SP_SEL0) lives here, up to the top of RAM - the two uses never overlap in time, and no
 *                           resident block is touched
 *   LT_ADDR                 what the inflate decoder needs (struct itab): the last 4 KB, above the select's sprites; a VS
 *                           jingle's copy is there until it is in sound RAM */
#define EFFAREA     (STATEA + 0x1800)
#define SELAREA     SCRATCH
#define SPRLOAD     ((u32 (*)(int, u32))0x80053f78)
#define D130        (*(u32 *)0x8003d130)        /* base the game's sprite loaders add to their offset argument */
/* ARENA, ARENA_END, SLOTAREA depend on the content (sizes of the effects file and of the largest packed block): the
 * disc builder writes them into the module table, so one compiled module serves any content. */
#define ARENA       (T.arena)
#define ARENA_END   (T.arena_end)
#define SLOTAREA    (T.slotarea)
#define LT_ADDR     0x807ff000u
#define SCRATCH     ARENA_END
#define CDCONTROL   ((int (*)(int, u8 *, u8 *))0x800128f0)
#define CDSYNC      ((int (*)(int, u8 *))0x80012880)
#define CDREAD      ((int (*)(int, u8 *, int))0x800156a0)
#define CDREADSYNC  ((int (*)(int, u8 *))0x800157a4)           /* (1, result): sectors still to come, 0 done, -1 error/timeout */
#define CDREADYCB   ((void *(*)(void *))0x800128d8)
#define XASTOP      ((void (*)(void))0x8004f1c8)
#define MKLOC       ((void (*)(u8 *, int))0x8002dcec)          /* file-table entry -> CdlLOC + size */
#ifdef MCACHE
#define ST_MAGIC    0x39504158u         /* "XAP9": the state has the per-match file cache (MCACHE) */
#else
#define ST_MAGIC    0x38504158u         /* "XAP8" */
#endif
#define R(n)        (((n) + 2047) & ~2047u)

struct xent { u32 msf; u32 size; };
#ifndef EFFHMAX
#define EFFHMAX     400
#endif
//                 /* pre-decode list of the effects set: entries (module table) */
struct tab { struct xent code[19], spr[19], ap8[19], ad8[19], eff, sel0, selap, sel2, selap2, effr, effae, pack[19]; u32 psum[19]; u32 slotstock[39]; u16 slots[20]; u32 arena, arena_end, slotarea; u32 sel2sum, selap2sum, effrsum, effaesum;
             u32 pad0; struct xent auxp; u32 auxpsum, auxarea;     /* auxp at 4 mod 8 like every file entry */
             struct xent ht8[19];                                       /* per character: PLxx.HT8, the pre-decode order (rawsetup) */
             u32 effhn, effh[EFFHMAX]; };                               /* the same for the effects set 0x26 (stock file's tiles) */
#define HT8_MAGIC   0x01385448u         /* "HT8", then u32 n, n x (tile | score << 16), highest score first */
/* effr + effae: restored effects file (set 0x26) and EFF1.AE8 (work/ap/SPEC.md section 17), with their word sums */
/* sel0 + selap: restored select-screen sprite file and SELECT.AP8 (work/ap/SPEC.md section 10); size 0 = none
 * sel2 + selap2: second select-screen sprite file (set 0x39) and SELECT2.AP8 (section 15), with their word sums */
/* slotstock: the game's own table pointer of every sprite set 0..38; slots: entries of an extended table per character
 * (and [19]: effects set 0x26), 0 = keep the game's; arena, arena_end, slotarea: the memory map above 2 MB (see below) */   /* sel0.size 0 = the game's own SP_SEL0 */
#define T_SEL0 (&T.sel0)   /* pack: the whole block, raw deflate; psum: sum of its words */
extern const struct tab T;              /* filled by the disc builder; at 4 mod 8 = reachable as fake file indices */
struct blk { int c; u32 addr, size, sum, id, used; };   /* id: file identity (disc positions, sizes, sum); used: battle number of the last use */
#define NBLK 8                          /* four in use + blocks kept from earlier battles while there is room */
struct state {
    u32 magic;
    struct blk b[NBLK];
    /* debug, per battle */
    u32 battles;                        /* battle loads done by this module */
    u8 slot[4];                         /* per list slot: 0 not loaded, 1 read from disc, 2 reused; | 0x10 AP8 applied, | 0x20 AP8 present but refused,
                                           | 0x40 packed stream failed (error code in perr): the plain files were read instead,
                                           | 0x80 AD8 applied, | 0x08 AD8 present but refused */
    u8 why[NBLK];                       /* per block record: 0 in use / empty, 1 not needed now but kept, 2 file identity, 3 checksum, 4 evicted for space */
    u32 addr[4];                        /* block address per list slot */
    u32 low[4];                         /* overlay copy address per list slot */
    u32 sumtime;                        /* words summed for validation this battle */
    u32 perr;                           /* last packed-stream failure: 1..14 decoder, 0x100 read, 0x200 size, 0x300 checksum */
    u32 waits, polls;                   /* decoder waits for data / CdReadSync polls this battle: >0 = the decoder keeps up with the drive */
    u32 effid, effsum;                  /* effects file in EFFAREA: identity (0 = none) and word sum */
    u32 effhow, sels;                   /* effects this battle: 1 stock read, 2 stock reused, 3 RESTORED read, 4 RESTORED reused; select-screen loads */
    u32 slotcur;                        /* next free byte of the slot-table area */
    u32 selhow;                         /* last select screen: 1 stock file above 2 MB, 2 restored file + SELECT.AP8 applied, 3 SELECT.AP8 refused,
                                           4 = 2 + the second set (SP_SEL2 + SELECT2.AP8 + stub) installed */
    u32 efferr;                         /* why the restored effects were not used: 1 undo met a foreign word, 2 file sums, 3 AE8 header,
                                           4 a record (address / stock id), 5 sprite file header, 6 slot table missing; 0 = used or not on the disc */
    u32 sel2err;                        /* why the second set was refused: 1 patch file sum, 2 header, 3 a patch offset, 4 a call site is not
                                           `jal 0x80030dd4`, 5 table entries of set 0x39 not zero, 6 sprite file sum; 0 = installed or not on the disc */
    struct aux { u32 msf, size, addr, sum; } aux[7];    /* raw file copies (see mod_loadfile), one per auxpri() position; size 0 = empty */
    u32 auxhits, auxmiss, auxstored;    /* debug: cache hits, whitelisted reads from the disc, copies kept */
    u32 corehits, coreloads, selres;    /* compressed core: files served, pack reads; selres 1 = select sprites in the scratch area */
    u32 sellow;                         /* where the game would have put its own SP_SEL0 (select screen memory, unused on this path) */
    /* decoded-tile cache (speed 1.1, see rawsetup); offsets used by ap8glue.S raw_dec */
    u32 rawoff;                         /* 0x1b0: 1 = no copies in battle (tests poke it; pre-decode still runs) */
    u32 rawcur, rawlo;                  /* 0x1b4: battle copies grow down from rawcur to rawlo */
    u32 rsn;                            /* 0x1bc: sets with redirected sec1 entries (rs[]); 0 = no cache */
    u32 decw[2];                        /* 0x1c0: the tile decoder's first two words before our hook */
    u32 rawskip, solow;                 /* 0x1c8: raw_dec copies no RAW tile for a call returning here (see rawsetup) */
    u32 rsave[5];                       /* 0x1d0: raw_dec's ra, v0, a0, a1, a2 (no stack) */
    struct rset { u32 s1, n, s2; } rs[5];   /* 0x1e4: sec1 table, entries, sec2 of every cached set */
    /* debug: last battle load */
    u32 pdtiles, pdbytes, pdvbl, pdevict, pdsets, ldvbl, pdfree;    /* tiles / bytes decoded, vblanks the cache took (salvage to
                                           the end of the load), kept blocks dropped for it, -, vblanks of the battle load, bytes left */
    u32 pdsalv, pdwait, pdt0;           /* copies salvaged from the last load, tiles decoded while the drive streamed */
    u32 inload;                         /* mod_hook is loading: rawundo does nothing (its own plain-file reads) */
    u32 idx, idxn, idxsum;              /* index of the copies (pdend) for the next load's salvage */
#ifdef MCACHE
    struct mc { u32 msf, size, addr, sum, used; } m[20];   /* per-match file cache (mod_loadfile, mclass): size 0 = empty */
    u32 mhits, mmiss, mstored, mdrops, mtick;               /* debug: hits, misses, copies kept, copies dropped; LRU clock */
    u32 mhide;                                              /* mod_hook placing: the copies count as free (findgap2, frees) */
#endif
};
typedef char state_fits[(sizeof(struct state) <= 0x400) ? 1 : -1];
#define AUXN 7
#define NM 20                         /* a fight load reads 17 such files: LRU over fewer slots would miss every time */

/* from the EXE part of the loader (tools/tagload, addresses passed by the linker) */
extern struct { u8 dropped; u8 loaded; u8 strong; u8 fat; u32 start, end; u8 ap8; u8 title; u8 effp; } tl_dbg;
#define UNDOLIST    ((u32 *)(STATEA + 0x400))         /* count + { address, stock id, new id }: what effundo() in the EXE restores */
#define EFF_LO      0x80091afcu
#define EFF_LEN     0xd48u
u32 varload(u32 (*fn)(int, u32), int set, u32 off, const struct xent *var);
u32 effhook(int set, u32 off, s16 *list);
void flushcache(void);
#define BOSSNEW 0xF9
/* restored frames switched off in OPTION MODE (tl_dbg.title 3): every hook takes the stock content.  The restored
 * sprite files are the stock files plus appended data (SPEC 1), so an unpatched overlay draws the stock frames from them. */
#ifdef RAM8OPT
#define FRAMES_OFF  (tl_dbg.title & 1)                      /* (the module runs with title >= 2 only) */
#define MODE_OFF    (tl_dbg.title & 4)                      /* EX OPTIONS, 8MB MODE OFF: nothing up here runs in a fight */
#define DECODER     ((volatile u32 *)0x8001b5b0u)           /* the tile decoder's first two words; hooked: j, nop */
#else
#define FRAMES_OFF  (tl_dbg.title == 3)
#define MODE_OFF    0
#endif
#ifndef VERSION
#define VERSION "TAG HACK 1.3"
#endif
#define PRINT       ((void (*)(const char *, int, int, int, int, int))0x8002d79c)   /* (text, x, y, x step, colour, 1) */
#include <inflate.h>                                /* pepa.systems.ps1 c/ (tools/ap8/inflate.h is the older one, still MSHvSF's) */

#ifdef STREAM
#define VSYNC       ((int (*)(int))0x80011960)
#include "stream.h"
static int sm_packs(void);
#endif
struct rd { const u8 *base; int total, job; u8 loc[4], res[8]; };
/* what the decoder (pepa ps1/c/inflate) works with besides the scratchpad: the last 4 KB of RAM */
struct itab { u8 sm[0x1c0]; u16 lsym[288], lsub[640]; u32 sp[220], sv[220]; struct rd *rd; };
#define ITAB ((struct itab *)LT_ADDR)
typedef char itab_fits[INFLATE_SM_ADDR == LT_ADDR && sizeof(struct itab) <= 0x1000 ? 1 : -1];

static void rdstart(struct rd *r)       /* the game's own sequence (0x8002dd40), without its blocking wait */
{
    do {
        XASTOP();
        if (!CDCONTROL(2, r->loc, r->res)) continue;
        CDSYNC(0, r->res);
    } while (!CDREAD(r->total, (u8 *)r->base, 0x80));
}

/* the decoder ran out of input: wait for the drive -> the new limit (16 bytes behind it are there).  Never gives up (the
 * decoder has no way to stop): a read that failed is done again, all of it */
static void pdwait(void);
const u8 *in_more(const u8 *p)
{
    struct rd *r = ITAB->rd;
    if (!r) return p + 0x10000;
    STATE->waits++;
    for (;;) {
        int left;
        const u8 *arrived;
#ifdef STREAM
        if (r->job >= 0) {
            struct strm *v = SM;
            u32 w;
            sm_pump();
            w = v->words;                       /* (before cur: the callback moves on to the next job in one go) */
            left = v->cur > (u32)r->job ? 0 : v->cur == (u32)r->job && w ? (int)(w >> 9) : r->total;
            if (left && v->st == SM_OFF) { r->job = -1; rdstart(r); }
            /* (all here: still back every 16 KB of input, the list's next command is sent from sm_pump) */
            if (left == 0 && v->cur < v->nj) { STATE->polls++; return p + 0x4000; }
        } else
#endif
        if ((left = CDREADSYNC(1, r->res)) < 0) {
            CDREADYCB(0);                       /* else the next CdRead takes this one's callback for the game's */
            rdstart(r); left = r->total;
        }
        STATE->polls++;
        if (left == 0) return p + 0x10000;
        arrived = r->base + (r->total - left) * 2048 - 40;
        if (arrived > p) return arrived;
        if (*(u32 *)(STATEA + 0x1200)) { /* (PD->on) tile cache, phase A: decode a tile while the data is coming (one tile format's decoder
                                           works in the scratchpad: the tables are put back) */
            u32 *sp = (u32 *)0x1f800000u, i;
            for (i = 0; i < 220; i++) ITAB->sv[i] = sp[i];
            pdwait();
            for (i = 0; i < 220; i++) sp[i] = ITAB->sv[i];
        }
    }
}

/* -> bytes written; r: where the input comes from while it is decoded, 0 = it is there */
static int unpack(u8 *out, const u8 *in, struct rd *r)
{
    struct itab *t = ITAB;
    u32 *sp = (u32 *)0x1f800000u, i;
    Tabs tb;
    int n;
    tb.lfast = (u16 *)sp; tb.dfast = (u16 *)(sp + 128); tb.lsym = t->lsym; tb.lsub = t->lsub; tb.lfb = 8; tb.dfb = 6;
    for (i = 0; i < 220; i++) t->sp[i] = sp[i];
    for (i = 0; i < 59; i++) sp[160 + i] = inflate_ldtabs[i];
    t->rd = r;
    n = inflate(out, in, in, &tb);
    for (i = 0; i < 220; i++) sp[i] = t->sp[i];
    return n;
}

static u32 sum(u32 a, u32 n);

/* one read for the whole block: the packed stream goes to the scratch area and is decoded into the block
 * while the rest of it is still coming in.  0 = failed (the caller reads the plain files) */
static int packload(int c, struct blk *b)
{
    struct rd r;
    int e, k;
    u32 want = T.psum[c], out = b->size;
    MKLOC(r.loc, FAKE(&T.pack[c]));
#ifdef LATE8
    struct sjob *q = 0;
#endif
    if (!T.pack[c].size) return 0;
    r.total = (T.pack[c].size + 2047) >> 11; r.job = -1;
    r.base = (u8 *)SCRATCH;
#ifdef STREAM
    if ((r.job = sm_find(SK_PACK + c)) >= 0) {
        r.base = (u8 *)SM->j[r.job].addr;
#ifdef LATE8
        if ((e = sm_find(SK_TAIL + c)) >= 0) {
            q = &SM->j[e];
            INTTOPOS(lat[c].lba, r.loc);
            r.total = (lat[c].size + 2047) >> 11; want = lat[c].sum; out = lat[c].out;
        }
#endif
    } else {
    sm_hold();
#endif
    rdstart(&r);
#ifdef STREAM
    }
    k = r.job;
#endif
    e = unpack((u8 *)b->addr, r.base, &r) == (int)out ? 0 : 0x200;
#ifdef STREAM
    if (k >= 0) SM->j[k].size = 0;                              /* (its place is free) */
    if (r.job < 0)
#endif
    CDREADSYNC(0, r.res);                                       /* always let the read end before anything else uses the drive */
    if (!e && sum(b->addr, out) != want) e = 0x300;
#ifdef LATE8
    if (q) {
        if (e) q->size = 0;                                     /* (the plain files: whole) */
        else {                                                  /* what is behind the tail to its place; the tail may come */
            u32 *s = (u32 *)(b->addr + out), *d = (u32 *)(b->addr + b->size), *lo = (u32 *)(b->addr + lat[c].toff);
            while (s > lo) *--d = *--s;
            q->addr = (u32)lo;
        }
    }
#endif
    if (e) { STATE->perr = e; return 0; }
    b->sum = T.psum[c];
    return 1;
}

static u32 sum(u32 a, u32 n)
{
    u32 *p = (u32 *)a, *e = (u32 *)(a + n), s = 0;
    while (p < e) {
        s += p[0]; s += p[1]; s += p[2]; s += p[3];
        p += 4;
    }
    return s;
}

static u32 ident(int c)
{
    return 1 | (T.code[c].msf ^ (T.spr[c].msf << 1) ^ (T.ap8[c].msf << 2) ^ T.code[c].size ^ (T.spr[c].size << 8) ^ (T.ap8[c].size << 20) ^ T.pack[c].msf ^ T.psum[c] ^ (T.ad8[c].msf << 3) ^ (T.ad8[c].size << 12) ^ (T.ht8[c].msf << 4) ^ (T.ht8[c].size << 16));
}

static u32 need(int c)
{
    return R(T.code[c].size) + R(T.spr[c].size) + R(T.ap8[c].size) + R(T.ad8[c].size) + R(T.ht8[c].size);
}

static struct state *state(void)
{
    struct state *st = STATE;
    int i;
    if (st->magic != ST_MAGIC) {
        st->magic = ST_MAGIC;
        st->battles = 0;
        st->effid = 0;
        st->sels = 0;
        for (i = 0; i < NBLK; i++) st->b[i].c = -1;
        for (i = 0; i < AUXN; i++) st->aux[i].size = 0;
        st->auxhits = st->auxmiss = st->auxstored = 0;
        st->corehits = st->coreloads = st->selres = st->sellow = 0;
        st->rsn = st->rawoff = 0;
#ifdef MCACHE
        for (i = 0; i < NM; i++) st->m[i].size = 0;
        st->mhits = st->mmiss = st->mstored = st->mdrops = st->mtick = st->mhide = 0;
#endif
    }
    return st;
}

/* Shared VRAM slots (frame layouts with byte 3 != 0xff: one upload shared by every object showing the frame).  The
 * engine finds a set's table through SLOTPTR[set]; an entry is { u16 users, u16 -, u32 VRAM block }, the table ends
 * with users == 0xffff.  The stock tables sit in the EXE with fixed sizes.  A set whose restored file needs more slots
 * gets a fresh, larger table here (k: index into T.slots, 19 = the effects set); every other set gets the game's table back. */
static void slots(struct state *st, int set, int k)
{
    u32 n = T.slots[k], *t = (u32 *)st->slotcur, *p = t;
    if (!n) return;                     /* the game's own table: slotreset() has put it back */
    while (n--) { p[0] = 0; p[1] = 0; p += 2; }
    p[0] = 0xffff; p[1] = 0;            /* complete and terminated before anything can see it */
    st->slotcur = (u32)(p + 2);
    SLOTPTR[set] = (u32)t;
    if (k < 19 && T.slotstock[set + 19]) SLOTPTR[set + 19] = (u32)t;    /* the reduced-partner set shares the table */
}

/* Order, traced: the game clears the tables through the pointer list in 0x8005c168 (only caller 0x80054c80, reached from
 * 0x8002a4f0: battle loader 0x8002b0e8 BEFORE the effects hook, other screen loaders, and 0x80085334 inside the fight
 * program).  It never writes the pointer list.  So: at the start of a battle load it still sees the tables of the
 * previous battle - they are intact and terminated until slotreset() below, which runs later (effects hook); during
 * a fight it sees our tables, which are terminated, and zeroes them exactly as it does with its own. */
/* every battle, also when the 2 MB loader takes it: all sets back to the game's tables (a table handed out for the
 * previous battle is about to be reused or forgotten) */
static void slotreset(struct state *st)
{
    int i;
    for (i = 0; i < 39; i++) SLOTPTR[i] = T.slotstock[i];
    st->slotcur = SLOTAREA;
}

/* Second select-screen sprite set (SPEC section 15), after section 10 has been applied.  All or nothing: every check
 * is made before the first byte of SELECT.BIN or of the set tables is changed.
 * Where it lives: `low` = the place below 2 MB where the game would have put its own SP_SEL0 (745 KB; unused here
 * because that file went above 2 MB) - memory that belongs to the select screen for as long as SELECT.BIN runs, like
 * the stock file it replaces.  [SP_SEL2][SELECT2.AP8]; the 208-byte stub is position independent and runs in place,
 * inside the patch file.  The next screen start clears the set tables (0x8002a4f0) and replaces the overlay. */
static int sel2(struct state *st, u8 *low)
{
    u8 *a = low + R(T.sel2.size);
    u32 *w = (u32 *)a, *site, *h = (u32 *)low, np, nr, ns, i, stub;
    if (!T.sel2.size || !T.selap2.size) return 0;
    LOADFILE(FAKE(&T.selap2), a);
    if (sum((u32)a, (T.selap2.size + 15) & ~15u) != T.selap2sum) return 1;
    np = w[7]; nr = w[8]; ns = w[9];
    if (w[0] != 0x02385341u || w[1] != FT_SIZE(1) || a[24] != 0x39 || a[25] != 0x27 || T.selap2.size != 44 + 8 * np + 4 * nr + 4 * ns + w[10]) return 2;
    for (i = 0; i < np; i++)
        if (w[11 + 2 * i] + 4 > w[1]) return 3;
    site = w + 11 + 2 * np + nr;
    for (i = 0; i < ns; i++)
        if (site[i] + 4 > w[1] || (site[i] & 3) || *(u32 *)(0x80098000u + site[i]) != (0x0c000000u | (0x80030dd4u >> 2 & 0x3ffffffu))) return 4;
    if (SEC0[0x39] | SEC1[0x39] | SEC2[0x39] | SEC3[0x39]) return 5;
    LOADFILE(FAKE(&T.sel2), low);
    if (sum((u32)low, (T.sel2.size + 15) & ~15u) != T.sel2sum) return 6;
    /* everything is in memory and checked: install */
    SEC0[0x39] = (u32)low + h[0]; SEC1[0x39] = (u32)low + h[1]; SEC2[0x39] = (u32)low + h[2]; SEC3[0x39] = (u32)low + h[3];
    for (i = 0; i < np; i++) {
        u8 *d = (u8 *)(0x80098000u + w[11 + 2 * i]);
        u32 v = w[12 + 2 * i];
        d[0] = v; d[1] = v >> 8; d[2] = v >> 16; d[3] = v >> 24;
    }
    stub = (u32)(site + ns);
    flushcache();                       /* the stub is new code (critical section inside) */
    for (i = 0; i < ns; i++) *(u32 *)(0x80098000u + site[i]) = 0x0c000000u | ((stub & 0x0fffffffu) >> 2);
    flushcache();                       /* and the 28 call sites changed */
    return 0;
}

/* select screen, replaces SPRLOAD(0x27, off): the file goes to SELAREA instead of D130 + off.  The value returned
 * is the stock file's, so the caller's layout below 2 MB is unchanged (the space is simply not used).
 * Restored content: SELECT.AP8 is read first (behind the place of the sprite file) and checked; only then the
 * restored sprite file is loaded and the frame ids are written into SELECT.BIN (in RAM at 0x80098000, it is the
 * code that called us).  Anything wrong with the patch file = stock file, nothing patched: both or neither. */
void rawundo(struct state *st);
static u32 findgap(struct state *st, u32 n);

u32 mod_sel(int set, u32 off)
{
    struct state *st = state();
    u32 keep = D130, stock = (FT_SIZE(0x5a + set) + 3) & ~3u, n, i;
    u8 *a = (u8 *)(SELAREA + R(T.sel0.size));
    u32 *w = (u32 *)a;
    const struct xent *var = 0;
#ifdef STREAM
    sm_end(st);
#endif
    rawundo(st);
    st->selhow = 1;
    st->sel2err = 0;
    if (T.sel0.size && T.selap.size && !FRAMES_OFF) {
        LOADFILE(FAKE(&T.selap), a);
        n = w[2];
        if (w[0] == 0x01385341u && w[1] == FT_SIZE(1) && T.selap.size == 28 + 8 * n) {
            for (i = 0; i < n && w[7 + 2 * i] + 4 <= w[1]; i++) ;
            if (i == n) var = &T.sel0;
        }
        if (!var) st->selhow = 3;
    }
    D130 = SELAREA - off;
    varload(SPRLOAD, set, off, var);
    D130 = keep;
    if (var) {
        n = w[2];
        for (i = 0; i < n; i++) {
            u8 *d = (u8 *)(0x80098000u + w[7 + 2 * i]);
            u32 v = w[8 + 2 * i];
            d[0] = v; d[1] = v >> 8; d[2] = v >> 16; d[3] = v >> 24;
        }
        st->selhow = 2;
        st->sel2err = sel2(st, (u8 *)(keep + off));
        if (!st->sel2err && T.sel2.size) st->selhow = 4;
    }
    st->sels++;
    st->selres = 1;                     /* SP_SEL0 (and its patch file) occupy the scratch area until the next battle load */
    st->sellow = keep + off;
    return stock;
}

/* the effects file hook: 8 MB battle or not */
/* Restored effects (SPEC 17.5 steps 2-6; step 1, the undo, has already run in the EXE: effundo()).  The restored
 * file and EFF1.AE8 sit in EFFAREA, resident like the stock file was.  Everything is checked before the first
 * record is written; any failure = 0 and the caller goes on with the stock file.  -> 0 not used, 3 read, 4 reused */
static int effrestored(struct state *st, int set)
{
    u32 nf = (T.effr.size + 15) & ~15u, na = (T.effae.size + 15) & ~15u, id = T.effr.msf ^ T.effr.size ^ T.effaesum ^ 0x40000000;
    u8 *f = (u8 *)EFFAREA, *a = f + R(T.effr.size);
    u32 *h = (u32 *)f, *w = (u32 *)a, *rec = w + 8, n, i;
    int how = 4;
    st->efferr = 0;
    if (!T.effr.size || !T.effae.size) return 0;
    if (tl_dbg.effp) { tl_dbg.effp = 0; st->efferr = 1; return 0; }
    if (st->effid != id || sum((u32)f, nf) != T.effrsum || sum((u32)a, na) != T.effaesum) {
        st->effid = 0;
        LOADFILE(FAKE(&T.effr), f);
        LOADFILE(FAKE(&T.effae), a);
        if (sum((u32)f, nf) != T.effrsum || sum((u32)a, na) != T.effaesum) { st->efferr = 2; return 0; }
        st->effid = id;
        how = 3;
    }
    n = w[3];
    if (w[0] != 0x01384541u || a[4] != set || T.effae.size != 32 + 12 * n || n > 250) { st->efferr = 3; return 0; }
    for (i = 0; i < n; i++)
        if (rec[3 * i] - EFF_LO >= EFF_LEN || (rec[3 * i] & 3) || *(u32 *)rec[3 * i] != rec[3 * i + 1]) { st->efferr = 4; return 0; }
    if (h[0] != 16 || h[0] >= h[1] || h[1] >= h[2] || h[2] >= h[3] || h[3] >= T.effr.size || ((h[1] | h[2] | h[3]) & 3)) { st->efferr = 5; return 0; }
    if ((a[5] & 1) && T.slots[19] < 255) { st->efferr = 6; return 0; }
    /* install: slot table (255 entries, always at the start of the slot area: slotreset() has just reset it), set
     * pointers, the undo list, and last the records themselves */
    slots(st, set, 19);
    SEC0[set] = (u32)f + h[0]; SEC1[set] = (u32)f + h[1]; SEC2[set] = (u32)f + h[2]; SEC3[set] = (u32)f + h[3];
    UNDOLIST[0] = n;
    for (i = 0; i < 3 * n; i++) UNDOLIST[1 + i] = rec[i];
    tl_dbg.effp = 0x5a;                 /* from here on effundo() has work to do */
    for (i = 0; i < n; i++) *(u32 *)rec[3 * i] = rec[3 * i + 2];
    return how;
}

/* ---- decoded-tile cache (8 MB only; speed 1.1, work/speed/8mb/REPORT.md) ----
 * A cached tile is stored DECODED (4 bpp, e8*e9 bytes, the decoder's output) in free memory above 2 MB as
 *      u32 old offset | slot << 24, u32 check, u32 tile, u32 'XRAW', pixels    (check = word sum of the pixels ^ word 0)
 * and its sec1 entry (bits 0-21 = offset from the set's sec2) points at the tag.  The upload loops (tools/speed/upload,
 * rawchk) DMA the pixels straight to VRAM - no decode, no arena block, no copy - and every other decoder caller goes
 * through raw_dec (ap8glue.S, hooked on 0x8001b5b0), which copies a RAW tile and decodes anything else.
 * Filled during every battle load, highest score first (PLxx.HT8 in the block, T.effh for the effects; scores = decodes
 * measured with the restored frames, work/speed/8mb/hot8.py), as much as fits where each set's 22-bit offsets reach:
 *   salvage   copies of the last load that are still intact (the ranges it filled are scanned; check) for a set that is
 *             still resident
 *   phase A   while the drive streams a block (packload's waits): tiles of the sets already in place, into the arena only
 *             (the packed stream and the inflate tables use the scratch area above ARENA_END)
 *   phase B   end of the load: everything else, arena + scratch area
 * In battle raw_dec copies a tile that is still decoded into what is left (lazy).  rawundo puts every redirected entry
 * back (old offset from the copy's header) before anything can write into that memory or check a block (battle load,
 * effects load, file cache, select screen), so the blocks are the files again.  Copies stay where they are. */
#define XRAW        0x57415258u
#define OFFM        0x3fffffu
#define TOPRAM      0x80800000u
#define TRAMP       ((u32 (*)(u32, u32, u32))(STATEA + 0x11f0))     /* the decoder as it was (rawhook) */
#ifndef VSYNC
#define VSYNC       ((int (*)(int))0x80011960)
#endif
#define NF          16
#define NFR         40
#define EVSCORE     4                   /* a kept (unlisted) block is dropped for a tile with at least this score */
#define PAD         32                  /* behind every copy: the decoders may write up to a run (16 bytes) past n */
#define TSIZE(w)    ((((w) >> 24 & 15) + 1) * (((w) >> 28) + 1) << 7)

u32 raw_dec(u32 *src, u32 *dst, int n);
void rawhook(struct state *st);
typedef char rawoff_at_0x1b0[(__builtin_offsetof(struct state, rawoff) == 0x1b0 && __builtin_offsetof(struct state, decw) == 0x1c0 && __builtin_offsetof(struct state, rsave) == 0x1d0 && __builtin_offsetof(struct state, rs) == 0x1e4) ? 1 : -1];

struct fr { u32 lo, hi; };
struct ps { u32 *s1, n, s2; const u32 *h; u32 nh, k, id, blk; };
/* work area of one battle load: free ranges (sorted), the cached sets; in the state page behind TRAMP */
struct pd { u32 on, nf, ns, lim, rs, re; struct fr f[NFR]; struct ps p[5]; };
#define PD          ((struct pd *)(STATEA + 0x1200))
/* what the last load filled, for the next load's salvage: the free ranges it started from + the ids of its sets */
struct scan { u32 n, id[5]; struct fr f[NFR + 8]; };
#define SCAN        ((struct scan *)(STATEA + 0x1400))
typedef char scan_fits[(STATEA + 0x1400 + sizeof(struct scan) <= STATEA + 0x1800 && sizeof(struct pd) <= 0x200) ? 1 : -1];

static void undoset(u32 *s1, u32 n, u32 s2)
{
    for (; n; n--, s1++) {
        u32 w = *s1, o = w & OFFM;
        if (!(o & 3)) {
            u32 *p = (u32 *)(s2 + o);
            if (p[0] == XRAW) *s1 = (w & ~OFFM) | (p[-3] & OFFM);
        }
    }
}

void rawundo(struct state *st)
{
    u32 k;
    if (st->inload) return;             /* mod_hook's own plain-file reads: they write into blocks, never into the cache */
    for (k = 0; k < st->rsn; k++) undoset((u32 *)st->rs[k].s1, st->rs[k].n, st->rs[k].s2);
    st->rsn = 0;
    st->rawcur = st->rawlo = 0;
    PD->on = 0;
}

static u32 findgap2(struct state *st, u32 a, u32 n);

#ifdef EX_ONEFRAMES
/* the 2 MB game's TAG OFF mode (tools/solo.py) takes tiles above 0x80200000 for streamed ones: real RAM here, so the tile
 * decoder starts with j 0x8001b5b8, as without it.  From the main menu (loadhook), and from the first battle load: the attract
 * demo after power-on comes before any menu.  Nothing to do once rawhook's jump is in (second word 0). */
static void soloff(void)
{
    u32 j = 0x08000000u | (0x8001b5b8u >> 2 & 0x3ffffffu);
    if (!DECODER[1] || DECODER[0] == j) return;
    state()->solow = DECODER[0];
    DECODER[0] = j;                                             /* (flushed by the caller) */
}
#else
#define soloff()
#endif

/* free runs in [ARENA, top): not a block, not a cached file */
static int frees(struct state *st, struct fr *f, int max, u32 top)
{
    int k = 0, i;
    u32 a = ARENA;
    while (k < max) {
        u32 hi = top;
        a = findgap2(st, a, 16);
        if (a + 16 > top) break;
        for (i = 0; i < NBLK; i++)
            if (st->b[i].c >= 0 && st->b[i].addr >= a && st->b[i].addr < hi) hi = st->b[i].addr;
        for (i = 0; i < AUXN; i++)
            if (st->aux[i].size && st->aux[i].addr >= a && st->aux[i].addr < hi) hi = st->aux[i].addr;
#ifdef MCACHE
        for (i = 0; i < NM && !st->mhide; i++)
            if (st->m[i].size && st->m[i].addr >= a && st->m[i].addr < hi) hi = st->m[i].addr;
#endif
        f[k].lo = a; f[k].hi = hi; k++;
        a = hi;
    }
    return k;
}

/* take [a, e) out of the free ranges; 0 if it is not completely free */
static int carve(struct pd *d, u32 a, u32 e)
{
    int i, j;
    for (i = 0; i < (int)d->nf; i++) {
        struct fr *f = &d->f[i];
        if (a < f->lo || e > f->hi) continue;
        if (a > f->lo && e < f->hi) {   /* split */
            if (d->nf >= NFR) return 0;
            for (j = d->nf; j > i + 1; j--) d->f[j] = d->f[j - 1];
            d->f[i + 1].lo = e; d->f[i + 1].hi = f->hi; f->hi = a; d->nf++;
        } else if (a == f->lo) f->lo = e;
        else f->hi = a;
        return 1;
    }
    return 0;
}

static void addfree(struct pd *d, u32 a, u32 e)
{
    int i, j;
    if (d->nf >= NFR) return;
    for (i = 0; i < (int)d->nf && d->f[i].lo < a; i++) ;
    for (j = d->nf; j > i; j--) d->f[j] = d->f[j - 1];
    d->f[i].lo = a; d->f[i].hi = e; d->nf++;
}

/* lowest a >= lo, a <= amax, a + n <= d->lim, free -> taken; 0 = none */
static u32 falloc(struct pd *d, u32 n, u32 lo, u32 amax)
{
    u32 i;
    for (i = 0; i < d->nf; i++) {
        u32 a = d->f[i].lo, e = d->f[i].hi;
        if (a < lo) a = lo;
        if (e > d->lim) e = d->lim;
        if (a <= amax && a + n <= e) { carve(d, a, a + n); return a; }
    }
    return 0;
}

static u32 wsum(const u32 *p, u32 n)
{
    u32 s = 0;
    for (n >>= 4; n; n--, p += 4) { s += p[0]; s += p[1]; s += p[2]; s += p[3]; }
    return s;
}

/* copy of tile t of set q at a (header) -> the entry points at it */
static void point(struct ps *q, u32 t, u32 a)
{
    q->s1[t] = (q->s1[t] & ~OFFM) | (a + 12 - q->s2);
}

static void addset(struct state *st, u32 s1, u32 s2, const u32 *h, u32 nh, u32 id)
{
    struct pd *d = PD;
    struct ps *q = &d->p[d->ns];
    if (d->ns >= 5) return;
    q->s1 = (u32 *)s1; q->s2 = s2; q->n = (s2 - s1) >> 2; q->h = h; q->nh = nh; q->k = 0; q->id = id; q->blk = 0;
    st->rs[d->ns].s1 = s1; st->rs[d->ns].n = q->n; st->rs[d->ns].s2 = s2;
    d->ns++;
    st->rsn = d->ns;
}

static void addblk(struct state *st, struct blk *b)
{
    int c = b->c;
    u32 a = b->addr + R(T.code[c].size), *h = (u32 *)a, *ht;
    ht = (u32 *)(a + R(T.spr[c].size) + R(T.ap8[c].size) + R(T.ad8[c].size));
    if (!(T.ht8[c].size && ht[0] == HT8_MAGIC && T.ht8[c].size == 8 + 4 * ht[1])) ht = 0;
#ifdef LATE8
    if (ht && sm_find(SK_TAIL + c) >= 0) {                      /* the tail is not there yet: the tiles that are never in one */
        u32 n = ht[1];
        while (n && ht[n + 1] >> 16 <= LATE8) n--;
        addset(st, a + h[1], a + h[2], ht + 2, n, ident(c) ^ c);
        return;
    }
#endif
    addset(st, a + h[1], a + h[2], ht ? ht + 2 : 0, ht ? ht[1] : 0, ident(c) ^ c);
}

/* up to `max` tiles in score order (sets not blocked); -> tiles done, -1 = nothing left */
static int pdstep(struct state *st, struct blk **use, int max)
{
    struct pd *d = PD;
    int done = 0, i, j;
    while (done < max) {
        struct ps *q = 0;
#ifdef LATE8
        if (SM->late == 1) sm_pump();
#endif
        u32 sc = 0, t, w, o, n, a = 0, *p;
        for (i = 0; i < (int)d->ns; i++) {
            struct ps *r = &d->p[i];
            if (!r->blk && r->k < r->nh && (!q || r->h[r->k] >> 16 > sc)) { q = r; sc = r->h[r->k] >> 16; }
        }
        if (!q) return done ? done : -1;
        t = q->h[q->k] & 0xffff;
        if (t >= q->n) { q->k++; continue; }
        w = q->s1[t]; o = w & OFFM;
        if (!(o & 3) && *(u32 *)(q->s2 + o) == XRAW) { q->k++; continue; }
        n = TSIZE(w);
        for (;;) {
            a = falloc(d, n + 16 + PAD, q->s2, q->s2 + OFFM - 12);
            if (a || d->lim != TOPRAM || sc < EVSCORE || !use) break;
            for (j = 0; j < NBLK; j++) {    /* no room: a block kept from an earlier battle (not listed now) gives way */
                struct blk *b = &st->b[j];
                if (b->c >= 0 && b != use[0] && b != use[1] && b != use[2] && b != use[3] && b->addr >= q->s2 && b->addr + 8 - q->s2 <= OFFM) break;
            }
            if (j == NBLK) break;
            st->b[j].c = -1; st->why[j] = 4; st->pdevict++;
            addfree(d, st->b[j].addr, st->b[j].addr + st->b[j].size);
            if (SCAN->n < NFR + 8) { SCAN->f[SCAN->n].lo = st->b[j].addr; SCAN->f[SCAN->n].hi = st->b[j].addr + st->b[j].size; SCAN->n++; }
        }
        if (!a) {
            if (d->lim != TOPRAM) { q->blk = 1; continue; }     /* phase A: retried at the end of the load */
            q->k++; continue;
        }
        q->k++;
        p = (u32 *)a;
        TRAMP(q->s2 + o, a + 16, n);
        p[0] = o | (q - d->p) << 24; p[1] = wsum(p + 4, n) ^ p[0]; p[2] = t; p[3] = XRAW;
        point(q, t, a);
        st->pdtiles++; st->pdbytes += n; done++;
    }
    return done;
}

/* the battle load starts: free ranges below ARENA_END, the sets that are already in place (reused blocks, effects),
 * then the copies of the last load that are still intact (`lim`: ARENA_END when the drive will stream into the
 * scratch area, else the top of RAM) */
static void pdbegin(struct state *st, struct blk **use)
{
    struct pd *d = PD;
    u32 lim = TOPRAM, i, j, k, newn;
    struct fr newf[NFR];
#ifdef NOCACHE
    d->on = 0; st->rsn = 0; st->rawskip = 0; SCAN->n = 0;   /* developers: the build without the tile cache (A/B) */
    return;
#endif
    st->pdtiles = st->pdbytes = st->pdevict = st->pdsalv = st->pdwait = 0;
    st->pdt0 = VSYNC(-1);
    soloff();
    rawhook(st);                        /* decoder -> raw_dec (once per boot), TRAMP = the decoder */
    st->rawskip = 0;                    /* see raw_dec: no copy of a RAW tile for the stock pre-decode when the upload loops
                                           take RAW tiles from the cache (rawchk present: lui/ori of the tag in the loops) */
    if (*(u32 *)0x8005b348 == (0x0c000000u | (0x8001b5b0u >> 2 & 0x3ffffffu)))
        for (j = 0x800590c4; j < 0x80059d68; j += 4)
            if (*(u32 *)j == 0x3c035741u && *(u32 *)(j + 4) == 0x34635258u) { st->rawskip = 0x8005b350; break; }
    d->ns = 0; st->rsn = 0;
    d->nf = frees(st, d->f, NFR - 4, TOPRAM);
    for (i = 0; i < d->nf; i++) newf[i] = d->f[i];
    newn = d->nf;
    for (j = 0, k = 0; j < 4; j++)      /* a block will be read: its packed stream goes to the scratch area (ARENA_END up),
                                           the inflate tables to LT_ADDR; what lies between them is free during the load */
        if (use[j] && !use[j]->id) { lim = LT_ADDR; if (R(T.pack[use[j]->c].size) > k) k = R(T.pack[use[j]->c].size); }
    d->lim = lim;
    d->rs = 0;
    if (lim != TOPRAM) {                /* the stream's place is kept out until the end of the load (pdend) */
        d->rs = ARENA_END; d->re = ARENA_END + k + 0x800;
#ifdef STREAM
        if (sm_packs()) d->re = LT_ADDR;                    /* several packed blocks at once */
#endif
        if (!carve(d, d->rs, d->re)) d->lim = ARENA_END;      /* (not one free range: phase A stays in the arena) */
    }
    if (st->effhow && SEC2[0x26] >= EFFAREA) addset(st, SEC1[0x26], SEC2[0x26], T.effh, T.effhn, st->effid | 1);
    for (j = 0; j < 4; j++) {
        if (!use[j] || !use[j]->id) continue;
        for (i = 0; i < j && use[i] != use[j]; i++) ;
        if (i == j) addblk(st, use[j]);
    }
    /* salvage: walk the ranges the last load filled; a copy is taken when its set is resident (same id), its header and
       check hold, it lies where the set's offsets reach, below lim, and in free memory */
    {
        struct scan *sc = SCAN;
        u32 nr = sc->n < NFR + 8 ? sc->n : 0;
        for (i = 0; i < nr; i++) {
            u32 a = (sc->f[i].lo + 15) & ~15u, e = sc->f[i].hi < d->lim ? sc->f[i].hi : d->lim;
            while (a + 16 <= e) {
                u32 *p = (u32 *)a, sl = p[0] >> 24, t = p[2], w, n;
                struct ps *q = 0;
                if (p[3] != XRAW || sl >= 5) { a += 16; continue; }
                for (k = 0; k < d->ns; k++) if (d->p[k].id == sc->id[sl]) q = &d->p[k];
                if (!q || t >= q->n) { a += 16; continue; }
                w = q->s1[t]; n = TSIZE(w);
                if ((p[0] & OFFM) != (w & OFFM) || a + 16 + n + PAD > e) { a += 16; continue; }
                if (a >= q->s2 && a + 12 - q->s2 <= OFFM && (wsum(p + 4, n) ^ p[0]) == p[1] && carve(d, a, a + 16 + n + PAD)) {
                    p[0] = (w & OFFM) | (q - d->p) << 24; p[1] = wsum(p + 4, n) ^ p[0];    /* this load's slot */
                    point(q, t, a);
                    st->pdsalv++;
                }
                a += 16 + n + PAD;
            }
        }
        /* this load fills what was free when it began (salvaged copies included) */
        sc->n = newn;
        for (i = 0; i < newn; i++) sc->f[i] = newf[i];
        for (k = 0; k < 5; k++) sc->id[k] = k < d->ns ? d->p[k].id : 0;
    }
    d->on = 1;
}

/* phase A: a few tiles while the drive streams (packload's waits) */
static void pdwait(void)
{
    struct state *st = STATE;
    if (PD->on && st->inload && pdstep(st, 0, 1) > 0) st->pdwait++;
}

/* end of the load: every set, the scratch area too, then the index */
static void pdend(struct state *st, struct blk **use)
{
    struct pd *d = PD;
    u32 i, k;
    int s;
    if (!d->on) return;
    st->pdt0 = VSYNC(-1);               /* pdvbl: vblanks of this last phase (what the load still waits for) */
    st->pdsets = d->ns;
    if (d->rs && d->lim != ARENA_END) addfree(d, d->rs, d->re);    /* the stream's place */
    d->lim = TOPRAM;                    /* (the free ranges run to the top already: phase A only stopped at lim) */
    for (k = 0; k < d->ns; k++) d->p[k].blk = 0;
    pdstep(st, use, 0x7fffffff);
    /* a set that shares its sec1 table with another set of another sec2 would see wrong offsets: put it back */
    for (k = 0; k < d->ns; k++)
        for (s = 0; s < 40; s++)
            if (SEC1[s] == (u32)d->p[k].s1 && SEC2[s] != d->p[k].s2) { undoset(d->p[k].s1, d->p[k].n, d->p[k].s2); d->p[k].n = 0; st->rs[k].n = 0; }
    /* what is left: the largest free run takes the copies made during the battle */
    st->rawcur = st->rawlo = 0;
    st->pdfree = 0;
    for (i = 0; i < d->nf; i++) {
        st->pdfree += d->f[i].hi - d->f[i].lo;
        if (d->f[i].hi - d->f[i].lo > st->rawcur - st->rawlo) { st->rawlo = d->f[i].lo; st->rawcur = d->f[i].hi & ~3u; }
    }
    st->pdvbl = VSYNC(-1) - st->pdt0;
}

#ifdef APODLG
int dirload(const struct xent *ent);    /* tools/tagload (defsym) */
extern const struct xent bossdirent;
#endif
u32 mod_eff(int set, u32 off, s16 *list)
{
    s16 *ids = IDS;
    struct state *st = state();
    int boss;
    rawundo(st);                        /* the effects file is checked below: its entries back first */
    st->ldvbl = VSYNC(-1);
    st->selres = 0;
    boss = ids[0] == 0x10 || ids[1] == 0x10 || ids[2] == 0x10 || ids[3] == 0x10;
    slotreset(st);
#ifdef STREAM
    if (boss) sm_end(st);
#endif
    if (boss && !(ids[2] == 0x10 && ids[0] != 0x10 && ids[1] != 0x10 && list[0] >= 0 && list[2] == 8 && list[3] < 0)) {
        tl_dbg.effp = 0;                /* stock path: the records are stock (effundo), stock effects */
        return effhook(set, off, list);
    }
#ifdef APODLG
    if (boss) dirload(&bossdirent);     /* 1.4 --apodlg: bossfin() calls apofont() in the boss directory (tools/tagload) */
#endif
    tl_dbg.ap8 = 1;
    tl_dbg.dropped = boss ? BOSSNEW : 0;
    tl_dbg.fat = 0x80;                  /* stock RLE effects file */
    tl_dbg.strong = 0;
    tl_dbg.loaded = 0;
    st->effhow = FRAMES_OFF ? 0 : effrestored(st, set);
    if (!st->effhow) {                  /* stock effects file above 2 MB, resident: nothing is consumed below (returns 0) */
        u32 n = (T.eff.size + 15) & ~15u, id = T.eff.msf ^ T.eff.size ^ 0x80000000, *h = (u32 *)EFFAREA;
        if (st->effid == id && sum(EFFAREA, n) == st->effsum) {
            SEC0[set] = EFFAREA + h[0]; SEC1[set] = EFFAREA + h[1]; SEC2[set] = EFFAREA + h[2]; SEC3[set] = EFFAREA + h[3];
            st->effhow = 2;
        } else {
            u32 keep = D130;
            st->effid = 0;
            D130 = EFFAREA - off;
            varload(SETLOAD, set, off, &T.eff);
            D130 = keep;
            st->effsum = sum(EFFAREA, n);
            st->effid = id;
            st->effhow = 1;
        }
    }
    return 0;
}

static void apply(int c, u8 *ov, u8 *a, int slot)
{
    u8 *blob, *p;
    u32 frames, n, i, t;
    u32 *w = (u32 *)a;
    if (w[0] != 0x01385041u || a[4] != c) goto bad;
    blob = ov + w[2];
    for (i = 0; i < 16; i++)
        if (blob[i] != a[24 + i]) goto bad;
    frames = w[4];
    n = w[5];
    p = a + 40 + 4 * frames;
    for (i = 0; i < n; i++, p += 4) {
        u8 *r = blob + (p[0] | p[1] << 8) + 2;
        r[0] = p[2];
        r[1] = (r[1] & 0xf0) | p[3];
    }
    t = (u32)(a + 40) - (u32)blob;
    blob[8] = t; blob[9] = t >> 8; blob[10] = t >> 16; blob[11] = t >> 24;
    STATE->slot[slot] |= 0x10;
    return;
bad:
    STATE->slot[slot] |= 0x20;
}

/* PLxx.AD8 (work/ap/SPEC.md section 12): frame ids stored directly in the overlay's effect animations (capes, trails,
 * beam parts).  Applied to the fresh overlay copy; only if every record still holds its stock id (first pass), so a
 * wrong overlay is left alone as a whole.  The restored sprite file of the same content is in the same block. */
static void applyd(int c, u8 *ov, u8 *a, int slot)
{
    u32 *w = (u32 *)a, n = w[3], i, pass;
    if (w[0] != 0x01384441u || a[4] != c || w[2] != FT_SIZE(3 + c) || T.ad8[c].size != 16 + 12 * n) goto bad;
    for (pass = 0; pass < 2; pass++)
        for (i = 0; i < n; i++) {
            u8 *d = ov + w[4 + 3 * i];
            u32 v = w[6 + 3 * i];
            if (!pass) {
                if (w[4 + 3 * i] + 4 > w[2] || (d[0] | d[1] << 8 | d[2] << 16 | d[3] << 24) != w[5 + 3 * i]) goto bad;
            } else { d[0] = v; d[1] = v >> 8; d[2] = v >> 16; d[3] = v >> 24; }
        }
    STATE->slot[slot] |= 0x80;
    return;
bad:
    STATE->slot[slot] |= 0x08;
}

static int listed(s16 *list, int c)
{
    return list[0] == c || list[1] == c || list[2] == c || list[3] == c;
}

/* lowest address in the arena where n bytes are clear of every character block and every cached file (may lie past
 * ARENA_END: no room) */
static u32 findgap2(struct state *st, u32 a, u32 n)
{
    int k, moved;
    do {
        moved = 0;
        for (k = 0; k < NBLK; k++) {
            struct blk *b = &st->b[k];
            if (b->c >= 0 && a < b->addr + b->size && b->addr < a + n) { a = b->addr + b->size; moved = 1; }
        }
        for (k = 0; k < AUXN; k++) {
            struct aux *x = &st->aux[k];
            if (x->size && a < x->addr + R(x->size) && x->addr < a + n) { a = x->addr + R(x->size); moved = 1; }
        }
#ifdef MCACHE
        for (k = 0; k < NM && !st->mhide; k++) {
            struct mc *x = &st->m[k];
            if (x->size && a < x->addr + R(x->size) && x->addr < a + n) { a = x->addr + R(x->size); moved = 1; }
        }
#endif
    } while (moved);
    return a;
}

static u32 findgap(struct state *st, u32 n)
{
    return findgap2(st, ARENA, n);
}

/* drop the lowest-priority cached file below priority p (p = -1: any) -> 1 if one was dropped */
static int auxdrop(struct state *st, int p)
{
    int q;
    for (q = AUXN - 1; q > p; q--)
        if (st->aux[q].size) { st->aux[q].size = 0; return 1; }
    return 0;
}

/* ---- file cache (8 MB only): the files every select / win / VS screen and every fight load read again ----
 * The EXE's LOADFILE (0x8002de3c) is redirected here by loadhook() (main menu).  Two kinds:
 *  - CORE (AUX.PAK, made by the disc builder from this image's own files): portraits, SELECT.BIN, SP_SEL1, DEB.SCR and
 *    two sound headers, raw deflate, about 220 KB.  Read once into AUXAREA, a fixed area below the arena that the
 *    builder carves out of the room the four largest characters leave, so it is always resident; each request is
 *    unpacked straight into the caller's buffer.
 *  - RAW copies in free arena space: the two sound banks, KANJI.TEX and the restored select-screen files.  Character
 *    blocks always win: findgap() keeps copies clear of them and mod_hook drops copies (lowest priority first) when a
 *    character needs the space.  A copy is never kept at the expense of a character.
 * Every copy is checked (word sum) before use; anything wrong = the disc, exactly as before. */
#define AUDSTOP     ((void (*)(int))0x80016454)         /* first call of LOADFILE */
#define AUXAREA     (T.auxarea)
#define PHASE       (*(volatile unsigned short *)0x80042774)   /* 8 = battle load */
#define AUX_MAGIC   0x58554158u                         /* "XAUX" */
u32 orig_loadfile(int idx, u8 *dst);                    /* ap8glue.S: the two displaced instructions, then LOADFILE+8 */
#ifdef STREAM
static u32 held_loadfile(int idx, u8 *dst) { sm_hold(); return orig_loadfile(idx, dst); }
#define orig_loadfile held_loadfile
#endif
static int auxpri(int idx)
{
    static const short fixed[3] = { 264, 265, 268 };    /* SE/VB2/XS_MAIN.VB, SE/VB2/SELECT.VB, KANJI.TEX */
    int i;
    for (i = 0; i < 3; i++) if (fixed[i] == idx) return i;
    if (idx == FAKE(&T.selap)) return 3;
    if (idx == FAKE(&T.selap2)) return 4;
    if (idx == 129) return 5;                           /* A/A2/SP_SEL0.NSP: stock or (entry swapped by varload) restored */
    if (idx == FAKE(&T.sel2)) return 6;
    return -1;
}

static void wcopy(u32 *d, const u32 *s, u32 n)
{
    for (n >>= 4; n; n--) { d[0] = s[0]; d[1] = s[1]; d[2] = s[2]; d[3] = s[3]; d += 4; s += 4; }
}

/* core: -> 1 served into dst */
static int core(struct state *st, int idx, u32 msf, u32 size, u8 *dst)
{
    u32 *h = (u32 *)AUXAREA, n, i, np = (T.auxp.size + 15) & ~15u;
    if (!T.auxp.size) return 0;
    if (h[0] != AUX_MAGIC || sum(AUXAREA, np) != T.auxpsum) {
        st->coreloads++;
        orig_loadfile(FAKE(&T.auxp), (u8 *)AUXAREA);
        if (h[0] != AUX_MAGIC || sum(AUXAREA, np) != T.auxpsum) { h[0] = 0; return 0; }
    }
    n = h[1];
    for (i = 0; i < n; i++) {
        u32 *e = h + 2 + 5 * i;         /* idx, msf, size, offset, packed size */
        if (e[0] != (u32)idx || e[1] != msf || e[2] != size) continue;
        AUDSTOP(0);                     /* what LOADFILE does before reading */
        XASTOP();
        if (unpack(dst, (const u8 *)AUXAREA + e[3], 0) != (int)R(size)) return 0;    /* (dst is the caller's: the disc read that follows rewrites it) */
        st->corehits++;
        return 1;
    }
    return 0;
}

#ifdef MCACHE
/* ---- per-match file cache (8 MB, 1.5 load time, docs/LOADTIME.md): the files every fight load reads again besides the
 * characters - the sound directory and the chosen sound bank files (fake indices into the directory, tools/snd), the
 * stage, its VS screen, AKE.PAC, SP_EFF2, SP_EFF0, the stage's SP_SOxx.  Stored on a miss, at the TOP of the free arena
 * (character blocks are placed from the bottom), up to NM files, least recently used dropped first.  Character blocks
 * always win: mod_hook drops these copies before it changes anything of its own placement (they count as free there),
 * so blocks land where they would without the cache.  Every copy is checked (word sum) before use; anything wrong =
 * the disc. */
static int mclass(int idx)
{
    u32 a = FTABLE + 8 * idx;
    if (a >= SNDDIRBUF + 0x54 && a < SNDDIRBUF + 0x54 + 6 * 19 * 2 * 8) return 1;   /* sound level files e[6][19][2] */
    if (a == SNDENT) return 1;                                                      /* the sound directory */
    return (idx >= 0x4f && idx < 0x5a) || (idx >= 0x93 && idx < 0x9e)               /* STAGEn.BIN, VSn.SCR */
        || (idx >= 0x85 && idx < 0x92) || (idx >= 0xb6 && idx <= 0xb8);                              /* SP_EFF0, SP_SO00..0A, SP_EFF2, VS0L / VS0R.SCR, AKE.PAC */
}

static int mdrop(struct state *st)      /* the least recently used copy that neither this load nor the last one used goes
                                           -> 1.  A rematch reads the files in the same order as the last load: a file
                                           that does not fit must not push out the ones still to come, so when they do
                                           not all fit the same ones stay and hit every time */
{
    int k, v = -1;
    for (k = 0; k < NM; k++)
        if (st->m[k].size && (st->m[k].used >> 16) + 1 < st->battles && (v < 0 || st->m[k].used < st->m[v].used)) v = k;
    if (v < 0) return 0;
    st->m[v].size = 0; st->mdrops++;
    return 1;
}

static void mclear(struct state *st, u32 a, u32 e)     /* a character block takes [a, e): the copies there go */
{
    int k;
    for (k = 0; k < NM; k++) {
        struct mc *x = &st->m[k];
        if (x->size && x->addr < e && a < x->addr + R(x->size)) { x->size = 0; st->mdrops++; }
    }
}

/* highest 2048-aligned address below ARENA_END where n bytes are free, or 0 */
static u32 findtop(struct state *st, u32 n)
{
    struct fr f[48];                    /* every free range: each copy splits one (NF would stop before the top) */
    int k = frees(st, f, 48, ARENA_END), i;
    for (i = k - 1; i >= 0; i--) {
        u32 hi = f[i].hi & ~2047u;
        if (hi >= f[i].lo + n && ((hi - n) & ~2047u) >= f[i].lo) return (hi - n) & ~2047u;
    }
    return 0;
}

#ifdef STREAM
#include "stream.h"
#elif defined(VSBG)
/* ---- VS-screen prefetch (--vsbg, the 8 MB default path, docs/JINGLE.md) ----
 * The select's VS sequence plays its jingle from SPU RAM (tools/jingle/xvjg.c, JG_BG): the drive is free for the ~3 s
 * of the VS animation.  The SELECT.BIN copy calls vs_start (MOD+0x20) at the first VS timer tick (it also stops the XA
 * jingle, without waiting) and runs the reader (tools/ap8/vsbg.h) once a frame from both VS timers; the animation and
 * its timers stay stock.
 *  - plan (vs_start): the files the battle will read through mload - the last battle's list when the team and stage are
 *    the same (rec[], written by mload), else the stage's STAGEn / VSn and AKE / SP_EFF2 / SP_EFF0 - minus what the
 *    cache holds, each given a place in memory nobody uses during the VS screen: SP_SEL2's place below 2 MB (the select
 *    screen's second sprite set, not drawn by the VS screen; its copy aux[6] puts it back), free arena ranges, the top
 *    of RAM above the select sprites (the inflate tables' place).  First the jingle's SPU copy (to the top of RAM).
 *  - read (vsbg.h vs_tick + vs_cb, in the SELECT.BIN copy): one file per command (CdControlF, never a blocking libcd
 *    call), every sector taken by the CPU in libcd's data-ready callback (no CD DMA at all) and summed; a file is only
 *    started when it can end within the VS timers + the fade, else the reader stops: the drive is idle again long
 *    before the battle loader's first command.
 *  - battle (vs_battle, first file request of the battle load): every complete file is moved to the scratch area
 *    (free in the battle load until mod_hook) and checked against its sum; SP_SEL2's place is restored from aux[6]
 *    (main RAM ends as without the prefetch).  mload then copies a file from there instead of reading it, and goes on
 *    exactly as after a read (the same cache stores). */
#define SEL_STAGE   (*(volatile u8 *)0x80042781)
#include "vsbg.h"
typedef char vsp_fits[(STATEA + 0x15a0 + sizeof(struct vsp) <= STATEA + 0x1800 && STATEA + 0x1400 + sizeof(struct scan) <= STATEA + 0x15a0) ? 1 : -1];

static u32 vkey(void)
{
    s16 *i = IDS;
    return (i[0] & 0x7f) | (i[1] & 0x7f) << 7 | (i[2] & 0x7f) << 14 | (i[3] & 0x7f) << 21 | (u32)(SEL_STAGE & 15) << 28;
}

static int vs_cached(struct state *st, struct vsp *v, u32 msf, u32 size)
{
    int k;
    for (k = 0; k < NM; k++) if (st->m[k].size == size && st->m[k].msf == msf) return 1;
    for (k = 0; k < (int)v->np; k++) if (v->p[k].size == size && v->p[k].msf == msf) return 1;
    return 0;
}

static void vs_add(struct state *st, struct vsp *v, struct fr *z, int nz, u32 msf, u32 size, u32 *tot)
{
    u32 n = R(size);
    int i;
    if (!size || v->np >= NPF || vs_cached(st, v, msf, size) || *tot + n > LT_ADDR - SCRATCH) return;
    for (i = 0; i < nz; i++)
        if (z[i].lo + n <= z[i].hi) {
            struct pf *q = &v->p[v->np++];
            u32 m = msf & 0xff, s = msf >> 8 & 0xff, f = msf >> 16 & 0xff;
            q->lba = (m - (m >> 4) * 6) * 4500 + (s - (s >> 4) * 6) * 75 + f - (f >> 4) * 6;
            q->msf = msf; q->size = size; q->addr = z[i].lo; z[i].lo += n; *tot += n;
            return;
        }
}

/* the jingle call (xvjg.c): -> where its SPU copy goes, 0 = no prefetch (the stock XA jingle plays) */
u32 vs_start(u32 jlba, u32 jn, u32 t0)
{
    struct state *st = state();
    struct vsp *v = VSP;
    struct fr z[NF + 2];
    u32 top, tot = 0, k = vkey();
    int nz = 0, i;
    if (v->magic != VS_MAGIC) { v->magic = VS_MAGIC; v->nrec = 0; v->recb = ~0u; v->hits = 0; }
    v->st = VS_IDLE; v->np = v->rel = v->low = 0; v->cur = -1;
    v->plast = 0x7fffffff;
    top = R(T.sel0.size) > R(FT_SIZE(129)) ? R(T.sel0.size) : R(FT_SIZE(129));
    top = SELAREA + top + R(T.selap.size);
    if (top + jn * 2048 > TOPRAM || PHASE == 8) return 0;
    if (st->selhow == 4 && st->sellow && st->aux[6].size == T.sel2.size) {     /* SP_SEL2's place (aux[6] restores it) */
        z[0].lo = R(st->sellow + 0x4000); z[0].hi = (st->sellow + T.sel2.size) & ~2047u;
        if (z[0].lo < z[0].hi) { v->low = z[0].lo; v->lowhi = z[0].hi; nz = 1; }
    }
    nz += frees(st, z + nz, NF, ARENA_END);
    z[nz].lo = top; z[nz].hi = TOPRAM; nz++;      /* (a file there over jbuf waits for the jingle's uploads: vs_tick) */
    if (v->key == k && v->nrec <= NREC)
        for (i = 0; i < (int)v->nrec; i++) vs_add(st, v, z, nz, v->rec[i].msf, v->rec[i].size, &tot);
    else {
        static const u8 pred[5] = { 0x4f, 0x93, 0xb8, 0x91, 0x85 };     /* STAGEn, VSn, AKE.PAC, SP_EFF2, SP_EFF0 */
        u32 sg = SEL_STAGE;
        for (i = 0; i < 5; i++) {
            u32 idx = i == 1 && !sg ? 0xb6 : pred[i] + (i < 2 ? sg : 0);                /* (stage 0: VS0L.SCR) */
            const u8 *e = (const u8 *)(FTABLE + 8 * idx);
            if (i < 2 && sg > 10) continue;
            vs_add(st, v, z, nz, e[0] | e[1] << 8 | e[2] << 16, *(const u32 *)(e + 4), &tot);
        }
    }
    {                                   /* the XA jingle stops: XASTOP 0x8004f1c8 without its waits (CD mix off, pause, idle) */
        volatile u8 *a = (volatile u8 *)0x80050868u;
        a[0] = a[1] = a[2] = a[3] = 0;
        ((int (*)(volatile u8 *))0x80012c98)(a);
        CDCONTROLF(9, 0, 0);
        *(volatile s16 *)0x80053dc2u = 0; *(volatile u32 *)0x80053ee0u = 0; *(volatile u32 *)0x80053edcu = 0;
    }
    v->t0 = t0; v->jlba = jlba;
    v->jn = jn; v->jbuf = TOPRAM - jn * 2048;
    v->st = VS_MODE;
    return v->jbuf;
}

/* the battle load's first file request: the reader is done (or stopped); move the complete files up */
static void vs_battle(struct state *st)
{
    struct vsp *v = VSP;
    u32 d = SCRATCH, k, n, ok6 = 0;
    struct aux *x = &st->aux[6];
    if (v->magic != VS_MAGIC || v->st == VS_IDLE) return;
    if (v->st == VS_READ || v->st == VS_QUIET) { v->st = VS_END; CDREADYCB(v->cbold); CDCONTROLB(9, 0, 0); }
    v->st = VS_IDLE;
    if ((u32)(VSYNC(-1) - v->t0) > 600 || v->cur < 0 || v->cur > (int)v->np || v->np > NPF) v->cur = 0;    /* not this VS screen's battle */
    if (v->low && x->size == T.sel2.size && sum(x->addr, R(x->size)) == x->sum) ok6 = 1;
    for (k = 0; k < (u32)v->cur; k++) {
        struct pf *q = &v->p[k];
        n = R(q->size);
        wcopy((u32 *)d, (const u32 *)q->addr, n);
        if (v->low && q->addr >= v->low && q->addr < v->lowhi) {
            if (ok6) wcopy((u32 *)q->addr, (const u32 *)(x->addr + (q->addr - st->sellow)), n);
        }
        if (sum(d, n) != q->sum) { q->size = 0; continue; }
        q->addr = d; d += n;
    }
    v->np = v->cur;
    v->rel = 1;
}

/* mload, a file not in the cache: -> its size when the VS screen fetched it (copied to dst) */
static u32 vs_hit(u32 msf, u32 size, u8 *dst)
{
    struct vsp *v = VSP;
    u32 k;
    if (v->magic != VS_MAGIC || !v->rel) return 0;
    for (k = 0; k < v->np; k++) {
        struct pf *q = &v->p[k];
        if (q->size == size && q->msf == msf) {
            AUDSTOP(0);
            XASTOP();
            wcopy((u32 *)dst, (const u32 *)q->addr, R(size));
            q->size = 0; v->hits++;
            return size;
        }
    }
    return 0;
}

static void vs_rec(struct state *st, u32 msf, u32 size)
{
    struct vsp *v = VSP;
    if (v->magic != VS_MAGIC) { v->magic = VS_MAGIC; v->hits = 0; v->st = VS_IDLE; v->rel = 0; v->recb = ~0u; }
    if (v->recb != st->battles) { v->recb = st->battles; v->nrec = 0; v->key = vkey(); }
    if (v->nrec < NREC) { v->rec[v->nrec].msf = msf; v->rec[v->nrec].size = size; v->nrec++; }
}
#endif

static u32 mload(struct state *st, int idx, u32 msf, u32 size, u8 *dst)
{
    u32 n = R(size), a, got;
    int k, v = -1;
    struct mc *x;
#ifdef STREAM
    if ((got = sm_file(st, idx, msf, size, dst))) return got;
#elif defined(VSBG)
    if (PHASE == 8) vs_rec(st, msf, size);
#endif
    st->mtick = (st->battles << 16) | ((st->mtick + 1) & 0xffff);     /* used: load number (mod_hook counts after these
                                           files), then the order inside the load */
    for (k = 0; k < NM; k++) {
        x = &st->m[k];
        if (x->size == size && (x->msf & 0xffffffu) == msf && x->msf != ~0u) {
            if (sum(x->addr, n) == x->sum) {
                AUDSTOP(0);
                XASTOP();
                wcopy((u32 *)dst, (const u32 *)x->addr, n);
                x->used = st->mtick; st->mhits++;
                return size;
            }
            x->size = 0;
        }
    }
    st->mmiss++;
#ifndef STREAM
#ifdef VSBG
    if (!(got = vs_hit(msf, size, dst)))
#endif
#endif
    got = orig_loadfile(idx, dst);
    if (got != size || n > (ARENA_END - ARENA) / 4) return got;
    for (k = 0; k < NM; k++) if (!st->m[k].size) { v = k; break; }
    if (v < 0) { if (!mdrop(st)) return got; for (k = 0; k < NM; k++) if (!st->m[k].size) { v = k; break; } }
    while (!(a = findtop(st, n))) if (!mdrop(st)) return got;     /* no room: this file is not kept */
    x = &st->m[v];
    wcopy((u32 *)a, (const u32 *)dst, n);
#ifdef STREAM
    x->msf = msf | sm_tag(sm_key(idx));
#else
    x->msf = msf;
#endif
    x->addr = a; x->sum = sum(a, n); x->size = size; x->used = st->mtick;
    st->mstored++;
    return got;
}
#endif

u32 mod_loadfile(int idx, u8 *dst)
{
    struct state *st = state();
    const u8 *e = (const u8 *)(FTABLE + 8 * idx);
    u32 msf = e[0] | e[1] << 8 | e[2] << 16, size = *(const u32 *)(e + 4), n = R(size), a, got;
    int p;
    struct aux *x;
    rawundo(st);
#ifdef LATE8
    if (SM->late == 1) sm_hold();                               /* (goes on with the driver's next tick) */
#endif
#ifdef STREAM
    if (PHASE != 8) SM->battle = 0;
    else if (!SM->battle) sm_scene(st);
    if (idx == FAKE(&T.effr) || idx == FAKE(&T.effae)) if ((got = sm_file(st, idx, msf, size, dst))) return got;
#elif defined(VSBG)
    if (PHASE == 8) vs_battle(st);
#endif
    if (!size || ((u32)dst & 3)) return orig_loadfile(idx, dst);
    if (core(st, idx, msf, size, dst)) return size;
    p = auxpri(idx);
#ifdef MCACHE
    if (p < 0 && mclass(idx)) return mload(st, idx, msf, size, dst);
#endif
    if (p < 0) return orig_loadfile(idx, dst);
    x = &st->aux[p];
    if (x->size == size && x->msf == msf && sum(x->addr, n) == x->sum) {
        AUDSTOP(0);
        XASTOP();
        wcopy((u32 *)dst, (const u32 *)x->addr, n);
        st->auxhits++;
        return size;
    }
    x->size = 0;
    st->auxmiss++;
    got = orig_loadfile(idx, dst);
    if (n > ARENA_END - ARENA) return got;
    for (;;) {
        a = findgap(st, n);
        if (a + n <= ARENA_END) break;
        if (!auxdrop(st, p)) return got;
    }
    wcopy((u32 *)a, (const u32 *)dst, n);
    x->msf = msf; x->addr = a; x->sum = sum(a, n); x->size = size;
    st->auxstored++;
    return got;
}

/* main menu: LOADFILE -> mod_loadfile (once per boot / reset; the EXE in RAM is fresh after a reset) */
#ifdef FTSWAP
/* an image with the 2 MB game's compressed copies (--rdz --vspre): 8 MB mode reads the raw files, which are together at
 * the end of the disc, and the SELECT.BIN copy with its own VS code */
extern const struct { u32 idx; u32 e[2][2]; } ftt[FTSWAP];
static void ftswap(int off)
{
    int i;
    for (i = 0; i < FTSWAP; i++) {
        u32 *e = (u32 *)(FTABLE + 8 * ftt[i].idx);
        e[0] = ftt[i].e[off][0]; e[1] = ftt[i].e[off][1];
    }
}
#else
#define ftswap(off)
#endif
#ifdef RAM8OPT
/* (8MB MODE OFF: the EXE's own two words again, and the tile decoder's: rawhook in ap8glue.S, set by an 8 MB battle) */
static void loadhook(void)
{
    volatile u32 *p = (volatile u32 *)0x8002de3c;
    u32 a = 0x27bdffe0u, b = 0xafb00010u;                      /* addiu sp,sp,-0x20 ; sw s0,0x10(sp) */
    if (MODE_OFF) {
        if (p[0] == a) return;
        if (!DECODER[1]) { DECODER[0] = STATE->decw[0]; DECODER[1] = STATE->decw[1]; }
#ifdef EX_ONEFRAMES
        DECODER[0] = STATE->solow;
#endif
    } else {
        if (p[0] != a) return;
        soloff();
        a = 0x08000000u | ((u32)mod_loadfile >> 2 & 0x3ffffff);
        b = 0;
    }
    p[1] = b;
    p[0] = a;
    ftswap(a == 0x27bdffe0u);
    flushcache();
}
#else
static void loadhook(void)
{
    volatile u32 *p = (volatile u32 *)0x8002de3c;
    u32 j = 0x08000000u | ((u32)mod_loadfile >> 2 & 0x3ffffff);
    if (p[0] == j) return;
    if (p[0] != 0x27bdffe0u || p[1] != 0xafb00010u) return;    /* addiu sp,sp,-0x20 ; sw s0,0x10(sp) */
    p[1] = 0;
    p[0] = j;
    flushcache();
}
#endif

void mod_hook(int stage, s16 *list, int unused, u8 *heap)
{
    struct state *st = state();
    struct blk *b, *use[4];
    u8 *cur;
    int i, j, k;
    u32 gap = 0;
    rawundo(st);
#ifdef STREAM
    sm_battle(st, list);
#elif defined(VSBG)
    VSP->rel = 0; VSP->np = 0;          /* the scratch area is the packed stream's from here */
#endif
    st->battles++;
    tl_dbg.end = 0;                     /* set again when the last character is in place */
    st->sumtime = 0;
    st->perr = st->waits = st->polls = 0;
    /* the blocks we have: needed ones must validate; the others stay as they are while there is room */
    for (i = 0; i < 4; i++) { st->slot[i] = 0; st->addr[i] = 0; st->low[i] = 0; }
    for (i = 0; i < NBLK; i++) {
        b = &st->b[i];
        st->why[i] = 0;
        if (b->c < 0) continue;
        if (b->id != ident(b->c) || b->size != need(b->c)) st->why[i] = 2;
        else if (!listed(list, b->c)) { st->why[i] = 1; continue; }
        else {
            st->sumtime += b->size >> 2;
            if (sum(b->addr, b->size) != b->sum) st->why[i] = 3;
            else b->used = 2 * st->battles + (list[0] == b->c || list[1] == b->c);   /* P1's side outlives the opponents of the same battle */
        }
        if (st->why[i]) b->c = -1;
    }
    /* fresh opponent blocks (list slots 2, 3) get a gap behind them (an equal share of what the four blocks leave free),
       so that every set's 22-bit tile offsets reach some of the tile cache (rawsetup), not only the sets above the last
       block.  P1's side is placed first and packed (it stays resident through an arcade run: the opponents that come
       and go then always find one contiguous region above it). */
    {
        struct fr f[NF];
        u32 fr = 0, nd = 0, nn = 0;
#ifdef MCACHE
        st->mhide = 1;                  /* the per-match copies count as free while placing: the placement (gaps included)
                                           is the one without them; a block then drops only the copies it lands on */
#endif
        k = frees(st, f, NF, TOPRAM);
        for (i = 0; i < k; i++) fr += f[i].hi - f[i].lo;
        for (j = 0; j < 4; j++) {
            if (list[j] < 0) continue;
            for (i = 0; i < NBLK && st->b[i].c != list[j]; i++) ;
            if (i == NBLK) { nd += need(list[j]); nn += j >= 2; }
        }
        if (nn && fr > nd) gap = ((fr - nd) / nn) & ~2047u;
    }
again:
    /* a block for every listed character */
    for (j = 0; j < 4; j++) {
        int c = list[j], f;
        u32 a, n;
        use[j] = 0;
        if (c < 0) continue;
        for (i = 0; i < NBLK; i++)
            if (st->b[i].c == c) use[j] = &st->b[i];
        if (use[j]) continue;
        n = need(c);
        for (;;) {
            struct blk *v = 0;
            a = findgap(st, n + (j < 2 ? 0 : gap));    /* lowest free address, clear of every block and every cached file */
            for (f = 0; f < NBLK && st->b[f].c >= 0; f++) ;
            if (a + n <= ARENA_END && f < NBLK) break;
            if (gap) { gap = 0; continue; }     /* no room with gaps: none for the rest */
            for (i = 0; i < NBLK; i++) {            /* no room: the kept block that was used longest ago goes */
                b = &st->b[i];
                if (b->c >= 0 && !listed(list, b->c) && (!v || b->used < v->used)) v = b;
            }
            if (v) { v->c = -1; st->why[v - st->b] = 4; continue; }
            if (f < NBLK && auxdrop(st, -1)) continue;     /* then the cached files, lowest priority first */
            for (i = k = 0; i < j; i++)                    /* then the gap reserved behind a block placed just now (P1's
                                                               blocks would be read again otherwise) */
                if (use[i] && !use[i]->id && use[i]->size != need(use[i]->c)) { use[i]->size = need(use[i]->c); k = 1; }
            if (k) continue;
            for (i = 0; i < NBLK; i++)
                if (st->b[i].c >= 0) { st->b[i].c = -1; st->why[i] = 4; }
            goto again;                 /* an empty arena takes any four characters (checked by the disc builder) */
        }
        b = &st->b[f];
        b->c = c; b->addr = a; b->size = n + (j < 2 ? 0 : gap); b->id = 0;    /* id 0 = not read yet; the gap is only reserved while placing */
        b->used = 2 * st->battles + (j < 2);
        use[j] = b;
    }
    for (j = 0; j < 4; j++)
        if (use[j] && !use[j]->id) use[j]->size = need(use[j]->c);
#ifdef MCACHE
    st->mhide = 0;
    for (j = 0; j < 4; j++)
        if (use[j]) mclear(st, use[j]->addr, use[j]->addr + use[j]->size);
#endif
    st->inload = 1;
    pdbegin(st, use);                   /* tile cache: salvage, the sets in place (phase A runs in packload's waits) */
    POOLSIZE = POOL;
    POOLINIT(stage, list[0], list[2], heap, POOL);
    cur = heap + POOL;
    tl_dbg.start = (u32)cur;
    for (;;) {                          /* the point characters first (the packed blocks' order, stream.h sm_plan) */
        static const u8 ord[4] = { 0, 2, 1, 3 };
        int c;
        u32 code, csz, delta, t;
        u8 *hi, *spr, *ap, *ad;
        u16 *p;
        u32 *s, *d, *h;
        for (i = 0; i < 4 && list[ord[i]] < 0; i++) ;
        if (i == 4) break;
        j = ord[i];
        c = list[j];
        list[j] = -1;
        b = use[j];
        hi = (u8 *)b->addr;
        csz = T.code[c].size;
        spr = hi + R(csz);
        ap = spr + R(T.spr[c].size);
        ad = ap + R(T.ap8[c].size);
        if (b->id == 0) {
            st->slot[j] = 1;
            if (!packload(c, b)) {
                st->slot[j] = 0x41;
                LOADFILE(FAKE(&T.code[c]), hi);
                LOADFILE(FAKE(&T.spr[c]), spr);
                if (T.ap8[c].size) LOADFILE(FAKE(&T.ap8[c]), ap);
                if (T.ad8[c].size) LOADFILE(FAKE(&T.ad8[c]), ad);
                if (T.ht8[c].size) LOADFILE(FAKE(&T.ht8[c]), ad + R(T.ad8[c].size));
                b->sum = sum(b->addr, b->size);
            }
            b->id = ident(c);
            addblk(st, b);              /* in place: its tiles can be decoded from now on */
        } else st->slot[j] = 2;
        st->addr[j] = b->addr;
        st->low[j] = (u32)cur;
        /* overlay copy below 2 MB, relocated */
        code = FT_SIZE(3 + c);
        s = (u32 *)hi; d = (u32 *)cur;
        for (t = (code + 3) >> 2; t; t--) *d++ = *s++;
        delta = (u32)cur - LINKBASE;
        p = (u16 *)(hi + ((code + 3) & ~3u));
        for (k = 0; k < 3; k++) {
            while ((t = *p++) != 0xffff) {
                u32 *w = (u32 *)(cur + t * 4), v = *w;
                if (k == 0) v += delta;
                else if (k == 1) v = (v & 0xfc000000) | ((v + (delta >> 2)) & 0x03ffffff);
                else {
                    u32 *l = (u32 *)(cur + *p++ * 4), lv = *l;
                    u32 a = (v << 16) + (s16)lv + delta;
                    *l = (lv & 0xffff0000) | (a & 0xffff);
                    v = (v & 0xffff0000) | ((a + 0x8000) >> 16);
                }
                *w = v;
            }
        }
        if (!FRAMES_OFF) {
            if (T.ap8[c].size) apply(c, cur, ap, j);
            if (T.ad8[c].size) applyd(c, cur, ad, j);
            slots(st, c, c);
        }
        flushcache();
        ((void (*)(void))(INITTAB[c] + delta))();
        h = (u32 *)spr;
        SEC0[c] = (u32)spr + h[0];
        SEC1[c] = (u32)spr + h[1];
        SEC2[c] = (u32)spr + h[2];
        SEC3[c] = (u32)spr + h[3];
        cur += (((code >> 3) + 1) << 3);
        tl_dbg.loaded |= 1 << j;
    }
#ifdef STREAM
#ifdef LATE8
    if (!sm_finish())
#endif
    sm_end(st);
#endif
    pdend(st, use);
    st->inload = 0;
    tl_dbg.end = (u32)cur;              /* (after the tile cache: harnesses read the load's results when this is set) */
    st->ldvbl = VSYNC(-1) - st->ldvbl;
}

/* OPTION MODE gets a line "ARCADE FRAMES  ON  OFF" (restored frames on / off for this session; on at every boot).
 * OPDEMO.BIN (main menu + option screen, at 0x80098000) is patched in RAM from the main-menu hook, so a machine without
 * the 8 MB path keeps the 2 MB option screen.  Option screen facts: cursor at 0x80042193 (0..11), labels drawn by the
 * loop at 0x80098bdc (items 5..7 are 8 apart, the others 16), "PRESS START BUTTON TO EXIT" at the loop's end + 8, cursor
 * wrap at 0x8009927c, pad: 0x8002c8e0(port) = held now, 0x8002c8f8(port) = held before; values are drawn like SOUND MODE
 * (x 0x110 and 0x148, chosen colour 0x30, the other 0x33).
 * Two cases:
 *  - stock OPDEMO (2 MB built with --noarcbal): 13 lines, ARCADE FRAMES is item 12 (the 1.3 screen before ARCADE BALANCE).
 *  - the 1.3 disc's OPDEMO with ARCADE BALANCE (tools/arcbalpatch.py: item 12, 13 lines, its functions in the START skip
 *    module, found through the two jal words): 14 lines.  Items 0..8 stay where they are; items 9..13 are 12 apart
 *    (164 .. 212, a step function replaces the loop's +8 / +16), the values of items 9..11 follow (start 164, step 12),
 *    ARCADE BALANCE (theirs) at 200, ARCADE FRAMES (ours, item 13) at 212, the exit line at 224 as on the stock screen. */
#define OPT_CURSOR  (*(volatile signed char *)0x80042193)
#define OPT_ITEM    12
#ifndef BTN_OK
#define BTN_OK 0x40                       /* cross; a Japanese disc confirms with circle (tools/regiongame.py) */
#endif
#define PADNOW      ((u32 (*)(int))0x8002c8e0)
#define PADOLD      ((u32 (*)(int))0x8002c8f8)
#define SOUND       ((void (*)(int))0x8004d544)
#define JAL(f)      (0x0c000000u | ((u32)(f) >> 2 & 0x3ffffff))
#define JTARGET(w)  ((void *)(0x80000000u | ((w) & 0x3ffffffu) << 2))
static int opt_item = OPT_ITEM;
static void (*bal_draw)(int) __attribute__((section(".data")));       /* (the module has no BSS) */
static u32 (*bal_input)(int) __attribute__((section(".data")));

static void framesline(int y)
{
    int on = !FRAMES_OFF;
    PRINT("ARCADE FRAMES", 0x98, y, 8, OPT_CURSOR == opt_item ? 0x30 : 0x33, 1);
    PRINT("ON", 0x110, y, 8, on ? 0x30 : 0x33, 1);
    PRINT("OFF", 0x148, y, 8, on ? 0x33 : 0x30, 1);
}

/* end of the label loop: stock OPDEMO: our line at y (the loop's next position), the exit line 16 below;
   with ARCADE BALANCE: theirs at y, ours at y + 12 (the exit line at y + 24) */
static void optdraw(int y)
{
    if (bal_draw) { bal_draw(y); y += 12; }
    framesline(y);
}

/* the label loop's step after item i (14-line screen only) */
static int optstep(int i)
{
    return (unsigned)(i - 5) < 3 ? 8 : i >= 8 ? 12 : 16;
}

/* replaces the call 0x8002c8e0(port) at 0x800994a8 (after LEFT / RIGHT of items 0..8): LEFT, RIGHT or CROSS on our line */
static u32 optinput(int port)
{
    u32 now = bal_input ? bal_input(port) : PADNOW(port);
    if (OPT_CURSOR == opt_item && (now & ~PADOLD(port) & (0xa000 | BTN_OK))) {
        tl_dbg.title ^= 1;              /* 2 <-> 3 */
        SOUND(0x84);
    }
    return now;
}

static void optpatch(void)
{
    static const u32 at[9] = { 0x80098c1c, 0x80098c44, 0x80098c48, 0x80098c4c, 0x80098c50, 0x8009927c, 0x80099280, 0x800994a8, 0x8009908c };
    /* the stock words, stored XOR SK so that no game code is in this source; the compiler folds them back */
    #define SK 0x5ec7a11du
    static const u32 old[9] = { 0x7285a11eu ^ SK, 0x6ac2a185u ^ SK, 0x78e1a115u ^ SK, 0x5ec1951du ^ SK, 0x5ec1951eu ^ SK, 0x7685a111u ^ SK, 0x6ac5a116u ^ SK, 0x52c71325u ^ SK, 0x6ad6a1b5u ^ SK };
    /* ARCADE BALANCE's words (tools/arcbalpatch.py opt_words; at[1] and at[7] are jal to its functions) */
    static const u32 bal[9] = { 0x2c420004, 0, 0x02202021, 0x34050098, 0x26260010, 0x2842000d, 0x3402000c, 0, 0x341100a0 };
    /* 14-line screen: the label loop's step (0x80098c18..0x80098c30, stock words XOR SK) and the values of items 9..11 */
    static const u32 at2[8] = { 0x80098c18, 0x80098c20, 0x80098c24, 0x80098c28, 0x80098c2c, 0x80098c30, 0x800990f0, 0x8009908c };
    static const u32 old2[7] = { 0x78855ee6u ^ SK, 0x4e87a11eu ^ SK, 0x5ec7a11du ^ SK, 0x56c5c210u ^ SK, 0x78f6a115u ^ SK, 0x78f6a10du ^ SK, 0x78f6a10du ^ SK };
    u32 w[9], new[9];
    int i, n = 0, isbal = 1, isold = 1;
    for (i = 0; i < 9; i++) {
        w[i] = *(volatile u32 *)at[i];
        if (w[i] != old[i]) isold = 0;
        if (i == 1 || i == 7 ? (w[i] >> 26) != 3 : w[i] != bal[i]) isbal = 0;
    }
    if (isbal) {
        /* 0x80098c1c gets the step call's delay slot; the others: our jal targets in place of theirs */
        u32 s2[8] = { JAL(optstep), 0x02228821, 0, 0, 0, 0, 0x2631000c, 0x341100a4 };   /* jal optstep ; (c1c) ; addu s1,s1,v0 ; nops ; values: step 12, from 164 */
        for (i = 0; i < 6; i++) if (*(volatile u32 *)at2[i] != old2[i]) return;
        if (*(volatile u32 *)at2[6] != old2[6]) return;
        bal_draw = JTARGET(w[1]); bal_input = JTARGET(w[7]); opt_item = 13;
        /* c18 jal optstep, c1c move a0,s2 (delay), c20 addu s1,s1,v0, c24..c30 nop */
        new[0] = 0x02402021; new[1] = JAL(optdraw); new[2] = 0x02202021; new[3] = 0x34050098; new[4] = 0x26260018;
        new[5] = 0x2842000e; new[6] = 0x3402000d; new[7] = JAL(optinput); new[8] = 0x341100a4;
        for (i = 0; i < 9; i++) *(u32 *)at[i] = new[i];
        for (i = 0; i < 8; i++) *(u32 *)at2[i] = s2[i];
        flushcache();
        return;
    }
    new[0] = 0x2c420004;                /* sltiu v0,v0,4: items 5..8 8 apart -> the loop ends 16 higher */
    new[1] = JAL(optdraw); new[2] = 0x02202021;       /* jal optdraw ; move a0,s1 */
    new[3] = 0x34050098; new[4] = 0x26260010;         /* ori a1,zero,0x98 ; addiu a2,s1,16: the exit line */
    new[5] = 0x2842000d; new[6] = 0x3402000c;         /* cursor 0..12 */
    new[7] = JAL(optinput);
    new[8] = 0x341100a0;                /* "PRESS X BUTTON" of items 9..11 from y 160 (was 168): follows its labels */
    for (i = 0; i < 9; i++) {
        if (w[i] == new[i]) n++;
        else if (w[i] != old[i]) return;   /* not OPDEMO.BIN as we know it (or already the 14-line screen): leave it alone */
    }
    if (n == 9) return;
    (void)isold;
    for (i = 0; i < 9; i++) *(u32 *)at[i] = new[i];
    flushcache();
}

#ifdef EX_XROW
/* 1.4 EX OPTIONS (tools/exopt/xvex.c): ARCADE FRAMES is a row of the EX OPTIONS page (ex_xrow), OPTION MODE stays stock */
#ifdef EX_MROW
static void __attribute__((noinline)) pr(const char *s, int x, int y, int c) { PRINT(s, x, y, 8, c, 1); }
static void __attribute__((noinline)) onoff(const char *name, int bit, int y, int sel, u32 nw)
{
    int c;
    if (nw & (0xa000 | BTN_OK)) { tl_dbg.title ^= bit; SOUND(0x84); }                /* LEFT, RIGHT, CROSS */
    c = tl_dbg.title & bit ? 0x33 : 0x30;
    pr(name, EX_LX, y, sel ? 0x30 : 0x33);
    pr("ON", EX_VX0, y, c);
    pr("OFF", EX_VX0 + 0x28, y, c ^ 3);
}
#ifndef EX_ONEFRAMES                                     /* (else xvex.c's own row sets bit 0) */
static void framesrow(int y, int sel, u32 nw) { onoff("ARCADE FRAMES", 1, y, sel, nw); }
#endif
/* 8MB MODE: ON = the console's 8 MB are used (default), OFF = the 2 MB game from the next select screen or fight on */
static void moderow(int y, int sel, u32 nw) { onoff("8MB MODE", 4, y, sel, nw); }
#else
static void framesrow(int y, int sel, u32 nw)
{
    int on = !FRAMES_OFF;
    if (nw & (0xa000 | BTN_OK)) { tl_dbg.title ^= 1; SOUND(0x84); on = !on; }       /* LEFT, RIGHT, CROSS: 2 <-> 3 */
    PRINT("ARCADE FRAMES", EX_LX, y, 8, sel ? 0x30 : 0x33, 1);
    PRINT("ON", EX_VX0, y, 8, on ? 0x30 : 0x33, 1);
    PRINT("OFF", EX_VX0 + 0x28, y, 8, on ? 0x33 : 0x30, 1);
}
#endif
#endif

/* main menu, every frame (menuhook in the EXE, only when the 8 MB path is usable) */
void mod_menu(void)
{
#ifdef EX_XROW
#ifndef EX_ONEFRAMES
    *(void (**)(int, int, u32))EX_XROW = framesrow;
#endif
#ifdef EX_MROW
    *(void (**)(int, int, u32))EX_MROW = moderow;
#endif
#else
    optpatch();
#endif
    loadhook();
    /* two lines, "8MB" ending where the 2 MB line ends (y 214, CRT-safe bottom): one line "TAG HACK 1.3  8MB" reached
       x 224 and ran into OPTION MODE (items start at x 200; OPTION MODE at y 208 in the 5-item menu, 216 with --ach's
       6 items).  x 88..184 is clear of every item at every y. */
#ifdef EX_MROW
    pr(VERSION, 88, 206, 0x30);
    if (!MODE_OFF) pr("8MB", 88, 214, 0x30);
#else
    PRINT(VERSION, 88, 206, 8, 0x30, 1);
    PRINT("8MB", 88, 214, 8, 0x30, 1);
#endif
}
