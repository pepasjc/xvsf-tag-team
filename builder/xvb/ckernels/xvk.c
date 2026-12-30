/* The sound encoders, LZ4 and the arcade frame tools in C: one source, built twice -
 *   native  (gcc, C:/w64devkit):        xvk.dll, called from Python with ctypes (builder/xvb/ckernels/__init__.py)
 *   browser (clang --target=wasm32):    xvk.wasm, called through patcher/src/xvk_wasm.js
 * The Python functions named above each part are the reference (tests/test_ckernels.py compares the bytes).  No libc: the
 * scratch arrays come from the caller, so the WebAssembly module needs no allocator of its own.
 *
 * Array types: u8 = uint8_t*, i32 = int32_t*, f64 = double*; every integer value fits 32 bits.
 */
#include <stdint.h>
typedef int32_t i32; typedef uint8_t u8; typedef int64_t i64; typedef uint32_t u32;

#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#elif defined(__wasm__)
#define EXPORT __attribute__((visibility("default")))
#else
#define EXPORT
#endif

/* ---------------------------------------------------------------- 1.2 sound: ADPCM (tools/snd/adpcm.py) */
/* The numba functions _decode_core, _encode_core (+ _greedy_err, _beam_block, _pack) and resample._resample_core,
 * in int64 like numba.  The beam and the pool keep their lists sorted while they insert (same result as the Python sort +
 * dedupe). */
static const i64 SF0[5] = {0, 60, 115, 98, 122}, SF1[5] = {0, 0, -52, -55, -60};

EXPORT i32 snd_decode(const u8 *b, i32 nblk, i32 s1_, i32 s2_, i32 *out) {
    i64 s1 = s1_, s2 = s2_;
    for (i32 k = 0; k < nblk; k++) {
        i32 o = k * 16; i64 hdr = b[o];
        i64 sh = hdr & 15; if (sh > 12) sh = 9;
        i64 f = (hdr >> 4) & 7; if (f > 4) f = 4;
        i64 f0 = SF0[f], f1 = SF1[f];
        for (i32 i = 0; i < 28; i++) {
            i64 n = ((i64)b[o + 2 + (i >> 1)] >> ((i & 1) * 4)) & 15;
            if (n >= 8) n -= 16;
            i64 s = ((n << 12) >> sh) + ((s1 * f0 + s2 * f1 + 32) >> 6);
            if (s > 32767) s = 32767; else if (s < -32768) s = -32768;
            s2 = s1; s1 = s;
            out[k * 28 + i] = (i32)s;
        }
    }
    return 0;
}

static i64 greedy_err(const i32 *x, i32 o, i64 s1, i64 s2, i64 f0, i64 f1, i64 sh, i64 most) {
    i64 qs = 12 - sh, step = (i64)1 << qs, half = step >> 1, err = 0;
    for (i32 i = 0; i < 28; i++) {
        i64 xi = x[o + i], pred = (s1 * f0 + s2 * f1 + 32) >> 6;
        i64 n = (xi - pred + half) >> qs;
        if (n > 7) n = 7; else if (n < -8) n = -8;
        i64 s = n * step + pred;
        if (s > 32767) s = 32767; else if (s < -32768) s = -32768;
        i64 e = xi - s;
        err += e * e;
        if (err >= most) return err;
        s2 = s1; s1 = s;
    }
    return err;
}

typedef struct {
    i64 *cs1, *cs2, *cerr, *ns1, *ns2, *nerr, *fin_s1, *fin_s2, *fin_err;
    i32 *cpar, *cnib, *ord, *bpar, *bnib, *fin_nib;
} Beam;

static i32 beam_block(const i32 *x, i32 o, i64 s1, i64 s2, i64 f0, i64 f1, i64 sh, i32 B, i32 R, i32 keep, i64 bound, Beam *W) {
    i64 qs = 12 - sh, step = (i64)1 << qs, half = step >> 1;
    i32 nb = 1;
    W->cs1[0] = s1; W->cs2[0] = s2; W->cerr[0] = 0;
    i64 *ns1 = W->ns1, *ns2 = W->ns2, *nerr = W->nerr; i32 *ord = W->ord;
    for (i32 i = 0; i < 28; i++) {
        i64 xi = x[o + i];
        i32 k = 0;
        for (i32 b = 0; b < nb; b++) {
            i64 p1 = W->cs1[b];
            i64 pred = (p1 * f0 + W->cs2[b] * f1 + 32) >> 6;
            i64 n0 = (xi - pred + half) >> qs;
            if (n0 > 7) n0 = 7; else if (n0 < -8) n0 = -8;
            i64 lo = n0 - R, hi = n0 + R;
            if (lo < -8) lo = -8;
            if (hi > 7) hi = 7;
            i64 base = W->cerr[b];
            for (i64 n = lo; n <= hi; n++) {
                i64 s = n * step + pred;
                if (s > 32767) s = 32767; else if (s < -32768) s = -32768;
                i64 e = xi - s, c = base + e * e;
                if (c >= bound || (k == B && c >= nerr[ord[B - 1]])) continue;
                i32 d = -1, sl, j;
                for (i32 q = 0; q < k; q++) if (ns1[q] == s && ns2[q] == p1) { d = q; break; }
                if (d >= 0) {
                    if (nerr[d] <= c) continue;
                    j = 0; while (ord[j] != d) j++;
                    for (; j < k - 1; j++) ord[j] = ord[j + 1];
                    k--; sl = d;
                } else if (k == B) { sl = ord[B - 1]; k--; }
                else sl = k;
                j = k;
                while (j > 0 && nerr[ord[j - 1]] > c) { ord[j] = ord[j - 1]; j--; }
                ord[j] = sl; ns1[sl] = s; ns2[sl] = p1; nerr[sl] = c; W->cpar[sl] = b; W->cnib[sl] = (i32)n;
                k++;
            }
        }
        for (i32 q = 0; q < k; q++) {
            i32 sl = ord[q];
            W->bpar[i * B + q] = W->cpar[sl]; W->bnib[i * B + q] = W->cnib[sl];
            W->cs1[q] = ns1[sl]; W->cs2[q] = ns2[sl]; W->cerr[q] = nerr[sl];
        }
        nb = k;
        if (!nb) return 0;
    }
    i32 nf = nb < keep ? nb : keep;
    for (i32 q = 0; q < nf; q++) {
        W->fin_s1[q] = W->cs1[q]; W->fin_s2[q] = W->cs2[q]; W->fin_err[q] = W->cerr[q];
        i32 p = q;
        for (i32 i = 27; i >= 0; i--) { W->fin_nib[q * 28 + i] = W->bnib[i * B + p]; p = W->bpar[i * B + p]; }
    }
    return nf;
}

static void *carve(u8 **w, i64 bytes) { void *p = *w; *w += (bytes + 7) & ~(i64)7; return p; }

/* bytes of `work` snd_encode needs */
EXPORT i32 snd_encode_work(i32 nblk, i32 K, i32 M, i32 B, i32 R) {
    i64 P = (i64)K * M * K, n = 0;
    n += 9 * ((i64)8 * (B + K) + 8);                  /* the i64 arrays (generous) */
    n += 8 * ((i64)B * (2 * R + 1) + 8) * 3 + 2 * ((i64)28 * B * 4 + 8) + ((i64)K * 28 * 4 + 8);
    n += (i64)M * 12 + 16;
    n += P * (8 + 8 + 8 + 4 + 4 + 28 * 4 + 4) + 64;
    n += (i64)K * 24 + 32;
    n += (i64)nblk * K * (4 + 4 + 28) + 64;
    return (i32)n;
}

EXPORT i32 snd_encode(const i32 *x, i32 nblk, i32 s1, i32 s2, i32 K, i32 M, i32 B, i32 R, u8 *out, u8 *work) {
    i32 NC = B * (2 * R + 1);
    Beam W;
    W.cs1 = carve(&work, 8 * B); W.cs2 = carve(&work, 8 * B); W.cerr = carve(&work, 8 * B);
    W.ns1 = carve(&work, 8 * B); W.ns2 = carve(&work, 8 * B); W.nerr = carve(&work, 8 * B);
    W.cpar = carve(&work, 4 * NC); W.cnib = carve(&work, 4 * NC); W.ord = carve(&work, 4 * NC);
    W.bpar = carve(&work, 4 * 28 * B); W.bnib = carve(&work, 4 * 28 * B);
    W.fin_s1 = carve(&work, 8 * K); W.fin_s2 = carve(&work, 8 * K); W.fin_err = carve(&work, 8 * K);
    W.fin_nib = carve(&work, 4 * 28 * K);
    i64 *cerr_c = carve(&work, 8 * M); i32 *cidx_c = carve(&work, 4 * M);
    i64 P = (i64)K * M * K;
    i64 *pcost = carve(&work, 8 * P), *ps1_ = carve(&work, 8 * P), *ps2_ = carve(&work, 8 * P);
    i32 *ppar = carve(&work, 4 * P), *pcombo = carve(&work, 4 * P), *pnib = carve(&work, 4 * 28 * P), *porder = carve(&work, 4 * P);
    i64 *ks1 = carve(&work, 8 * K), *ks2 = carve(&work, 8 * K), *kerr = carve(&work, 8 * K);
    i32 *bt_par = carve(&work, 4 * (i64)nblk * K), *bt_combo = carve(&work, 4 * (i64)nblk * K);
    signed char *bt_nib = carve(&work, (i64)nblk * K * 28);
    i32 nk = 1;
    ks1[0] = s1; ks2[0] = s2; kerr[0] = 0;
    for (i32 blk = 0; blk < nblk; blk++) {
        i32 o = blk * 28, npool = 0, k = 0;        /* porder[0..k): the K best different end states so far */
        for (i32 p = 0; p < nk; p++) {
            i32 nm = 0;
            for (i32 combo = 0; combo < 65; combo++) {
                i32 f = combo / 13, sh = combo - f * 13, j;
                i64 e = greedy_err(x, o, ks1[p], ks2[p], SF0[f], SF1[f], sh, nm < M ? INT64_MAX : cerr_c[M - 1]);
                if (nm < M) { j = nm; nm++; }
                else if (e < cerr_c[M - 1]) j = M - 1;
                else continue;
                while (j > 0 && cerr_c[j - 1] > e) { cerr_c[j] = cerr_c[j - 1]; cidx_c[j] = cidx_c[j - 1]; j--; }
                cerr_c[j] = e; cidx_c[j] = combo;
            }
            for (i32 m = 0; m < nm; m++) {
                i32 combo = cidx_c[m], f = combo / 13, sh = combo - f * 13;
                /* costs only grow: what reaches the K-th best cannot come in any more */
                i64 bound = k == K ? pcost[porder[K - 1]] - kerr[p] : INT64_MAX;
                i32 nf = beam_block(x, o, ks1[p], ks2[p], SF0[f], SF1[f], sh, B, R, K, bound, &W);
                for (i32 q = 0; q < nf; q++) {
                    pcost[npool] = kerr[p] + W.fin_err[q];
                    ps1_[npool] = W.fin_s1[q]; ps2_[npool] = W.fin_s2[q]; ppar[npool] = p; pcombo[npool] = combo;
                    for (i32 i = 0; i < 28; i++) pnib[npool * 28 + i] = W.fin_nib[q * 28 + i];
                    i32 c = npool++;
                    i64 v = pcost[c], a1 = ps1_[c], a2 = ps2_[c];
                    if (k == K && v >= pcost[porder[K - 1]]) continue;
                    i32 d = -1;
                    for (i32 q = 0; q < k; q++) { i32 u = porder[q]; if (ps1_[u] == a1 && ps2_[u] == a2) { d = q; break; } }
                    if (d >= 0) {
                        if (pcost[porder[d]] <= v) continue;
                        for (i32 q = d; q < k - 1; q++) porder[q] = porder[q + 1];
                        k--;
                    }
                    if (k == K) k--;
                    i32 j = k;
                    while (j > 0 && pcost[porder[j - 1]] > v) { porder[j] = porder[j - 1]; j--; }
                    porder[j] = c; k++;
                }
            }
        }
        for (i32 q = 0; q < k; q++) {
            i32 c = porder[q];
            bt_par[blk * K + q] = ppar[c]; bt_combo[blk * K + q] = pcombo[c];
            for (i32 i = 0; i < 28; i++) bt_nib[((i64)blk * K + q) * 28 + i] = (signed char)pnib[c * 28 + i];
            ks1[q] = ps1_[c]; ks2[q] = ps2_[c]; kerr[q] = pcost[c];
        }
        nk = k;
    }
    i32 p = 0;
    for (i32 blk = nblk - 1; blk >= 0; blk--) {
        i32 combo = bt_combo[blk * K + p], f = combo / 13, sh = combo - f * 13, o = blk * 16;
        const signed char *nib = bt_nib + ((i64)blk * K + p) * 28;
        out[o] = (u8)((f << 4) | sh); out[o + 1] = 0;
        for (i32 j = 0; j < 14; j++) out[o + 2 + j] = (u8)((nib[2 * j] & 15) | ((nib[2 * j + 1] & 15) << 4));
        p = bt_par[blk * K + p];
    }
    return 0;
}

static i64 floordiv(i64 a, i64 b) { i64 q = a / b; if ((a % b != 0) && ((a < 0) != (b < 0))) q--; return q; }

/* resample._resample_core; num, den, D up to 2**36: passed as two 32-bit halves (lo, hi) */
EXPORT i32 snd_resample(const i32 *x, i32 n, u32 num_lo, i32 num_hi, u32 den_lo, i32 den_hi, u32 D_lo, i32 D_hi, i32 nout,
                        const i32 *H, i32 NTAB, i32 P, i32 *out) {
    i64 num = ((i64)num_hi << 32) | num_lo, den = ((i64)den_hi << 32) | den_lo, D = ((i64)D_hi << 32) | D_lo;
    i64 inv = ((i64)1 << 47) / D;
    i64 dq = den / num, dr = den - dq * num;
    i64 tq = (num * P) / D, tr = num * P - tq * D;
    i64 ip = 0, fr = 0;
    for (i32 j = 0; j < nout; j++) {
        i64 acc = 0, ssum = 0;
        i64 a = fr * P, i = a / D, r = a - i * D, k = ip;
        while (i < NTAB) {
            i64 w = (r * inv) >> 32, h0 = H[i];
            i64 c = h0 + (((H[i + 1] - h0) * w) >> 15);
            ssum += c;
            if (k >= 0 && k < n) acc += (i64)x[k] * c;
            k--; i += tq; r += tr;
            if (r >= D) { r -= D; i++; }
        }
        a = (num - fr) * P; i = a / D; r = a - i * D; k = ip + 1;
        while (i < NTAB) {
            i64 w = (r * inv) >> 32, h0 = H[i];
            i64 c = h0 + (((H[i + 1] - h0) * w) >> 15);
            ssum += c;
            if (k >= 0 && k < n) acc += (i64)x[k] * c;
            k++; i += tq; r += tr;
            if (r >= D) { r -= D; i++; }
        }
        i64 y = floordiv(2 * acc + ssum, 2 * ssum);
        if (y > 32767) y = 32767; else if (y < -32768) y = -32768;
        out[j] = (i32)y;
        ip += dq; fr += dr;
        if (fr >= num) { fr -= num; ip++; }
    }
    return 0;
}

/* ---------------------------------------------------------------- LZ4 block encoder / decoder (games/mshvsf/tools/tagload/lzb.py) */
/* compress(): the greedy hash-chain encoder with its exact-key chains (head[d[p:p+4]]: a dict in Python, an
 * open-addressed table on the 32-bit key here; same chains, same matches).
 * work: lzb_work(n) bytes; out: n + n / 255 + 32 bytes.  -> output length */
#define LZ_MINMATCH 4
#define LZ_MAXOFF 0xffff

static u32 lz_bits(i32 n) { u32 b = 4; while (((u32)1 << b) < (u32)(2 * (n > 8 ? n : 8))) b++; return b; }
EXPORT i32 lzb_work(i32 n) { return (i32)(4 * (i64)n + 8 * ((i64)1 << lz_bits(n)) + 64); }

static i32 lz_matchlen(const u8 *d, i32 a, i32 b, i32 lim) { i32 n = 0; while (b + n < lim && d[a + n] == d[b + n]) n++; return n; }

typedef struct { const u8 *d; i32 n, chain; i32 *prev; u32 *hkey; i32 *hval; u32 mask; } LZ;

static u32 lz_key(const u8 *d, i32 p) { return (u32)d[p] | ((u32)d[p + 1] << 8) | ((u32)d[p + 2] << 16) | ((u32)d[p + 3] << 24); }
static i32 lz_slot(LZ *z, u32 key) {
    u32 h = (key * 2654435761u) & z->mask;
    while (z->hval[h] >= 0 && z->hkey[h] != key) h = (h + 1) & z->mask;
    return (i32)h;
}
static void lz_insert(LZ *z, i32 p) {
    i32 s = lz_slot(z, lz_key(z->d, p));
    z->prev[p] = z->hval[s];                     /* -1 when new */
    z->hkey[s] = lz_key(z->d, p); z->hval[s] = p;
}
static void lz_best(LZ *z, i32 p, i32 *bl_, i32 *bo_) {
    i32 bl = 0, bo = 0, mlim = z->n;
    const u8 *d = z->d;
    i32 c = z->hval[lz_slot(z, lz_key(d, p))], t = z->chain;
    while (c >= 0 && t) {
        if (p - c > LZ_MAXOFF) break;
        if (p + bl < mlim && d[c + bl] == d[p + bl]) {
            i32 l = lz_matchlen(d, c, p, mlim);
            if (l > bl) { bl = l; bo = p - c; if (p + bl >= mlim) break; }
        }
        c = z->prev[c]; t--;
    }
    *bl_ = bl; *bo_ = bo;
}
static i32 lz_emit(u8 *out, i32 o, const u8 *lits, i32 ll, i32 ml, i32 off) {
    out[o++] = (u8)(((ll < 15 ? ll : 15) << 4) | (ml ? (ml - LZ_MINMATCH < 15 ? ml - LZ_MINMATCH : 15) : 0));
    if (ll >= 15) { i32 r = ll - 15; while (r >= 255) { out[o++] = 255; r -= 255; } out[o++] = (u8)r; }
    for (i32 k = 0; k < ll; k++) out[o++] = lits[k];
    if (ml) {
        out[o++] = (u8)(off & 0xff); out[o++] = (u8)(off >> 8);
        if (ml - LZ_MINMATCH >= 15) { i32 r = ml - LZ_MINMATCH - 15; while (r >= 255) { out[o++] = 255; r -= 255; } out[o++] = (u8)r; }
    }
    return o;
}

/* start: the stream begins at d[start], its matches may use the bytes before it */
EXPORT i32 lzb_compress(const u8 *d, i32 n, i32 chain, u8 *out, u8 *work, i32 start) {
    LZ z; u32 bits = lz_bits(n);
    z.d = d; z.n = n; z.chain = chain; z.mask = ((u32)1 << bits) - 1;
    z.prev = carve(&work, 4 * (i64)n);
    z.hkey = carve(&work, 4 * ((i64)1 << bits)); z.hval = carve(&work, 4 * ((i64)1 << bits));
    for (u32 h = 0; h <= z.mask; h++) z.hval[h] = -1;
    i32 o = 0, lit0 = start, i = start, lim = n - LZ_MINMATCH + 1;
    for (i32 p = 0; p < start && p < n - 4; p++) lz_insert(&z, p);
    while (i < lim) {
        i32 bl, bo; lz_best(&z, i, &bl, &bo);
        lz_insert(&z, i);
        if (bl >= LZ_MINMATCH) {
            if (i + 1 < lim) {
                i32 bl2, bo2; lz_best(&z, i + 1, &bl2, &bo2);
                if (bl2 > bl + 1) { i += 1; lz_insert(&z, i); bl = bl2; bo = bo2; }
            }
            o = lz_emit(out, o, d + lit0, i - lit0, bl, bo);
            i32 e = i + bl < n - 4 ? i + bl : n - 4;
            for (i32 p = i + 1; p < e; p++) lz_insert(&z, p);
            i += bl; lit0 = i;
        } else i += 1;
    }
    if (lit0 < n) o = lz_emit(out, o, d + lit0, n - lit0, 0, 0);
    return o;
}

/* games/mvc/tools/ap8/lz4w.py compress(): the same chains with the end rules of the LZ4 format (no match starts in the last 12
 * bytes or reaches the last 5) and always a last run of literals.  work: lzb_work(n) bytes */
EXPORT i32 lz4w_compress(const u8 *d, i32 n, i32 depth, u8 *out, u8 *work) {
    LZ z; u32 bits = lz_bits(n);
    z.d = d; z.n = n - 5; z.chain = depth; z.mask = ((u32)1 << bits) - 1;
    z.prev = carve(&work, 4 * (i64)n);
    z.hkey = carve(&work, 4 * ((i64)1 << bits)); z.hval = carve(&work, 4 * ((i64)1 << bits));
    for (u32 h = 0; h <= z.mask; h++) z.hval[h] = -1;
    i32 o = 0, lit0 = 0, i = 0, in = 0, lim = n - 12;
    while (i < lim) {
        i32 bl, bo;
        while (in < i) lz_insert(&z, in++);
        lz_best(&z, i, &bl, &bo);
        if (bl < LZ_MINMATCH) { i++; continue; }
        if (i + 1 < lim) {
            i32 bl2, bo2;
            while (in < i + 1) lz_insert(&z, in++);
            lz_best(&z, i + 1, &bl2, &bo2);
            if (bl2 > bl + 1) { i++; bl = bl2; bo = bo2; }
        }
        o = lz_emit(out, o, d + lit0, i - lit0, bl, bo);
        i += bl; lit0 = i;
    }
    return lz_emit(out, o, d + lit0, n - lit0, 0, 0);
}

/* cdrom.py seal(): EDC and ECC (P, Q) of n sectors of 2352 bytes, mode 2 form 1, in place */
static void ecc_block(const u8 *b, i32 majors, i32 minors, i32 mult, i32 inc, const u8 *f, const u8 *r, u8 *out) {
    i32 size = majors * minors;
    for (i32 major = 0; major < majors; major++) {
        i32 at = (major >> 1) * mult + (major & 1); u8 x = 0, y = 0;
        for (i32 m = 0; m < minors; m++) { u8 t = b[at]; at += inc; if (at >= size) at -= size; x ^= t; y ^= t; x = f[x]; }
        x = r[f[x] ^ y]; out[major] = x; out[major + majors] = x ^ y;
    }
}

EXPORT i32 seal_sectors(u8 *secs, i32 n) {
    u32 lut[256]; u8 f[256], r[256];
    for (u32 i = 0; i < 256; i++) {
        u32 e = i; for (i32 k = 0; k < 8; k++) e = (e >> 1) ^ (e & 1 ? 0xD8018001u : 0);
        lut[i] = e; u8 j = (u8)((i << 1) ^ (i & 0x80 ? 0x11D : 0)); f[i] = j; r[i ^ j] = (u8)i;
    }
    for (i32 k = 0; k < n; k++) {
        u8 *s = secs + (i64)k * 2352, h[4]; u32 e = 0;
        for (i32 i = 16; i < 2072; i++) e = (e >> 8) ^ lut[(e ^ s[i]) & 255];
        for (i32 i = 0; i < 4; i++) { s[2072 + i] = (u8)(e >> (8 * i)); h[i] = s[12 + i]; s[12 + i] = 0; }     /* the header counts as zero */
        ecc_block(s + 12, 86, 24, 2, 86, f, r, s + 2076);
        ecc_block(s + 12, 52, 43, 86, 88, f, r, s + 2248);
        for (i32 i = 0; i < 4; i++) s[12 + i] = h[i];
    }
    return n;
}

/* the sequences of an LZ4 stream: per sequence {start, literals at, literals, match length or 0, end, output before it}
 * -> how many (at most n / 3 + 2), or -1 (the stream ends inside one) */
EXPORT i32 lz_seqs(const u8 *z, i32 n, i32 *out) {
    i32 i = 0, op = 0, k = 0;
    while (i < n) {
        i32 *s = out + 6 * k++, t = z[i], ll = t >> 4, ml = (t & 15) + LZ_MINMATCH; s[0] = i++; s[5] = op;
        if (ll == 15) for (;;) { if (i >= n) return -1; i32 b = z[i++]; ll += b; if (b != 255) break; }
        s[1] = i; s[2] = ll; i += ll; op += ll; s[3] = 0; s[4] = i;
        if (i >= n) return i == n ? k : -1;
        i += 2;
        if ((t & 15) == 15) for (;;) { if (i >= n) return -1; i32 b = z[i++]; ml += b; if (b != 255) break; }
        s[3] = ml; s[4] = i; op += ml;
    }
    return i == n ? k : -1;
}

/* pepa xa.py decode_sectors(): the 18 sound groups (128 bytes each) of n CD-XA sectors, 4-bit samples; stereo: interleaved */
EXPORT i32 xa_decode(const u8 *d, i32 n, i32 stereo, short *out) {
    i32 st[2][2] = {{0, 0}, {0, 0}}; i32 at[2] = {0, 1};
    for (i32 g = 0; g < 18 * n; g++, d += 128) for (i32 u = 0; u < 8; u++) {
        i32 ch = stereo ? u & 1 : 0, p = d[4 + u], sh = p & 15, f = (p >> 4) & 3; if (sh > 12) sh = 9;
        i32 k0 = (i32)SF0[f], k1 = (i32)SF1[f], old = st[ch][0], older = st[ch][1];
        for (i32 i = 0; i < 28; i++) {
            i32 q = d[16 + 4 * i + (u >> 1)]; q = u & 1 ? q >> 4 : q & 15; q = ((q ^ 8) - 8) * 4096;
            i32 v = (q >> sh) + ((old * k0 + older * k1 + 32) >> 6); v = v > 32767 ? 32767 : v < -32768 ? -32768 : v;
            out[at[ch]] = (short)v; at[ch] += stereo ? 2 : 1; older = old; old = v;
        }
        st[ch][0] = old; st[ch][1] = older;
    }
    return 0;
}

/* bytes a whole stream gives, or -1 */
EXPORT i32 lzb_length(const u8 *c, i32 clen) {
    i32 ip = 0, op = 0;
    while (ip < clen) {
        i32 t = c[ip++], ll = t >> 4, ml = (t & 15) + LZ_MINMATCH;
        if (ll == 15) for (;;) { if (ip >= clen) return -1; i32 b = c[ip++]; ll += b; if (b != 255) break; }
        ip += ll; op += ll;
        if (ip >= clen) return ip == clen ? op : -1;
        ip += 2;
        if ((t & 15) == 15) for (;;) { if (ip >= clen) return -1; i32 b = c[ip++]; ml += b; if (b != 255) break; }
        op += ml;
    }
    return op;
}

/* decompress(c, n) (mode 0: the whole stream, must give n bytes) / decompress_n(c, n) (mode 1: sequences until n bytes
 * are out, the stream must end there).  op: bytes in `out` before the stream.  -> n, or -1 (the Python version's assertion fails) */
EXPORT i32 lzb_decompress(const u8 *c, i32 clen, i32 n, i32 mode, u8 *out, i32 op) {
    i32 ip = 0;
    while (mode ? op < n : ip < clen) {
        if (ip >= clen) return -1;
        i32 t = c[ip++], ll = t >> 4;
        if (ll == 15) for (;;) { if (ip >= clen) return -1; i32 b = c[ip++]; ll += b; if (b != 255) break; }
        if (ip + ll > clen || op + ll > n) return -1;
        for (i32 k = 0; k < ll; k++) out[op++] = c[ip++];
        if (mode ? op >= n : ip >= clen) break;
        if (ip + 2 > clen) return -1;
        i32 off = c[ip] | (c[ip + 1] << 8); ip += 2;
        i32 ml = (t & 15) + LZ_MINMATCH;
        if ((t & 15) == 15) for (;;) { if (ip >= clen) return -1; i32 b = c[ip++]; ml += b; if (b != 255) break; }
        if (!(0 < off && off <= op) || op + ml > n) return -1;
        for (i32 k = 0; k < ml; k++) { out[op] = out[op - off]; op++; }
    }
    if (op != n) return -1;
    if (mode && ip != clen) return -1;
    return n;
}

/* ---------------------------------------------------------------- 8 MB arcade frames (tools/ap/aplib.py, tools/nsp.py) */
/* aplib.pack(): the VRAM rectangle packer.  w, h: block sizes in cells; order: the blocks in the order aplib.pack sorts
 * them; occ: 64 * maxw bytes.  out: [found, W, H, x0, y0, x1, y1, ...] (x = y = -1: the block found no place, as
 * pos[i] = None in Python) */
EXPORT i32 ap_pack(const i32 *w, const i32 *h, const i32 *order, i32 nb, i32 maxw, i32 maxh, u8 *occ, i32 *pos, i32 *out) {
    i32 w0 = 0;
    for (i32 i = 0; i < nb; i++) if (w[i] > w0) w0 = w[i];
    out[0] = 0;
    for (i32 W = w0; W <= maxw; W++) {
        for (i32 k = 0; k < 64 * W; k++) occ[k] = 0;
        i32 H = 0;
        for (i32 i = 0; i < nb; i++) { pos[2 * i] = -1; pos[2 * i + 1] = -1; }
        for (i32 q = 0; q < nb; q++) {
            i32 i = order[q], bw = w[i], bh = h[i], done = 0;
            for (i32 y = 0; y < 64 - bh && !done; y++) {
                for (i32 x = 0; x <= W - bw; x++) {
                    i32 busy = 0;
                    for (i32 yy = y; yy < y + bh && !busy; yy++)
                        for (i32 xx = x; xx < x + bw; xx++) if (occ[yy * W + xx]) { busy = 1; break; }
                    if (busy) continue;
                    for (i32 yy = y; yy < y + bh; yy++) for (i32 xx = x; xx < x + bw; xx++) occ[yy * W + xx] = 1;
                    pos[2 * i] = x; pos[2 * i + 1] = y;
                    if (y + bh > H) H = y + bh;
                    done = 1; break;
                }
            }
        }
        if (H <= maxh && (!out[0] || W * H < out[1] * out[2])) {
            out[0] = 1; out[1] = W; out[2] = H;
            for (i32 k = 0; k < 2 * nb; k++) out[3 + k] = pos[k];
        }
    }
    return out[0];
}

/* aplib.rle_encode(): the stock sprite RLE.  out: n + n / 16 + 16 bytes.  -> output length */
EXPORT i32 ap_rle_encode(const u8 *raw, i32 n, u8 *out) {
    i32 o = 0, i = 0, l0 = 0, ln = 0;          /* pending literals: raw[l0 .. l0 + ln) (always contiguous) */
    while (i < n) {
        i32 b = raw[i];
        if ((b >> 4) == (b & 15)) {
            i32 j = i;
            while (j < n && raw[j] == b && j - i < 16) j++;
            if (j - i >= 2) {
                for (i32 k = 0; k < ln; k += 16) { i32 c = ln - k < 16 ? ln - k : 16; out[o++] = (u8)(c - 1); for (i32 m = 0; m < c; m++) out[o++] = raw[l0 + k + m]; }
                ln = 0;
                out[o++] = (u8)(((j - i - 1) << 4) | (b & 15)); i = j; continue;
            }
        }
        if (ln == 0) l0 = i;
        ln++; i++;
    }
    for (i32 k = 0; k < ln; k += 16) { i32 c = ln - k < 16 ? ln - k : 16; out[o++] = (u8)(c - 1); for (i32 m = 0; m < c; m++) out[o++] = raw[l0 + k + m]; }
    return o;
}

/* nsp.NSP.decode_all(): every tile's rle_decode (src = sec2).  out[ooff[i] ..] gets n = tn[i] bytes, clen[i] the source
 * bytes used, over[i] the bytes the last token wrote past n.  -> 0, or -1 - i when tile i reads past the end of src (the
 * Python model raises there: the caller falls back to it) */
EXPORT i32 nsp_decode_all(const u8 *src, i32 slen, const i32 *toff, const i32 *tn, i32 count, u8 *out, const i32 *ooff, i32 *clen, i32 *over) {
    for (i32 i = 0; i < count; i++) {
        i32 p = toff[i], n = tn[i], k = 0; i64 o = ooff[i];
        while (k < n) {
            if (p >= slen || p < 0) return -1 - i;
            i32 b = src[p++];
            if (b & 0xF0) {
                i32 c = (b >> 4) + 1; u8 v = (u8)((b & 15) * 0x11);
                for (i32 j = 0; j < c; j++) { if (k < n) out[o + k] = v; k++; }
            } else {
                i32 c = (b & 15) + 1;
                if (p + c > slen) {                 /* src[p:p+c] is short in Python: fewer bytes, no error */
                    i32 m = slen - p;
                    for (i32 j = 0; j < m; j++) { if (k < n) out[o + k] = src[p + j]; k++; }
                    p += c;                         /* (as Python: p moves on by c; the next token read fails) */
                } else {
                    for (i32 j = 0; j < c; j++) { if (k < n) out[o + k] = src[p + j]; k++; }
                    p += c;
                }
            }
        }
        clen[i] = p - toff[i]; over[i] = k - n;
    }
    return 0;
}

/* aplib.gfx_decode()'s unsh(): the recursive half interleave of each bank of 64-bit words, in place.  q: nwords
 * words (as bytes), bank: words per bank (a power of two); tmp: bank words */
static void unsh_perm(i64 n, i32 *perm, i32 *t) {
    /* perm[k] = the source index of output word k for one bank of n words (n a power of two, >= 2):
     * unsh(a) = concat(l[:h/2], r[:h/2], l[h/2:], r[h/2:]) with l = unsh(a[:h]), r = unsh(a[h:]) */
    if (n == 2) { perm[0] = 0; perm[1] = 1; return; }
    i64 h = n / 2, q = h / 2;
    unsh_perm(h, t, perm);                    /* (perm as scratch) l's permutation of h words -> t */
    for (i64 k = 0; k < q; k++) { perm[k] = t[k]; perm[q + k] = t[k] + (i32)h; perm[h + k] = t[q + k]; perm[h + q + k] = t[q + k] + (i32)h; }
}
EXPORT i32 ap_unsh(uint64_t *q, i32 nwords, i32 bank, uint64_t *tmp, i32 *perm, i32 *t) {
    if (bank < 2 || (bank & (bank - 1))) return -1;
    unsh_perm(bank, perm, t);
    for (i64 b = 0; b + bank <= nwords; b += bank) {
        for (i64 k = 0; k < bank; k++) tmp[k] = q[b + perm[k]];
        for (i64 k = 0; k < bank; k++) q[b + k] = tmp[k];
    }
    return 0;
}

/* 4 bit planes of 8 pixels (4 bytes) -> 8 colour indices, n groups */
EXPORT i32 ap_pixels(const u8 *g, i32 n, u8 *out) {
    for (i32 k = 0; k < n; k++, g += 4, out += 8)
        for (i32 x = 0; x < 8; x++) { i32 s = 7 - x; out[x] = (u8)((g[0] >> s & 1) | (g[1] >> s & 1) << 1 | (g[2] >> s & 1) << 2 | (g[3] >> s & 1) << 3); }
    return 0;
}

/* ---------------------------------------------------------------- SPU playback model (games/mvc/tools/snd/sndhq.py play_pcm)
 * x: the pcm with 3 zeros before and 1 after (len n + 4), G: the 512 gaussian table, out: nout values (int32) */
EXPORT i32 snd_play_pcm(const i32 *x, i32 n, i32 step, const i32 *G, i32 *out, i32 nout) {
    for (i32 j = 0; j < nout; j++) {
        i64 c = (i64)j * step;
        i64 p = c >> 12; i32 i = (i32)((c >> 4) & 0xff);
        i64 v = (((i64)G[0xff - i] * x[p]) >> 15) + (((i64)G[0x1ff - i] * x[p + 1]) >> 15) + (((i64)G[0x100 + i] * x[p + 2]) >> 15) + (((i64)G[i] * x[p + 3]) >> 15);
        out[j] = v < -32768 ? -32768 : v > 32767 ? 32767 : (i32)v;
    }
    (void)n;
    return 0;
}
