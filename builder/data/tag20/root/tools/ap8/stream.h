/* Battle files read ahead (--stream, the 8 MB default path; docs/LOADTIME.md 19).  Included by ap8mod.c in place of its
 * VSBG part: the VS jingle and everything a battle load reads come as ONE list of reads that starts in the first VS
 * frame and goes on while the battle loader already works with the first files.
 *
 * On the disc (tools/mkap8disc.py): per stage one run of sectors in reading order (the strip: jingle, VSn, STAGEn,
 * SP_SOn, AKE, SP_EFF2, SP_EFF0, the restored SP_EFF1 and its patch, XS_MAIN's bank; the sound directory comes right
 * after the jingle; all but the jingle, the directory and the bank as LZ4 copies, decoded in place: a copy is read to the
 * end of the file's own place), per character his bank and his packed block.  The strips are copies; the game's own file entries
 * stay where they are, and whatever is not in the list is read from there.
 *
 *  - vs_start (the select's VS sequence, MOD+0x20): the list for this team and stage, without what the file cache or a
 *    resident block already has.  Its second half (sm_plan: the banks, the packed blocks) follows as soon as the sound
 *    directory is in: it has the sizes and places of every bank level, and the choice among them is snddir.c's.  A file goes straight to its place in the file cache (m[], reserved), the restored
 *    effects to EFFAREA, a packed block to the scratch area (not before the select screen is over).  A file the cache has
 *    no room for: sm_zone.
 *  - sm_cb (libcd's data-ready callback): sectors with their headers, one lost = read again from there.  The next file
 *    follows in the same command when it is next on the disc.
 *  - sm_pump: commands only from the main program: the VS timers (sm_tick), a loader that waits, the block decoder.
 *  - mod_loadfile: a file of the list is waited for, everything else holds the list (sm_hold) while it is read.
 *
 * --late8: a partner's block comes in two pieces.  The first (packed) is all but the tail, the tiles the pre-decode never
 * gets to; the tail (raw sectors, last in the list) goes straight to its place in the block once the first is decoded,
 * and is still being read when the fight intro runs: sm_finish hooks the XA driver as tools/tagload/defer.c does
 * (partners are not on the screen before the fight phase; the drive is idle until the first note of the music). */
#ifndef SM                               /* first inclusion: the declarations */
#include "vsbg.h"                       /* CDREADYCB, CDCONTROLF, VSYNC .. */
#define CDGETSECTOR ((int (*)(void *, int))0x80012cb8u)
#define INTTOPOS    ((u8 *(*)(int, u8 *))0x80012d3cu)
#define POSTOINT    ((int (*)(u8 *))0x80012e40u)
#define SEL_STAGE   (*(volatile u8 *)0x80042781)
#define CDFLUSH     ((void (*)(void))0x80013e38u)                     /* libcd: forget the command that runs */
#define CDSTAT      (*(volatile u8 *)0x80022460u)                    /* libcd: the last interrupt, 2: complete */
#define SMLOST      12                  /* vblanks for the answer to a command (libcd's own limit, common/cdlimit.py, is longer) */
#define SMGAP       24                  /* sectors read over instead of a new command (a short seek costs more) */

enum { SM_OFF, SM_ARMED, SM_SEEK, SM_READ, SM_JUMP };                 /* JUMP: still reading, the next file is somewhere else */
#ifdef LATE8
#define SK_TAIL     0x500               /* + character */
#define VSMODE      (*(volatile u32 *)0x80010008u)      /* TEAM VERSUS: four on the screen */
#define XAPEND      (*(volatile u32 *)0x80050964u)      /* a driver command its tick still has to carry out */
#define XATICK      ((void (*)(void))0x8004e94cu)
/* the disc builder's: the first piece (sector, bytes, sum of what it decodes to, bytes of that), the tail (sector, bytes,
 * its place in the block) */
extern const struct { u32 lba, size, sum, out, tlba, tsize, toff; } lat[19];
/* ap8glue.S: per hooked function its first two instructions and the jump behind them, `j stub` and its address */
extern struct dhook { u32 w[2], next[2], stub, *site; } late_hook[3];
#endif
enum { SK_SND = 0x200, SK_DIR = 0x300, SK_EFFR, SK_EFFAE, SK_JG, SK_PACK = 0x400, SK_USED = 0xffff };
struct sjob { u32 lba, addr, size; u16 key; s16 mc; };          /* size 0: dropped, or its place is free again; mc: cache record, -1 none */
#define NJ 28
typedef char sjob_words[sizeof(struct sjob) == 16 ? 1 : -1];
struct strm {
    u32 magic;
    volatile u32 st, cur, words, bad;                           /* cur: jobs below it are complete */
    volatile u32 lba, dst, t0;
    u32 nj, tries, hold, battle;                                /* battle: the select screen is over */
    void *cb;
    u32 low, lowhi, top;                                        /* sm_zone */
    u32 seek;                                                   /* sectors of the place before may still come */
    u32 late;                                                   /* the XA driver is hooked: tails are read in the intro */
    volatile u32 gate;                                          /* jobs from here on are not read yet (sm_plan has to run) */
    u32 lost;                                                   /* since when a command has no answer, 0: none open */
    u32 plan, xs, z[6];                                         /* sector of XS_MAIN's bank in the strip (0: planned); sm_zone */
    struct sjob j[NJ];                                          /* (the callback changes cur, words, lba, dst; the rest
                                                                   only the main program) */
};
#define SM ((struct strm *)(STATEA + 0x15a0))
static void sm_pump(void);
static void sm_hold(void);
static int sm_find(u32 key);
static u32 sm_wait(int k);
static void sm_end(struct state *st);

#else                                   /* second: the code */
typedef char strm_fits[(0x15a0 + sizeof(struct strm) <= 0x1800 && 0x1400 + sizeof(struct scan) <= 0x15a0) ? 1 : -1];
/* the disc builder's: strip start per stage; sectors of the copies: per stage VSn, STAGEn, SP_SOn, then those that are the
 * same for every stage.  A copy starts with { offset of the LZ4 stream, bytes it decodes to }, the rest is raw */
extern const struct { u32 strip[11]; u8 var[11][3], fix[5]; } smt;
#include "../snd/lz4dec.h"
#define ISCOPY(key) ((key) < SK_SND || (key) - SK_EFFR < 2u)

static int sm_ready(struct strm *v, u32 k)                      /* may job k be read now?  (also from the callback) */
{
    struct sjob *q = &v->j[k], *p;
    if (k >= v->gate) return 0;
#ifdef LATE8
    if (q->key - SK_TAIL < 19u) return q->addr != 0;            /* (its block is placed and decoded: packload) */
#endif
    if (q->addr < SCRATCH || q->addr >= v->top) return 1;
    if (!v->battle) return 0;                                   /* the scratch area holds the select screen's sprites */
    if (q->key < SK_PACK) return 1;
    for (p = v->j; p < q; p++)                                  /* a place an unused block or file still has */
        if (p->key != SK_USED && p->size && p->addr + R(p->size) > q->addr &&
            p->addr - (p->key < SK_SND ? R(FT_SIZE(p->key)) - p->size : 0) < q->addr + R(q->size)) return 0;
    return 1;
}

/* on to the next job (words = 0: the last one is complete, or dropped) -> 0: none, or not yet */
static int sm_next(struct strm *v)
{
    struct sjob *q;
    while (v->cur < v->nj && !v->j[v->cur].size) v->cur++;
    if (v->cur >= v->nj || !sm_ready(v, v->cur)) return 0;
    q = &v->j[v->cur];
    v->words = R(q->size) >> 2; v->dst = q->addr;
    return 1;
}

static void sm_cb(int intr, u8 *res)
{
    struct strm *v = SM;
    u32 h[3];
    int at;
    (void)res;
    if (v->st != SM_READ || v->bad) return;
    if (intr != 1) { v->bad = 1; return; }
    CDGETSECTOR(h, 3);
    at = POSTOINT((u8 *)h) - (int)v->lba;
    if (at && v->seek) return;
    v->seek = 0;
    v->t0 = VSYNC(-1);
    if (at) {                           /* before it (read over): wait; past it (one was lost): again from there */
        if (at > 0 || at < -SMGAP) v->bad = 1;
        return;
    }
    CDSTAT = 2;                         /* (the read runs: its answer is not waited for any more, should it be lost) */
    CDGETSECTOR((void *)v->dst, 512);
    v->dst += 2048;
    v->lba++;
    if (v->words -= 512) return;
    v->tries = 0;
    v->cur++;
    if (sm_next(v)) {
        u32 l = v->j[v->cur].lba, d = l - v->lba;
        v->lba = l;
        if (d > SMGAP) v->st = SM_JUMP;                         /* no pause first: sm_pump sends the drive there */
        return;
    }
    v->st = SM_SEEK;
    CDCONTROLF(9, 0, 0);
    CDREADYCB(v->cb);
}

static void sm_halt(struct strm *v)                             /* the read stops; sm_pump goes on from the next sector */
{
    if (v->st != SM_READ && v->st != SM_JUMP) return;
    v->st = SM_SEEK;
    CDREADYCB(v->cb);
    if (VSYNC(-1) - (int)v->t0 > 2) CDSTAT = 2;                 /* (or a lost answer to the read would hold the picture here) */
    CDCONTROLF(9, 0, 0);
}

static void sm_plan(struct state *st);
static void sm_pump(void)
{
    struct strm *v = SM;
    u8 res[8], loc[4];
    if (v->magic != VS_MAGIC || v->st == SM_OFF) return;
    if (v->plan && v->cur > 1) sm_plan(STATE);                  /* (the directory is job 1) */
    if (v->st == SM_READ) {
        if (!v->bad && VSYNC(-1) - (int)v->t0 < 90) return;
        sm_halt(v);
        v->st = SM_ARMED;                                       /* with the drive's mode: its answer may be what was lost */
        if (++v->tries > 6) {
#ifdef LATE8
            u32 k;                                              /* a tail somebody counts on is read whatever happens */
            for (k = v->cur; k < v->nj; k++)
                if (v->j[k].key - SK_TAIL < 19u && v->j[k].size && v->j[k].addr) {
                    if (k != v->cur) { v->cur = k; v->words = 0; }
                    v->tries = 0;
                    return;
                }
#endif
            v->st = SM_OFF;                                     /* the loader reads the files itself */
        }
        return;
    }
    if (!CDSYNC(1, res)) {                                      /* an answer that never comes must not hold the game */
        if (!v->lost) v->lost = VSYNC(-1);
        else if (VSYNC(-1) - (int)v->lost >= SMLOST) CDFLUSH();
        return;
    }
    v->lost = 0;
    if (v->st == SM_ARMED) {
        v->st = SM_SEEK;
        loc[0] = 0xa0;
        CDCONTROLF(0x0e, loc, 0);
        return;
    }
    if (v->hold) return;
    if (!v->words) {
        if (!sm_next(v)) return;
        v->lba = v->j[v->cur].lba;
    }
    INTTOPOS(v->lba, loc);
    v->bad = 0;
    v->seek = 1;
    v->t0 = VSYNC(-1);
    if (v->st != SM_JUMP) v->cb = CDREADYCB(sm_cb);
    v->st = SM_READ;
    CDCONTROLF(6, loc, 0);
}

/* the drive is needed for something else: the list waits (until the next sm_pump) */
static void sm_hold(void)
{
    struct strm *v = SM;
    u8 res[8];
    if (v->magic != VS_MAGIC || v->st == SM_OFF) return;
    sm_halt(v);
    CDSYNC(0, res);
    v->st = SM_ARMED;                                           /* (the other read changes the drive's mode) */
}

#ifdef LATE8
static void late_hooks(int on)
{
    struct dhook *k;
    SM->late = on;
    for (k = late_hook; k < late_hook + 3; k++) {
        k->site[0] = on ? k->stub : k->w[0];
        k->site[1] = on ? 0 : k->w[1];
    }
    flushcache();
}

int late_step(void)                                             /* the driver's tick -> 1: nothing left */
{
    struct strm *v = SM;
    u8 res[8];
    sm_pump();
    if (v->st != SM_OFF && (v->cur < v->nj || !CDSYNC(1, res))) return 0;   /* (sm_pump has the time limit; OFF: it gave up) */
    v->st = SM_OFF; v->nj = 0;
    late_hooks(0);
    return 1;
}

/* cmd: the driver's command (2, the seek to the music, is only noted: its tick sends it), -1 = its stop */
void late_gate(int cmd)
{
    if (cmd == 2 || (cmd < 0 && SM->st == SM_ARMED)) return;
    while (!late_step()) ;
    if (cmd == 5) {                                             /* plays from where the drive stands: the seek comes first */
        int t = VSYNC(-1);
        while (XAPEND && VSYNC(-1) - t < 120) XATICK();
        CDSYNC(0, 0);
    }
}

/* the end of the battle load: tails still to come */
static int sm_finish(void)
{
    struct strm *v = SM;
    if (v->magic != VS_MAGIC || v->st == SM_OFF) return 0;
    while (v->cur < v->nj && !v->words && !v->j[v->cur].size) v->cur++;
    if (v->cur >= v->nj) return 0;
    v->hold = 0;
    late_hooks(1);
    return 1;
}
#endif

static void sm_end(struct state *st)                            /* the list is over; reserved cache records nobody filled go */
{
    struct strm *v = SM;
    u32 k;
    if (v->magic != VS_MAGIC) { v->magic = VS_MAGIC; v->st = SM_OFF; v->nj = 0; }
    if (v->st != SM_OFF) { sm_hold(); v->st = SM_OFF; }
#ifdef LATE8
    if (v->late == 1) late_hooks(0);
    for (k = v->cur; k < v->nj; k++)                            /* (never seen: a tail not read, its block is not whole) */
        if (v->j[k].key - SK_TAIL < 19u && v->j[k].addr) {
            int i;
            for (i = 0; i < NBLK; i++) if (st->b[i].c == (int)(v->j[k].key - SK_TAIL)) st->b[i].c = -1;
        }
    v->late = 0;
#endif
    for (k = 0; k < v->nj; k++)
        if (v->j[k].mc >= 0 && st->m[v->j[k].mc].msf == ~0u) st->m[v->j[k].mc].size = 0;
    v->nj = 0;
}

/* wait for job k -> its address, 0: not read (the list was given up) */
static u32 sm_wait(int k)
{
    struct strm *v = SM;
    while (v->st != SM_OFF && v->cur <= (u32)k) sm_pump();
    if (v->plan && v->cur > 1) sm_plan(STATE);                  /* (while the directory is still in the list) */
    return v->cur > (u32)k ? v->j[k].addr : 0;
}

static int sm_packs(void)                                       /* packed blocks of the list still to be decoded */
{
    struct strm *v = SM;
    u32 k, n = 0;
    if (v->magic == VS_MAGIC)
        for (k = 0; k < v->nj; k++) n += v->j[k].key - SK_PACK < 19u && v->j[k].size;
    return n;
}

static int sm_find(u32 key)
{
    struct strm *v = SM;
    u32 k;
    if (v->magic == VS_MAGIC)
        for (k = 0; k < v->nj; k++) if (v->j[k].key == key) return k;
    return -1;
}

#define SDIR ((u32)SNDDIRBUF + 0x54)                            /* the sound directory's entries e[6][19][VH, VB] */
static u32 sm_key(int idx)
{
    u32 a = FTABLE + 8 * idx;
    if (a - SDIR < 6 * 19 * 16) return SK_SND + ((a - SDIR) >> 3);
    if (a == SNDENT) return SK_DIR;
    if (idx == FAKE(&T.effr)) return SK_EFFR;
    if (idx == FAKE(&T.effae)) return SK_EFFAE;
    return (u32)idx < SK_SND ? (u32)idx : ~0u;
}

/* a cache record's msf word: byte 3 = its sound file's key + 1 (the plan does not know the directory's positions) */
static u32 sm_tag(u32 key) { return key - SK_SND < 0x101 ? (key == SK_DIR ? 0xffu : key - SK_SND + 1) << 24 : 0; }

static int sm_cached(struct state *st, u32 key, u32 size)
{
    u32 t = sm_tag(key), m = key < SK_SND ? *(const u32 *)(FTABLE + 8 * key) & 0xffffff : 0;
    int k;
    for (k = 0; k < NM; k++)
        if (st->m[k].size == size && st->m[k].msf != ~0u && (t ? (st->m[k].msf & 0xff000000u) == t : st->m[k].msf == m)) return 1;
    return 0;
}

/* a place in the file cache: free arena, else over blocks kept from earlier battles that this team does not use */
static u32 sm_place(struct state *st, u32 n, u32 team)
{
    u32 a;
    int i, v;
    while (!(a = findtop(st, n))) {
        for (i = 0, v = -1; i < NBLK; i++)
            if (st->b[i].c >= 0 && !(team >> st->b[i].c & 1) && (v < 0 || st->b[i].used < st->b[v].used)) v = i;
        if (v >= 0) st->b[v].c = -1;
        else if (!mdrop(st)) return 0;
    }
    return a;
}

/* A file the cache has no room for (the four blocks of this team are resident) gets a place for this load only:
 *   low .. lowhi    SP_SEL2's place below 2 MB (the second sprite set of the select, not drawn by the VS screen; aux[6]
 *                   puts it back).  sm_scene moves these files to SCRATCH + the same offset
 *   top .. jingle   above the select sprites
 *   behind the low files' new place .. top: only once the select screen is over (sm_ready) */
static u32 sm_zone(struct strm *v, u32 *z, u32 n)
{
    u32 a;
    int i;
    for (i = 0; i < 3; i++)
        if ((a = z[2 * i]) + n <= z[2 * i + 1]) { z[2 * i] += n; return a; }
    return 0;
}

/* the first file request of the battle load: the select screen is over */
static void sm_scene(struct state *st)
{
    struct strm *v = SM;
    struct aux *x = &st->aux[6];
    u32 k, d = SCRATCH - v->low, ok = 0, seen = 0;
    v->battle = 1;
    v->z[0] = v->z[1];                                          /* (no more files there) */
    if ((k = sm_find(SK_JG)) != ~0u) v->j[k].key = SK_USED;     /* (in sound RAM) */
    if (v->magic != VS_MAGIC || v->st == SM_OFF || !v->low) return;
    for (k = 0; k < v->nj; k++) {
        struct sjob *q = &v->j[k];
        if (!q->size || q->addr < v->low || q->addr >= v->lowhi) continue;
        if (!seen++) {
            if (v->cur < v->nj) sm_halt(v);
            ok = x->size == T.sel2.size && sum(x->addr, R(x->size)) == x->sum;
        }
        if (k <= v->cur) {                                      /* (the one being read: what is in of it) */
            u32 n = k < v->cur ? R(q->size) : v->words ? v->dst - q->addr : 0;
            wcopy((u32 *)(q->addr + d), (const u32 *)q->addr, n);
            if (ok) wcopy((u32 *)q->addr, (const u32 *)(x->addr + (q->addr - st->sellow)), n);
            if (k == v->cur && v->words) v->dst += d;
        }
        q->addr += d;
    }
}

/* add a file; lba = its sector on the disc copy, addr = 0: to the file cache; pk: bytes of its LZ4 copy, 0 = raw */
static void sm_add(struct state *st, u32 *z, u32 key, u32 lba, u32 size, u32 addr, u32 team, u32 pk)
{
    struct strm *v = SM;
    struct sjob *q = &v->j[v->nj];
    int k = -1;
    if (!size || v->nj >= NJ) return;
    if (!addr) {
        if (sm_cached(st, key, size)) return;
        for (k = 0; k < NM && st->m[k].size; k++) ;
        if (k == NM && mdrop(st)) for (k = 0; st->m[k].size; k++) ;
        if (k < NM && (addr = sm_place(st, R(size), team))) {
            st->m[k].msf = ~0u; st->m[k].addr = addr; st->m[k].size = size; st->m[k].used = st->battles << 16 | 0xffff;
        } else {
            k = -1;
            if (!(addr = sm_zone(v, z, R(size)))) return;
        }
    }
    if (pk) { addr += R(size) - pk; size = pk; }
    q->key = key; q->lba = lba; q->size = size; q->addr = addr; q->mc = k;
    v->nj++;
}

/* the characters of this battle (bits), 0: the boss is in it, his team loads as before */
static u32 sm_team(void)
{
    u32 t = 0, i;
    for (i = 0; i < 4; i++) {
        if (IDS[i] == 0x10) return 0;
        t |= 1u << (IDS[i] >> 1 & 31);
    }
    return t >> 19 ? 0 : t;
}

/* jobs from `from` on: the files that have to wait for the scene go last -> the first of these */
static u32 sm_sort(struct strm *v, u32 from)
{
#define LATE(q) ((q)->addr >= SCRATCH && (q)->addr < v->top)
    u32 i, c, p;
    for (i = v->nj; i > from; i--)
        for (c = from; c + 1 < i; c++)
            if (LATE(&v->j[c]) && !LATE(&v->j[c + 1])) {
                volatile u32 *w = (volatile u32 *)&v->j[c];
                for (p = 0; p < 4; p++) { u32 x = w[p]; w[p] = w[p + 4]; w[p + 4] = x; }
            }
    for (i = from; i < v->nj && !LATE(&v->j[i]); i++) ;
    return i;
}

/* the jingle call (tools/jingle/xvjg.c): -> where its SPU copy goes, 0 = the stock XA jingle plays */
u32 vs_start(u32 jlba, u32 jn, u32 t0)
{
    struct state *st = state();
    struct strm *v = SM;
    u32 top, *z = v->z, sg = SEL_STAGE, l, team = sm_team(), i;
    sm_end(st);
    v->cur = v->words = v->bad = v->tries = v->lost = v->hold = v->battle = v->plan = 0;
    top = R(T.sel0.size) > R(FT_SIZE(129)) ? R(T.sel0.size) : R(FT_SIZE(129));
    top = SELAREA + top + R(T.selap.size);
    if (top + jn * 2048 > TOPRAM || PHASE == 8 || sg > 10) return 0;
    v->low = v->lowhi = 0;
    if (st->selhow == 4 && st->sellow && st->aux[6].size == T.sel2.size) {
        v->low = R(st->sellow + 0x4000); v->lowhi = (st->sellow + T.sel2.size) & ~2047u;
    }
    v->top = z[2] = top; z[3] = TOPRAM - jn * 2048;
    z[0] = v->low; z[1] = v->lowhi;
    z[4] = SCRATCH + (v->lowhi - v->low); z[5] = top;
    (void)jlba;
    l = smt.strip[sg];
    sm_add(st, z, SK_JG, l, jn * 2048, TOPRAM - jn * 2048, 0, 0); l += jn;
    i = ((struct xent *)SNDENT)->size;
    sm_add(st, z, SK_DIR, l, i, 0, team, 0); l += R(i) >> 11;
    for (i = 0; i < 8; i++) {
        static const u8 file[6] = { 0x93, 0x4f, 0x86, 0xb8, 0x91, 0x85 };      /* VSn.SCR, STAGEn.BIN, SP_SOn, AKE.PAC, SP_EFF2, SP_EFF0 */
        u32 pk = i < 3 ? smt.var[sg][i] : smt.fix[i - 3], key = i < 6 ? file[i] + (i < 3 ? sg : 0) : SK_EFFR + i - 6;
        if (key == 0x93) key = 0xb6;                            /* (stage 0: VS0L.SCR; VS0.SCR is never read) */
        if (i < 6) sm_add(st, z, key, l, FT_SIZE(key), 0, team, pk << 11);
        else if (!FRAMES_OFF && !st->effid)                     /* (else resident from an earlier battle) */
            sm_add(st, z, key, l, (&T.effr)[i - 6].size, EFFAREA + (i - 6) * R(T.effr.size), team, pk << 11);
        l += pk;
    }
    v->xs = l;
    v->gate = sm_sort(v, 0);
    v->plan = 1;
    if ((u32)sm_find(SK_DIR) >= v->gate) sm_plan(st);           /* cached (or, never seen, its place is not free yet) */
    {                                   /* the XA jingle stops: XASTOP 0x8004f1c8 without its waits (CD mix off, pause, idle) */
        volatile u8 *a = (volatile u8 *)0x80050868u;
        a[0] = a[1] = a[2] = a[3] = 0;
        ((int (*)(volatile u8 *))0x80012c98)(a);
        CDCONTROLF(9, 0, 0);
        *(volatile s16 *)0x80053dc2u = 0; *(volatile u32 *)0x80053ee0u = 0; *(volatile u32 *)0x80053edcu = 0;
    }
    (void)t0;
    v->st = SM_ARMED;
    return TOPRAM - jn * 2048;
}

/* the second half of the list, behind v->gate: the callback does not go there yet */
static void sm_plan(struct state *st)
{
    struct strm *v = SM;
    s16 *ids = IDS;
    const u32 (*e)[19][2][2];                                   /* level, bank (18: XS_MAIN), VH / VB: file entry */
    const u16 *h;
    static const u8 ord[4] = { 0, 2, 1, 3 };                    /* (mod_hook's order) */
    u32 d = 0, team = sm_team(), late = 0, best = ~0u, pick = 0, i, k, c, p;
    v->plan = 0;
    if ((k = sm_find(SK_DIR)) != ~0u) d = v->cur > k ? v->j[k].addr : 0;
    else for (k = 0; k < NM; k++)
        if (st->m[k].size && st->m[k].msf >> 24 == 0xff && sum(st->m[k].addr, R(st->m[k].size)) == st->m[k].sum) d = st->m[k].addr;
    if (d && *(u32 *)d != 0x31535658u) d = 0;                   /* "XVS1" */
    c = team | (team >> 18 & 1) << 11;                          /* (18 has 11's bank) */
    e = (const u32 (*)[19][2][2])(d + 0x54);
    h = (const u16 *)(d + 0x2c);                                /* snddir.c snd_policy, 8 MB */
    for (i = 0; d && team && i < 16 && h[i] != 0xffff; i++) {
        u32 xl = h[i] >> 4 & 15, cl = h[i] & 15, z, t = z = e[xl][18][1][1];
        for (k = 0; k < 18; k++) if (c >> k & 1) { u32 n = e[cl][k][1][1]; t += n; if (!n) z = 0; }
        if (!z || t > 0x7ea80u - 0x1010u) continue;
        t = (u32)(h[i] >> 8) << 20 | (0xfffffu - t);
        if (t < best) { best = t; pick = h[i]; }
    }
    if (best != ~0u)                                            /* XS_MAIN, then the characters', last the one in front of
                                                                   the first block */
        for (k = 5; k--; ) {
            u32 l, key, n, vh, vb;
            i = k == 4 ? 18 : ids[ord[k]] >> 1;
            if (k < 4) { if (i == 18) i = 11; if (!(c >> i & 1)) continue; c &= ~(1u << i); }
            l = k == 4 ? pick >> 4 & 15 : pick & 15; key = SK_SND + 2 * (19 * l + i); n = e[l][i][0][1];
            vh = POSTOINT((u8 *)e[l][i][0]); vb = POSTOINT((u8 *)e[l][i][1]);
            if (k == 4 && l == SNDL8) vb = (vh = v->xs) + (R(n) >> 11);
            if (vb > vh) sm_add(st, v->z, key, vh, n, 0, team, 0);
            sm_add(st, v->z, key + 1, vb, e[l][i][1][1], 0, team, 0);
            if (vb < vh) sm_add(st, v->z, key, vh, n, 0, team, 0);
        }
    sm_sort(v, v->gate);
#ifdef LATE8
    if (!VSMODE)
        for (i = 1; i < 4; i += 2)                              /* partners who are not on point too */
            if (ids[i] >> 1 != ids[0] >> 1 && ids[i] >> 1 != ids[2] >> 1) late |= 1u << (ids[i] >> 1 & 31);
#else
    (void)late;
#endif
    for (p = SCRATCH, k = 0; k < 4; k++) {                      /* packed blocks, in the loader's order */
        u32 lba, size, n;
        c = ids[ord[k]] >> 1;
        if (c > 18 || !(team >> c & 1)) continue;
        team &= ~(1u << c);
        lba = POSTOINT((u8 *)&T.pack[c]); size = T.pack[c].size;
        for (i = 0; i < NBLK; i++) if (st->b[i].c == (int)c && st->b[i].id == ident(c)) break;
        if (i < NBLK) continue;
#ifdef LATE8
        if (!lat[c].tsize) late &= ~(1u << c);
        if (late >> c & 1) { lba = lat[c].lba; size = lat[c].size; late |= 0x80000000u; }
        else late &= ~(1u << c);
#endif
        n = R(size);
        if (p + n > LT_ADDR) p = SCRATCH;
        sm_add(st, v->z, SK_PACK + c, lba, size, p, 0, 0);
        p += n;
    }
#ifdef LATE8
    if (late >> 31)
        for (c = 0; c < 19; c++)
            if (late >> c & 1 && sm_find(SK_PACK + c) >= 0) {
                struct sjob *q = &v->j[v->nj++];                /* (NJ: 24 jobs at most before these) */
                q->key = SK_TAIL + c; q->lba = lat[c].tlba; q->size = lat[c].tsize; q->addr = 0; q->mc = -1;
            }
#endif
    v->gate = ~0u;
}

/* once a frame from the VS timers (vsbg.h vs_jtick): q = a frame to keep free of work -> the jingle's sectors read */
u32 sm_tick(u32 jup, int left, int q, int ina)
{
    struct strm *v = SM;
    (void)jup; (void)left; (void)ina;
    v->hold = q;
    if (q) sm_halt(v); else sm_pump();
    return v->cur ? v->j[0].size >> 11 : v->words ? (v->j[0].size >> 11) - (v->words >> 9) : 0;
}

/* a file request: -> size when it comes from the list */
static u32 sm_file(struct state *st, int idx, u32 msf, u32 size, u8 *dst)
{
    struct strm *v = SM;
    int k = sm_find(sm_key(idx));
    struct sjob *q;
    u32 a;
    if (k < 0 || (!ISCOPY((q = &v->j[k])->key) && q->size != size) || !(a = sm_wait(k))) return 0;
    if (ISCOPY(q->key) && q->size != R(size)) {
        const u32 *s = (const u32 *)a;
        const u8 *ip = (const u8 *)a + s[0];
        u8 *op = (u8 *)(a += q->size - R(size));
        rz_decode(&ip, &op, (const u8 *)~0u, op + s[1]);
    }
    if (q->mc >= 0) {
        struct mc *x = &st->m[q->mc];
        st->mtick = (st->battles << 16) | ((st->mtick + 1) & 0xffff);
        x->msf = msf | sm_tag(q->key); x->sum = sum(a, R(size)); x->used = st->mtick;
        q->mc = -1;
        st->mstored++;
    }
    q->key = SK_USED;                   /* (once: a second request of the load takes the cache's copy) */
    AUDSTOP(0);
    if (a != (u32)dst) wcopy((u32 *)dst, (const u32 *)a, R(size));
    return size;
}

/* mod_hook, before it places the characters' blocks: the files are in (they come before the packed blocks), records of
 * files this load did not ask for go, and so do packed blocks it does not want */
static void sm_battle(struct state *st, s16 *list)
{
    struct strm *v = SM;
    u32 k;
    if (v->magic != VS_MAGIC || !v->nj) return;
    if (v->plan) sm_plan(st);                                   /* (never seen: nobody waited for the directory) */
    for (k = 0; k < v->nj; k++) {
        struct sjob *q = &v->j[k];
        if (q->key >= SK_PACK && q->key != SK_USED) {           /* (a tail: SK_PACK + 0x100 + character) */
            if (listed(list, q->key & 0xff)) continue;
            sm_halt(v);
            if (v->cur == k) v->words = 0;
            q->size = 0;
        } else {
            sm_wait(k);
            if (q->mc >= 0) { st->m[q->mc].size = 0; q->mc = -1; }
            q->key = SK_USED;
        }
    }
}
#endif
