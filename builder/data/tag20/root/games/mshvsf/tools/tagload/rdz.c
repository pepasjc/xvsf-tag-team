/* Compressed stock files (1.2 load time, games/mshvsf/docs/LOADTIME12.md): FACE.TEX and the stage files BG*.ARC have an
 * LZ4-block copy on the disc (tools/tagload/lzb.py, 24-40 % of the size).  The rewritten stock reader RD 0x80024554
 * (glue.S .rdent) sees a non-zero byte 3 in the file's game file-table entry, makes sure the loader blob is in the
 * arena (idle from the first read of a battle load to the fight, work/loader/arena_idle.py) and calls rdz(idx, dst)
 * (blob entry + 8; the 8 MB blob: rdz8, tools/ap8/ap8.c, which keeps the copies in upper RAM).
 *
 * rz_read reads the copy so that it ENDS where the stock read would have ended (the raw size rounded up to whole
 * sectors) and decodes it forwards to dst IN PLACE while the sectors arrive: lzb.py proves for every file that the
 * output never passes the input still to be read, and gives the longest sequence (guard): a sequence is decoded only
 * when that many bytes after it are in memory.  The copy's last bytes are stored raw where the encoder ends with
 * literals.  Afterwards dst holds exactly the bytes of the stock read (the rest of the file's last sector included).
 * The read is the stock loop's (glue.S .rdloop): same libcd calls, same retries; a failed read starts over (decoding
 * too: the re-read input is the disc's again).  So does a read that libcd started again by itself (a sector with another
 * header than the expected one, an error answer, a second without a sector: CdReadSync only shows a count that went up):
 * its first sectors land on output that is decoded already.  CdReadBreak first: a CdRead issued over a running read
 * takes that read's callback for the caller's and puts it back at its end.
 *
 * rdz keeps no state in the blob (its word sum must stay valid: the glue then skips reading the blob again).
 */
#include "rdz.h"

struct rzdir rz_dir __attribute__((section(".rzdir"))) = { RZ_MAGIC, 0 };     /* filled by mktag.py */

#define FTAB  ((u32 *)0x800247dcu)
#ifndef FT_SPARE
#define FT_SPARE 0x10f
#endif
#define SPARE FT_SPARE
typedef int (*rd_t)(int idx, void *dst);
#define RD         ((rd_t)0x80024554)
#define XASTOP     ((void (*)(void))0x8007c0e0)                     /* the stock read loop calls it first */
#define LOC        ((void (*)(u8 *, int))0x80024404)                /* CdlLOC + size of a file-table entry */
#define CDCONTROL  ((int (*)(int, u8 *, u8 *))0x80014b34)
#define CDSYNC     ((int (*)(int, u8 *))0x80014acc)
#define CDREAD     ((int (*)(int, void *, int))0x80016f78)
#define CDREADSYNC ((int (*)(int, u8 *))0x80017114)
#define CDREADBREAK ((void (*)(void))0x80016dd8)

typedef struct { u32 v; } __attribute__((packed, may_alias)) uw;
#define SMALL __attribute__((optimize("Os")))   /* (all but the decoder: the blob has 16 sectors) */

/* LZ4 block sequences from *pip to *pop until oe, starting a sequence only below lim; op <= ip (in place) */
void rz_decode(const u8 **pip, u8 **pop, const u8 *lim, u8 *oe)
{
    const u8 *ip = *pip;
    u8 *op = *pop;
    while (op < oe && ip < lim) {
        u32 t = *ip++, n = t >> 4, b, off;
        const u8 *m;
        if (n == 15) do { b = *ip++; n += b; } while (b == 255);
        for (; n >= 4; n -= 4, op += 4, ip += 4) ((uw *)op)->v = ((const uw *)ip)->v;
        while (n--) *op++ = *ip++;
        if (op >= oe) break;
        off = ip[0] | ip[1] << 8;
        ip += 2;
        n = (t & 15) + 4;
        if ((t & 15) == 15) do { b = *ip++; n += b; } while (b == 255);
        m = op - off;
        if (off >= 4)
            for (; n >= 4; n -= 4, op += 4, m += 4) ((uw *)op)->v = ((const uw *)m)->v;
        while (n--) *op++ = *m++;
    }
    *pip = ip;
    *pop = op;
}

/* the copy of file idx: its directory entry, and F = where the read puts it (F + size = the end of the stock read) */
SMALL u8 *rz_where(int idx, u8 *dst, const struct rzent **pe)
{
    u32 k = ((const u8 *)FTAB)[idx * 8 + 3];
    const struct rzent *e;
    if (!k || k > rz_dir.n || rz_dir.magic != RZ_MAGIC) return 0;
    e = &rz_dir.e[k - 1];
    *pe = e;
    return dst + ((FTAB[idx * 2 + 1] + 2047) & ~2047u) - e->size;
}

SMALL static void wcopy(u32 *d, const u8 *s, u32 n)        /* s may be unaligned (dst of the stock read: any address) */
{
    while (n--) { *d++ = ((const uw *)s)->v; s += 4; }
}

/* read the copy to F, decoding while it arrives; store != 0: the copy's bytes also go there (4-aligned, before the
 * decoder overwrites them) */
SMALL void rz_read(const struct rzent *e, u8 *F, u8 *dst, u32 *store)
{
    u32 n = e->size >> 11, loc[2], res[2];
    u8 *oe = dst + e->dlen, *end = F + e->size;
    XASTOP();
    for (;;) {
        const u8 *ip;
        u8 *op, *cp, *av;
        int r, was = n;
        FTAB[SPARE * 2] = e->msf;
        FTAB[SPARE * 2 + 1] = e->size;
        LOC((u8 *)loc, SPARE);
        if (!CDCONTROL(2, (u8 *)loc, (u8 *)res) || CDSYNC(0, (u8 *)res) == 5) continue;
        if (!CDREAD(n, F, 0x80)) continue;
        ip = F + e->soff; op = dst; cp = F;
        do {
            r = CDREADSYNC(1, (u8 *)res);
            if (r < 0 || r > was) break;
            was = r;
            av = r ? F + ((n - r - (r < (int)n)) << 11) : end;      /* sectors surely in memory (one held back) */
            if (store && av > cp) {
                wcopy(store + ((cp - F) >> 2), cp, (av - cp) >> 2);
                cp = av;
            }
            rz_decode(&ip, &op, r ? av - e->guard : end, oe);
        } while (r > 0);
        if (r == 0) return;
        CDREADBREAK();
    }
}

/* the copy is already in memory at src (upper RAM): decode it to dst, the raw tail copied */
SMALL void rz_from(const struct rzent *e, const u8 *src, u8 *dst, u32 R)
{
    const u8 *ip = src + e->soff;
    u8 *op = dst;
    u32 k;
    XASTOP();
    rz_decode(&ip, &op, src + e->size, dst + e->dlen);
    for (k = e->dlen; k < R; k++) dst[k] = src[e->size - R + k];
}

u32 rz_rsize(int idx) { return (FTAB[idx * 2 + 1] + 2047) & ~2047u; }

#ifdef VSPRE
u8 *vs_take(u32 msf);                           /* tagload.c */
#endif

SMALL int rdz(int idx, u8 *dst)
{
    const struct rzent *e;
    u8 *F = rz_where(idx, dst, &e);
#ifdef VSPRE
    if (F) {
        const u8 *a = vs_take(e->msf);          /* (a stage's copy is at its in-place position: lzb.py's proof holds) */
        if (a) {
            volatile u16 *sv = (volatile u16 *)0x1f801c00u;
            rz_from(e, a, dst, rz_rsize(idx));
            /* the bank upload after a stage waits until voices 0..15 are silent; the select's last sounds, which ended
             * during the stage read before: release linear, fastest, KOFF (as XvSF --voxoff, docs/LOADTIME.md 11) */
            for (; sv < (volatile u16 *)0x1f801d00u; sv += 8) sv[5] &= ~0x3fu;
            *(volatile u16 *)0x1f801d8cu = 0xffff;
            return FTAB[idx * 2 + 1];
        }
    }
#endif
    if (!F) {                                   /* (never: mktag.py marks only files with a copy) the raw file */
        FTAB[SPARE * 2] = FTAB[idx * 2] & 0xffffffu;
        FTAB[SPARE * 2 + 1] = FTAB[idx * 2 + 1];
        return RD(SPARE, dst);
    }
    rz_read(e, F, dst, 0);
    return FTAB[idx * 2 + 1];
}
