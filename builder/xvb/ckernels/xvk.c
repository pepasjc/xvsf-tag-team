/* The sprite encoders' hot loops (builder/xvb/kernels.py) in C: one source, built twice -
 *   native  (gcc, C:/w64devkit):        xvk.dll, called from Python with ctypes (builder/xvb/ckernels/__init__.py)
 *   browser (clang --target=wasm32):    xvk.wasm, called from patcher/src/kernels_wasm.js
 * Line by line the Python reference (kernels.py stays the fallback and the reference; tests/test_ckernels.py runs
 * every kernel through both and compares the bytes).  No libc: the scratch arrays the Python code allocates per tile
 * come from the caller (`tmp`, sized by the wrapper) so the WebAssembly module needs no allocator of its own.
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

#define NRMAX 64

/* ---------------------------------------------------------------- game RLE */
static i32 rle_decode(const u8 *mem, i64 pos, i32 n, u8 *out, i64 o) {
    i64 p = pos; i32 k = 0;
    while (k < n) {
        i32 b = mem[p++];
        if (b & 0xF0) {
            i32 v = (b & 15) * 0x11, c = (b >> 4) + 1;
            for (i32 j = 0; j < c; j++) { if (k < n) out[o + k] = (u8)v; k++; }
        } else {
            i32 c = (b & 15) + 1;
            for (i32 j = 0; j < c; j++) { if (k < n) out[o + k] = mem[p + j]; k++; }
            p += c;
        }
    }
    return (i32)(p - pos);
}

EXPORT i32 rle_decode_all(const u8 *mem, i32 base, const i32 *toff, const i32 *tn, i32 count, u8 *out, const i32 *ooff, i32 *clen) {
    for (i32 i = 0; i < count; i++) clen[i] = rle_decode(mem, (i64)base + toff[i], tn[i], out, ooff[i]);
    return 0;
}

/* ---------------------------------------------------------------- XVM1 */
/* tmp: 4 * (max tile + 1) int32 */
EXPORT i32 xvm_parse_acc(const i32 *S, const i32 *offs, const i32 *Ws, i32 ntiles, const i32 *tab, const i32 *ctx, const i32 *lens,
                         i32 NS, const i32 *RUNS, i32 NRr, i32 pen, i32 *choice, i32 *hist, i32 *tmp) {
    i32 ESC = 256 + 2 * NRr;
    for (i32 ti = 0; ti < ntiles; ti++) {
        i32 b = offs[ti], n = offs[ti + 1] - b, W = Ws[ti];
        i32 *up = tmp, *rep = tmp + (n + 1), *eq = tmp + 2 * (n + 1), *cost = tmp + 3 * (n + 1);
        for (i32 i = 0; i <= n; i++) { up[i] = 0; rep[i] = 0; eq[i] = 0; cost[i] = 0; }
        for (i32 i = n - 1; i >= 0; i--) {
            i32 s = S[b + i];
            i32 u = i >= W ? S[b + i - W] : 255;
            if (s == u) up[i] = i != W - 1 ? up[i + 1] + 1 : 1;
            else up[i] = 0;
            eq[i] = (i + 1 < n && S[b + i + 1] == s && i != W - 1) ? eq[i + 1] + 1 : 1;
        }
        for (i32 i = 0; i < n; i++) {
            i32 pv = i ? S[b + i - 1] : 255;
            rep[i] = S[b + i] == pv ? eq[i] : 0;
        }
        for (i32 i = n - 1; i >= 0; i--) {
            i32 t = tab[b + i] * NS;
            i32 l = lens[t + S[b + i]];
            if (l == 0) l = lens[t + ESC] + 8;
            i32 best = cost[i + 1] + 4 * l, bc = 0;
            i32 lim = up[i];
            for (i32 r = 0; r < NRr; r++) {
                if (RUNS[r] > lim) break;
                l = lens[t + 256 + r];
                if (l == 0) continue;
                i32 c = cost[i + RUNS[r]] + 4 * l + pen;
                if (c < best) { best = c; bc = 1 + r; }
            }
            lim = rep[i];
            for (i32 r = 0; r < NRr; r++) {
                if (RUNS[r] > lim) break;
                l = lens[t + 256 + NRr + r];
                if (l == 0) continue;
                i32 c = cost[i + RUNS[r]] + 4 * l + pen;
                if (c < best) { best = c; bc = 1 + NRr + r; }
            }
            cost[i] = best; choice[b + i] = bc;
        }
        i32 i = 0;
        while (i < n) {
            i32 c = choice[b + i];
            if (c == 0) { hist[ctx[b + i] * NS + S[b + i]] += 1; i += 1; }
            else { hist[ctx[b + i] * NS + 255 + c] += 1; i += RUNS[(c - 1) % NRr]; }
        }
    }
    return 0;
}

EXPORT i32 xvm_emit(const i32 *S, const i32 *offs, const i32 *Ws, i32 ntiles, const i32 *tab, const i32 *choice, const i32 *RUNS, i32 NRr,
                    const i32 *lens, i32 NS, const i32 *codes, u8 *out, i32 *ooffs) {
    i32 ESC = 256 + 2 * NRr, p = 0;
    for (i32 ti = 0; ti < ntiles; ti++) {
        i32 b = offs[ti], n = offs[ti + 1] - b, W = Ws[ti];
        ooffs[ti] = p;
        i64 acc = (W >> 3) - 1; i32 nb = 4, i = 0;
        while (i < n) {
            i32 t = tab[b + i] * NS, c = choice[b + i], raw = -1, sym;
            if (c == 0) {
                sym = S[b + i]; i += 1;
                if (lens[t + sym] == 0) { raw = sym; sym = ESC; }
            } else { sym = 255 + c; i += RUNS[(c - 1) % NRr]; }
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

static i32 xvm_ref_decode(const u8 *mem, i64 src, i32 n, i64 model, u8 *out) {
    i64 fbo = model + ((i64)mem[model + 8] | ((i64)mem[model + 9] << 8));
    i64 buf = (i64)mem[src] * 16777216 + (((i64)mem[src + 1] << 16) | ((i64)mem[src + 2] << 8) | (i64)mem[src + 3]);
    i64 src0 = src; src += 4;
    i64 W = ((buf >> 28) + 1) << 3;
    buf = (buf << 4) & 0xFFFFFFFF;
    i64 c = 12, P = 255, ph = 15 << 8;
    i64 o = 0;
    while (o < n) {
        i64 U = o >= W ? (i64)out[o - W] : 255;
        i64 t = mem[model + 76 + (ph | U)];
        i64 a = model + 4172 + (t << 7) + ((buf >> 25) & 0x7e);
        i64 e = (i64)mem[a] | ((i64)mem[a + 1] << 8);
        if ((e & 0xC000) == 0xC000) {
            i64 w = buf >> 20, p = fbo + (t << 5), sh = 5;
            for (;;) {
                i64 lim = (i64)mem[p] | ((i64)mem[p + 1] << 8);
                if (w < lim) break;
                p += 4; sh -= 1;
            }
            i64 adj = (i64)mem[p + 2] | ((i64)mem[p + 3] << 8);
            if (adj & 0x8000) adj -= 0x10000;
            a = model + adj + ((w >> sh) << 1);
            e = (i64)mem[a] | ((i64)mem[a + 1] << 8);
        }
        i64 l = e & 15;
        buf = (buf << l) & 0xFFFFFFFF; c -= l;
        if (e & 0x8000) {
            if (e & 0x1000) {
                P = buf >> 24;
                buf = (buf << 8) & 0xFFFFFFFF; c -= 8;
                out[o++] = (u8)P;
            } else {
                a = model + 12 + ((e >> 3) & 0x3e);
                i64 r = (i64)mem[a] | ((i64)mem[a + 1] << 8);
                if (e & 0x2000) { for (i64 k = 0; k < r; k++) out[o++] = (u8)P; }
                else {
                    for (i64 k = 0; k < r; k++) { out[o] = o >= W ? out[o - W] : 255; o++; }
                    P = out[o - 1];
                }
            }
        } else {
            P = (e >> 4) & 255;
            out[o++] = (u8)P;
        }
        ph = (P >> 4) << 8;
        if (c < 0) {
            i64 v = ((i64)mem[src] << 8) | (i64)mem[src + 1];
            buf = (buf | (v << (-c))) & 0xFFFFFFFF;
            src += 2; c += 16;
        }
    }
    return (i32)(src - src0);
}

EXPORT i32 xvm_verify(const u8 *mem, i32 o2, i32 o3, i32 xvm_end, const i32 *woff, const i32 *tn, i32 count, const u8 *raw, const i32 *roff, u8 *scratch) {
    i32 bad = 0;
    for (i32 i = 0; i < count; i++) {
        i32 n = tn[i], used;
        if (woff[i] >= xvm_end) {
            used = rle_decode(mem, (i64)o2 + woff[i], n, scratch, 0);
            if ((i64)o2 + woff[i] + used > o3) return -1 - i;
        } else {
            used = xvm_ref_decode(mem, (i64)o2 + woff[i], n, o2, scratch);
            if ((i64)woff[i] + used > xvm_end) return -1 - i;
        }
        i32 r = roff[i];
        for (i32 k = 0; k < n; k++) if (scratch[k] != raw[r + k]) { bad += 1; break; }
    }
    return bad;
}

/* ---------------------------------------------------------------- XVH1 */
/* tmp: 2 * (max tile + 1) int32 */
EXPORT i32 xvh_parse_acc(const i32 *S, const i32 *offs, const i32 *Ws, i32 ntiles, const i32 *tab, const i32 *cq, const i32 *lens,
                         i32 NS, const i32 *RUNS, i32 NRr, i32 *choice, i32 *hist, i32 *tmp) {
    for (i32 ti = 0; ti < ntiles; ti++) {
        i32 b = offs[ti], n = offs[ti + 1] - b, W = Ws[ti];
        i32 *runlen = tmp, *cost = tmp + (n + 1);
        for (i32 i = 0; i <= n; i++) { runlen[i] = 0; cost[i] = 0; }
        for (i32 i = n - 1; i >= 0; i--) {
            i32 u = i >= W ? S[b + i - W] : 15;
            runlen[i] = S[b + i] == u ? runlen[i + 1] + 1 : 0;
        }
        for (i32 i = n - 1; i >= 0; i--) {
            i32 t = tab[b + i] * NS;
            i32 l = lens[t + S[b + i]];
            if (l == 0) l = 30;
            i32 best = cost[i + 1] + l, bc = 0, rl = runlen[i];
            for (i32 r = 0; r < NRr; r++) {
                if (RUNS[r] > rl) break;
                l = lens[t + 16 + r];
                if (l == 0) l = 30;
                i32 c = cost[i + RUNS[r]] + l;
                if (c < best) { best = c; bc = r + 1; }
            }
            cost[i] = best; choice[b + i] = bc;
        }
        i32 i = 0;
        while (i < n) {
            i32 c = choice[b + i];
            if (c == 0) { hist[cq[b + i] * NS + S[b + i]] += 1; i += 1; }
            else { hist[cq[b + i] * NS + 15 + c] += 1; i += RUNS[c - 1]; }
        }
    }
    return 0;
}

EXPORT i32 xvh_emit(const i32 *S, const i32 *offs, const i32 *Ws, i32 ntiles, const i32 *tab, const i32 *choice, const i32 *RUNS,
                    const i32 *lens, i32 NS, const i32 *codes, u8 *out, i32 *ooffs) {
    i32 p = 0;
    for (i32 ti = 0; ti < ntiles; ti++) {
        i32 b = offs[ti], n = offs[ti + 1] - b, W = Ws[ti];
        ooffs[ti] = p;
        i64 acc = (W >> 4) - 1; i32 nb = 4, i = 0;
        while (i < n) {
            i32 t = tab[b + i] * NS, c = choice[b + i], sym;
            if (c == 0) { sym = S[b + i]; i += 1; }
            else { sym = 15 + c; i += RUNS[c - 1]; }
            i32 l = lens[t + sym];
            acc = (acc << l) | codes[t + sym]; nb += l;
            while (nb >= 8) { out[p++] = (u8)((acc >> (nb - 8)) & 255); nb -= 8; }
            acc &= ((i64)1 << nb) - 1;
        }
        if (nb) out[p++] = (u8)((acc << (8 - nb)) & 255);
    }
    return p;
}

static i32 xvh_ref_decode(const u8 *mem, i64 src, i32 n, i64 model, const i32 *RUNS, u8 *out, i32 *rb) {
    for (i32 i = 0; i < 258; i++) rb[i] = 15;
    i64 src0 = src;
    i64 map2 = model + (i64)mem[model + 8] + ((i64)mem[model + 9] << 8);
    i64 tofs = model + (i64)mem[model + 10] + ((i64)mem[model + 11] << 8);
    i64 buf = (i64)mem[src] * 16777216 + 0x800000; src += 1;
    i64 W = ((buf >> 28) + 1) * 16;
    buf = (buf << 4) & 0xFFFFFFFF;
    i64 x = 0, L = 15 << 8, UL = 15, lo = 0, o = 0, run = 0;
    while (o < n) {
        i64 U = rb[x], p;
        if (run == 0) {
            i64 c1 = mem[model + 12 + (L | (U << 4) | UL)];
            i64 t = mem[map2 + ((c1 << 4) | rb[x + 1])];
            i64 rec = model + ((i64)mem[tofs + 2 * t] | ((i64)mem[tofs + 2 * t + 1] << 8));
            i64 sp = rec + 12, d = 0;
            for (;;) {
                i64 tt = (buf << 1) & 0xFFFFFFFF;
                if (tt == 0) {
                    buf = (i64)mem[src] * 16777216 + 0x800000; src += 1;
                    tt = (buf << 1) & 0xFFFFFFFF;
                }
                d = d * 2 + (buf >> 31);
                buf = tt;
                i64 c = mem[rec]; rec += 1;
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
        if (x == W) { x = 0; L = 15 << 8; UL = 15; }
        else { L = p << 8; UL = U; }
    }
    return (i32)(src - src0);
}

EXPORT i32 xvh_verify(const u8 *mem, i32 o2, i32 o3, const i32 *woff, const i32 *tn, i32 count, const u8 *raw, const i32 *roff,
                      const i32 *RUNS, u8 *scratch, i32 *rb) {
    i32 bad = 0;
    for (i32 i = 0; i < count; i++) {
        i32 n = tn[i];
        i32 used = xvh_ref_decode(mem, (i64)o2 + woff[i], n, o2, RUNS, scratch, rb);
        if ((i64)o2 + woff[i] + used > o3) return -1 - i;
        i32 r = roff[i];
        for (i32 k = 0; k < n; k++) if (scratch[k] != raw[r + k]) { bad += 1; break; }
    }
    return bad;
}

/* ---------------------------------------------------------------- Huffman code lengths */
#define LESS(ca, a, cb, b) ((ca) < (cb) || ((ca) == (cb) && (a) < (b)))
EXPORT i32 hufflens_many(const i32 *counts, i32 NS, i32 K, i32 limit, i32 *lens, i32 *work) {
    i32 C = 0, PAR = 2 * NS, AL = 4 * NS, ORD = 6 * NS;
    for (i32 k = 0; k < K; k++) {
        i32 base = k * NS, m = 0;
        for (i32 s = 0; s < NS; s++) {
            lens[base + s] = 0;
            if (counts[base + s] != 0) { work[C + s] = counts[base + s]; work[AL + m] = s; m++; }
        }
        if (m == 0) continue;
        if (m == 1) { lens[base + work[AL]] = 1; continue; }
        i32 nidx = m;
        for (i32 j = 0; j < m; j++) work[ORD + j] = work[AL + j];
        for (i32 j = m / 2 - 1; j >= 0; j--) {
            i32 q = j;
            for (;;) {
                i32 c1 = 2 * q + 1;
                if (c1 >= m) break;
                i32 c2 = c1 + 1, x = work[AL + c1];
                if (c2 < m) { i32 y = work[AL + c2]; if (LESS(work[C + y], y, work[C + x], x)) { c1 = c2; x = y; } }
                i32 y = work[AL + q];
                if (LESS(work[C + x], x, work[C + y], y)) { work[AL + q] = x; work[AL + c1] = y; q = c1; }
                else break;
            }
        }
        i32 uid = NS, alive = m;
        while (alive > 1) {
            i32 a = 0, b = 0;
            for (i32 rp = 0; rp < 2; rp++) {
                i32 top = work[AL];
                alive -= 1;
                i32 last = work[AL + alive], q = 0;
                for (;;) {
                    i32 c1 = 2 * q + 1;
                    if (c1 >= alive) break;
                    i32 c2 = c1 + 1, x = work[AL + c1];
                    if (c2 < alive) { i32 y = work[AL + c2]; if (LESS(work[C + y], y, work[C + x], x)) { c1 = c2; x = y; } }
                    if (LESS(work[C + x], x, work[C + last], last)) { work[AL + q] = x; q = c1; }
                    else break;
                }
                if (alive > 0) work[AL + q] = last;
                if (rp == 0) a = top; else b = top;
            }
            work[C + uid] = work[C + a] + work[C + b];
            work[PAR + a] = uid; work[PAR + b] = uid;
            i32 q = alive; alive += 1;
            while (q > 0) {
                i32 par = (q - 1) / 2, y = work[AL + par];
                if (LESS(work[C + uid], uid, work[C + y], y)) { work[AL + q] = y; q = par; }
                else break;
            }
            work[AL + q] = uid;
            uid += 1;
        }
        i32 root = uid - 1, mx = 0;
        for (i32 j = 0; j < nidx; j++) {
            i32 s = work[ORD + j], d = 0, x = s;
            while (x != root) { x = work[PAR + x]; d += 1; }
            lens[base + s] = d;
            if (d > mx) mx = d;
        }
        if (mx > limit) {
            i64 Kr = 0;
            for (i32 j = 0; j < nidx; j++) {
                i32 s = work[ORD + j];
                if (lens[base + s] > limit) lens[base + s] = limit;
                Kr += (i64)1 << (limit - lens[base + s]);
            }
            i64 full = (i64)1 << limit;
            while (Kr > full) {
                i32 done = 0;
                for (i32 j = 0; j < nidx; j++) work[AL + j] = work[ORD + j];
                for (i32 j = 1; j < nidx; j++) {
                    i32 x = work[AL + j], q = j - 1;
                    while (q >= 0) {
                        i32 y = work[AL + q];
                        if (lens[base + y] < lens[base + x] || (lens[base + y] == lens[base + x] && counts[base + y] > counts[base + x])) { work[AL + q + 1] = y; q--; }
                        else break;
                    }
                    work[AL + q + 1] = x;
                }
                for (i32 j = 0; j < nidx; j++) {
                    i32 s = work[AL + j];
                    if (lens[base + s] < limit) {
                        Kr -= (i64)1 << (limit - lens[base + s] - 1); lens[base + s] += 1;
                        if (Kr <= full) { done = 1; break; }
                    }
                }
                if (done) break;
            }
            for (i32 j = 0; j < nidx; j++) work[AL + j] = work[ORD + j];
            for (i32 j = 1; j < nidx; j++) {
                i32 x = work[AL + j], q = j - 1;
                while (q >= 0) {
                    i32 y = work[AL + q];
                    if (counts[base + y] < counts[base + x]) { work[AL + q + 1] = y; q--; }
                    else break;
                }
                work[AL + q + 1] = x;
            }
            for (i32 j = 0; j < nidx; j++) {
                i32 s = work[AL + j];
                while (lens[base + s] > 1 && Kr + ((i64)1 << (limit - lens[base + s])) <= full) { Kr += (i64)1 << (limit - lens[base + s]); lens[base + s] -= 1; }
            }
        }
    }
    return 0;
}

/* ---------------------------------------------------------------- numpy's introsort argsort (tie order) */
EXPORT i32 argsort_np(const double *v, i32 num, i32 *idx, i32 *stack) {
    for (i32 i = 0; i < num; i++) idx[i] = i;
    if (num < 2) return 0;
    i32 pl = 0, pr = num - 1, sp = 0, cdepth = 0, t = num, tmp;
    while (t > 1) { t >>= 1; cdepth++; }
    cdepth *= 2;
    for (;;) {
        if (cdepth < 0) {
            i32 n = pr - pl + 1, a = pl - 1, l = n >> 1;
            while (l > 0) {
                tmp = idx[a + l]; i32 i = l, j = l << 1;
                while (j <= n) {
                    if (j < n && v[idx[a + j]] < v[idx[a + j + 1]]) j++;
                    if (v[tmp] < v[idx[a + j]]) { idx[a + i] = idx[a + j]; i = j; j += j; }
                    else break;
                }
                idx[a + i] = tmp;
                l--;
            }
            while (n > 1) {
                tmp = idx[a + n]; idx[a + n] = idx[a + 1]; n--;
                i32 i = 1, j = 2;
                while (j <= n) {
                    if (j < n && v[idx[a + j]] < v[idx[a + j + 1]]) j++;
                    if (v[tmp] < v[idx[a + j]]) { idx[a + i] = idx[a + j]; i = j; j += j; }
                    else break;
                }
                idx[a + i] = tmp;
            }
        } else {
            while (pr - pl > 15) {
                i32 pm = pl + ((pr - pl) >> 1);
                if (v[idx[pm]] < v[idx[pl]]) { tmp = idx[pm]; idx[pm] = idx[pl]; idx[pl] = tmp; }
                if (v[idx[pr]] < v[idx[pm]]) { tmp = idx[pr]; idx[pr] = idx[pm]; idx[pm] = tmp; }
                if (v[idx[pm]] < v[idx[pl]]) { tmp = idx[pm]; idx[pm] = idx[pl]; idx[pl] = tmp; }
                double vp = v[idx[pm]];
                i32 pi = pl, pj = pr - 1;
                tmp = idx[pm]; idx[pm] = idx[pj]; idx[pj] = tmp;
                for (;;) {
                    pi++;
                    while (v[idx[pi]] < vp) pi++;
                    pj--;
                    while (vp < v[idx[pj]]) pj--;
                    if (pi >= pj) break;
                    tmp = idx[pi]; idx[pi] = idx[pj]; idx[pj] = tmp;
                }
                i32 pk = pr - 1;
                tmp = idx[pi]; idx[pi] = idx[pk]; idx[pk] = tmp;
                cdepth--;
                if (pi - pl < pr - pi) { stack[sp] = pi + 1; stack[sp + 1] = pr; stack[sp + 2] = cdepth; sp += 3; pr = pi - 1; }
                else { stack[sp] = pl; stack[sp + 1] = pi - 1; stack[sp + 2] = cdepth; sp += 3; pl = pi + 1; }
            }
            for (i32 pi = pl + 1; pi <= pr; pi++) {
                i32 vi = idx[pi]; double vp = v[vi]; i32 pj = pi;
                while (pj > pl && vp < v[idx[pj - 1]]) { idx[pj] = idx[pj - 1]; pj--; }
                idx[pj] = vi;
            }
        }
        if (sp == 0) break;
        sp -= 3;
        pl = stack[sp]; pr = stack[sp + 1]; cdepth = stack[sp + 2];
    }
    return 0;
}

/* ---------------------------------------------------------------- clustering */
EXPORT i32 cost_argmin(const i32 *indptr, i32 rows, const i32 *cols, const double *vals, const double *LT, i32 K, i32 *new_, double *cur, double *acc) {
    for (i32 r = 0; r < rows; r++) {
        for (i32 t = 0; t < K; t++) acc[t] = 0.0;
        for (i32 j = indptr[r]; j < indptr[r + 1]; j++) {
            i64 b = (i64)cols[j] * K; double v = vals[j];
            for (i32 t = 0; t < K; t++) acc[t] += v * LT[b + t];
        }
        i32 best = 0;
        for (i32 t = 1; t < K; t++) if (acc[t] < acc[best]) best = t;
        new_[r] = best; cur[r] = acc[best];
    }
    return 0;
}

/* ---------------------------------------------------------------- 1.2 sound: ADPCM (tools/snd/adpcm.py) */
/* The numba functions _decode_core, _encode_core (+ _greedy_err, _beam_block, _pack) and resample._resample_core,
 * in int64 like numba.  The beam and the pool keep their lists with the insert-as-you-go selection of
 * patcher/src/kernels.js (same result as the Python sort + dedupe; checked by tests/test_ckernels.py). */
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

EXPORT i32 lzb_compress(const u8 *d, i32 n, i32 chain, u8 *out, u8 *work) {
    LZ z; u32 bits = lz_bits(n);
    z.d = d; z.n = n; z.chain = chain; z.mask = ((u32)1 << bits) - 1;
    z.prev = carve(&work, 4 * (i64)n);
    z.hkey = carve(&work, 4 * ((i64)1 << bits)); z.hval = carve(&work, 4 * ((i64)1 << bits));
    for (u32 h = 0; h <= z.mask; h++) z.hval[h] = -1;
    i32 o = 0, lit0 = 0, i = 0, lim = n - LZ_MINMATCH + 1;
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

/* decompress(c, n) (mode 0: the whole stream, must give n bytes) / decompress_n(c, n) (mode 1: sequences until n bytes
 * are out, the stream must end there).  -> n, or -1 (the Python version's assertion fails) */
EXPORT i32 lzb_decompress(const u8 *c, i32 clen, i32 n, i32 mode, u8 *out) {
    i32 ip = 0, op = 0;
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
