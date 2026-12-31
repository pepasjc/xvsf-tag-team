/* MvC 8 MB per-match file cache + per-character blocks (mkap8.py --rcache; linked into the 8 MB module,
 * docs/LOADTIME.md section 13).
 *
 * The game reads every file through one loader, RD(idx, dst) at 0x80024800 (FTAB entry idx = BCD MSF + size).  On
 * 8 MB the module patches RD's first two words to `j rc_rd` at every battle (2 MB never runs this).  rc_rd:
 *   hit  (an entry with the same MSF and size, or a block entry with the MSF and at least the sectors asked for, and
 *        its word sum right): the stored sectors copied to dst, the sum checked in the same pass (wrong -> the stock
 *        read, the entry dropped).  The copy writes the same whole sectors the CD read writes (RD reads
 *        ceil(size / 2048) sectors), so RAM after a hit equals RAM after the read.
 *   miss the stock read (DrawSync(0) + 0x80024684, RD's own body), then stored (LRU over the entries not used in this
 *        load) when it is a file <= RC_MAX read in the battle load scene into the 2 MB RAM, to the module's address or
 *        to an s8 slot (.SN8 files are read again every battle).  Async reads (the select scene's stage) pass through.
 *   Space: R8 arena range 1 (the arcade-frames records keep range 0), the free tails above the s8 staging / state,
 *   then range 0 between the records (ap8r.c drops the entries a new record needs: rc_evict).
 *
 * Character blocks (c8d, built by mkap8.py at the end of the image): per character
 *     [header sector][code item a0 | set st | its .SN8 file]  [its PLxx.R8, raw DEFLATE]
 * When a character's R8 record is not resident (ap8r.c r8fill), rc_fetch reads the block (one seek) into the cache
 * as block entries (keyed by the items' own MSF) and the deflated R8 right behind it (no seek) to the end of the
 * record's reserved space, then inflates it in place (pepa inflate_asm: tables in the scratchpad, saved / restored;
 * mkap8 sizes the reserve so the output never reaches unread input).  So a new character costs one seek and 0.69 of
 * its R8 sectors, instead of three seeks and the whole R8 file.
 *
 * The state lives at RCST (outside the module: the module image is re-read every battle, which resets its .data /
 * .bss; nothing here keeps state in them across calls that may re-read the module). */
#include "inflate.h"
typedef unsigned short u16t;

#define FTAB   ((u32 *)0x800255e4u)
#define SCENE  (*(volatile u8 *)0x8007bdccu)
#define ASYNC  (*(volatile short *)0x8007b718u)   /* > 0: RD starts the read and returns; the callback clears both */
#define ABUSY  (*(volatile short *)0x8007b71au)
#define RD_AT  ((u32 *)0x80024800u)
#define SPARE  0x1ab                              /* FTAB entry borrowed for raw reads (entry8.S / ap8r.c do the same) */
#define MODA   0x80200000u
#define RCST   0x807df400u                       /* state: below the --frames8 menu routine 0x807dfe00 */
#define RCMAG  0x33435238u                       /* '8RC3' */
#define NRC    80
#define RC_MAX 0x28000u                          /* 160 KB: code items, sets, blob, directory, tables, SPC / SPVC, .SN8 */
#define BLK    0x80000000u                       /* size flag: block entry (MSF only; size = bytes stored) */
#define S8SLOT 0x80660000u                       /* s8 slot .SN8 files (s8.h S8_SLOT, 4 x 0x38000) */
#define S8END  0x80740000u
#define R8H    0x807df000u                       /* ap8r.c arena header: 7 words, then 12 x {c, msf, size, base, sum, used} */

struct rce { u32 msf, size, base, sum, used, own; };   /* own: character | item << 8 of a block entry (0: a file) */
struct rcs { u32 magic, tick, hits, miss, stored, bad, nent, blk, rlo, rhi, inf, dbg[5]; struct rce e[NRC]; };
#define S ((struct rcs *)RCST)

/* character blocks (mkap8.py add_module): msf / sectors of [header + items], msf / bytes of the deflated R8, its raw
 * size and the bytes to reserve for the in-place decode */
struct c8e { u32 msf, nsect, zmsf, zsize, raw, resv, sent, rsum; };   /* sent: no deflated sector ends with it; rsum: word sum of the R8 */
struct c8dir { u32 magic, on; struct c8e c[0x17]; };
struct c8dir c8d __attribute__((section(".dir8m"))) = { 0x44423843u };          /* 'C8BD' */
/* the same words for TAG OFF, whose R8 files are others (ap8r.c r8o); msf 0: none */
struct c8dir c8o __attribute__((section(".dir8m"))) = { 0x4f423843u };          /* 'C8BO' */
static const struct c8e *c8of(int c)
{
    const struct c8dir *d = *(volatile u8 *)0x80011768u && c8o.on ? &c8o : &c8d;
    return c > 0 && c < 0x17 && d->on ? &d->c[c] : 0;
}
#ifdef AP8DEFER
/* --defer8 (docs/LOADTIME.md 15): each character's R8 as LZ4 (lz4w.py), what sel8 reads and decodes in the fight intro:
 * first LBA, sectors, bytes, the in-place decode reserve, the arrival sentinel (filled by mkap8.py) */
struct l4e { u32 lba, n, size, resv, sent; };
struct l4dir { u32 magic, on; struct l4e c[0x16]; };
struct l4dir l4d __attribute__((section(".dir8m"))) = { 0x44344c38u };          /* '8L4D' */
#endif
#define C8BMAG 0x31423843u                        /* 'C8B1': block header {magic, c, n, {msf, bytes, off} x n} */
#define R8HKEY 0xc8000048u                        /* --defer8: key of a block's R8 head item (| c << 8; mkap8 R8HEAD_KEY) */

#define NRG 4
static const u32 rclo[NRG] = { 0x80740000u, 0x807d2000u, 0x807e2000u, 0x80220000u };
static const u32 rchi[NRG] = { 0x807d0000u, 0x807df000u, 0x807f0000u, 0x80600000u };

extern void flushcache(void);
int rc_rd(int idx, void *dst);

static u32 r2k(u32 x) { return (x + 2047) & ~2047u; }
static u32 nb(const struct rce *e) { return e->size & ~BLK; }

static int orig(int idx, void *dst)
{
    ((void (*)(int))0x80011864)(0);
    return ((int (*)(int, void *))0x80024684)(idx, dst);
}

static int rdraw(u32 msf, u32 size, void *dst)    /* the stock read of (msf, size), through the borrowed entry */
{
    u32 a = FTAB[SPARE * 2], b = FTAB[SPARE * 2 + 1];
    int n;
    FTAB[SPARE * 2] = msf; FTAB[SPARE * 2 + 1] = size;
    n = orig(SPARE, dst);
    FTAB[SPARE * 2] = a; FTAB[SPARE * 2 + 1] = b;
    return n;
}

static struct rcs *st(void)
{
    if (S->magic != RCMAG || S->nent != NRC) {
        u32 *w = (u32 *)S, k;
        for (k = 0; k < sizeof(struct rcs) / 4; k++) w[k] = 0;
        S->magic = RCMAG; S->nent = NRC;
    }
    return S;
}

/* TAG OFF: the battles tl_main leaves to the stock loader and its files (tagload.c TYPESEL, the same test): a side with a
 * second fighter in TRAINING or with ARCADE FRAMES OFF, the demos */
int rc_stock(void)
{
    const volatile short *t = (const volatile short *)0x8007b8aau;
    u32 mode = *(volatile u8 *)0x8007b740u, hum = *(volatile u8 *)0x8007bdc9u;
    int s;
    if (!*(volatile u8 *)0x80011768u) return 0;
    if (mode == 2 || !hum) return 1;
    if (mode != 3 && !*(volatile u8 *)0x80011769u) return 0;
    for (s = 0; s < 2; s++) if (t[2 * s] != t[2 * s + 1]) return 1;
    return 0;
}

/* every battle (ap8_modmain): a new load epoch, RD -> rc_rd */
void rc_init(void)
{
    u32 j = 0x08000000u | (((u32)rc_rd >> 2) & 0x03ffffffu);
    st()->tick++;
    S->rlo = S->rhi = 0;
    if (RD_AT[0] != j || RD_AT[1] != 0) {
        RD_AT[0] = j; RD_AT[1] = 0;
        flushcache();
    }
}

#ifdef AP8DEFER
/* --defer8 (docs/LOADTIME.md 15): a partner record queued for sel8 owns its whole decode reserve until it is in.
 * sel8.h struct sel8dj at SEL8_DJ: magic, ..., j[2] from word 27, 16 words each: c, k, a, rs, ..., st (word 10) */
#define DJW ((volatile u32 *)0x807f8400u)
int dj_over(u32 a, u32 n)
{
    int i;
    if (DJW[0] != 0x4a443853u) return 0;
    for (i = 0; i < 2; i++) {
        const volatile u32 *j = DJW + 27 + 16 * i;
        if (j[10] >= 1 && j[10] <= 3 && a < j[2] + j[3] && a + n > j[2]) return 1;
    }
    return 0;
}
#endif

static int fits(u32 a, u32 n, int self)
{
    int j, ok = 0;
    const u32 *r8 = (const u32 *)R8H + 7;
    for (j = 0; j < NRG; j++) if (a >= rclo[j] && a + n <= rchi[j]) ok = 1;
    if (!ok) return 0;
#ifdef AP8DEFER
    if (dj_over(a, n)) return 0;
#endif
    if (a < S->rhi && a + n > S->rlo) return 0;  /* the record being filled (ap8r.c) */
    if (((const u32 *)R8H)[0] == 0x48523852u)    /* 'R8RH': never over an arcade-frames record of this battle */
        for (j = 0; j < 12; j++, r8 += 6)
            if (r8[0] && r8[5] == ((const u32 *)R8H)[1] && a < r8[3] + r2k(r8[2]) && a + n > r8[3]) return 0;
    for (j = 0; j < NRC; j++) {
        const struct rce *o = &S->e[j];
        if (j != self && o->size && a < o->base + r2k(nb(o)) && a + n > o->base) return 0;
    }
    return 1;
}

static void r8drop(u32 a, u32 n)                 /* records of earlier battles under [a, a + n): no longer resident */
{
    u32 *r8 = (u32 *)R8H + 7;
    int j;
    if (((const u32 *)R8H)[0] != 0x48523852u) return;
    for (j = 0; j < 12; j++, r8 += 6)
        if (r8[0] && a < r8[3] + r2k(r8[2]) && a + n > r8[3]) r8[0] = 0;
}

static u32 gap(u32 n, int self)
{
    int j;
    const u32 *r8 = (const u32 *)R8H + 7;
    for (j = 0; j < NRG; j++) if (fits(rclo[j], n, self)) return rclo[j];
    for (j = 0; j < NRC; j++) {
        const struct rce *o = &S->e[j];
        if (j != self && o->size && fits(o->base + r2k(nb(o)), n, self)) return o->base + r2k(nb(o));
    }
    if (((const u32 *)R8H)[0] == 0x48523852u)    /* after an arcade-frames record */
        for (j = 0; j < 12; j++, r8 += 6)
            if (r8[0] && fits(r8[3] + r2k(r8[2]), n, self)) return r8[3] + r2k(r8[2]);
    if (S->rhi && fits(S->rhi, n, self)) return S->rhi;
    return 0;
}

/* n bytes of cache space for entry slot *pk (a free slot, else the LRU one not used in this load; LRU entries of
 * earlier loads evicted until it fits) -> address, 0: no room */
static u32 alloc(u32 n, int *pk)
{
    int k, best = -1;
    u32 a;
    for (k = 0; k < NRC; k++) {
        if (!S->e[k].size) { best = k; break; }
        if (S->e[k].used != S->tick && (best < 0 || S->e[k].used < S->e[best].used)) best = k;
    }
    if (best < 0) return 0;
    S->e[best].size = 0;
    while (!(a = gap(n, best))) {
        int v = -1;
        for (k = 0; k < NRC; k++)
            if (k != best && S->e[k].size && S->e[k].used != S->tick && (v < 0 || S->e[k].used < S->e[v].used)) v = k;
        if (v < 0) return 0;
        S->e[v].size = 0;
    }
    r8drop(a, n);
    *pk = best;
    return a;
}

static u32 wsum(const u32 *p, u32 n) { u32 s = 0; n /= 4; while (n--) s += *p++; return s; }

#ifdef RCDBG
static void verify(u32 op)                       /* (debug build) every live entry's sum; dbg: count, msf, op, base */
{
    int k;
    S->dbg[4] = op;
    for (k = 0; k < NRC; k++) {
        struct rce *e = &S->e[k];
        if (e->size && wsum((const u32 *)e->base, r2k(nb(e))) != e->sum) {
            if (!S->dbg[0]) { S->dbg[1] = e->msf; S->dbg[2] = op; S->dbg[3] = e->base; }
            S->dbg[0]++; e->size = 0;
        }
    }
}
#define VERIFY(op) verify(op)
#else
#define VERIFY(op)
#endif

static void store(u32 msf, u32 size, const u32 *src)
{
    int k;
    u32 a = alloc(r2k(size), &k), s = 0, i, *d = (u32 *)a;
    if (!a) return;
    for (i = 0; i < r2k(size) / 4; i++) { u32 w = src[i]; d[i] = w; s += w; }
    S->e[k].msf = msf; S->e[k].base = a; S->e[k].sum = s; S->e[k].used = S->tick;
    S->e[k].size = size; S->e[k].own = 0;
    S->stored++;
}

/* ap8r.c r8gap: does [a, a + n) hold an entry of this load?  rc_end(k): end of entry k (0: free slot, 1: past the last) */
int rc_hot(u32 a, u32 n)
{
    int k;
    for (k = 0; k < NRC; k++)
        if (S->e[k].size && S->e[k].used == S->tick && a < S->e[k].base + r2k(nb(&S->e[k])) && a + n > S->e[k].base) return 1;
    return 0;
}

u32 rc_end(int k)
{
    if (k >= NRC) return 1;
    return S->e[k].size ? S->e[k].base + r2k(nb(&S->e[k])) : 0;
}

/* ap8r.c: an arcade-frames record goes to [lo, hi): the cache entries there are dropped */
void rc_evict(u32 lo, u32 hi)
{
    int k;
    VERIFY(0x30000);
    for (k = 0; k < NRC; k++)
        if (S->e[k].size && S->e[k].base < hi && S->e[k].base + r2k(nb(&S->e[k])) > lo) S->e[k].size = 0;
}

static int keep(u32 d, u32 size)
{
    if (SCENE != 8 || !size || size > (rc_stock() ? 0x90000u : RC_MAX)) return 0;   /* (the stock sprite files) */
    return d < 0x80200000u || d == MODA || (d >= S8SLOT && d < S8END);
}

static u32 msfadd(u32 m, u32 n)                  /* BCD minute | second << 8 | frame << 16, n sectors on */
{
    u32 k, v[3];
    for (k = 0; k < 3; k++) v[k] = (m >> 8 * k & 15) + (m >> 8 * k + 4 & 15) * 10;
    n += (v[0] * 60 + v[1]) * 75 + v[2];
    v[0] = n / 4500; v[1] = n / 75 % 60; v[2] = n % 75;
    for (m = k = 0; k < 3; k++) m |= (v[k] / 10 << 4 | v[k] % 10) << 8 * k;
    return m;
}

int rc_rd(int idx, void *dst)
{
    struct rcs *R = st();
    VERIFY(0x10000 | R->tick << 8 | (R->hits + R->miss) & 0xff);
    u32 msf = FTAB[idx * 2], size = FTAB[idx * 2 + 1];
    int k, n;
    if (!ASYNC && size)
        for (k = 0; k < NRC; k++) {
            struct rce *e = &R->e[k];
            if (e->size && e->msf == msf && (e->size == size || ((e->size & BLK) && (r2k(size) <= nb(e) || !e->own)))) {
                const u32 *s = (const u32 *)e->base;
                u32 *d = (u32 *)dst, i, sum = 0, all = r2k(nb(e)) / 4, m = r2k(size) / 4 < all ? r2k(size) / 4 : all;
                /* the module's own copy: checked before this code is written over.  It is stored before the select's
                 * engine has ended (ap8r.c r8_prefetch), which can still write there; the next battle but one then
                 * ran into the wrong words and stopped (console, 2.0) */
                if (d == (u32 *)MODA && wsum(s, r2k(nb(e))) != e->sum) { e->size = 0; R->bad++; break; }
                for (i = 0; i < m; i++) { u32 w = s[i]; d[i] = w; sum += w; }
                for (; i < all; i++) sum += s[i];
                if (sum == e->sum) {
                    e->used = R->tick; R->hits++;
                    if (4 * m >= size) return (int)size;
                    e->size = 0;                  /* the select read the file's first sectors (sel8.c files_done) */
                    rdraw(msfadd(msf, m >> 9), size - 4 * m, d + m);
                    if (keep((u32)dst, size)) store(msf, size, (const u32 *)dst);
                    return (int)size;
                }
                e->size = 0; R->bad++;            /* changed: the stock read (dst overwritten anyway) */
                break;
            }
        }
    n = orig(idx, dst);
    if (!ASYNC) {
        R->miss++;
        if (keep((u32)dst, size)) store(msf, size, (const u32 *)dst);
    }
    return n;
}

/* ---- character blocks ---- */

/* ap8r.c r8_prefetch: the battle's characters' block entries belong to this load (not evicted by the new blocks) */
void rc_touch(const int *list, int n)
{
    int k, s;
    st();
    for (k = 0; k < NRC; k++)
        for (s = 0; s < n; s++)
            if (S->e[k].size && S->e[k].own && (S->e[k].own & 0xff) == (u32)list[s] &&
                (S->e[k].own >> 8 < 2 || (S->e[k].msf & 0xff0000ffu) == R8HKEY)) S->e[k].used = S->tick;
            /* (the .SN8 item is left out: a resident character's s8 slot keeps its own copy; the R8 head of --defer8
               stays) */
}

/* bytes the R8 record of character c needs while it is filled (>= sz: the in-place decode reserve) */
u32 rc_resv(int c, u32 sz)
{
    const struct c8e *b = c8of(c);
    return b && b->msf && b->resv > sz ? b->resv : sz;
}

static u16t lsym[288], lsub[640];
static u32 spsave[220];
static const u8 *z0p, *zend;
static u32 znsec, zsent;

/* libcd's CdRead starts a read again by itself when a sector is not the expected one; when no sector comes at all, only
 * CdReadSync does, a second after the last one, and it gives up after 20.  Nobody calls it in the async mode, so the two
 * waits below do, once a sector is late: a drive that lost a command would stop the game here (#40; XvSF #24).  Given
 * up: the game's own read of the whole file, which repeats until the file is in.  Either way the first sectors come
 * again over output that is already decoded there: the sum check fails and the caller reads the R8 file. */
#define CDREADSYNC ((int (*)(int, u8 *))0x80016e24u)
#define VCOUNTS    (*(volatile int *)0x8001e214u)
#define CDLASTVC   (*(volatile int *)0x8001e7bcu)          /* CdRead: VCOUNT of the last sector */
static u32 zmsf, zbytes;
static void in_late(void)
{
    u8 res[8];
    if (ASYNC > 0 && VCOUNTS - CDLASTVC > 60 && CDREADSYNC(1, res) < 0) ASYNC = 0;
}

/* the deflated R8 streams in (async RD): wait until input past p has arrived.  Arrival = the last word of the sector
 * is no longer the sentinel written there before the read (the DMA fills a sector front to back; mkap8 picks a
 * sentinel no sector of this file ends with). */
const u8 *in_more(const u8 *p)
{
    u32 k = ((u32)(p + 16 - z0p)) >> 11;
    if (k >= znsec) k = znsec - 1;
    while (((volatile u32 *)z0p)[(k << 9) + 511] == zsent) {
        if (ASYNC > 0) in_late();
        else if (((volatile u32 *)z0p)[(k << 9) + 511] == zsent) { ASYNC = 0; ABUSY = 0; rdraw(zmsf, zbytes, (void *)z0p); }
    }
    k++;
    while (k < znsec && ((volatile u32 *)z0p)[(k << 9) + 511] != zsent) k++;   /* everything already in */
    return k >= znsec ? zend : z0p + (k << 11) - 16;      /* the limit has 16 more bytes present behind it */
}

static int unz(u8 *out, const u8 *in, u32 n)
{
    u32 *sp = (u32 *)0x1f800000u, i;
    int r;
    Tabs tb;
    tb.lfast = (u16t *)0x1f800000u; tb.dfast = (u16t *)0x1f800200u; tb.lsym = lsym; tb.lsub = lsub;
    tb.lfb = 8; tb.dfb = 6;
    for (i = 0; i < 220; i++) spsave[i] = sp[i];
    for (i = 0; i < 59; i++) sp[160 + i] = inflate_ldtabs[i];
    z0p = in; zend = in + n;
    r = inflate(out, in, in, &tb);               /* lim = in: in_more() at once, data as it arrives */
    for (i = 0; i < 220; i++) sp[i] = spsave[i];
    return r;
}

/* the record of character c goes to [a, a + its reserve): read its block (items -> cache) and the deflated R8 behind
 * it, inflate into a.  1: the record is there (raw bytes), 0: no block / failed (the caller reads the R8 file) */
static void blkread(int c, const struct c8e *b)  /* header + items, one read; then one block entry per item */
{
    u32 n = b->nsect << 11, i, *h;
    int kh;
    h = (u32 *)alloc(n, &kh);
    if (!h) return;
    S->e[kh].size = 0;
    rdraw(b->msf, n, h);
    if (h[0] == C8BMAG && h[1] == (u32)c && h[2] <= 4) {
        for (i = 0; i < h[2]; i++) {
            u32 *it = h + 3 + 3 * i, base = (u32)h + it[2];
            int j = kh;
            if (i) {                             /* a free slot for the other items (same space, no eviction) */
                for (j = 0; j < NRC; j++) if (!S->e[j].size && j != kh) break;
                if (j == NRC) break;
            }
            S->e[j].msf = it[0]; S->e[j].base = base; S->e[j].sum = wsum((u32 *)base, r2k(it[1]));
            S->e[j].used = S->tick; S->e[j].size = BLK | it[1]; S->e[j].own = (u32)c | i << 8;
        }
        S->blk++;
    }
}

#ifdef AP8DEFER
/* --defer8: character c's R8 head (block item 3: header, record patches, frame table, sprite-file header) from the
 * cache, the block read first when it is not there (no deflated R8).  -> the head (sum checked), *pn its bytes; 0 none */
const u32 *rc_head(int c, u32 *pn)
{
    const struct c8e *b = c8of(c);
    int k, pass;
    if (!b || !b->msf) return 0;
    st();
    for (pass = 0; pass < 2; pass++) {
        for (k = 0; k < NRC; k++) {
            struct rce *e = &S->e[k];
            if ((e->size & BLK) && e->msf == (R8HKEY | (u32)c << 8)) {
                if (wsum((const u32 *)e->base, r2k(nb(e))) != e->sum) { e->size = 0; break; }
                e->used = S->tick;
                *pn = nb(e);
                return (const u32 *)e->base;
            }
        }
        if (!pass) blkread(c, b);
    }
    return 0;
}
#endif

int rc_fetch(int c, u8 *a)
{
    const struct c8e *b = c8of(c);
    u32 rs, z0, n, i;
    if (!b || !b->msf) return 0;
    rs = rc_resv(c, r2k(b->raw));
    st()->rlo = (u32)a; S->rhi = (u32)a + rs;
    {                                            /* the block only when its items are not cached (the select read it,
                                                    not the deflated R8: docs/LOADTIME.md 15) */
        int k, m = 0, need = c == 0x10 ? 3 : 7;
        for (k = 0; k < NRC; k++) {
            struct rce *e = &S->e[k];
            if ((e->size & BLK) && (e->own & 0xff) == (u32)c && (e->own >> 8) < 3 && (e->msf & 0xff0000ffu) != R8HKEY &&
                wsum((const u32 *)e->base, r2k(nb(e))) == e->sum) { m |= 1 << (e->own >> 8); e->used = S->tick; }
        }
        if ((m & need) != need) blkread(c, b);
    }
    z0 = (u32)a + rs - r2k(b->zsize);            /* deflated R8 at the end of the reserve, decoded forward while it */
    znsec = r2k(b->zsize) >> 11;                 /* streams in (the game's async RD mode) */
    zsent = b->sent;
    for (n = 0; n < znsec; n++) ((u32 *)z0)[(n << 9) + 511] = zsent;
    zmsf = b->zmsf; zbytes = b->zsize;
    ASYNC = 1;
    rdraw(zmsf, zbytes, (void *)z0);
    i = (u32)unz(a, (const u8 *)z0, b->zsize);
    while (ASYNC > 0) in_late();                 /* the callback clears it when the last sector is in (its status check
                                                    may still say -1: the decoded file's word sum is what counts) */
    ASYNC = 0; ABUSY = 0;
    if (i == b->raw) {
        for (n = i; n & 3; n++) a[n] = 0;
        if (wsum((const u32 *)a, n) != b->rsum) i = 0;
    }
    S->rlo = S->rhi = 0;
    VERIFY(0x20000 | c);
    if (i != b->raw) { S->bad++; return 0; }
    for (; i < r2k(b->raw); i++) a[i] = 0;      /* the file's sector padding, as a read leaves it */
    S->inf++;
    return 1;
}
