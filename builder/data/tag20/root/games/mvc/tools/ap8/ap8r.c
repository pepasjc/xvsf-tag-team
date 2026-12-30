/* 8 MB "arcade frames" (mkap8.py --frames8; included by ap8m.c with -DAP8FR, never in a 2 MB path).
 *
 * Per character one disc file PLxx.R8 (tools/ap/build8.py, built from the user's arcade ROM at disc build time):
 * [header][record patches][frame-id table: stock + new ids][sprite file: the stock DSP + appended tiles / frames].
 * It replaces the stock PLxx_10.A0 cache of the 1.0 module: one arena of variable-size records in the upper RAM the
 * voice stores leave free ([0x80220000, 0x80600000) and [0x80740000, 0x807d0000)), each record exactly its file
 * (2 KB steps), LRU over the records the current battle does not use; the same character twice (mirror) shares one
 * record (the game only reads the sprite file and the table).
 *
 *   ap8_modmain -> r8_prefetch(list): every character of the battle resident before anything is placed (a full arena
 *                  is emptied and refilled in slot order: the four largest records fit together, mkap8.py checks it)
 *   ap8_uncut(c, F) -> r8_patch: the code item's animation blob (F + word 7) gets the record's table (blob + 8 = table
 *                  - blob, read by the game at run time) and the patched records their new frame index (byte 0 + bits
 *                  12-14 of the second half-word).  Every patched record and the stock table are checked first: any
 *                  difference -> nothing patched (stock frames; the restored sprite file starts with the stock one)
 *   ap8_a0(idx) -> the record: word 3 = the sprite file's offset, as the A0 header word the loader reads (D = A + ah[3])
 */
#define R8H      0x807df000u                     /* arena header (the 1.0 A0 cache header page; unused with --frames8) */
#define R8HMAGIC 0x48523852u                     /* 'R8RH' */
#define R8FMAGIC 0x31463852u                     /* 'R8F1' */
#define NR8      12
#define R8AS     0x20                            /* record key: character c (01-16) or R8AS + assist id (DAxx.R8) */
#define AS_BITS  (*(volatile u8 *)0x8007b744u)    /* assists chosen (bit per side), ids * 4 at 0x8007b8d8 (tagload.c) */
#define AS_ID(q) (((volatile short *)0x8007b8d8u)[q] >> 2)
#ifdef RAM8OPT
#define R8OFFBIT & 1
#else
#define R8OFFBIT
#endif
#define R8OFF    0x807dff40u                     /* card byte (mkap8 R8BYTE): bit 0 ARCADE FRAMES OFF, bit 1 8MB MODE OFF (sel8.c) */
#define SPARE8   0x1ab                           /* file table entry used for reads (entry8.S uses it the same way) */

struct r8f { u32 msf, size; };
struct r8dir { u32 magic, on; struct r8f f[0x17]; struct r8f a[0x16]; };   /* f: characters 01-16, a: assists 00-15 */
struct r8dir r8d __attribute__((section(".dir8m"))) = { 0x52443852u };        /* 'R8DR', filled by mkap8.py */

/* TAG OFF: two fighters leave room for every arcade frame (tools/ap/full8.py), all tiles as fast records (common/dsp/fxrec.py),
 * which go through the RAM decoder and so through its cache.  Only the deflated files are on the disc (rc.c c8o); msf = theirs */
struct r8odir { u32 magic, on; struct r8f f[0x17]; };
struct r8odir r8o __attribute__((section(".dir8m"))) = { 0x4f523852u };       /* 'R8RO', filled by mkap8.py */
#define R8SOLO(c) ((c) >= 1 && (c) <= 0x16 && r8o.on && *(volatile u8 *)0x80011768u)

struct r8e { u32 c, msf, size, base, sum, used; };
struct r8h { u32 magic, tick, hits, reads, fails, patched, nrec; struct r8e e[NR8]; };

#ifdef AP8RC                                     /* --rcache: range 1 is the file cache's (rc.c); range 0 holds a battle */
#ifdef AP8RC
extern void rc_evict(u32 lo, u32 hi);
extern int rc_stock(void);
extern u32 rc_resv(int c, u32 sz);
extern int rc_fetch(int c, u8 *a);
extern void rc_touch(const int *list, int n);
extern int rc_hot(u32 a, u32 n);
extern u32 rc_end(int k);
#endif
static const u32 r8lo[2] = { 0x80220000u, 0x80220000u }, r8hi[2] = { 0x80600000u, 0x80600000u };
#ifdef AP8DEFER
extern int dj_over(u32 a, u32 n);
extern const u32 *rc_head(int c, u32 *pn);
#endif
#else
static const u32 r8lo[2] = { 0x80220000u, 0x80740000u }, r8hi[2] = { 0x80600000u, 0x807d0000u };
#endif
static u32 r8busy, r8chk;                        /* records of this battle / sum-checked (module .bss: fresh every battle) */
#ifdef AP8DEFER
/* --defer8 (docs/LOADTIME.md 15): a partner's record whose rest sel8 reads in the fight intro.  sel8.h struct sel8dj at
 * 0x807f8400 (words: magic 0, n 1, state 2; j[2] from word 27, 16 words each: c, k, a, rs, zlba, zn, zsize, raw, sent,
 * rsum, st, got, t_q, ...).  The module queues; sel8 reads, decodes, sets the arena entry's sum; its gate completes
 * whatever is left before the fight phase, the battle music, any RD, or leaving the battle. */
#define DJW      ((volatile u32 *)0x807f8400u)
#define DJMAGIC  0x4a443853u
#define DJ(i)    (DJW + 27 + 16 * (i))
struct c8e { u32 msf, nsect, zmsf, zsize, raw, resv, sent, rsum; };   /* rc.c c8d */
struct c8dir { u32 magic, on; struct c8e c[0x17]; };
struct l4e { u32 lba, n, size, resv, sent; };    /* rc.c l4d: the LZ4 copy of each R8 */
struct l4dir { u32 magic, on; struct l4e c[0x16]; };
extern struct c8dir c8d;
extern struct l4dir l4d;
static int r8defc;                               /* the partner deferred this battle (0: none) */
static const struct l4e *r8l4(int c)             /* c's LZ4 stream, 0: none */
{
    return c >= 1 && c <= 0x16 && l4d.on && l4d.c[c - 1].n && c8d.on && c8d.c[c].msf ? &l4d.c[c - 1] : 0;
}
static int r8partner(int c) { return c && c == r8defc; }
#endif

static const struct r8f *r8f_of(int c)            /* directory entry of record key c, 0: none */
{
    const struct r8f *f = c >= R8AS && c < R8AS + 0x16 ? &r8d.a[c - R8AS] : R8SOLO(c) ? &r8o.f[c] : c >= 1 && c <= 0x16 ? &r8d.f[c] : 0;
    return f && r8d.on && f->size ? f : 0;
}

static u32 r8sum(const u32 *p, u32 n) { u32 s = 0x5a17u; n >>= 2; while (n--) s += *p++; return s; }
static u32 r8r2k(u32 x) { return (x + 2047) & ~2047u; }

static void r8read(u32 msf, u32 size, void *P)
{
    u32 a = FTAB[SPARE8 * 2], b = FTAB[SPARE8 * 2 + 1];
    FTAB[SPARE8 * 2] = msf; FTAB[SPARE8 * 2 + 1] = size;
    RD(SPARE8, P);
    FTAB[SPARE8 * 2] = a; FTAB[SPARE8 * 2 + 1] = b;
}

static struct r8h *r8hdr(void)
{
    struct r8h *H = (struct r8h *)R8H;
    if (H->magic != R8HMAGIC) {
        u32 *w = (u32 *)H; int k;
        for (k = 0; k < (int)(sizeof *H / 4); k++) w[k] = 0;
        H->magic = R8HMAGIC;
    }
    return H;
}

static int r8fits(struct r8h *H, u32 a, u32 size, int self)
{
    int j, ok = 0;
    for (j = 0; j < 2; j++) if (a >= r8lo[j] && a + size <= r8hi[j]) ok = 1;
    if (!ok) return 0;
    for (j = 0; j < NR8; j++) {
        const struct r8e *o = &H->e[j];
        if (j != self && o->c && a < o->base + r8r2k(o->size) && a + size > o->base) return 0;
    }
#ifdef AP8DEFER
    if (dj_over(a, size)) return 0;
#endif
    return 1;
}

/* end of record j's space: its file, or with r8rsv (--defer8) the whole reserve of a queued partner record.  The reserve
 * is larger than the file, and dj_over rejects anything inside it, so the file's end is never a place while the job is
 * queued; without the reserve's end as a candidate, the last record of a full battle found no place (VERSUS hang on the
 * VS screen, 2026-12-07: tests/test_scenario_mvc8_selhang.py).  r8fill tries the reserve's ends only where it would
 * otherwise fail, so every place found before stays the same (and with it the file cache's layout and load times) */
static int r8rsv;
static u32 r8end(struct r8h *H, int j)
{
    u32 e = H->e[j].base + r8r2k(H->e[j].size);
#ifdef AP8DEFER
    int q;
    if (r8rsv && DJW[0] == DJMAGIC)
        for (q = 0; q < (int)DJW[1] && q < 2; q++)
            if (DJ(q)[10] >= 1 && DJ(q)[10] <= 3 && DJ(q)[1] == (u32)j && DJ(q)[2] == H->e[j].base &&
                DJ(q)[2] + DJ(q)[3] > e)
                e = DJ(q)[2] + DJ(q)[3];
#endif
    return e;
}

static u32 r8gap(struct r8h *H, u32 size, int self)
{
    int j, r;
#ifdef AP8RC
    {                                            /* first: a place clear of the file cache's entries of this load */
        u32 a;
        if (r8fits(H, r8lo[0], size, self) && !rc_hot(r8lo[0], size)) return r8lo[0];
        for (j = 0; j < NR8; j++) {
            const struct r8e *o = &H->e[j];
            a = r8end(H, j);
            if (j != self && o->c && r8fits(H, a, size, self) && !rc_hot(a, size)) return a;
        }
        for (j = 0; (a = rc_end(j)) != 1; j++)
            if (a && r8fits(H, a, size, self) && !rc_hot(a, size)) return a;
    }
#endif
    for (r = 0; r < 2; r++) if (r8fits(H, r8lo[r], size, self)) return r8lo[r];
    for (j = 0; j < NR8; j++) {
        const struct r8e *o = &H->e[j];
        if (j != self && o->c && r8fits(H, r8end(H, j), size, self)) return r8end(H, j);
    }
    return 0;
}

/* record of character c resident (read when missing / changed); -1: no room without evicting this battle's records */
static int r8fill(struct r8h *H, int c)
{
    const struct r8f *f;
    struct r8e *e;
    int k, best = -1;
    u32 a, sz, rs;
#ifdef AP8DEFER
    const u32 *hd;
    u32 hn;
#endif
    if (!(f = r8f_of(c))) return -1;
    sz = r8r2k(f->size);
#ifdef AP8RC
    rs = rc_resv(c, sz);                         /* the in-place decode needs more room while it runs (rc.c) */
#ifdef AP8DEFER
    hd = 0; hn = 0;
    if (r8partner(c) && DJW[0] == DJMAGIC && DJW[1] < 2) {
        rs = r8l4(c)->resv > sz ? r8l4(c)->resv : sz;
        hd = rc_head(c, &hn);                    /* the head (its block read if needed) before the record's place is
                                                    taken: the place may then cover the block (moved below) */
    }
#endif
#else
    rs = sz;
#endif
    for (k = 0; k < NR8; k++) {
        e = &H->e[k];
        if (e->c == (u32)c + 1 && e->msf == f->msf && e->size == f->size) {
            if (r8chk >> k & 1) ;                    /* checked this battle (mirror) */
            else if (r8sum((u32 *)e->base, e->size) != e->sum) {     /* changed (game used the RAM?): read again */
#ifdef AP8RC
                if (R8SOLO(c)) { e->c = 0; continue; }
#endif
                r8read(f->msf, f->size, (void *)e->base); H->reads++;
                e->sum = r8sum((u32 *)e->base, e->size);
            } else H->hits++;
            r8chk |= 1u << k;
            e->used = H->tick; r8busy |= 1u << k;
            return k;
        }
    }
    for (k = 0; k < NR8; k++) {
        if (r8busy >> k & 1) continue;
        if (!H->e[k].c) { best = k; break; }
        if (best < 0 || H->e[k].used < H->e[best].used) best = k;
    }
    if (best < 0) return -1;
    e = &H->e[best];
    e->c = 0;
    while (!(a = r8gap(H, rs, best))) {          /* evict the least recently used record not in this battle */
        int j, v = -1;
        for (j = 0; j < NR8; j++)
            if (j != best && H->e[j].c && !(r8busy >> j & 1) && (v < 0 || H->e[j].used < H->e[v].used)) v = j;
        if (v < 0) {                             /* nothing left to evict: the end of a queued reserve (r8end) */
            r8rsv = 1; a = r8gap(H, rs, best); r8rsv = 0;
            if (a) break;
            return -1;
        }
        H->e[v].c = 0;
    }
    e->base = a; e->msf = f->msf; e->size = f->size;
#ifdef AP8DEFER
    {                                            /* a partner: its head now, the rest in the fight intro (sel8) */
        const struct c8e *b = &c8d.c[c];
        const struct l4e *l = r8l4(c);
        u32 i;
        int q;
        if (r8partner(c)) DJW[20] = (DJW[20] << 4) | (!l ? 1 : DJW[1] >= 2 ? 2 : rs < l->resv ? 3 : 4);   /* (dbg[1]) */
        if (r8partner(c) && l && DJW[0] == DJMAGIC && DJW[1] < 2 && rs >= l->resv) {
            q = (int)DJW[1];
            DJ(q)[0] = c; DJ(q)[1] = best; DJ(q)[2] = a; DJ(q)[3] = rs;
            DJ(q)[10] = 1;                           /* (taken: a block read below stays out of the reserve) */
            rc_evict(a, a + rs);                     /* (the head's bytes stay where they are until the copy below) */
            if (!hd || hn > sz) { DJ(q)[10] = 0; DJW[20] = DJW[20] << 4 | 5; }
            else {
                u32 *d = (u32 *)a;
                if ((u32)d <= (u32)hd) for (i = 0; i < hn / 4; i++) d[i] = hd[i];   /* (in place: forward / backward) */
                else for (i = hn / 4; i-- > 0; ) d[i] = hd[i];
                DJ(q)[4] = l->lba; DJ(q)[5] = l->n; DJ(q)[6] = l->size; DJ(q)[7] = b->raw; DJ(q)[8] = l->sent;
                DJ(q)[9] = b->rsum;
                DJ(q)[11] = 0; DJ(q)[12] = *(volatile u32 *)0x8001e214u;
                DJW[1] = q + 1;
                e->sum = 0;                          /* (set by sel8 when the record is complete) */
                e->c = c + 1; e->used = H->tick;
                r8busy |= 1u << best; r8chk |= 1u << best;
                return best;
            }
        }
    }
#endif
#ifdef AP8RC
    rc_evict(a, a + rs);                         /* file-cache entries in the record's space (rc.c) */
    if (R8SOLO(c)) while (!rc_fetch(c, (u8 *)a)) ;       /* (as the game's loader: until the file is in) */
    else if (!rc_fetch(c, (u8 *)a))              /* the character's block + its deflated R8 (rc.c), else the file */
#endif
    r8read(f->msf, f->size, (void *)a);
    H->reads++;
    e->sum = r8sum((u32 *)a, f->size);
    e->c = c + 1; e->used = H->tick;
    r8busy |= 1u << best; r8chk |= 1u << best;
    return best;
}

#ifdef AP8FR_LAZY
static signed char *r8list;                      /* (bisect) the battle's list: prefetch at the first record use (in tl_main) */
static void r8_prefetch(signed char *list0);
#endif
static int r8find(int c)
{
    struct r8h *H = r8hdr();
    int k;
#ifdef AP8FR_LAZY
    if (r8list) { signed char *l = r8list; r8list = 0; r8_prefetch(l); }
#endif
    for (k = 0; k < NR8; k++) if ((r8busy >> k & 1) && H->e[k].c == (u32)c + 1) return k;
    return r8fill(H, c);
}

#ifdef AP8RC
/* (docs/LOADTIME.md 14) no room for a record of this battle: its resident records are moved down to the bottom of range
 * 0 in address order (a word copy, each one lower than it was) and the others dropped, instead of re-reading them all */
static void r8compact(struct r8h *H)
{
    u32 dst = r8lo[0], done = 0, i, n;
    int k, b;
    for (;;) {
        for (b = -1, k = 0; k < NR8; k++)
            if ((r8busy >> k & 1) && H->e[k].c && !(done >> k & 1) && (b < 0 || H->e[k].base < H->e[b].base)) b = k;
        if (b < 0) break;
        done |= 1u << b;
        n = r8r2k(H->e[b].size);
#ifdef AP8DEFER
        {                                        /* a queued partner record: its whole reserve (only the head is in) */
            int q;
            for (q = 0; q < (int)DJW[1] && q < 2; q++)
                if (DJ(q)[10] == 1 && DJ(q)[1] == (u32)b) {
                    n = DJ(q)[3];
                    if (H->e[b].base != dst) DJ(q)[2] = dst;
                }
        }
#endif
        if (H->e[b].base != dst) {
            u32 *d = (u32 *)dst;
            const u32 *sp = (const u32 *)H->e[b].base;
            rc_evict(dst, dst + n);
            for (i = 0; i < n / 4; i++) d[i] = sp[i];
            H->e[b].base = dst;
        }
        dst += n;
    }
    for (k = 0; k < NR8; k++) if (H->e[k].c && !(r8busy >> k & 1)) H->e[k].c = 0;
    H->fails += 0x10000;                         /* (counted: compactions in the high half) */
}
#endif

/* every record of the list resident: list = P1, P2, P1 partner, P2 partner, P1 assist, P2 assist */
static void r8_fillall(struct r8h *H, const int *list)
{
    int s, k;
    for (s = 0; s < 6; s++) {                       /* pass 2: fill (resident: sum check / hit) */
        if (!r8f_of(list[s])) continue;
        if (r8fill(H, list[s]) < 0) {               /* no room: empty the arena, fill in slot order */
#ifdef AP8RC
            r8compact(H);                           /* (first: the resident ones packed at the bottom) */
            if (r8fill(H, list[s]) >= 0) continue;
#endif
            for (k = 0; k < NR8; k++) H->e[k].c = 0;
            r8busy = r8chk = 0;
#ifdef AP8DEFER
            if (DJW[0] == DJMAGIC) { DJW[1] = 0; DJ(0)[10] = DJ(1)[10] = 0; }
#endif
            for (s = 0; s < 6; s++) if (r8f_of(list[s])) r8fill(H, list[s]);
            break;
        }
    }
    for (k = 0, H->nrec = 0; k < NR8; k++) H->nrec += !!H->e[k].c;
}

static void r8_prefetch(signed char *list0)
{
    struct r8h *H;
    int s, k, list[6];
#ifdef AP8RC
    int stock = rc_stock();                      /* the stock loader's battle: no record */
    {                                            /* --sel8 (docs/LOADTIME.md 14): the select's engine decodes what it
                                                    read completely first (its records are then resident here) */
        const volatile u32 *s8 = (const volatile u32 *)0x807f8000u;     /* sel8.h SEL8_ST: magic, installed, finish */
        if (s8[0] == 0x31384c53u && s8[2] >= 0x807f0000u && s8[2] < 0x807f8000u) ((void (*)(int))s8[2])(stock);
    }
#endif
    H = r8hdr();
#ifdef AP8DEFER
    r8defc = 0;
    if (DJW[0] == DJMAGIC) { DJW[1] = 0; DJW[2] = 0; DJ(0)[10] = DJ(1)[10] = 0; }
#endif
#ifdef AP8RC
    if (stock) { H->tick++; return; }
#endif
    for (s = 0; s < 4; s++) list[s] = list0[s];
    if (*(volatile u8 *)0x80011768u) list[2] = list[3] = -1;     /* TAG OFF: no full partner (tagload.c PARTNERS) */
    for (s = 0; s < 2; s++) list[4 + s] = (AS_BITS >> s & 1) && AS_ID(s) >= 0 && AS_ID(s) < 0x16 ? R8AS + AS_ID(s) : -1;
#ifdef AP8RC
    rc_touch(list, 4);                           /* their cached block items stay (rc.c) */
#endif
    H->tick++;
    H->hits = H->reads = H->fails = H->patched = 0;
    for (s = 0; s < 6; s++) {                       /* pass 1: records already resident are this battle's (no eviction) */
        int c = list[s];
        const struct r8f *f = r8f_of(c);
        if (!f) continue;
        for (k = 0; k < NR8; k++)
            if (H->e[k].c == (u32)c + 1 && H->e[k].msf == f->msf && H->e[k].size == f->size) {
                r8busy |= 1u << k;
                H->e[k].used = H->tick;              /* this battle's (rc.c leaves them alone) */
            }
    }
#ifdef AP8DEFER
    if (DJW[0] == DJMAGIC && list[0] != 0x11 && list[1] != 0x11) {   /* one partner whose record is missing goes to the
                                                       fight intro: the largest one the intro's drive time holds (AP8DEFER
                                                       sectors); not with Onslaught (its intro leaves too little idle CPU:
                                                       the decode crossed vblanks) */
        u32 bn = 0;
        for (s = 2; s < 4; s++) {
            int c = list[s], res = 0;
            const struct l4e *l = r8l4(c);
            if (c < 1 || c == list[0] || c == list[1] || !l || l->n > AP8DEFER || l->n <= bn) continue;
            for (k = 0; k < NR8; k++) if ((r8busy >> k & 1) && H->e[k].c == (u32)c + 1) res = 1;
            if (!res) { r8defc = c; bn = l->n; }
        }
        DJW[19] = (u32)r8defc | bn << 8 | (u32)(list[2] & 0xff) << 16 | (u32)(list[3] & 0xff) << 24;   /* (dbg[0]) */
        DJW[20] = 0;
    }
#endif
    r8_fillall(H, list);
}

/* tl_main, when the battle's characters and assists are final and nothing is placed yet.  START after a win in ARCADE
 * skips the stage and VS screens (EXE 0x80046d3c): the CPU partner still equals its main and the assist bits are 0 when
 * r8_prefetch runs, tl_main draws the partner and sets the assists after it.  Their records were then read one by one
 * between the others, and one that found no gap in a split arena stopped the game in ap8_a0 (#40). */
void ap8_final(signed char *list0, const int *as)
{
    int s, list[6];
#ifdef AP8RC
    if (rc_stock()) return;
#endif
    for (s = 0; s < 4; s++) list[s] = list0[s];
    for (s = 0; s < 2; s++) list[4 + s] = as[s] >= 0 && as[s] < 0x16 ? R8AS + as[s] : -1;
    r8_fillall(r8hdr(), list);
}

#ifdef AP8DEFER
/* the end of the load (tl_main done): the queued records go to sel8 (state 1); a record whose arena slot was reused
 * meanwhile (cannot happen: busy) is dropped from the queue */
static void r8_defer_go(int ok)
{
    struct r8h *H = r8hdr();
    int q;
    if (DJW[0] != DJMAGIC || !DJW[1]) return;
    for (q = 0; q < (int)DJW[1]; q++) {
        u32 k = DJ(q)[1];
        if (DJ(q)[10] != 1) continue;
        if (k >= NR8 || H->e[k].c != DJ(q)[0] + 1 || H->e[k].base != DJ(q)[2]) DJ(q)[10] = 0;
        else if (!ok) { H->e[k].c = 0; DJ(q)[10] = 0; }   /* the loader declined (stock load): not this battle's */
    }
    DJW[2] = ok;
}
#endif

static const u32 *r8_apply(int c, u8 *F, int tabchk);
static void r8_patch(int c, u8 *F) { r8_apply(c, F, 1); }

/* assist a's code item P (tagload.c, AP8FR, before relocation / init): the record's stock frame table (also undoes the
 * 2 MB --ascut words: no table compare) + restored records; -> the record (sprite file at word 3) or 0 (tier data) */
#ifdef AP8FR_NOAS
u8 *ap8_aspatch(int a, u8 *P) { (void)a; (void)P; return 0; }      /* (bisect build) assists: stock 2 MB tier */
#else
u8 *ap8_aspatch(int a, u8 *P) { return (u8 *)r8_apply(R8AS + a, P, 0); }
#endif

static const u32 *r8_apply(int c, u8 *F, int tabchk)
{
    struct r8h *H = r8hdr();
    int k = r8find(c);
    const u32 *R;
    u8 *blob;
    u32 *bh, *T, i, nf0, m;
    const u8 *old;
    const u8 *p;
    if (k < 0) { H->fails++; return 0; }
    R = (const u32 *)H->e[k].base;
    if (R[0] != R8FMAGIC || R[1] != (c >= R8AS ? 0x100u + c - R8AS : (u32)c)) { H->fails++; return 0; }
#ifdef AP8FR_NOPATCH
    return c >= R8AS ? 0 : R;                    /* (bisect build) no table / record patches */
#endif
    if (*(volatile u8 *)R8OFF R8OFFBIT) return c >= R8AS ? 0 : R;     /* EX OPTIONS ARCADE FRAMES OFF: stock frames (mvc_8_1_2) */
    blob = F + R[7]; bh = (u32 *)blob; nf0 = R[6]; m = R[8];
    T = (u32 *)((u8 *)R + R[4]);
    if (bh[0] != 0x10 || (bh[3] - bh[2]) >> 2 != nf0) { H->fails++; return 0; }
    old = blob + bh[2];                          /* stock table: compare by bytes (only 2-byte aligned) */
    for (i = 0; tabchk && i < nf0; i++, old += 4)
        if ((old[0] | old[1] << 8 | old[2] << 16 | (u32)old[3] << 24) != T[i]) { H->fails++; return 0; }
    for (i = 0, p = (const u8 *)R + R[9]; i < m; i++, p += 8) {
        const u8 *r = F + (p[0] | p[1] << 8 | p[2] << 16);
        u32 cur = r[0] | ((r[3] >> 4) & 7) << 8;
        if (cur != (u32)(p[6] | p[7] << 8)) { H->fails++; return 0; }
    }
    bh[2] = (u32)T - (u32)blob;
    for (i = 0, p = (const u8 *)R + R[9]; i < m; i++, p += 8) {
        u8 *r = F + (p[0] | p[1] << 8 | p[2] << 16);
        u32 nw = p[4] | p[5] << 8;
        r[0] = nw & 0xff;
        r[3] = (r[3] & 0x8f) | ((nw >> 8) & 7) << 4;
    }
    H->patched++;
    return R;
}

/* stock_a0(c) of tagload.c inverted: PLxx_10.A0 file index -> character */
static int r8char(int idx)
{
    int c;
    for (c = 1; c <= 0x16; c++) {
        int k = 3 * (c - 1) + 10 + (c > 0x10 ? 5 : 0);
        if (k + (c == 0x10 ? 7 : 2) - 1 == idx) return c;
    }
    return -1;
}

u8 *ap8_a0(int idx)
{
    int k = r8find(r8char(idx));
    if (k < 0) {                                 /* cannot happen (mkap8.py checks the sizes): a stopped game is */
        for (;;) ;                               /* better than a sprite set from another character */
    }
    return (u8 *)((struct r8h *)R8H)->e[k].base;
}
