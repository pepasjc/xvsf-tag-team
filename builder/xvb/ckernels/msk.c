/* The MSHvSF sprite encoders' own hot loops (builder/mshb/kernels.py) in C.  Compiled with xvk.c into the same
 * modules (xvk.dll / xvk.wasm, see __init__.py); same rules: no libc, scratch from the caller, line by line the
 * Python reference (tests/test_ckernels.py, builder/tests/check_ckernels.py compare the two). */
#include <stdint.h>
typedef int32_t i32; typedef uint8_t u8; typedef int64_t i64;

#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#elif defined(__wasm__)
#define EXPORT __attribute__((visibility("default")))
#else
#define EXPORT
#endif

EXPORT i32 msk_dsp_rle_all(const u8 *mem, i32 base, const i32 *toff, const i32 *tn, i32 count, u8 *out, const i32 *ooff, i32 *clen, i32 *wlen) {
    for (i32 i = 0; i < count; i++) {
        i64 p = (i64)base + toff[i]; i32 n = tn[i], k = 0, extra = 0; i64 o = ooff[i];
        while (k < n) {
            i32 b = mem[p++];
            if (b & 0xF0) {
                u8 v = (u8)((b & 15) * 0x11);
                for (i32 j = 0; j < (b >> 4) + 1; j++) { out[o + k] = v; k++; }
                extra = 0;
            } else {
                i32 c = (b & 15) + 1;
                for (i32 j = 0; j < c; j++) { out[o + k] = mem[p + j]; k++; }
                p += c; extra = c & 1;
            }
        }
        clen[i] = (i32)(p - base - toff[i]);
        if (extra) { out[o + k] = mem[p]; k++; }
        wlen[i] = k;
    }
    return 0;
}

static i32 rle_n(const u8 *mem, i64 pos, i32 n, u8 *out) {
    i64 p = pos; i32 k = 0;
    while (k < n) {
        i32 b = mem[p++];
        if (b & 0xF0) {
            i32 v = (b & 15) * 0x11, c = (b >> 4) + 1;
            for (i32 j = 0; j < c; j++) { if (k < n) out[k] = (u8)v; k++; }
        } else {
            i32 c = (b & 15) + 1;
            for (i32 j = 0; j < c; j++) { if (k < n) out[k] = mem[p + j]; k++; }
            p += c;
        }
    }
    return (i32)(p - pos);
}

static i32 rle_written(const u8 *mem, i64 pos, i32 n, u8 *out) {
    i64 p = pos; i32 k = 0, extra = 0;
    while (k < n) {
        i32 b = mem[p++];
        if (b & 0xF0) {
            u8 v = (u8)((b & 15) * 0x11);
            for (i32 j = 0; j < (b >> 4) + 1; j++) { out[k] = v; k++; }
            extra = 0;
        } else {
            i32 c = (b & 15) + 1;
            for (i32 j = 0; j < c; j++) { out[k] = mem[p + j]; k++; }
            p += c; extra = c & 1;
        }
    }
    if (extra) { out[k] = mem[p]; k++; }
    return k;
}

EXPORT i32 msk_dsm_emit(const i32 *S, const i32 *offs, const i32 *Ws, i32 ntiles, const i32 *tab, const i32 *choice, const i32 *RUNS, i32 NRr,
                        const i32 *lens, i32 NS, const i32 *codes, u8 *out, i32 *ooffs) {
    i32 ESC = 256 + 2 * NRr, p = 0;
    for (i32 ti = 0; ti < ntiles; ti++) {
        i32 b = offs[ti], n = offs[ti + 1] - b, W = Ws[ti];
        ooffs[ti] = p;
        out[p++] = (u8)W;
        i64 acc = 0; i32 nb = 0, i = 0;
        while (i < n) {
            i32 t = tab[b + i] * NS, c = choice[b + i], raw = -1, sym;
            if (c == 0) { sym = S[b + i]; i += 1; if (lens[t + sym] == 0) { raw = sym; sym = ESC; } }
            else { sym = 255 + c; i += RUNS[(c - 1) % NRr]; }
            i32 l = lens[t + sym];
            acc = (acc << l) | codes[t + sym]; nb += l;
            if (raw >= 0) { acc = (acc << 8) | raw; nb += 8; }
            while (nb >= 8) { out[p++] = (u8)((acc >> (nb - 8)) & 255); nb -= 8; }
            acc &= ((i64)1 << nb) - 1;
        }
        if (nb) out[p++] = (u8)((acc << (8 - nb)) & 255);
    }
    return p;
}

static i32 dsm_ref_decode(const u8 *mem, i64 src, i32 n, i64 model, u8 *out) {
    i64 fbo = model + ((i64)mem[model + 8] | ((i64)mem[model + 9] << 8));
    i64 W = mem[src];
    i64 buf = (i64)mem[src + 1] * 16777216 + (((i64)mem[src + 2] << 16) | ((i64)mem[src + 3] << 8) | (i64)mem[src + 4]);
    i64 src0 = src; src += 5;
    i64 c = 16, P = 255, ph = 15 << 8, o = 0;
    while (o < n) {
        i64 U = o >= W ? (i64)out[o - W] : 255;
        i64 t = mem[model + 76 + (ph | U)];
        i64 a = model + 4172 + (t << 7) + ((buf >> 25) & 0x7e);
        i64 e = (i64)mem[a] | ((i64)mem[a + 1] << 8);
        if ((e & 0xC000) == 0xC000) {
            i64 w = buf >> 20, p = fbo + (t << 5), sh = 5;
            for (;;) { i64 lim = (i64)mem[p] | ((i64)mem[p + 1] << 8); if (w < lim) break; p += 4; sh -= 1; }
            i64 adj = (i64)mem[p + 2] | ((i64)mem[p + 3] << 8);
            if (adj & 0x8000) adj -= 0x10000;
            a = model + adj + ((w >> sh) << 1);
            e = (i64)mem[a] | ((i64)mem[a + 1] << 8);
        }
        i64 l = e & 15;
        buf = (buf << l) & 0xFFFFFFFF; c -= l;
        if (e & 0x8000) {
            if (e & 0x1000) { P = buf >> 24; buf = (buf << 8) & 0xFFFFFFFF; c -= 8; out[o++] = (u8)P; }
            else {
                a = model + 12 + ((e >> 3) & 0x3e);
                i64 r = (i64)mem[a] | ((i64)mem[a + 1] << 8);
                if (e & 0x2000) { for (i64 k = 0; k < r; k++) out[o++] = (u8)P; }
                else { for (i64 k = 0; k < r; k++) { out[o] = o >= W ? out[o - W] : 255; o++; } P = out[o - 1]; }
            }
        } else { P = (e >> 4) & 255; out[o++] = (u8)P; }
        ph = (P >> 4) << 8;
        if (c < 0) { i64 v = ((i64)mem[src] << 8) | (i64)mem[src + 1]; buf = (buf | (v << (-c))) & 0xFFFFFFFF; src += 2; c += 16; }
    }
    return (i32)(src - src0);
}

EXPORT i32 msk_dsm_verify(const u8 *mem, i32 end, const i32 *woff, const i32 *tn, i32 count, const u8 *raw, const i32 *roff, u8 *scratch) {
    i32 bad = 0;
    for (i32 i = 0; i < count; i++) {
        i32 n = tn[i];
        if (woff[i] >= end) rle_n(mem, woff[i], n, scratch);
        else { i32 used = dsm_ref_decode(mem, woff[i], n, 0, scratch); if ((i64)woff[i] + used > end) return -1 - i; }
        i32 r = roff[i];
        for (i32 k = 0; k < n; k++) if (scratch[k] != raw[r + k]) { bad++; break; }
    }
    return bad;
}

EXPORT i32 msk_dsh_emit(const i32 *S, const i32 *offs, const i32 *Ws, i32 ntiles, const i32 *tab, const i32 *choice, const i32 *RUNS,
                        const i32 *lens, i32 NS, const i32 *codes, const i32 *hv, const i32 *hl, const i32 *tail, const i32 *toff, u8 *out, i32 *ooffs) {
    i32 p = 0;
    for (i32 ti = 0; ti < ntiles; ti++) {
        i32 b = offs[ti], n = offs[ti + 1] - b;
        ooffs[ti] = p;
        i64 acc = hv[ti]; i32 nb = hl[ti], i = 0;
        while (i < n) {
            i32 t = tab[b + i] * NS, c = choice[b + i], sym;
            if (c == 0) { sym = S[b + i]; i += 1; }
            else { sym = 15 + c; i += RUNS[c - 1]; }
            i32 l = lens[t + sym];
            acc = (acc << l) | codes[t + sym]; nb += l;
            while (nb >= 8) { out[p++] = (u8)((acc >> (nb - 8)) & 255); nb -= 8; }
            acc &= ((i64)1 << nb) - 1;
        }
        for (i32 k = toff[ti]; k < toff[ti + 1]; k++) {
            acc = (acc << 8) | tail[k];
            out[p++] = (u8)((acc >> nb) & 255);
            acc &= ((i64)1 << nb) - 1;
        }
        if (nb) out[p++] = (u8)((acc << (8 - nb)) & 255);
    }
    return p;
}

#define GETBIT() (nbits == 0 ? (buf = mem[src++], nbits = 8) : 0, nbits -= 1, (buf >> nbits) & 1)
static i32 dsh_ref_decode(const u8 *mem, i64 src, i32 n, i64 model, const i32 *RUNS, u8 *out, i32 *rb, i32 *used) {
    for (i32 i = 0; i < 260; i++) rb[i] = 15;
    i64 src0 = src;
    i64 m1 = model + 12 + 2 * ((i64)mem[model + 10] | ((i64)mem[model + 11] << 8));
    i64 buf = 0; i32 nbits = 0;
    i64 v = 0; i32 k = 0, wc = 0;
    for (;;) {
        v = v * 2 + GETBIT(); k++;
        if ((k == 1 && v == 0) || (k == 2 && v == 2)) { wc = (i32)(v >> 1); break; }
        if (k == 6) { wc = (i32)(v & 15); break; }
    }
    i32 W = (wc + 1) * 16;
    v = 0; k = 0; i32 rep = 0, e = 0;
    for (;;) {
        v = v * 2 + GETBIT(); k++;
        if (k == 2 && v == 2) { e = 0; break; }
        if (k == 5 && (v >> 4) == 0) { e = (i32)(v & 15); rep = 1; break; }
        if (k == 6) { e = (i32)(v & 15); break; }
    }
    i32 x = 0, run = 0; i64 L = 15, UL = 15, lo = 0, o = 0;
    while (o < n) {
        i64 U = rb[x], p;
        if (run == 0) {
            i64 c1 = mem[m1 + ((L << 8) | (U << 4) | UL)];
            i64 t = mem[m1 + 4096 + ((c1 << 4) | rb[x + 1])];
            i64 sp = model + ((i64)mem[model + 12 + 2 * t] | ((i64)mem[model + 13 + 2 * t] << 8));
            i64 rec = sp - 1, d = 0;
            for (;;) {
                d = d * 2 + GETBIT();
                i64 c = mem[rec]; rec -= 1;
                if (d < c) break;
                d -= c; sp += c;
            }
            i64 sym = mem[sp + d];
            if (sym < 16) p = sym;
            else { run = RUNS[sym - 16] - 1; p = U; }
        } else { run -= 1; p = U; }
        rb[x] = (i32)p;
        if (x & 1) out[o++] = (u8)(lo | (p << 4));
        else lo = p;
        x += 1;
        if (x == W) { x = 0; L = 15; UL = 15; }
        else { L = p; UL = U; }
    }
    if (rep) { for (i32 q = 0; q < e; q++) out[n + q] = out[n - 1]; }
    else {
        for (i32 q = 0; q < e; q++) {
            i64 vv = 0;
            for (i32 j = 0; j < 8; j++) vv = vv * 2 + GETBIT();
            out[n + q] = (u8)vv;
        }
    }
    *used = (i32)(src - src0);
    return n + e;
}

EXPORT i32 msk_dsh_verify(const u8 *mem, i32 end, const i32 *woff, const i32 *tn, i32 count, const u8 *want, const i32 *wofs, const i32 *RUNS, u8 *scratch, i32 *rb) {
    i32 bad = 0;
    for (i32 i = 0; i < count; i++) {
        i32 n = tn[i], m;
        if (woff[i] >= end) m = rle_written(mem, woff[i], n, scratch);
        else {
            i32 used; m = dsh_ref_decode(mem, woff[i], n, 0, RUNS, scratch, rb, &used);
            if ((i64)woff[i] + used > end) return -1 - i;
        }
        i32 w0 = wofs[i];
        if (m != wofs[i + 1] - w0) { bad++; continue; }
        for (i32 k = 0; k < m; k++) if (scratch[k] != want[w0 + k]) { bad++; break; }
    }
    return bad;
}

/* the same answer as the branch-and-bound search below (the first t of minimum cost; cost < 2**31, asserted by the
   caller): every cost of the row, a dense multiply-add over t that the compiler vectorises (SIMD) */
EXPORT i32 msk_cost_argmin_dense(const i32 *indptr, i32 rows, const i32 *cols, const i32 *vals, const u8 *LT, i32 K, const i32 *hint, i32 *new_, i32 *cur, i32 *bj, i32 *acc) {
    (void)hint; (void)bj;
    for (i32 r = 0; r < rows; r++) {
        i32 j0 = indptr[r], j1 = indptr[r + 1];
        for (i32 t = 0; t < K; t++) acc[t] = 0;
        for (i32 j = j0; j < j1; j++) {
            const u8 *L = LT + (long)cols[j] * K; i32 v = vals[j];
            for (i32 t = 0; t < K; t++) acc[t] += v * (i32)L[t];
        }
        i32 bt = 0, bc = acc[0];
        for (i32 t = 1; t < K; t++) if (acc[t] < bc) { bc = acc[t]; bt = t; }
        new_[r] = bt; cur[r] = bc;
    }
    return 0;
}

EXPORT i32 msk_cost_argmin_bb(const i32 *indptr, i32 rows, const i32 *cols, const i32 *vals, const u8 *LT, i32 K, const i32 *hint, i32 *new_, i32 *cur, i32 *bj, i32 *acc) {
    for (i32 r = 0; r < rows; r++) {
        i32 j0 = indptr[r], m = indptr[r + 1] - j0;
        for (i32 j = 0; j < m; j++) bj[j] = cols[j0 + j] * K;
        i32 p = m < 2 ? m : 2;
        for (i32 t = 0; t < K; t++) acc[t] = 0;
        for (i32 j = 0; j < p; j++) { i32 b = bj[j], v = vals[j0 + j]; for (i32 t = 0; t < K; t++) acc[t] += v * LT[b + t]; }
        i32 bt = hint[r]; i32 bc = acc[bt];
        for (i32 j = p; j < m; j++) bc += vals[j0 + j] * LT[bj[j] + bt];
        for (i32 t = 0; t < K; t++) {
            if (t == bt) continue;
            i32 s = acc[t], j = p;
            if (t < bt) {
                if (s > bc) continue;
                while (j < m) { s += vals[j0 + j] * LT[bj[j] + t]; if (s > bc) break; j++; }
                if (s <= bc) { bt = t; bc = s; }
            } else {
                if (s >= bc) continue;
                while (j < m) { s += vals[j0 + j] * LT[bj[j] + t]; if (s >= bc) break; j++; }
                if (s < bc) { bt = t; bc = s; }
            }
        }
        new_[r] = bt; cur[r] = bc;
    }
    return 0;
}

/* ---------------------------------------------------------------- DSM2 (mshb/dsm2.py; mshb/kernels.py d2_*) */
static int d2_less(const i32 *W, const i32 *D, i32 x, i32 y) {          /* (count, depth, id) order */
    return W[x] < W[y] || (W[x] == W[y] && (D[x] < D[y] || (D[x] == D[y] && x < y)));
}

EXPORT i32 msk_d2_hufflens(const i32 *counts, i32 NS, i32 K, i32 limit, u8 *lens, i32 *work) {
    i32 *WT = work, *DP = work + 2 * NS, *PAR = work + 4 * NS, *HP = work + 6 * NS, *NZ = work + 8 * NS, *DE = work + 9 * NS, *BW = work + 10 * NS;
    for (i32 k = 0; k < K; k++) {
        const i32 *cn = counts + (i64)k * NS; u8 *ln = lens + (i64)k * NS;
        i32 m = 0;
        for (i32 s = 0; s < NS; s++) { ln[s] = 0; if (cn[s] > 0) NZ[m++] = s; }
        if (m == 0) continue;
        if (m == 1) { ln[NZ[0]] = 1; continue; }
        for (i32 j = 0; j < m; j++) { i32 s = NZ[j]; WT[s] = cn[s]; DP[s] = 0; PAR[s] = -1; HP[j] = s; }
        i32 hn = m;
        for (i32 j = hn / 2 - 1; j >= 0; j--) {
            i32 q = j;
            for (;;) {
                i32 c1 = 2 * q + 1; if (c1 >= hn) break;
                i32 x = HP[c1];
                if (c1 + 1 < hn) { i32 y = HP[c1 + 1]; if (d2_less(WT, DP, y, x)) { c1 = c1 + 1; x = y; } }
                i32 y = HP[q];
                if (d2_less(WT, DP, x, y)) { HP[q] = x; HP[c1] = y; q = c1; } else break;
            }
        }
        i32 nxt = NS;
        while (hn > 1) {
            i32 a = 0, b = 0;
            for (i32 rep = 0; rep < 2; rep++) {
                i32 top = HP[0]; hn--; i32 last = HP[hn], q = 0;
                for (;;) {
                    i32 c1 = 2 * q + 1; if (c1 >= hn) break;
                    i32 x = HP[c1];
                    if (c1 + 1 < hn) { i32 y = HP[c1 + 1]; if (d2_less(WT, DP, y, x)) { c1 = c1 + 1; x = y; } }
                    if (d2_less(WT, DP, x, last)) { HP[q] = x; q = c1; } else break;
                }
                if (hn > 0) HP[q] = last;
                if (rep == 0) a = top; else b = top;
            }
            WT[nxt] = WT[a] + WT[b];
            DP[nxt] = (DP[a] > DP[b] ? DP[a] : DP[b]) + 1;
            PAR[nxt] = -1; PAR[a] = nxt; PAR[b] = nxt;
            i32 q = hn; hn++;
            while (q > 0) {
                i32 pq = (q - 1) / 2, y = HP[pq];
                if (d2_less(WT, DP, nxt, y)) { HP[q] = y; q = pq; } else break;
            }
            HP[q] = nxt; nxt++;
        }
        i32 mx = 0;
        for (i32 j = 0; j < m; j++) {
            i32 s = NZ[j], d = 0, u = s;
            while (PAR[u] >= 0) { u = PAR[u]; d++; }
            DE[s] = d; if (d > mx) mx = d;
        }
        if (mx > limit) {
            i64 cap = (i64)1 << limit, kraft = 0;
            for (i32 j = 0; j < m; j++) { i32 s = NZ[j]; if (DE[s] > limit) DE[s] = limit; kraft += (i64)1 << (limit - DE[s]); }
            for (i32 j = 0; j < m; j++) BW[j] = NZ[j];
            for (i32 j = 1; j < m; j++) {
                i32 x = BW[j], q = j - 1;
                while (q >= 0) { i32 y = BW[q]; if (cn[y] > cn[x] || (cn[y] == cn[x] && y > x)) { BW[q + 1] = y; q--; } else break; }
                BW[q + 1] = x;
            }
            while (kraft > cap) {
                for (i32 j = 0; j < m; j++) {
                    i32 s = BW[j];
                    if (DE[s] < limit) { kraft -= (i64)1 << (limit - DE[s] - 1); DE[s]++; if (kraft <= cap) break; }
                }
            }
            while (kraft < cap) {
                i32 changed = 0;
                for (i32 j = m - 1; j >= 0; j--) {
                    i32 s = BW[j];
                    if (DE[s] > 1) {
                        i64 add = (i64)1 << (limit - DE[s]);
                        if (kraft + add <= cap) { DE[s]--; kraft += add; changed = 1; if (kraft == cap) break; }
                    }
                }
                if (!changed) break;
            }
        }
        for (i32 j = 0; j < m; j++) { i32 s = NZ[j]; ln[s] = (u8)DE[s]; }
    }
    return 0;
}

static i32 d2_ref_decode(const u8 *mem, i64 src_off, i32 W, i32 n, u8 *out) {
    const i64 M = 0xFFFFFFFFLL, o_lut = 76 + 4352;
    i64 sub_off = mem[8] | (mem[9] << 8);
    i64 buf = ((i64)mem[src_off] << 24) | (mem[src_off + 1] << 16) | (mem[src_off + 2] << 8) | mem[src_off + 3];
    i64 src = src_off + 4, c = 16, P = 255, ph = 16 << 8;
    i32 o = 0;
    while (o < n) {
        if (o % W == 0) ph = 16 << 8;
        i64 U = o >= W ? out[o - W] : 255;
        i64 t = mem[76 + (ph | U)];
        i64 a = o_lut + (t << 7) + ((buf >> 25) & 0x7E);
        i64 e = mem[a] | (mem[a + 1] << 8);
        if ((e & 0xC000) == 0xC000) {
            i64 s = ((e >> 11) & 7) + 24, idx = ((buf << 6) & M) >> s, j = (e & 0x7FF) << 2;
            a = sub_off + ((j + idx) << 1);
            e = mem[a] | (mem[a + 1] << 8);
        }
        i64 l = e & 15;
        buf = (buf << l) & M; c -= l;
        if (e & 0x8000) {
            if (e & 0x1000) { P = buf >> 24; buf = (buf << 8) & M; c -= 8; out[o++] = (u8)P; }
            else {
                a = 12 + ((e >> 3) & 0x3E);
                i64 r = mem[a] | (mem[a + 1] << 8);
                if (e & 0x2000) for (i64 q = 0; q < r; q++) out[o++] = (u8)P;
                else { for (i64 q = 0; q < r; q++) { out[o] = o >= W ? out[o - W] : 255; o++; } P = out[o - 1]; }
            }
        } else { P = (e >> 4) & 255; out[o++] = (u8)P; }
        ph = (P >> 4) << 8;
        if (c < 0) { i64 v = (mem[src] << 8) | mem[src + 1]; buf = (buf | (v << (-c))) & M; src += 2; c += 16; }
    }
    return (i32)(src - src_off);
}

EXPORT i32 msk_d2_verify(const u8 *mem, i32 end, const i32 *woff, const i32 *tn, i32 count, const u8 *raw, const i32 *roff, u8 *scratch) {
    i32 bad = 0;
    for (i32 i = 0; i < count; i++) {
        i32 n = tn[i];
        if (woff[i] >= end) rle_n(mem, woff[i], n, scratch);
        else { i32 used = d2_ref_decode(mem, (i64)woff[i] + 1, mem[woff[i]], n, scratch); if ((i64)woff[i] + 1 + used > end) return -1 - i; }
        i32 r = roff[i];
        for (i32 k = 0; k < n; k++) if (scratch[k] != raw[r + k]) { bad++; break; }
    }
    return bad;
}

/* log2 in plain double arithmetic (mshb/kernels.py d2_log2, operation for operation); frexp for normal numbers */
static double d2_log2(double x) {
    union { double d; uint64_t u; } v; v.d = x;
    i32 e = (i32)((v.u >> 52) & 0x7FF) - 1022;
    v.u = (v.u & 0x800FFFFFFFFFFFFFULL) | ((uint64_t)1022 << 52);
    double m = v.d;
    if (m < 0.7071067811865476) { m = m * 2.0; e -= 1; }
    double s = (m - 1.0) / (m + 1.0), z = s * s, p = 1.0 / 23.0;
    p = p * z + 1.0 / 21.0; p = p * z + 1.0 / 19.0; p = p * z + 1.0 / 17.0; p = p * z + 1.0 / 15.0; p = p * z + 1.0 / 13.0;
    p = p * z + 1.0 / 11.0; p = p * z + 1.0 / 9.0; p = p * z + 1.0 / 7.0; p = p * z + 1.0 / 5.0; p = p * z + 1.0 / 3.0; p = p * z + 1.0;
    return (double)e + (2.0 * s * p) * 1.4426950408889634;
}

static double d2_blk(const double *t, i32 n) {
    if (n < 8) { double r = 0.0; for (i32 i = 0; i < n; i++) r += t[i]; return r; }
    double r0 = t[0], r1 = t[1], r2 = t[2], r3 = t[3], r4 = t[4], r5 = t[5], r6 = t[6], r7 = t[7];
    i32 i = 8;
    for (; i < n - (n % 8); i += 8) { r0 += t[i]; r1 += t[i + 1]; r2 += t[i + 2]; r3 += t[i + 3]; r4 += t[i + 4]; r5 += t[i + 5]; r6 += t[i + 6]; r7 += t[i + 7]; }
    double r = ((r0 + r1) + (r2 + r3)) + ((r4 + r5) + (r6 + r7));
    for (; i < n; i++) r += t[i];
    return r;
}

static double d2_pw(const double *t, i32 n) {                   /* numpy's pairwise add.reduce */
    if (n <= 128) return d2_blk(t, n);
    i32 n2 = n / 2; n2 -= n2 % 8;
    return d2_pw(t, n2) + d2_pw(t + n2, n - n2);
}

static double d2_ent(const double *a, const double *b, i32 NS, double *tmp) {
    double n = 0.0;
    for (i32 s = 0; s < NS; s++) { double c = a[s]; if (b) c += b[s]; tmp[s] = c; n += c; }
    if (n < 1.0) n = 1.0;
    for (i32 s = 0; s < NS; s++) { double c = tmp[s]; tmp[s] = c > 0.0 ? c * d2_log2(n / c) : 0.0; }
    return d2_pw(tmp, NS);
}

EXPORT i32 msk_d2_assign(const double *C, i32 K0, i32 NS, const double *H, i32 nr, i32 *lab, double *Lw, double *tmp) {
    for (i32 t = 0; t < K0; t++) {
        for (i32 s = 0; s < NS; s++) tmp[s] = C[(i64)t * NS + s] + 0.5;
        double S = d2_pw(tmp, NS);
        for (i32 s = 0; s < NS; s++) Lw[(i64)t * NS + s] = -d2_log2(tmp[s] / S);
    }
    for (i32 r = 0; r < nr; r++) {
        const double *h = H + (i64)r * NS;
        i32 best = 0; double bv = 0.0;
        for (i32 t = 0; t < K0; t++) {
            const double *L = Lw + (i64)t * NS; double v = 0.0;
            for (i32 s = 0; s < NS; s++) if (h[s] != 0.0) v += h[s] * L[s];
            if (t == 0 || v < bv) { bv = v; best = t; }
        }
        lab[r] = best;
    }
    return 0;
}

static void d2_rowmin(const double *Mx, i32 K0, i32 r, double *rmin, i32 *rarg) {
    const double *row = Mx + (i64)r * K0; double b = row[0]; i32 a = 0;
    for (i32 c = 1; c < K0; c++) if (row[c] < b) { b = row[c]; a = c; }
    rmin[r] = b; rarg[r] = a;
}

EXPORT i32 msk_d2_merge(double *C, i32 K0, i32 NS, i32 K, i32 *alive, i32 *lab, i32 nlab, double *Mx, double *E, double *rmin, i32 *rarg, double *tmp) {
    const double INF = __builtin_inf();
    for (i32 i = 0; i < K0; i++) E[i] = d2_ent(C + (i64)i * NS, 0, NS, tmp);
    for (i64 i = 0; i < (i64)K0 * K0; i++) Mx[i] = INF;
    for (i32 i = 0; i < K0 - 1; i++)
        for (i32 j = i + 1; j < K0; j++) Mx[(i64)i * K0 + j] = (d2_ent(C + (i64)i * NS, C + (i64)j * NS, NS, tmp) - E[i]) - E[j];
    for (i32 r = 0; r < K0; r++) d2_rowmin(Mx, K0, r, rmin, rarg);
    i32 ncl = K0;
    while (ncl > K) {
        i32 i = 0; double bv = rmin[0];
        for (i32 r = 1; r < K0; r++) if (rmin[r] < bv) { bv = rmin[r]; i = r; }
        i32 j = rarg[i];
        for (i32 s = 0; s < NS; s++) C[(i64)i * NS + s] += C[(i64)j * NS + s];
        E[i] = d2_ent(C + (i64)i * NS, 0, NS, tmp);
        alive[j] = 0;
        for (i32 q = 0; q < nlab; q++) if (lab[q] == j) lab[q] = i;
        for (i32 c = 0; c < K0; c++) Mx[(i64)j * K0 + c] = INF;
        rmin[j] = INF; rarg[j] = 0;
        for (i32 r = 0; r < K0; r++) Mx[(i64)r * K0 + j] = INF;
        for (i32 r = 0; r < K0; r++) {
            if (r == i || !alive[r]) continue;
            double v = (d2_ent(C + (i64)i * NS, C + (i64)r * NS, NS, tmp) - E[i]) - E[r];
            if (r < i) Mx[(i64)r * K0 + i] = v; else Mx[(i64)i * K0 + r] = v;
        }
        for (i32 r = 0; r < K0; r++) {
            if (!alive[r]) continue;
            if (r == i || rarg[r] == j || rarg[r] == i) d2_rowmin(Mx, K0, r, rmin, rarg);
            else if (r < i) {
                double v = Mx[(i64)r * K0 + i];
                if (v < rmin[r] || (v == rmin[r] && i < rarg[r])) { rmin[r] = v; rarg[r] = i; }
            }
        }
        ncl--;
    }
    return 0;
}
