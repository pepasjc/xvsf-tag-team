/* The MvC builder's hot loops in C (the twin of builder/xvb/ckernels/xvk.c for builder/mvcb): one source, built twice -
 *   native  (gcc, C:/w64devkit):        work/ckernels/mvk.dll, called from Python with ctypes
 *   browser (clang --target=wasm32):    patcher/src/mvk.wasm, called through patcher/src/xvk_wasm.js (XVKC.create)
 * Line by line the Python reference (builder/mvcb/codecs.py, games/mvc/tools/codec2/dsr.py, games/mvc/tools/l2/g2pack.py
 * stay the reference and the fallback; tests/test_mvc_ckernels.py compares the bytes).  No libc: scratch memory comes
 * from the caller.  A kernel that meets input the Python code would reject (index past the data) returns -1 and the
 * caller runs the Python code instead, which raises as before.
 */
#include <stdint.h>
typedef int32_t i32; typedef uint8_t u8; typedef int64_t i64; typedef uint32_t u32; typedef uint16_t u16;

#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#elif defined(__wasm__)
#define EXPORT __attribute__((visibility("default")))
#else
#define EXPORT
#endif

/* ---------------------------------------------------------------- stock RLE: bytes the decoder writes (codecs.rle_written)
 * per tile i: out[ooff[i] ..] = written bytes (n + overrun, at most n + 17), wlen[i] = their count, used[i] = stream bytes.
 * -> 0, or -1 (a read past the data: Python raises there) */
EXPORT i32 mvk_rle_written(const u8 *s, i32 slen, const i32 *offs, const i32 *ns, i32 cnt, u8 *out, const i32 *ooff, i32 *wlen, i32 *used) {
    for (i32 i = 0; i < cnt; i++) {
        i32 p = offs[i], n = ns[i], k = 0, extra = 0; u8 *o = out + ooff[i];
        if (p < 0) return -1;
        while (k < n) {
            if (p >= slen) return -1;
            i32 b = s[p++];
            if (b & 0xF0) {
                u8 v = (u8)((b & 15) * 0x11); i32 c = (b >> 4) + 1;
                for (i32 j = 0; j < c; j++) o[k++] = v;
                extra = 0;
            } else {
                i32 c = (b & 15) + 1;
                for (i32 j = 0; j < c && p + j < slen; j++) o[k++] = s[p + j];   /* (a slice: shorter at the end) */
                p += c; extra = c & 1;
            }
        }
        if (extra) { if (p >= slen) return -1; o[k++] = s[p]; }
        wlen[i] = k; used[i] = p - offs[i];
    }
    return 0;
}

/* ---------------------------------------------------------------- DSM1 model: code lengths from the decoder tables (codecs.dsm_model)
 * lens: K * NS bytes (zeroed by the caller) -> nlong, or -1 (a read past the data) */
static inline i32 rd16(const u8 *s, i32 slen, i32 p, i32 *ok) { if (p < 0 || p + 2 > slen) { *ok = 0; return 0; } return s[p] | s[p + 1] << 8; }

EXPORT i32 mvk_dsm_lens(const u8 *s0, i32 slen, i32 o_fb, i32 K, i32 NR, i32 NS, u8 *lens) {
    const i32 O_LUT = 76 + 4096, o_long = o_fb + K * 32;
    i32 nlong = 0, ok = 1;
    for (i32 t = 0; t < K; t++) {
        for (i32 w = 0; w < 4096; w++) {
            i32 e = rd16(s0, slen, O_LUT + 2 * (t * 64 + (w >> 6)), &ok);
            if ((e & 0xC000) == 0xC000) {
                i32 p = o_fb + (t << 5), sh = 5;
                for (;;) {
                    i32 lim = rd16(s0, slen, p, &ok);
                    if (!ok) return -1;
                    if (w < lim) break;
                    p += 4; sh--;
                    if (sh < -64) return -1;
                }
                i32 adj = rd16(s0, slen, p + 2, &ok); if (adj & 0x8000) adj -= 65536;
                i32 a = adj + ((w >> (sh < 0 ? 0 : sh)) << 1);
                if (sh < 0) return -1;                       /* (Python: a negative shift raises) */
                e = rd16(s0, slen, a, &ok);
                if (a < 0) return -1;
                i32 nl = (a - o_long) / 2 + 1;                /* (Python floor division: a >= o_long in a valid model) */
                if (a - o_long < 0 && ((a - o_long) & 1)) nl -= 1;
                if (nl > nlong) nlong = nl;
            }
            if (!ok) return -1;
            i32 l = e & 15, sy;
            if (e & 0x8000) {
                if (e & 0x1000) sy = 256 + 2 * NR;
                else if (e & 0x2000) sy = 256 + NR + ((e >> 4) & 0xFF);
                else sy = 256 + ((e >> 4) & 0xFF);
            } else sy = (e >> 4) & 0xFF;
            if (sy >= NS) return -1;
            lens[t * NS + sy] = (u8)l;
        }
    }
    return nlong;
}

/* ---------------------------------------------------------------- DSR1 (games/mvc/tools/codec2/dsr.py tile_decisions + rc_encode) */
static i32 dsr_decisions(const i32 *px, i32 H, i32 W, const i32 *nodes, const i32 *pairs, const i32 *jump, const i32 *cont,
                         const i32 *lp, const i32 *probs, i32 pstride, i32 *outp, u8 *outb) {
    i32 k = 0, f[8];
#define P(yy, xx) px[(yy) * W + (xx)]
    for (i32 y = 0; y < H; y++) {
        i32 inrun = 0, pos = 0;
        for (i32 x = 0; x < W; x++) {
            f[0] = x > 0 ? P(y, x - 1) : 15;
            f[1] = y > 0 ? P(y - 1, x) : 15;
            f[2] = (y > 0 && x > 0) ? P(y - 1, x - 1) : 15;
            f[3] = (y > 0 && x + 1 < W) ? P(y - 1, x + 1) : 15;
            f[4] = x > 1 ? P(y, x - 2) : 15;
            f[5] = y > 1 ? P(y - 2, x) : 15;
            f[6] = (y > 0 && x > 1) ? P(y - 1, x - 2) : 15;
            f[7] = (y > 0 && x + 2 < W) ? P(y - 1, x + 2) : 15;
            i32 s = P(y, x), known;
            if (inrun) {
                i32 c = (f[1] == f[2] ? 1 : 0) | (f[3] == f[1] ? 2 : 0) | (f[1] != 15 ? 4 : 0) | (pos << 3) |
                        (f[7] == f[3] ? 32 : 0) | (f[5] == f[1] ? 64 : 0) |
                        (((y > 1 && x + 1 < W) ? P(y - 2, x + 1) : 15) == f[3] ? 128 : 0);
                if (s == f[1]) { outp[k] = cont[c]; outb[k] = 1; k++; pos = pos + 1 < 3 ? pos + 1 : 3; continue; }
                outp[k] = cont[c]; outb[k] = 0; k++;
                inrun = 0; known = 1;
            } else known = 0;
            i32 i = jump[f[0] * 16 + f[1]], nd;
            for (;;) {
                nd = nodes[i];
                if (nd & 0x8000) break;
                i32 t = nd & 0xFF, r;
                if (t < 40) { i32 n = t / 5, kk = t % 5; r = kk < 4 ? ((f[n] >> kk) & 1) : (f[n] == 15); }
                else r = f[pairs[(t - 40) * 2]] == f[pairs[(t - 40) * 2 + 1]];
                i = r ? (i32)((u32)nd >> 16) : i + 1;
            }
            i32 lf = nd & 0x7FFF;
            if (!known) {
                outp[k] = probs[lf * pstride];
                if (s == f[1]) { outb[k] = 1; k++; inrun = 1; pos = 0; continue; }
                outb[k] = 0; k++;
            }
            if (f[0] != f[1]) {
                outp[k] = lp[lf];
                if (s == f[0]) { outb[k] = 1; k++; continue; }
                outb[k] = 0; k++;
            }
            i32 idx = 1;
            for (i32 sh = 3; sh >= 0; sh--) { i32 b = (s >> sh) & 1; outp[k] = probs[lf * pstride + idx]; outb[k] = (u8)b; k++; idx = idx * 2 + b; }
        }
    }
#undef P
    return k;
}

static i32 dsr_rc(const i32 *ps, const u8 *bs, i32 n, u8 *out) {
    i64 low = 0, rng = 0xFFFFFFFFLL, cache = 0, csize = 1; i32 o = 0;
    for (i32 i = 0; i < n + 5; i++) {
        i32 nsh;
        if (i < n) {
            i64 bound = (rng >> 8) * (i64)ps[i];
            if (bs[i] == 0) rng = bound; else { low += bound; rng -= bound; }
            nsh = 0;
            while (rng < (1LL << 24)) { rng = (rng << 8) & 0xFFFFFFFFLL; nsh++; }
        } else nsh = 1;
        for (i32 q = 0; q < nsh; q++) {
            if (low < 0xFF000000LL || low >= (1LL << 32)) {
                i64 carry = low >> 32, temp = cache;
                for (;;) {
                    out[o++] = (u8)((temp + carry) & 0xFF); temp = 0xFF;
                    csize--;
                    if (csize == 0) break;
                }
                cache = (low >> 24) & 0xFF;
            }
            csize++;
            low = (low & 0x00FFFFFFLL) << 8;
        }
    }
    return o;
}

/* every tile of a batch (codecs.dsr_emit): raw[roff[i] ..] = the tile's n bytes (n = wb * h, two pixels per byte, low
 * nibble first); stream = wb, then the range coder bytes without the leading 0.  out[ooff[i] ..], ooff[cnt] = end.
 * Scratch: px int32 (max tile * 2), ps int32 and bs u8 (max tile * 16 + 64), ob u8 (max tile * 4 + 80).
 * -> total bytes, or -1 (a stream not starting with 0: the Python code asserts) */
EXPORT i32 mvk_dsr_emit(const u8 *raw, const i32 *roff, const i32 *wbs, const i32 *ns, i32 cnt, const i32 *nodes, const i32 *pairs,
                        const i32 *jump, const i32 *cont, const i32 *lp, const i32 *probs, i32 pstride, u8 *out, i32 *ooff,
                        i32 *px, i32 *ps, u8 *bs, u8 *ob) {
    i32 o = 0;
    for (i32 i = 0; i < cnt; i++) {
        i32 wb = wbs[i], n = ns[i], h = n / wb, W = wb * 2;
        const u8 *a = raw + roff[i];
        for (i32 j = 0; j < h * wb; j++) { px[2 * j] = a[j] & 15; px[2 * j + 1] = a[j] >> 4; }
        i32 nd = dsr_decisions(px, h, W, nodes, pairs, jump, cont, lp, probs, pstride, ps, bs);
        i32 nb = dsr_rc(ps, bs, nd, ob);
        if (nb < 1 || ob[0] != 0) return -1;
        ooff[i] = o;
        out[o++] = (u8)wb;
        for (i32 j = 1; j < nb; j++) out[o++] = ob[j];
    }
    ooff[cnt] = o;
    return o;
}

/* ---------------------------------------------------------------- G2 frame-group section (games/mvc/tools/l2/g2pack.py pack)
 * sec1 (n1 bytes), starts (ns offsets, or ns < 0: the sequential parse) -> the G2 section in out (cap bytes), its
 * length; -1 where the Python code would raise or meet a case this port does not take (the caller then runs it).
 * goff: scratch int32, (n1 / 6 + 2) or ns entries.  Counter.most_common order: count descending, then first seen. */
static inline i32 bget(const u8 *d, i32 n, i32 p) { return (p >= 0 && p < n) ? d[p] : 0; }
static inline i32 part_size(const u8 *d, i32 n, i32 q) {
    i32 v = bget(d, n, q + 1) | bget(d, n, q + 2) << 8, xm = (v >> 12) & 3, ym = v >> 14;
    return 6 + (xm == 3) + (ym == 3);
}
typedef struct { i32 fl, xm, ym, tile, b3, xr, yr; } Fields;
static inline void fields_at(const u8 *d, i32 q, Fields *f) {
    i32 v = d[q + 1] | d[q + 2] << 8; f->fl = d[q]; f->xm = (v >> 12) & 3; f->ym = v >> 14; f->tile = v & 0xFFF; f->b3 = d[q + 3];
    i32 r = q + 4;
    if (f->xm == 3) { f->xr = d[r] | d[r + 1] << 8; r += 2; } else { f->xr = d[r]; r += 1; }
    f->yr = f->ym == 3 ? (d[r] | d[r + 1] << 8) : d[r];
}
typedef struct { i32 cnt[8192]; i32 seq[8192]; i32 next; } Ctr;
static void ctr_add(Ctr *c, i32 k) { if (!c->cnt[k]) c->seq[k] = c->next++; c->cnt[k]++; }
/* the top n keys (most_common(n)) -> count of keys written to top[] */
static i32 ctr_top(const Ctr *c, i32 K, i32 n, i32 *top) {
    i32 m = 0;
    for (i32 j = 0; j < n; j++) {
        i32 best = -1;
        for (i32 k = 0; k < K; k++) {
            if (!c->cnt[k]) continue;
            i32 used = 0; for (i32 q = 0; q < m; q++) if (top[q] == k) { used = 1; break; }
            if (used) continue;
            if (best < 0 || c->cnt[k] > c->cnt[best] || (c->cnt[k] == c->cnt[best] && c->seq[k] < c->seq[best])) best = k;
        }
        if (best < 0) break;
        top[m++] = best;
    }
    return m;
}
typedef struct { u8 *o; i32 cap, n; i32 bits; u32 acc; i32 nacc; } Out;
static inline void put8(Out *w, i32 v) { if (w->n < w->cap) w->o[w->n] = (u8)v; w->n++; }
static inline void bput(Out *w, u32 val, i32 nb) {            /* Bits.put: LSB first */
    w->acc |= val << w->nacc; w->nacc += nb; w->bits += nb;
    while (w->nacc >= 8) { put8(w, w->acc & 0xFF); w->acc >>= 8; w->nacc -= 8; }
}
static inline void bflush(Out *w) { if (w->nacc > 0) put8(w, w->acc & 0xFF); w->acc = 0; w->nacc = 0; w->bits = 0; }

#define NA 7
#define ND 7
#define NB 31
EXPORT i32 mvk_g2_pack(const u8 *s, i32 n1, const i32 *starts, i32 ns, u8 *out, i32 cap, i32 *goff, u8 *work) {
    /* work: 5 counters (5 * sizeof(Ctr)) + a body buffer (65536 + 64) */
    Ctr *cA = (Ctr *)work, *cD = cA + 1, *cB = cA + 2, *cX = cA + 3, *cY = cA + 4;
    u8 *body = (u8 *)(cA + 5);
    for (i32 i = 0; i < (i32)(5 * sizeof(Ctr) / 4); i++) ((i32 *)work)[i] = 0;
    i32 ng = 0, tail = n1;
    if (ns >= 0) {
        for (i32 g = 0; g < ns; g++) {
            i32 p = starts[g];
            if (p < 0 || p + 6 > n1) return -1;
            i32 n = s[p] | s[p + 1] << 8, q = p + 6;
            for (i32 k = 0; k < n; k++) q += part_size(s, n1, q);
            if (q > n1) return -1;                              /* (Python: a short record) */
            goff[ng++] = p;
        }
        tail = n1;                                              /* (no tail) */
    } else {
        i32 p = 0;
        while (p + 6 <= n1) {
            i32 n = s[p] | s[p + 1] << 8, q = p + 6;
            for (i32 k = 0; k < n; k++) q += part_size(s, n1, q);
            if (q > n1) break;
            goff[ng++] = p; p = q;
        }
        tail = p;
    }
    i32 tlen = ns >= 0 ? 0 : n1 - tail;
    /* counts */
    for (i32 g = 0; g < ng; g++) {
        i32 p = goff[g], n = s[p] | s[p + 1] << 8, q = p + 6, pt = 0; Fields f;
        for (i32 k = 0; k < n; k++) {
            fields_at(s, q, &f); q += part_size(s, n1, q);
            ctr_add(cA, f.fl * 16 + (f.xm | f.ym << 2));
            if (f.tile - pt != 1) ctr_add(cD, f.tile - pt + 4096);
            ctr_add(cB, f.b3);
            if (f.xm != 3) ctr_add(cX, f.xr);
            if (f.ym != 3) ctr_add(cY, f.yr);
            pt = f.tile;
        }
    }
    i32 A[NA], DT[ND], B3[NB], X[NB], Y[NB], t[NB];
    i32 nA = ctr_top(cA, 4096, NA, t);
    for (i32 i = 0; i < NA; i++) A[i] = i < nA ? t[i] : 0;
    i32 nD = ctr_top(cD, 8192, ND, t);
    for (i32 i = 0; i < ND; i++) DT[i] = i < nD ? t[i] - 4096 : 0x7fff;
    i32 nB = ctr_top(cB, 256, NB, t); for (i32 i = 0; i < NB; i++) B3[i] = i < nB ? t[i] : 0;
    i32 nX = ctr_top(cX, 256, NB, t); for (i32 i = 0; i < NB; i++) X[i] = i < nX ? t[i] : 0;
    i32 nY = ctr_top(cY, 256, NB, t); for (i32 i = 0; i < NB; i++) Y[i] = i < nY ? t[i] : 0;
    /* indexes (iA: the last index of a key, as the dict comprehension; the others: real entries only) */
    static i32 iA[4096], iD[8192], iB[256], iX[256], iY[256];
    for (i32 i = 0; i < 4096; i++) iA[i] = -1;
    for (i32 i = 0; i < 8192; i++) iD[i] = -1;
    for (i32 i = 0; i < 256; i++) iB[i] = iX[i] = iY[i] = -1;
    for (i32 i = 0; i < NA; i++) iA[A[i]] = i;
    for (i32 i = 0; i < nD; i++) iD[DT[i] + 4096] = i;
    for (i32 i = 0; i < nB; i++) iB[B3[i]] = i;
    for (i32 i = 0; i < nX; i++) iX[X[i]] = i;
    for (i32 i = 0; i < nY; i++) iY[Y[i]] = i;
    /* layout: header 16, tab 122, anchors, streams, tail */
    i32 nanch = (ng + 15) / 16, o_anch = 16 + 122, o_str = o_anch + 4 * nanch;
    Out w = { out, cap, 0, 0, 0, 0 };
    w.n = o_str;                                                 /* streams first, the head after */
    i32 ai = 0;
    for (i32 g = 0; g < ng; g++) {
        i32 off = goff[g], n = s[off] | s[off + 1] << 8, q = off + 6, pt = 0, rsum = 0; Fields f;
        if (g % 16 == 0) {
            i32 sl = w.n - o_str;
            if (off > 0xFFFF || sl > 0xFFFF) return -1;
            i32 a = o_anch + 4 * ai++;
            if (a + 4 > cap) return -1;
            out[a] = off & 0xFF; out[a + 1] = off >> 8; out[a + 2] = sl & 0xFF; out[a + 3] = sl >> 8;
        }
        if (n >= 256) return -1;
        Out b = { body, 65536, 0, 0, 0, 0 };
        if (n < 127) put8(&b, n); else { put8(&b, 127); put8(&b, n); }
        for (i32 k = 0; k < 4; k++) put8(&b, s[off + 2 + k]);
        for (i32 k = 0; k < n; k++) {
            i32 sz = part_size(s, n1, q);
            fields_at(s, q, &f); q += sz; rsum += sz;
            i32 m = f.xm | f.ym << 2, ka = f.fl * 16 + m;
            if (iA[ka] >= 0) bput(&b, iA[ka], 3);
            else { bput(&b, 7, 3); bput(&b, f.fl, 8); bput(&b, f.xm, 2); bput(&b, f.ym, 2); }
            i32 d = f.tile - pt;
            if (d == 1) bput(&b, 0, 1);
            else if (iD[d + 4096] >= 0) { bput(&b, 1, 1); bput(&b, iD[d + 4096], 3); }
            else { bput(&b, 1, 1); bput(&b, 7, 3); bput(&b, f.tile, 12); }
            i32 vals[3] = { f.b3, f.xr, f.yr }, modes[3] = { 0, f.xm, f.ym }; const i32 *idx[3] = { iB, iX, iY };
            for (i32 j = 0; j < 3; j++) {
                if (modes[j] == 3) bput(&b, vals[j], 16);
                else if (idx[j][vals[j]] >= 0) bput(&b, idx[j][vals[j]], 5);
                else { bput(&b, 31, 5); bput(&b, vals[j], 8); }
            }
            pt = f.tile;
        }
        bflush(&b);
        if (b.n > 65536) return -1;
        i32 span = g + 1 < ng ? goff[g + 1] - off : 6 + rsum;
        if (span < 6 + rsum) return -1;
        if (b.n < 255) put8(&w, b.n); else { put8(&w, 255); put8(&w, b.n & 0xFF); put8(&w, b.n >> 8); }
        if (span - 6 < 255) put8(&w, span - 6);
        else { if (span > 0xFFFF) return -1; put8(&w, 255); put8(&w, span & 0xFF); put8(&w, span >> 8); }
        for (i32 j = 0; j < b.n; j++) put8(&w, body[j]);
    }
    i32 slen = w.n - o_str;
    if (o_str + slen >= 0x10000) return -1;
    if (n1 > 0xFFFF || ng > 0xFFFF || tlen > 0xFFFF) return -1;
    for (i32 j = 0; j < tlen; j++) put8(&w, s[tail + j]);
    while (w.n % 4) put8(&w, 0);
    if (w.n > cap) return -1;
    /* head: magic, sizes, offsets; tab */
    u8 *h = out;
    h[0] = 'G'; h[1] = '2'; h[2] = 'P'; h[3] = 'K';
    i32 hv[6] = { n1, ng, o_anch, o_str, tlen, 0 };
    for (i32 j = 0; j < 6; j++) { h[4 + 2 * j] = hv[j] & 0xFF; h[5 + 2 * j] = (hv[j] >> 8) & 0xFF; }
    u8 *tb = out + 16;
    for (i32 i = 0; i < NA; i++) { tb[2 * i] = (u8)(A[i] >> 4); tb[2 * i + 1] = (u8)(A[i] & 15); }
    for (i32 i = 0; i < ND; i++) { tb[14 + 2 * i] = DT[i] & 0xFF; tb[15 + 2 * i] = (DT[i] >> 8) & 0xFF; }
    for (i32 i = 0; i < NB; i++) { tb[28 + i] = (u8)B3[i]; tb[59 + i] = (u8)X[i]; tb[90 + i] = (u8)Y[i]; }
    tb[121] = 0;
    return w.n;
}

/* ---------------------------------------------------------------- SPU playback model (games/mvc/tools/snd/sndhq.py play_pcm)
 * x: the pcm with 3 zeros before and 1 after (len n + 4), G: the 512 gaussian table, out: nout values (int32) */
EXPORT i32 mvk_play_pcm(const i32 *x, i32 n, i32 step, const i32 *G, i32 *out, i32 nout) {
    for (i32 j = 0; j < nout; j++) {
        i64 c = (i64)j * step;
        i64 p = c >> 12; i32 i = (i32)((c >> 4) & 0xff);
        i64 v = (((i64)G[0xff - i] * x[p]) >> 15) + (((i64)G[0x1ff - i] * x[p + 1]) >> 15) + (((i64)G[0x100 + i] * x[p + 2]) >> 15) + (((i64)G[i] * x[p + 3]) >> 15);
        out[j] = v < -32768 ? -32768 : v > 32767 ? 32767 : (i32)v;
    }
    (void)n;
    return 0;
}

/* ---------------------------------------------------------------- tiles the frame groups use (common/dsp/dsp.py DSP.groups:
 * the sequential parse, a group running past the section is left out) -> mask[4096] = 1 per tile used; returns the
 * parse end p (sec1_tail = n1 - p) */
EXPORT i32 mvk_used_tiles(const u8 *s, i32 n1, u8 *mask) {
    i32 p = 0;
    while (p + 6 <= n1) {
        i32 cnt = s[p] | s[p + 1] << 8, q = p + 6;
        for (i32 k = 0; k < cnt; k++) q += part_size(s, n1, q);
        if (q > n1) break;
        q = p + 6;
        for (i32 k = 0; k < cnt; k++) { mask[(bget(s, n1, q + 1) | bget(s, n1, q + 2) << 8) & 0xFFF] = 1; q += part_size(s, n1, q); }
        p = q;
    }
    return p;
}

/* ---------------------------------------------------------------- l1b greedy suffix / prefix merge (games/mvc/tools/sec3/l1b.py pack)
 * n strings (buf, lens) in `keep` order -> body = b"".join(keep) after the merge loop: repeatedly the pair (i, j), i != j,
 * in list order with the largest overlap k (first such pair on ties; k < min(len x, len y), x.endswith(y[:k])) becomes
 * x + y[k:] at the end of the list.  ids up to 2n: st/ln (2n), ov (4n*n, scratch), L (2n), pi (total length + 1).
 * arena (acap bytes) holds every string made (no reuse).  -> body length, -1: arena too small */
static i32 overlap(const u8 *x, i32 lx, const u8 *y, i32 ly, i32 *pi) {
    i32 m = lx < ly ? lx : ly;
    if (m <= 1) return 0;
    pi[0] = 0;
    for (i32 i = 1, k = 0; i < m; i++) {
        while (k && y[i] != y[k]) k = pi[k - 1];
        if (y[i] == y[k]) k++;
        pi[i] = k;
    }
    i32 k = 0;
    for (i32 i = lx - m; i < lx; i++) {                 /* (only the last m bytes of x can hold a prefix of y shorter than m) */
        while (k && (k == m || x[i] != y[k])) k = pi[k - 1];
        if (k < m && x[i] == y[k]) k++;
    }
    while (k >= m) k = k ? pi[k - 1] : 0;
    return k;
}

EXPORT i32 mvk_l1b_merge(const u8 *buf, const i32 *lens, i32 n, u8 *arena, i32 acap, i32 *st, i32 *ln, i32 *ov, i32 *L, i32 *pi, u8 *body) {
    i32 used = 0, N2 = 2 * n, nl = n, nid = n;
    for (i32 i = 0, o = 0; i < n; i++) {
        if (used + lens[i] > acap) return -1;
        for (i32 j = 0; j < lens[i]; j++) arena[used + j] = buf[o + j];
        st[i] = used; ln[i] = lens[i]; used += lens[i]; o += lens[i]; L[i] = i;
    }
    for (i32 i = 0; i < N2 * N2; i++) ov[i] = -1;
    for (;;) {
        i32 bk = 0, bi = -1, bj = -1;
        for (i32 i = 0; i < nl; i++)
            for (i32 j = 0; j < nl; j++) {
                if (i == j) continue;
                i32 a = L[i], b = L[j], *c = &ov[a * N2 + b];
                if (*c < 0) *c = overlap(arena + st[a], ln[a], arena + st[b], ln[b], pi);
                if (*c > bk) { bk = *c; bi = i; bj = j; }
            }
        if (!bk) break;
        i32 a = L[bi], b = L[bj], nlen = ln[a] + ln[b] - bk;
        if (nid >= N2) return -1;
        if (used + nlen > acap) return -1;
        for (i32 j = 0; j < ln[a]; j++) arena[used + j] = arena[st[a] + j];
        for (i32 j = bk; j < ln[b]; j++) arena[used + ln[a] + j - bk] = arena[st[b] + j];
        st[nid] = used; ln[nid] = nlen; used += nlen;
        i32 w = 0;
        for (i32 q = 0; q < nl; q++) if (q != bi && q != bj) L[w++] = L[q];
        L[w++] = nid++; nl = w;
    }
    i32 o = 0;
    for (i32 q = 0; q < nl; q++) { i32 id = L[q]; for (i32 j = 0; j < ln[id]; j++) body[o++] = arena[st[id] + j]; }
    return o;
}

/* ---------------------------------------------------------------- checker-form tiles (games/mvc/tools/speed5/chkform.py tiles)
 * per tile i (decoded raw bytes at raw[roff[i]], wb, h, flag, clen): out[i] = 1 when form_of finds a checker phase and
 * 2 * len(rle(filled)) < clen.  px / f: scratch int32 (max pixels), fb: u8 (max n) */
static i32 rle_len(const u8 *raw, i32 n) {
    i32 out = 0, i = 0;
    while (i < n) {
        i32 b = raw[i], j = i;
        if ((b >> 4) == (b & 15)) {
            while (j < n && raw[j] == b && j - i < 16) j++;
            if (j - i >= 2) { out += 1; i = j; continue; }
        }
        j = i;
        while (j < n && j - i < 16) {
            if ((raw[j] >> 4) == (raw[j] & 15) && j + 1 < n && raw[j + 1] == raw[j]) break;
            j++;
        }
        if (j == i) j = i + 1;
        out += 1 + (j - i); i = j;
    }
    return out;
}

EXPORT i32 mvk_chk_tiles(const u8 *raw, const i32 *roff, const i32 *wbs, const i32 *hs, const i32 *flags, const i32 *clens, i32 cnt,
                         u8 *out, i32 *px, u8 *fb) {
    for (i32 t = 0; t < cnt; t++) {
        out[t] = 0;
        i32 wb = wbs[t], h = hs[t], n = wb * h, W = 2 * wb;
        if (n < 64 || flags[t]) continue;
        const u8 *a = raw + roff[t];
        for (i32 k = 0; k < n; k++) { px[2 * k] = a[k] & 15; px[2 * k + 1] = a[k] >> 4; }
        for (i32 ph = 0; ph < 2; ph++) {
            i32 okm = 1, anyk = 0;
            for (i32 y = 0; y < h && okm; y++)
                for (i32 x = 0; x < W; x++) {
                    i32 v = px[y * W + x];
                    if (((y + x) & 1) == ph) { if (v != 15) anyk = 1; }
                    else if (v != 15) { okm = 0; break; }
                }
            if (!(okm && anyk)) continue;
            for (i32 y = 0; y < h; y++)
                for (i32 x = 0; x < W; x += 2) {
                    i32 v[2];
                    for (i32 e = 0; e < 2; e++) {
                        i32 xx = x + e, p = px[y * W + xx];
                        if (((y + xx) & 1) != ph) p = xx > 0 ? px[y * W + xx - 1] : px[y * W + 1];
                        v[e] = p;
                    }
                    fb[y * wb + x / 2] = (u8)(v[0] | (v[1] << 4));
                }
            if (2 * rle_len(fb, n) < clens[t]) out[t] = 1;
            break;                                       /* (form_of returns at the first phase that fits) */
        }
    }
    return 0;
}
