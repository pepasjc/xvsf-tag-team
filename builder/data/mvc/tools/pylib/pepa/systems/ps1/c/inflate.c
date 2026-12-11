/* Raw DEFLATE decoder (RFC 1951) for the streamed overlays and the embedded
 * resources. Output goes straight to its final place (the window is the
 * output itself). The input may still be arriving from the CD: before every
 * symbol the reader checks in < lim and otherwise calls in_more(), which
 * returns a new limit with at least 16 more bytes behind it (one symbol
 * with its extra bits takes at most four 2-byte refills). */
#include "inflate.h"

/* Supplied by the caller: wait until input past p has arrived, return the
 * new limit (everything before it plus 16 bytes is present). */
const u8 *in_more(const u8 *p);

/* Bit reader: 16-bit refills from a halfword-aligned input (every stream
 * starts 4-aligned; a stored block re-aligns after itself), keeping >= 16
 * valid bits after each REFILL. Bits above bc are always zero. */
#define REFILL() do { if (bc < 16) { bb |= (u32)*(const u16 *)in << bc; in += 2; bc += 16; } } while (0)
#define DROP(n) do { bb >>= (n); bc -= (n); } while (0)

/* Direct tables, supplied by the caller (see inflate.h's Tabs): their size
 * picks speed vs stack/scratchpad. The rest lives in free RAM at
 * INFLATE_SM_ADDR (inflate.h; 0x80033200 in Chrono Trigger) on PS1, or
 * static on host (HOST_TEST). */
typedef struct {
    u16 lcnt[16], dcnt[16];
    u16 dsym[32];
    u8 lens[288 + 32];
} InflateSm;
#if defined(__STDC_VERSION__) && __STDC_VERSION__ >= 201112L
_Static_assert(sizeof(InflateSm) == 0x1C0, "InflateSm size changed; update INFLATE_SM_ADDR docs");
#endif
#ifdef HOST_TEST
static InflateSm sm;
#else
#define sm (*(InflateSm *)INFLATE_SM_ADDR)
#endif

static const u8 rev4[16] = {0, 8, 4, 12, 2, 10, 6, 14, 1, 9, 5, 13, 3, 11, 7, 15};

#ifdef HOST_TEST
static const u16 lbase[29] = {3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31,
                              35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258};
static const u8 lext[29] = {0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2,
                            3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0};
static const u16 dbase[30] = {1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193,
                              257, 385, 513, 769, 1025, 1537, 2049, 3073, 4097, 6145,
                              8193, 12289, 16385, 24577};
static const u8 dext[30] = {0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6,
                            7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13};
#endif
static const u8 clorder[19] = {16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15};

#ifndef HOST_TEST
typedef struct {
    u8 *out;
    const u8 *in;
    const u8 *lim;
    u32 bb;
    int bc;
    const u16 *lsym;
} InfState;
extern int inflate_block_asm(InfState *st);

#define LT(b, e) ((u32)(b) | ((u32)(e) << 16) | (((1u << (e)) - 1u) << 24))
#define DT(b, e) ((u32)(b) | ((u32)(e) << 16))
const u32 inflate_ldtabs[59] = {
    LT(3,0), LT(4,0), LT(5,0), LT(6,0), LT(7,0), LT(8,0), LT(9,0), LT(10,0),
    LT(11,1), LT(13,1), LT(15,1), LT(17,1), LT(19,2), LT(23,2), LT(27,2), LT(31,2),
    LT(35,3), LT(43,3), LT(51,3), LT(59,3), LT(67,4), LT(83,4), LT(99,4), LT(115,4),
    LT(131,5), LT(163,5), LT(195,5), LT(227,5), LT(258,0),
    DT(1,0), DT(2,0), DT(3,0), DT(4,0), DT(5,1), DT(7,1), DT(9,2), DT(13,2),
    DT(17,3), DT(25,3), DT(33,4), DT(49,4), DT(65,5), DT(97,5), DT(129,6), DT(193,6),
    DT(257,7), DT(385,7), DT(513,8), DT(769,8), DT(1025,9), DT(1537,9), DT(2049,10), DT(3073,10),
    DT(4097,11), DT(6145,11), DT(8193,12), DT(12289,12), DT(16385,13), DT(24577,13)
};
#endif

static int __attribute__((noinline)) rev_bits(int code, int l)
{
    return ((rev4[code & 15] << 8) | (rev4[(code >> 4) & 15] << 4) | rev4[(code >> 8) & 15]) >> (12 - l);
}

/* Canonical code tables: cnt per length, symbols sorted by (length, value),
 * direct table over the first fb bits, and optional 2nd-level subtables in
 * lsub[] (when lsub != 0 and fb == 8) for all 9..15-bit codes. */
static void build(const u8 *len, int n, u16 *fast, int fb, u16 *cnt, u16 *sym, u16 *lsub)
{
    u16 offs[16];
    int i, l, k, code, fsz = 1 << fb;
    u32 *fw = (u32 *)fast;

    for (l = 0; l < 16; l++)
        cnt[l] = 0;
    for (i = 0; i < n; i++)
        cnt[len[i]]++;
    cnt[0] = 0;
    offs[1] = 0;
    for (l = 1; l < 15; l++)
        offs[l + 1] = offs[l] + cnt[l];
    for (i = 0; i < n; i++)
        if (len[i])
            sym[offs[len[i]]++] = i;
    for (i = 0; i < (fsz >> 1); i++)
        fw[i] = 0;
    code = 0;
    k = 0;
    for (l = 1; l <= fb; l++) {
        int j, step = 1 << l, c = cnt[l];
        for (j = 0; j < c; j++, code++) {
            int r = rev_bits(code, l);
            u16 val = (u16)((l << 9) | sym[k++]);
            for (; r < fsz; r += step)
                fast[r] = val;
        }
        code <<= 1;
    }
    if (lsub) {
        u8 *maxe = sm.lens;
        int code9 = code, k9 = k, sub_used = 0;
        for (i = 0; i < 64; i++)
            ((u32 *)maxe)[i] = 0;
        for (l = 9; l <= 15; l++) {
            int j, ex = l - 8, c = cnt[l];
            for (j = 0; j < c; j++, code++)
                maxe[rev_bits(code >> ex, 8)] = (u8)ex;
            code <<= 1;
        }
        for (i = 0; i < 256; i++) {
            int sb = maxe[i];
            if (sb) {
                int sz = 1 << sb, j;
                fast[i] = (u16)(0x8000u | (sb << 12) | sub_used);
                for (j = 0; j < sz; j++)
                    lsub[sub_used + j] = 0;
                sub_used += sz;
            }
        }
        code = code9;
        k = k9;
        for (l = 9; l <= 15; l++) {
            int j, ex = l - 8, step = 1 << ex, mask = step - 1, c = cnt[l];
            for (j = 0; j < c; j++, code++) {
                int p = rev_bits(code >> ex, 8);
                u16 fe = fast[p];
                int soff = fe & 0x0FFF;
                int ssz = 1 << ((fe >> 12) & 7);
                int r = rev_bits(code & mask, ex);
                u16 val = (u16)((l << 9) | sym[k++]);
                for (; r < ssz; r += step)
                    lsub[soff + r] = val;
            }
            code <<= 1;
        }
    }
}

#ifdef HOST_TEST
/* Code longer than the direct table: bit by bit. bb holds >= 16 bits.
 * Returns len << 16 | sym, or -1. */
static int slow(u32 bb, const u16 *cnt, const u16 *sym)
{
    int l, code = 0, first = 0, index = 0;
    for (l = 1; l < 16; l++) {
        int c;
        code |= bb & 1;
        bb >>= 1;
        c = cnt[l];
        if (code - first < c)
            return (l << 16) | sym[index + code - first];
        index += c;
        first += c;
        first <<= 1;
        code <<= 1;
    }
    return -1;
}

#define DECODE(s, fast, fb, cnt, sym) do {                       \
        int e_ = (fast)[bb & ((1 << (fb)) - 1)];                 \
        if (e_) {                                                \
            DROP(e_ >> 9);                                       \
            s = e_ & 511;                                        \
        } else {                                                 \
            e_ = slow(bb, cnt, sym);                             \
            if (e_ < 0)                                          \
                return -1;                                       \
            DROP(e_ >> 16);                                      \
            s = e_ & 0xFFFF;                                     \
        }                                                        \
    } while (0)
#else
#define DECODE(s, fast, fb, cnt, sym) do {                       \
        int e_ = (fast)[bb & ((1 << (fb)) - 1)];                 \
        if (!e_)                                                 \
            return -1;                                           \
        DROP(e_ >> 9);                                           \
        s = e_ & 511;                                            \
    } while (0)
#endif

#define CHECK() do { if (in >= lim) lim = in_more(in); } while (0)

int inflate(u8 *out, const u8 *in, const u8 *lim, const Tabs *tb)
{
    u16 *lfast = tb->lfast, *dfast = tb->dfast, *lsym = tb->lsym;
    int LFB = tb->lfb, DFB = tb->dfb;
    u8 *start = out;
    u32 bb = 0;
    int bc = 0, final;

    do {
        int type;
        CHECK();
        REFILL();
        final = bb & 1;
        type = (bb >> 1) & 3;
        DROP(3);
        if (type == 0) {
            u32 len;
            DROP(bc & 7);
            REFILL();
            len = bb & 0xFFFF;
            DROP(16);
            REFILL();
            DROP(16);
            in -= bc >> 3;
            bb = 0;
            bc = 0;
            while (len) {
                u32 k;
                CHECK();
                k = lim - in;
                if (k > len)
                    k = len;
                len -= k;
                while (k--)
                    *out++ = *in++;
            }
            if ((u32)in & 1) {
                bb = *in++;
                bc = 8;
            }
            continue;
        }
        if (type == 1) {
            int i;
            for (i = 0; i < 288; i++)
                sm.lens[i] = i < 144 ? 8 : i < 256 ? 9 : i < 280 ? 7 : 8;
            for (i = 0; i < 30; i++)
                sm.lens[288 + i] = 5;
            build(sm.lens, 288, lfast, LFB, sm.lcnt, lsym, tb->lsub);
            build(sm.lens + 288, 30, dfast, DFB, sm.dcnt, sm.dsym, 0);
        } else if (type == 2) {
            int hlit, hdist, hclen, i, n;
            REFILL();
            hlit = (bb & 31) + 257;
            hdist = ((bb >> 5) & 31) + 1;
            hclen = ((bb >> 10) & 15) + 4;
            DROP(14);
            for (i = 0; i < 19; i++)
                sm.lens[i] = 0;
            for (i = 0; i < hclen; i++) {
                CHECK();
                REFILL();
                sm.lens[clorder[i]] = bb & 7;
                DROP(3);
            }
            build(sm.lens, 19, lfast, 7, sm.lcnt, lsym, 0);
            n = hlit + hdist;
            for (i = 0; i < n;) {
                int s, r, v;
                CHECK();
                REFILL();
                DECODE(s, lfast, 7, sm.lcnt, lsym);
                if (s < 16) {
                    sm.lens[i++] = s;
                    continue;
                }
                REFILL();
                if (s == 16) {
                    if (!i)
                        return -1;
                    v = sm.lens[i - 1];
                    r = 3 + (bb & 3);
                    DROP(2);
                } else if (s == 17) {
                    v = 0;
                    r = 3 + (bb & 7);
                    DROP(3);
                } else {
                    v = 0;
                    r = 11 + (bb & 127);
                    DROP(7);
                }
                if (i + r > n)
                    return -1;
                while (r--)
                    sm.lens[i++] = v;
            }
            build(sm.lens, hlit, lfast, LFB, sm.lcnt, lsym, tb->lsub);
            build(sm.lens + hlit, hdist, dfast, DFB, sm.dcnt, sm.dsym, 0);
        } else {
            return -1;
        }
#ifndef HOST_TEST
        {
            InfState ist;
            ist.out = out;
            ist.in = in;
            ist.lim = lim;
            ist.bb = bb;
            ist.bc = bc;
            ist.lsym = tb->lsub;
            if (inflate_block_asm(&ist) < 0)
                return -1;
            out = ist.out;
            in = ist.in;
            lim = ist.lim;
            bb = ist.bb;
            bc = ist.bc;
            continue;
        }
#else
        for (;;) {
            int s;
            CHECK();
            REFILL();
            DECODE(s, lfast, LFB, sm.lcnt, lsym);
            if (s < 256) {
                *out++ = s;
                continue;
            }
            if (s == 256)
                break;
            {
                int len, ds, dist, x;
                const u8 *from;
                s -= 257;
                if (s >= 29)
                    return -1;
                REFILL();
                x = lext[s];
                len = lbase[s] + (bb & ((1 << x) - 1));
                DROP(x);
                REFILL();
                DECODE(ds, dfast, DFB, sm.dcnt, sm.dsym);
                if (ds >= 30)
                    return -1;
                REFILL();
                x = dext[ds];
                dist = dbase[ds] + (bb & ((1 << x) - 1));
                DROP(x);
                from = out - dist;
                while (len--)
                    *out++ = *from++;
            }
        }
#endif
    } while (!final);
    return out - start;
}
