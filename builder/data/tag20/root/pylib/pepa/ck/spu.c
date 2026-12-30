/* PS1 SPU ADPCM decoder and search encoder: the C twins of pepa.systems.ps1.spuadpcm _decode_core and _encode_core
 * (+ _greedy_err, _beam_block, _pack), in int64 like the numba code.  The beam and the pool keep their lists with an
 * insert-as-you-go selection (same result as the Python sort + dedupe; tests/ps1/test_ckernels_spu.py). */
#include "ck.h"

static const i64 SF0[5] = {0, 60, 115, 98, 122}, SF1[5] = {0, 0, -52, -55, -60};

EXPORT i32 spu_decode(const u8 *b, i32 nblk, i32 s1_, i32 s2_, i32 *out) {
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

static i64 greedy_err(const i32 *x, i32 o, i64 s1, i64 s2, i64 f0, i64 f1, i64 sh) {
    i64 qs = 12 - sh, step = (i64)1 << qs, half = step >> 1, err = 0;
    for (i32 i = 0; i < 28; i++) {
        i64 xi = x[o + i], pred = (s1 * f0 + s2 * f1 + 32) >> 6;
        i64 n = (xi - pred + half) >> qs;
        if (n > 7) n = 7; else if (n < -8) n = -8;
        i64 s = n * step + pred;
        if (s > 32767) s = 32767; else if (s < -32768) s = -32768;
        i64 e = xi - s;
        err += e * e;
        s2 = s1; s1 = s;
    }
    return err;
}

typedef struct {
    i64 *cs1, *cs2, *cerr, *ns1, *ns2, *nerr, *fin_s1, *fin_s2, *fin_err;
    i32 *cpar, *cnib, *ord, *bpar, *bnib, *fin_nib;
} Beam;

static i32 beam_block(const i32 *x, i32 o, i64 s1, i64 s2, i64 f0, i64 f1, i64 sh, i32 B, i32 R, i32 keep, Beam *W) {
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
                if (k == B && c >= nerr[ord[B - 1]]) continue;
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
    }
    i32 nf = nb < keep ? nb : keep;
    for (i32 q = 0; q < nf; q++) {
        W->fin_s1[q] = W->cs1[q]; W->fin_s2[q] = W->cs2[q]; W->fin_err[q] = W->cerr[q];
        i32 p = q;
        for (i32 i = 27; i >= 0; i--) { W->fin_nib[q * 28 + i] = W->bnib[i * B + p]; p = W->bpar[i * B + p]; }
    }
    return nf;
}



/* bytes of `work` spu_encode needs */
EXPORT i32 spu_encode_work(i32 nblk, i32 K, i32 M, i32 B, i32 R) {
    i64 P = (i64)K * M * K, n = 0;
    n += 9 * ((i64)8 * (B + K) + 8);                  /* the i64 arrays (generous) */
    n += 8 * ((i64)B * (2 * R + 1) + 8) * 3 + 2 * ((i64)28 * B * 4 + 8) + ((i64)K * 28 * 4 + 8);
    n += (i64)M * 12 + 16;
    n += P * (8 + 8 + 8 + 4 + 4 + 28 * 4 + 4) + 64;
    n += (i64)K * 24 + 32;
    n += (i64)nblk * K * (4 + 4 + 28) + 64;
    return (i32)n;
}

EXPORT i32 spu_encode(const i32 *x, i32 nblk, i32 s1, i32 s2, i32 K, i32 M, i32 B, i32 R, u8 *out, u8 *work) {
    i32 NC = B * (2 * R + 1);
    Beam W;
    W.cs1 = ck_carve(&work, 8 * B); W.cs2 = ck_carve(&work, 8 * B); W.cerr = ck_carve(&work, 8 * B);
    W.ns1 = ck_carve(&work, 8 * B); W.ns2 = ck_carve(&work, 8 * B); W.nerr = ck_carve(&work, 8 * B);
    W.cpar = ck_carve(&work, 4 * NC); W.cnib = ck_carve(&work, 4 * NC); W.ord = ck_carve(&work, 4 * NC);
    W.bpar = ck_carve(&work, 4 * 28 * B); W.bnib = ck_carve(&work, 4 * 28 * B);
    W.fin_s1 = ck_carve(&work, 8 * K); W.fin_s2 = ck_carve(&work, 8 * K); W.fin_err = ck_carve(&work, 8 * K);
    W.fin_nib = ck_carve(&work, 4 * 28 * K);
    i64 *cerr_c = ck_carve(&work, 8 * M); i32 *cidx_c = ck_carve(&work, 4 * M);
    i64 P = (i64)K * M * K;
    i64 *pcost = ck_carve(&work, 8 * P), *ps1_ = ck_carve(&work, 8 * P), *ps2_ = ck_carve(&work, 8 * P);
    i32 *ppar = ck_carve(&work, 4 * P), *pcombo = ck_carve(&work, 4 * P), *pnib = ck_carve(&work, 4 * 28 * P), *porder = ck_carve(&work, 4 * P);
    i64 *ks1 = ck_carve(&work, 8 * K), *ks2 = ck_carve(&work, 8 * K), *kerr = ck_carve(&work, 8 * K);
    i32 *bt_par = ck_carve(&work, 4 * (i64)nblk * K), *bt_combo = ck_carve(&work, 4 * (i64)nblk * K);
    signed char *bt_nib = ck_carve(&work, (i64)nblk * K * 28);
    i32 nk = 1;
    ks1[0] = s1; ks2[0] = s2; kerr[0] = 0;
    for (i32 blk = 0; blk < nblk; blk++) {
        i32 o = blk * 28, npool = 0;
        for (i32 p = 0; p < nk; p++) {
            i32 nm = 0;
            for (i32 combo = 0; combo < 65; combo++) {
                i32 f = combo / 13, sh = combo - f * 13, j;
                i64 e = greedy_err(x, o, ks1[p], ks2[p], SF0[f], SF1[f], sh);
                if (nm < M) { j = nm; nm++; }
                else if (e < cerr_c[M - 1]) j = M - 1;
                else continue;
                while (j > 0 && cerr_c[j - 1] > e) { cerr_c[j] = cerr_c[j - 1]; cidx_c[j] = cidx_c[j - 1]; j--; }
                cerr_c[j] = e; cidx_c[j] = combo;
            }
            for (i32 m = 0; m < nm; m++) {
                i32 combo = cidx_c[m], f = combo / 13, sh = combo - f * 13;
                i32 nf = beam_block(x, o, ks1[p], ks2[p], SF0[f], SF1[f], sh, B, R, K, &W);
                for (i32 q = 0; q < nf; q++) {
                    pcost[npool] = kerr[p] + W.fin_err[q];
                    ps1_[npool] = W.fin_s1[q]; ps2_[npool] = W.fin_s2[q]; ppar[npool] = p; pcombo[npool] = combo;
                    for (i32 i = 0; i < 28; i++) pnib[npool * 28 + i] = W.fin_nib[q * 28 + i];
                    npool++;
                }
            }
        }
        i32 k = 0;
        for (i32 c = 0; c < npool; c++) {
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


/* The path spu_encode took, one entry a block: the (filter, shift) byte and the rank of the kept in-block path among
 * the K the beam finishes with.  With both recorded, spu_encode_path repeats an encoding with one beam a block in place
 * of the whole search. */
static Beam beam_carve(u8 **work, i32 K, i32 B, i32 R) {
    i32 NC = B * (2 * R + 1);
    Beam W;
    W.cs1 = ck_carve(work, 8 * B); W.cs2 = ck_carve(work, 8 * B); W.cerr = ck_carve(work, 8 * B);
    W.ns1 = ck_carve(work, 8 * B); W.ns2 = ck_carve(work, 8 * B); W.nerr = ck_carve(work, 8 * B);
    W.cpar = ck_carve(work, 4 * NC); W.cnib = ck_carve(work, 4 * NC); W.ord = ck_carve(work, 4 * NC);
    W.bpar = ck_carve(work, 4 * 28 * B); W.bnib = ck_carve(work, 4 * 28 * B);
    W.fin_s1 = ck_carve(work, 8 * K); W.fin_s2 = ck_carve(work, 8 * K); W.fin_err = ck_carve(work, 8 * K);
    W.fin_nib = ck_carve(work, 4 * 28 * K);
    return W;
}

/* blocks (16 bytes each, made by spu_encode from x) -> rank[nblk]; -> 0, or 1 + the first block no path gives */
EXPORT i32 spu_path(const i32 *x, i32 nblk, i32 s1, i32 s2, i32 K, i32 B, i32 R, const u8 *blocks, u8 *rank, u8 *work) {
    Beam W = beam_carve(&work, K, B, R);
    i64 a1 = s1, a2 = s2;
    for (i32 blk = 0; blk < nblk; blk++) {
        const u8 *b = blocks + blk * 16;
        i32 f = b[0] >> 4, sh = b[0] & 15;
        if (f > 4 || sh > 12) return blk + 1;                   /* never written by spu_encode; SF0 / SF1 hold 5 filters */
        i32 nf = beam_block(x, blk * 28, a1, a2, SF0[f], SF1[f], sh, B, R, K, &W), q;
        for (q = 0; q < nf; q++) {
            i32 i = 0;
            while (i < 28 && ((W.fin_nib[q * 28 + i] ^ (b[2 + (i >> 1)] >> ((i & 1) * 4))) & 15) == 0) i++;
            if (i == 28) break;
        }
        if (q == nf) return blk + 1;
        rank[blk] = (u8)q; a1 = W.fin_s1[q]; a2 = W.fin_s2[q];
    }
    return 0;
}

EXPORT i32 spu_encode_path(const i32 *x, i32 nblk, i32 s1, i32 s2, i32 K, i32 B, i32 R, const u8 *head, const u8 *rank, u8 *out, u8 *work) {
    Beam W = beam_carve(&work, K, B, R);
    i64 a1 = s1, a2 = s2;
    for (i32 blk = 0; blk < nblk; blk++) {
        i32 f = head[blk] >> 4, sh = head[blk] & 15, q = rank[blk];
        if (f > 4 || sh > 12 || q >= K) return blk + 1;     /* fin_* hold K paths */
        if (q >= beam_block(x, blk * 28, a1, a2, SF0[f], SF1[f], sh, B, R, q + 1, &W)) return blk + 1;
        u8 *o = out + blk * 16;
        const i32 *nib = W.fin_nib + q * 28;
        o[0] = head[blk]; o[1] = 0;
        for (i32 j = 0; j < 14; j++) o[2 + j] = (u8)((nib[2 * j] & 15) | ((nib[2 * j + 1] & 15) << 4));
        a1 = W.fin_s1[q]; a2 = W.fin_s2[q];
    }
    return 0;
}
