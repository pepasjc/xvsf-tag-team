/* The DSM5 sprite encoder and its reference decoder (pepa.codec.sprite.dsm5 encode / _decode, with the parts of dsm4 and
 * dsm it uses) in C.  Compiled with xvk.c into the same modules; same rules: no libc, scratch from the caller.
 *
 * The bytes are the Python encoder's: same candidates in the same order, same first-wins rule on equal costs.  What is
 * faster here without a change of the result:
 *   - rows with the same bytes, the same row above and the same left neighbour are priced once per model (price),
 *     as a table state x next state -> cheapest op; the tiles then only chain those tables;
 *   - costs are integers (1/16 bit; "no code" counts in steps of 2^24, see slow_strip), so the order of the sums does not matter;
 *   - the entropy comparisons (context merging, op classes) run on x log2 x differences over the symbols that change; where
 *     two candidates are closer than MARGIN the reference's own sums decide, in numpy's order of additions, with the log2
 *     of the reference builds.
 * tests/test_ckernels.py compares sections with the Python encoder; tests/test_builder20.py whole images. */
#include <stdint.h>
typedef int32_t i32; typedef uint32_t u32; typedef uint8_t u8; typedef uint16_t u16; typedef int64_t i64; typedef uint64_t u64;

#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#elif defined(__wasm__)
#define EXPORT __attribute__((visibility("default")))
#else
#define EXPORT
#endif

enum { P = 6, LIMIT = 12, ZERO = 256, START = 257, ESC = 256, NLIT = 257, HDR = 20, OESC = 257, NOPS = 258, NCTX = 4096, MAXKM = 8, MAXK = 256 };
#define NONE ((i64)1 << 30)
#define NON 0x1000000                                    /* "no code" in priced costs */
#define UNIT 16                                          /* priced costs: 1/16 bit */
#define MARGIN 1e-6
#define INF __builtin_inf()

static void zero(void *p, i64 n) { __builtin_memset(p, 0, (uintptr_t)n); }                 /* wasm: memory.fill / memory.copy */
static void copy(void *d, const void *s, i64 n) { __builtin_memcpy(d, s, (uintptr_t)n); }

typedef struct { u8 *p, *end; i32 bad; } Mem;
static void *take(Mem *m, i64 n) {
    n = (n + 15) & ~(i64)15;
    if (m->end - m->p < n) { m->bad = 1; return 0; }
    void *r = m->p; m->p += n; return r;
}

/* ---------------------------------------------------------------- log2 */
static double rough_log2(double x) {                      /* fast, about 1e-16 relative */
    union { double d; u64 u; } v; v.d = x;
    i32 e = (i32)((v.u >> 52) & 0x7FF) - 1022;
    v.u = (v.u & 0x800FFFFFFFFFFFFFULL) | ((u64)1022 << 52);
    double m = v.d;
    if (m < 0.7071067811865476) { m = m * 2.0; e -= 1; }
    double s = (m - 1.0) / (m + 1.0), z = s * s, p = 1.0 / 23.0;
    p = p * z + 1.0 / 21.0; p = p * z + 1.0 / 19.0; p = p * z + 1.0 / 17.0; p = p * z + 1.0 / 15.0; p = p * z + 1.0 / 13.0;
    p = p * z + 1.0 / 11.0; p = p * z + 1.0 / 9.0; p = p * z + 1.0 / 7.0; p = p * z + 1.0 / 5.0; p = p * z + 1.0 / 3.0; p = p * z + 1.0;
    return (double)e + (2.0 * s * p) * 1.4426950408889634;
}

/* log2 as the C library of the reference builds computes it (Windows ucrtbase, which numpy calls): ln(1 + i / 64) in two
 * parts, a short series for the rest, plain doubles.  About 1 result in 650 is not the nearest double, and one such last
 * bit decides between two equal merges, so the encoder follows it.  tests/test_ckernels.py compares it with numpy. */
static const double LN_HI[65] = {
    0.0, 0.015504181385040283, 0.030771613121032715, 0.04580950736999512, 0.06062459945678711, 0.07522338628768921, 0.08961212635040283,
    0.10379678010940552, 0.11778301000595093, 0.1315762996673584, 0.14518195390701294, 0.15860497951507568, 0.17185020446777344, 0.18492233753204346,
    0.19782572984695435, 0.2105647325515747, 0.22314351797103882, 0.23556602001190186, 0.24783611297607422, 0.259957492351532, 0.2719336748123169,
    0.2837681174278259, 0.2954641580581665, 0.3070250153541565, 0.31845372915267944, 0.3297532796859741, 0.34092652797698975, 0.3519763946533203,
    0.36290544271469116, 0.3737163543701172, 0.38441169261932373, 0.39499378204345703, 0.4054650664329529, 0.4158278703689575, 0.42608433961868286,
    0.43623673915863037, 0.4462870955467224, 0.4562373757362366, 0.46608972549438477, 0.4758458733558655, 0.4855077862739563, 0.4950772523880005,
    0.5045560002326965, 0.5139456987380981, 0.5232481360435486, 0.5324647426605225, 0.5415972471237183, 0.5506470799446106, 0.5596157312393188,
    0.5685046911239624, 0.5773153305053711, 0.5860490202903748, 0.5947070717811584, 0.6032907962799072, 0.6118015050888062, 0.6202403903007507,
    0.6286086440086365, 0.6369074583053589, 0.6451379060745239, 0.6533012390136719, 0.6613984704017639, 0.6694306135177612, 0.6773988008499146,
    0.6853039860725403, 0.6931471228599548,
};
static const double LN_LO[65] = {
    0.0, 5.150924970947729e-09, 4.554572097352728e-08, 2.8661299085979178e-08, 2.2359647733205606e-08, 3.494989831671423e-08, 3.23392843005887e-08,
    1.3572238047247937e-08, 2.565043252680442e-08, 5.8121360874151214e-08, 5.593748495782881e-08, 5.066156290049962e-08, 5.2458885784840096e-08,
    9.619685356326535e-10, 1.3482965534659446e-08, 3.65557749306383e-08, 3.334317093740692e-08, 5.130086505360884e-08, 5.0928507038030605e-08,
    3.2085394084550206e-08, 4.067132486430042e-08, 5.570281867061252e-08, 5.483566937248043e-08, 1.99407553679345e-08, 1.9658551724508723e-09,
    6.686493860720673e-09, 5.899360346421134e-08, 2.8503857872155447e-08, 5.097467729102845e-08, 5.542346689332102e-08, 6.29100830926604e-09,
    2.6197411946856394e-08, 4.167521150111864e-08, 2.477475344608208e-08, 5.569221720179642e-08, 2.761628769925529e-08, 7.081697099423215e-09,
    5.774535102211518e-08, 4.43021445893362e-09, 3.1514098435749586e-08, 2.9507744508973667e-08, 1.4409851026316715e-08, 1.0519698753855183e-08,
    5.2364136172269755e-08, 7.72099925253243e-09, 5.620894938293642e-08, 3.5309026109857795e-08, 3.8008051683556824e-08, 5.669610383861464e-08,
    4.4228706309734985e-08, 3.452945251056811e-08, 2.4713203453044743e-08, 3.596553434224872e-08, 5.5158177035778086e-08, 3.601718675118614e-08,
    1.9451106796429618e-08, 1.5413737663134935e-08, 3.931710344901745e-09, 5.5299060775883977e-08, 3.2999073763758614e-08, 1.184360109224461e-08,
    4.0424868036830135e-08, 2.274189159002843e-08, 1.702637913334092e-08, 5.7699990475432854e-08,
};

static double ref_log2(double x) {
    const double HI = 0x1.7154400000000p+0, LO = 0x1.b295c17f0bbbep-19;                 /* log2(e) */
    union { double d; u64 u; } v; v.d = x;
    if (x <= 0) return -INF;
    if (v.u >= 0x3fee0faa00000000ULL && v.u <= 0x3ff1082c00000000ULL) {
        double r = x - 1.0, u = r / (r + 2.0), c = u * r; u = u + u;
        double z = u * u, p = z * 0x1.c8034c85dfff0p-12; p = p + 0x1.2492307f1519fp-9; p = p * z; p = p + 0x1.9999999bac6d4p-7; p = p * z;
        p = p + 0x1.55555555554e6p-4; p = p * (z * u);
        v.d = r; v.u &= 0xffffffff00000000ULL;
        double h = v.d, l = (p - c) + (r - h);
        return ((l * LO + h * LO) + l * HI) + h * HI;
    }
    i32 e = (i32)(v.u >> 52 & 0x7FF) - 1023, i = (i32)(v.u >> 46 & 63) + (i32)(v.u >> 45 & 1);
    v.u = (v.u & 0x000FFFFFFFFFFFFFULL) | 0x3fe0000000000000ULL;
    double F = (double)(64 + i) * 0.0078125, f = v.d - F, u = f / (f * 0.5 + F), z = u * u;
    double p = z * 0x1.249423bd94741p-9; p = p + 0x1.9999999865edep-7; p = p * z; p = p + 0x1.5555555555557p-4; p = p * z;
    double q = (p * u + u) + LN_LO[i];
    return ((double)e + LN_HI[i] * HI) + ((q * LO + LN_HI[i] * LO) + q * HI);
}

/* a * b + c rounded once (the reference's matrix product runs on fused instructions; WebAssembly has none): exact sums,
 * the small parts rounded to odd (Boldo, Melquiond) */
typedef struct { double h, l; } DD;
static inline DD two_sum(double a, double b) { double s = a + b, v = s - a; DD r = { s, (a - (s - v)) + (b - v) }; return r; }
static inline DD two_mul(double a, double b) {
    const double C = 134217729.0;
    double p = a * b, t = C * a, ah = t - (t - a), al = a - ah; t = C * b; double bh = t - (t - b), bl = b - bh;
    DD r = { p, ((ah * bh - p) + ah * bl + al * bh) + al * bl }; return r;
}
static double fused(double a, double b, double c) {
    DD u = two_mul(a, b), t = two_sum(c, u.l), v = two_sum(u.h, t.h), z = two_sum(t.l, v.l);
    union { double d; u64 u; } x; x.d = z.h;
    if (z.l != 0 && !(x.u & 1)) x.u += (z.l > 0) == (z.h > 0) ? 1 : -1;
    return v.h + x.d;
}

/* numpy's pairwise add.reduce */
static double pw(const double *t, i32 n) {
    if (n < 8) { double r = 0.0; for (i32 i = 0; i < n; i++) r += t[i]; return r; }
    if (n <= 128) {
        double r0 = t[0], r1 = t[1], r2 = t[2], r3 = t[3], r4 = t[4], r5 = t[5], r6 = t[6], r7 = t[7];
        i32 i = 8;
        for (; i < n - (n % 8); i += 8) { r0 += t[i]; r1 += t[i + 1]; r2 += t[i + 2]; r3 += t[i + 3]; r4 += t[i + 4]; r5 += t[i + 5]; r6 += t[i + 6]; r7 += t[i + 7]; }
        double r = ((r0 + r1) + (r2 + r3)) + ((r4 + r5) + (r6 + r7));
        for (; i < n; i++) r += t[i];
        return r;
    }
    i32 n2 = n / 2; n2 -= n2 % 8;
    return pw(t, n2) + pw(t + n2, n - n2);
}

/* ---------------------------------------------------------------- Huffman lengths (dsm.hufflens) */
typedef struct { i64 w[2 * NOPS]; i32 dep[2 * NOPS], par[2 * NOPS], hp[2 * NOPS], nz[NOPS], bw[NOPS]; } Huf;
static inline i32 less(const Huf *H, i32 x, i32 y) {
    return H->w[x] < H->w[y] || (H->w[x] == H->w[y] && (H->dep[x] < H->dep[y] || (H->dep[x] == H->dep[y] && x < y)));
}
static void sift(Huf *H, i32 q, i32 hn, i32 v) {
    for (;;) {
        i32 c = 2 * q + 1; if (c >= hn) break;
        i32 x = H->hp[c];
        if (c + 1 < hn && less(H, H->hp[c + 1], x)) { c++; x = H->hp[c]; }
        if (!less(H, x, v)) break;
        H->hp[q] = x; q = c;
    }
    H->hp[q] = v;
}
static void hufflens(Huf *H, const i64 *f, i32 n, u8 *lens) {
    i32 m = 0;
    for (i32 s = 0; s < n; s++) { lens[s] = 0; if (f[s] > 0) H->nz[m++] = s; }
    if (!m) return;
    if (m == 1) { lens[H->nz[0]] = 1; return; }
    for (i32 j = 0; j < m; j++) { i32 s = H->nz[j]; H->w[s] = f[s]; H->dep[s] = 0; H->par[s] = -1; H->hp[j] = s; }
    i32 hn = m, nxt = n;
    for (i32 j = hn / 2 - 1; j >= 0; j--) sift(H, j, hn, H->hp[j]);
    while (hn > 1) {
        i32 a = H->hp[0]; hn--; sift(H, 0, hn, H->hp[hn]);
        i32 b = H->hp[0];
        H->w[nxt] = H->w[a] + H->w[b]; H->dep[nxt] = (H->dep[a] > H->dep[b] ? H->dep[a] : H->dep[b]) + 1;
        H->par[nxt] = -1; H->par[a] = nxt; H->par[b] = nxt;
        sift(H, 0, hn, nxt);                              /* pop + push in one: the heap's order is total */
        nxt++;
    }
    i32 mx = 0;
    for (i32 j = 0; j < m; j++) {
        i32 s = H->nz[j], d = 0, u = s;
        while (H->par[u] >= 0) { u = H->par[u]; d++; }
        H->dep[s] = d; if (d > mx) mx = d;
    }
    i32 *D = H->dep;
    if (mx > LIMIT) {
        i64 cap = (i64)1 << LIMIT, kraft = 0;
        for (i32 j = 0; j < m; j++) { i32 s = H->nz[j]; if (D[s] > LIMIT) D[s] = LIMIT; kraft += (i64)1 << (LIMIT - D[s]); H->bw[j] = s; }
        for (i32 j = 1; j < m; j++) {
            i32 x = H->bw[j], q = j - 1;
            while (q >= 0 && f[H->bw[q]] > f[x]) { H->bw[q + 1] = H->bw[q]; q--; }
            H->bw[q + 1] = x;
        }
        while (kraft > cap)
            for (i32 j = 0; j < m; j++) {
                i32 s = H->bw[j];
                if (D[s] < LIMIT) { kraft -= (i64)1 << (LIMIT - D[s] - 1); D[s]++; if (kraft <= cap) break; }
            }
        while (kraft < cap) {
            i32 changed = 0;
            for (i32 j = m - 1; j >= 0; j--) {
                i32 s = H->bw[j];
                if (D[s] > 1) {
                    i64 add = (i64)1 << (LIMIT - D[s]);
                    if (kraft + add <= cap) { D[s]--; kraft += add; changed = 1; if (kraft == cap) break; }
                }
            }
            if (!changed) break;
        }
    }
    for (i32 j = 0; j < m; j++) lens[H->nz[j]] = (u8)D[H->nz[j]];
}

static i32 nonzero(const i64 *h, i32 n) { i32 c = 0; for (i32 i = 0; i < n; i++) c += h[i] != 0; return c; }
static void lens0(Huf *H, const i64 *h, i32 n, u8 *lens) { if (nonzero(h, n) <= 1) zero(lens, n); else hufflens(H, h, n, lens); }

static void codes_of(const u8 *lens, i32 n, u16 *rev) {   /* dsm4._codes */
    i32 cnt[LIMIT + 2], next[LIMIT + 2], c = 0;
    zero(cnt, sizeof cnt);
    for (i32 s = 0; s < n; s++) { rev[s] = 0; if (lens[s]) cnt[lens[s]]++; }
    for (i32 l = 1; l <= LIMIT; l++) { c <<= 1; next[l] = c; c += cnt[l]; }
    for (i32 s = 0; s < n; s++) {
        i32 l = lens[s]; if (!l) continue;
        i32 v = next[l]++, r = 0;
        for (i32 i = 0; i < l; i++) { r = r << 1 | (v & 1); v >>= 1; }
        rev[s] = (u16)r;
    }
}

static i64 sub_bytes(const u8 *lens, i32 n, i32 size) {
    u16 rev[NOPS]; u8 top[64]; i32 any = 0;
    for (i32 s = 0; s < n; s++) any |= lens[s] > P;
    if (!any) return 0;
    codes_of(lens, n, rev); zero(top, 64);
    for (i32 s = 0; s < n; s++) if (lens[s] > P && lens[s] > top[rev[s] & 63]) top[rev[s] & 63] = lens[s];
    i64 t = 0;
    for (i32 i = 0; i < 64; i++) if (top[i]) t += (i64)size << (top[i] - P);
    return t;
}

/* dsm4._prune: escapable = the first 256 symbols.  h[esc] may be anything; -> lens, out */
static void prune(Huf *H, const i64 *h, i32 n, i32 esc, i32 size, u8 *lens, u8 *out) {
    static const i32 limits[10] = { 0, 8, 16, 32, 64, 128, 256, 512, 1024, 4096 };
    i64 hh[NOPS], sav[NOPS]; u8 l0[NOPS], L[NOPS], o[NOPS];
    zero(out, n);
    if (nonzero(h, n) <= 1) { zero(lens, n); return; }
    copy(hh, h, 8 * n); hh[esc] = 1; hufflens(H, hh, n, l0);
    for (i32 s = 0; s < n; s++) sav[s] = h[s] * (l0[esc] + 8 - l0[s]);
    i64 best = -1; i32 last = -1;
    for (i32 q = 0; q < 10; q++) {
        i32 cnt = 0; i64 moved = 0;
        for (i32 s = 0; s < n; s++) {
            o[s] = s < 256 && h[s] > 0 && l0[s] > P && sav[s] < limits[q];
            hh[s] = o[s] ? 0 : h[s]; if (o[s]) { cnt++; moved += h[s]; }
        }
        if (cnt == last) continue;                        /* the set only grows: the same set again costs the same */
        last = cnt;
        hh[esc] = h[esc] + moved;
        lens0(H, hh, n, L);
        i64 bits = 8 * moved;
        for (i32 s = 0; s < n; s++) bits += hh[s] * L[s];
        bits += 8 * sub_bytes(L, n, size);
        if (best < 0 || bits < best) { best = bits; copy(lens, L, n); copy(out, o, n); }
    }
}

/* ---------------------------------------------------------------- the encoder's state */
typedef struct { u8 v[8], up[8]; u8 left, mask, blank, w; u16 ctx[8]; } Row;       /* bytes inverted: transparent is 0 */
typedef struct {
    i32 Km, K, mlen;
    i32 delta[MAXKM][NOPS]; u8 oesc[MAXKM][NOPS], olen[MAXKM][NOPS];
    i32 osole[MAXKM], lsole[MAXK];
    u8 llen[MAXK][NLIT];                                  /* pixel domain */
    u8 tmap[NCTX];                                        /* pixel domain */
    /* codes */
    i64 op_len[MAXKM][ZERO + 1]; i32 op_code[MAXKM][ZERO + 1]; u8 op_next[MAXKM][ZERO + 1];
    u8 table[NCTX];                                       /* by the context of inverted bytes */
    i32 lit_len[MAXK][256], lit_code[MAXK][256];          /* by inverted byte */
} Model;

typedef struct {
    Mem mem; Huf H;
    i32 R, nt, U;                                         /* strip rows, tiles, distinct rows */
    const i32 *at; u8 *first; i32 *rid[2];
    Row *row; const i32 *weight;                          /* 1/16 bit per literal, per tile */
    u32 *W;                                               /* U x 8 x 8: priced ops */
    u8 *model; i32 model_cap;
    i32 *hist; double *xl; i32 nxl;
    double *small; i32 nsmall;
} Enc;

static double xlog(Enc *E, double x) { i32 i = (i32)x; return i < E->nxl ? E->xl[i] : x * rough_log2(x); }

static double ratio_log2(Enc *E, i64 n, i64 c) {          /* ref_log2(n / c), kept for small counts */
    if (n < E->nsmall) {
        double *p = E->small + (n * (n - 1) / 2 + c - 1);
        if (*p == 0.0 && n != c) *p = ref_log2((double)n / (double)c);
        return *p;
    }
    return ref_log2((double)n / (double)c);
}

/* ---------------------------------------------------------------- op classes (dsm4._cluster) */
static void argsort_nb(const i64 *A, i32 n, i32 *R) {     /* numba's quicksort on indices */
    i32 lo[100], hi[100], k = 1;
    for (i32 i = 0; i < n; i++) R[i] = i;
    if (n < 2) return;
    lo[0] = 0; hi[0] = n - 1;
#define SWAP(a, b) { i32 t_ = R[a]; R[a] = R[b]; R[b] = t_; }
    while (k > 0) {
        k--; i32 low = lo[k], high = hi[k];
        while (high - low >= 15) {
            i32 mid = (low + high) >> 1;
            if (A[R[mid]] < A[R[low]]) SWAP(low, mid)
            if (A[R[high]] < A[R[mid]]) SWAP(high, mid)
            if (A[R[mid]] < A[R[low]]) SWAP(low, mid)
            i64 pv = A[R[mid]];
            SWAP(high, mid)
            i32 i = low, j = high - 1;
            for (;;) {
                while (i < high && A[R[i]] < pv) i++;
                while (j >= low && pv < A[R[j]]) j--;
                if (i >= j) break;
                SWAP(i, j)
                i++; j--;
            }
            SWAP(i, high)
            if (high - i > i - low) { if (high > i) { lo[k] = i + 1; hi[k] = high; k++; } high = i - 1; }
            else { if (i > low) { lo[k] = low; hi[k] = i - 1; k++; } low = i + 1; }
        }
        for (i32 i = low + 1; i <= high; i++) {
            i32 q = R[i], j = i; i64 v = A[q];
            while (j > low && v < A[R[j - 1]]) { R[j] = R[j - 1]; j--; }
            R[j] = q;
        }
    }
}

static double ent_seq(Enc *E, const i64 *t, const i64 *c, i32 n) {        /* dsm4._ent of t + c */
    i64 N = 0;
    for (i32 s = 0; s < n; s++) N += t[s] + (c ? c[s] : 0);
    if (!N) return 0.0;
    double r = 0.0;
    for (i32 s = 0; s < n; s++) { i64 x = t[s] + (c ? c[s] : 0); if (x > 0) r += (double)x * ratio_log2(E, N, x); }
    return r;
}

static void cluster(Enc *E, const i64 *C, i32 *cm, i32 K, i32 iters) {
    enum { NK = START + 1 };
    i64 T[MAXKM][NOPS], tot[NK], neg[NK], TT[MAXKM]; i32 order[NK];
    double S[MAXKM];                                      /* sum of x log2 x of a class */
    zero(T, sizeof T); zero(TT, sizeof TT);
    for (i32 v = 0; v < NK; v++) {
        tot[v] = 0;
        for (i32 s = 0; s < NOPS; s++) { i64 x = C[v * NOPS + s]; tot[v] += x; T[cm[v]][s] += x; }
        TT[cm[v]] += tot[v]; neg[v] = -tot[v];
    }
    for (i32 k = 0; k < K; k++) { S[k] = 0; for (i32 s = 0; s < NOPS; s++) S[k] += xlog(E, (double)T[k][s]); }
    argsort_nb(neg, NK, order);
    i32 sym[NOPS];
    for (i32 it = 0; it < iters; it++) {
        i32 changed = 0;
        for (i32 oi = 0; oi < NK; oi++) {
            i32 v = order[oi]; if (!tot[v]) continue;
            const i64 *c = C + v * NOPS; i32 ns = 0, k0 = cm[v];
            for (i32 s = 0; s < NOPS; s++) if (c[s]) sym[ns++] = s;
            for (i32 q = 0; q < ns; q++) { i32 s = sym[q]; S[k0] += xlog(E, (double)(T[k0][s] - c[s])) - xlog(E, (double)T[k0][s]); T[k0][s] -= c[s]; }
            TT[k0] -= tot[v];
            double cost[MAXKM], bc = 1e300; i32 best = k0, close = 0;
            for (i32 k = 0; k < K; k++) {
                double d = xlog(E, (double)(TT[k] + tot[v])) - xlog(E, (double)TT[k]);
                for (i32 q = 0; q < ns; q++) { i32 s = sym[q]; d -= xlog(E, (double)(T[k][s] + c[s])) - xlog(E, (double)T[k][s]); }
                cost[k] = d;
            }
            for (i32 k = 0; k < K; k++) {
                double g = cost[k] - (bc - 1e-9);
                if (g < MARGIN && g > -MARGIN) close = 1;
                if (cost[k] < bc - 1e-9) { bc = cost[k]; best = k; }
            }
            if (close) {
                bc = 1e300; best = k0;
                for (i32 k = 0; k < K; k++) {
                    double d = ent_seq(E, T[k], c, NOPS) - ent_seq(E, T[k], 0, NOPS);
                    if (d < bc - 1e-9) { bc = d; best = k; }
                }
            }
            if (best != k0) changed++;
            cm[v] = best;
            for (i32 q = 0; q < ns; q++) { i32 s = sym[q]; S[best] += xlog(E, (double)(T[best][s] + c[s])) - xlog(E, (double)T[best][s]); T[best][s] += c[s]; }
            TT[best] += tot[v];
        }
        if (!changed) break;
    }
}

/* ---------------------------------------------------------------- the op machine (dsm5._fit_ops) */
/* The op machine over all strips.  A row's place is state * nd + op, with the ops that occur numbered 0..nd-1 (id: per row,
 * op_of: back); `start` is the place before a strip.  go[place] = next state * nd. */
typedef struct { u16 id[NOPS], op_of[NOPS]; i32 nd, start; u16 *row; } Used;

static void ways(const Used *U_, const i32 (*delta)[NOPS], i32 s0, const u8 (*esc)[NOPS], i32 Km, i32 *go) {
    for (i32 k = 0; k < Km; k++) for (i32 d = 0; d < U_->nd; d++) { i32 op = U_->op_of[d]; go[k * U_->nd + d] = delta[k][esc[k][op] ? OESC : op] * U_->nd; }
    go[U_->start] = s0 * U_->nd;
}

/* T[state][op], and per row its state when st */
static void histogram(const Enc *E, const Used *U_, const i32 *go, i64 (*T)[NOPS], i32 Km, u8 *st) {
    i32 n[MAXKM * NOPS + 1], a = U_->start, nd = U_->nd; const u16 *id = U_->row; const u8 *first = E->first;
    zero(n, sizeof n); zero(T, (i64)Km * NOPS * 8);
    for (i32 i = 0; i < E->R; i++) { i32 g = go[first[i] ? U_->start : a]; a = g + id[i]; n[a]++; if (st) st[i] = (u8)(g / nd); }
    for (i32 k = 0; k < Km; k++) for (i32 d = 0; d < nd; d++) T[k][U_->op_of[d]] = n[k * nd + d];
}

/* H[place][op id of the next row] and T from it; h0: the ops of the first rows */
static void pairs(const Enc *E, const Used *U_, const i32 *go, i32 *H, i64 (*T)[NOPS], i32 Km) {
    i32 nd = U_->nd, S = U_->start, a = S; const u16 *id = U_->row; const u8 *first = E->first;
    zero(H, 4 * (i64)(S + 1) * nd); zero(T, (i64)Km * NOPS * 8);
    for (i32 i = 0; i < E->R; i++) { i32 p = first[i] ? S : a, o = id[i]; H[p * nd + o]++; a = go[p] + o; }
    for (i32 p = 0; p <= S; p++) {
        i32 k = go[p] / nd, sum[NOPS]; const i32 *h = H + (i64)p * nd;
        for (i32 d = 0; d < nd; d++) sum[d] = h[d];
        for (i32 d = 0; d < nd; d++) if (sum[d]) T[k][U_->op_of[d]] += sum[d];
    }
}

static void op_lens(Huf *H, const i64 *h, const u8 *esc, u8 *lens, i64 *out) {
    i64 hh[NOPS], m = 0;
    copy(hh, h, sizeof hh);
    for (i32 s = 0; s < 256; s++) if (esc[s]) { m += hh[s]; hh[s] = 0; }
    hh[OESC] = m;
    lens0(H, hh, NOPS, lens);
    if (out) copy(out, hh, sizeof hh);
}

typedef struct { i64 C[(START + 1) * NOPS]; i32 H[(MAXKM * NOPS + 1) * NOPS]; Used U; } Big;

static void fit_ops(Enc *E, Big *B, const u16 *ops, i32 Km, i32 (*delta)[NOPS], i32 *s0_, u8 (*lens)[NOPS], u8 (*esc)[NOPS], u8 *st) {
    i64 T[MAXKM][NOPS]; i32 cm[START + 1], rank[START + 1]; i64 tot[START + 1], h0[NOPS];
    const i32 R = E->R;
    zero(B->C, sizeof B->C); zero(h0, sizeof h0);
    i32 prev = START;
    for (i32 i = 0; i < R; i++) { if (E->first[i]) { prev = START; h0[ops[i]]++; } B->C[prev * NOPS + ops[i]]++; prev = ops[i]; }
    Used *U_ = &B->U; i32 go[MAXKM * NOPS + 1]; U_->nd = 0;
    {
        u8 any[NOPS]; zero(any, NOPS); for (i32 i = 0; i < R; i++) any[ops[i]] = 1;
        for (i32 s = 0; s < NOPS; s++) if (any[s]) { U_->id[s] = (u16)U_->nd; U_->op_of[U_->nd++] = (u16)s; }
        for (i32 i = 0; i < R; i++) U_->row[i] = U_->id[ops[i]];
        U_->start = Km * U_->nd;
    }
    const i32 nd = U_->nd;
    for (i32 v = 0; v <= START; v++) { tot[v] = 0; for (i32 s = 0; s < NOPS; s++) tot[v] += B->C[v * NOPS + s]; }
    for (i32 v = 0; v <= START; v++) { i32 r = 0; for (i32 u = 0; u <= START; u++) r += tot[u] > tot[v] || (tot[u] == tot[v] && u < v); rank[v] = r; }
    for (i32 v = 0; v <= START; v++) cm[v] = rank[v] % Km;
    cluster(E, B->C, cm, Km, 30);
    for (i32 k = 0; k < Km; k++) { for (i32 s = 0; s < NOPS; s++) delta[k][s] = cm[s]; delta[k][OESC] = cm[0]; }
    i32 s0 = cm[START], bs0 = s0; i64 best = -1;
    i32 bd[MAXKM][NOPS];
    zero(esc, (i64)Km * NOPS);
    for (i32 it = 0; it < 40; it++) {
        ways(U_, (const i32 (*)[NOPS])delta, s0, (const u8 (*)[NOPS])esc, Km, go); pairs(E, U_, go, B->H, T, Km);
        i64 bits = 0;
        for (i32 k = 0; k < Km; k++) {
            i64 hh[NOPS]; op_lens(&E->H, T[k], esc[k], lens[k], hh);
            for (i32 s = 0; s < NOPS; s++) bits += hh[s] * lens[k][s];
            bits += 8 * hh[OESC];
        }
        if (best < 0 || bits < best) { best = bits; copy(bd, delta, (i64)Km * NOPS * 4); bs0 = s0; }
        double cost[NOPS][MAXKM]; zero(cost, sizeof cost);
        for (i32 k = 0; k < Km; k++) {
            double t[NOPS], S, z;
            for (i32 s = 0; s < NOPS; s++) t[s] = (double)T[k][s] + 0.02;
            S = pw(t, NOPS); z = -ref_log2(0.02 / S);
            for (i32 s = 0; s < NOPS; s++) cost[s][k] = T[k][s] ? -ref_log2(t[s] / S) : z;
        }
        double near[NOPS][MAXKM]; for (i32 d = 0; d < nd; d++) for (i32 j = 0; j < MAXKM; j++) near[d][j] = cost[U_->op_of[d]][j];
        i32 same = 1;
        for (i32 k = 0; k < Km; k++)
            for (i32 v = 0; v < nd; v++) {
                i32 s = U_->op_of[v]; if (!T[k][s]) continue;
                const i32 *h = B->H + (i64)(k * nd + v) * nd; double a[MAXKM]; i32 any = 0, bj = 0;
                for (i32 j = 0; j < MAXKM; j++) a[j] = 0;
                for (i32 o = 0; o < nd; o++) if (h[o]) { double x = h[o]; any = 1; for (i32 j = 0; j < MAXKM; j++) a[j] += x * near[o][j]; }
                if (!any) continue;
                for (i32 j = 1; j < Km; j++) if (a[j] < a[bj]) bj = j;
                if (delta[k][s] != bj) { delta[k][s] = bj; same = 0; }
            }
        double b0 = INF; i32 n0 = 0;
        for (i32 j = 0; j < Km; j++) { double x = 0; for (i32 o = 0; o < NOPS; o++) if (h0[o]) x += cost[o][j] * (double)h0[o]; if (x < b0) { b0 = x; n0 = j; } }
        s0 = n0;
        if (same) break;
    }
    copy(delta, bd, (i64)Km * NOPS * 4); s0 = bs0;
    for (i32 it = 0; it < 12; it++) {
        ways(U_, (const i32 (*)[NOPS])delta, s0, (const u8 (*)[NOPS])esc, Km, go); histogram(E, U_, go, T, Km, 0);
        i32 same = 1; u8 L[NOPS], o[NOPS];
        for (i32 k = 0; k < Km; k++) {
            T[k][OESC] = 0; prune(&E->H, T[k], NOPS, OESC, 4, L, o);
            for (i32 s = 0; s < NOPS; s++) if (o[s] && !esc[k][s]) { esc[k][s] = 1; same = 0; }
        }
        if (same) break;
    }
    ways(U_, (const i32 (*)[NOPS])delta, s0, (const u8 (*)[NOPS])esc, Km, go); histogram(E, U_, go, T, Km, st);
    for (i32 k = 0; k < Km; k++) op_lens(&E->H, T[k], esc[k], lens[k], 0);
    *s0_ = s0;
}

/* ---------------------------------------------------------------- contexts -> tables */
static double ent_np(Enc *E, const i32 *a, const i32 *b, double *tmp) {   /* dsm._ent of a + b */
    i64 n = 0;
    for (i32 s = 0; s < NLIT; s++) n += a[s] + (b ? b[s] : 0);
    if (n < 1) n = 1;
    for (i32 s = 0; s < NLIT; s++) { i32 c = a[s] + (b ? b[s] : 0); tmp[s] = c ? (double)c * ratio_log2(E, n, c) : 0.0; }
    return pw(tmp, NLIT);
}

static void merge_init(Enc *E, const i32 *hist, const i32 *used, i32 nu, i32 K, i32 *tmap) {      /* dsm._merge_init */
    Mem save = E->mem; Mem *M = &E->mem;
    i32 K0 = K * 4 > 800 ? K * 4 : 800; if (K0 > nu) K0 = nu;
    i64 *tot = take(M, 8 * (i64)nu); i32 *order = take(M, 4 * (i64)nu), *tmp_o = take(M, 4 * (i64)nu), *lab = take(M, 4 * (i64)nu);
    i32 *C = take(M, 4 * (i64)K0 * NLIT); i64 *CT = take(M, 8 * (i64)K0);
    u16 *sy = take(M, 2 * (i64)K0 * NLIT); i32 *ns = take(M, 4 * (i64)K0);
    double *Mx = take(M, 8 * (i64)K0 * K0), *Ex = take(M, 8 * (i64)K0 * K0), *En = take(M, 8 * (i64)K0), *rmin = take(M, 8 * (i64)K0);
    u8 *alive = take(M, K0); double tmp[NLIT];
    if (M->bad) return;
    for (i32 i = 0; i < nu; i++) { const i32 *h = hist + (i64)used[i] * NLIT; i64 t = 0; for (i32 s = 0; s < NLIT; s++) t += h[s]; tot[i] = t; order[i] = i; }
    for (i32 w = 1; w < nu; w *= 2) {                     /* stable, largest first */
        for (i32 a = 0; a < nu; a += 2 * w) {
            i32 m = a + w < nu ? a + w : nu, e = a + 2 * w < nu ? a + 2 * w : nu, x = a, y = m, o = a;
            while (x < m || y < e) tmp_o[o++] = y >= e || (x < m && tot[order[x]] >= tot[order[y]]) ? order[x++] : order[y++];
        }
        i32 *t = order; order = tmp_o; tmp_o = t;
    }
    for (i32 i = 0; i < K0; i++) { copy(C + (i64)i * NLIT, hist + (i64)used[order[i]] * NLIT, 4 * NLIT); lab[order[i]] = i; }
    if (nu > K0) {
        Mem s2 = *M;
        double *L = take(M, 8 * (i64)NLIT * K0), *acc = take(M, 8 * (i64)K0);        /* by symbol, then seed */
        if (M->bad) return;
        for (i32 t = 0; t < K0; t++) {
            for (i32 s = 0; s < NLIT; s++) tmp[s] = (double)C[(i64)t * NLIT + s] + 0.5;
            double S = pw(tmp, NLIT), z = -ref_log2(0.5 / S);
            for (i32 s = 0; s < NLIT; s++) L[(i64)s * K0 + t] = tmp[s] == 0.5 ? z : -ref_log2(tmp[s] / S);
        }
        for (i32 q = K0; q < nu; q++) {
            const i32 *h = hist + (i64)used[order[q]] * NLIT; i32 b = 0;
            for (i32 t = 0; t < K0; t++) acc[t] = 0;
            for (i32 s = 0; s < NLIT; s++) if (h[s]) { double x = h[s]; const double *l = L + (i64)s * K0; for (i32 t = 0; t < K0; t++) acc[t] += x * l[t]; }
            for (i32 t = 1; t < K0; t++) if (acc[t] < acc[b]) b = t;
            double lo = acc[b], be = INF;
            for (i32 t = 0; t < K0; t++) {                /* equal but for the last bits: the sums of the reference's product */
                if (acc[t] > lo + MARGIN) continue;
                double p0 = 0; i32 s = 0;                 /* (OpenBLAS on one thread cuts the 257 columns at 128 and 192) */
                for (i32 cut = 0; cut < 3; cut++) {
                    double x = 0; i32 e = cut == 0 ? 128 : cut == 1 ? 192 : NLIT;
                    for (; s < e; s++) if (h[s]) x = fused(h[s], L[(i64)s * K0 + t], x);
                    p0 += x;
                }
                if (p0 < be) { be = p0; b = t; }
            }
            lab[order[q]] = b;
        }
        for (i32 q = K0; q < nu; q++) { const i32 *h = hist + (i64)used[order[q]] * NLIT; i32 *c = C + (i64)lab[order[q]] * NLIT; for (i32 s = 0; s < NLIT; s++) c[s] += h[s]; }
        i32 bad = M->bad; *M = s2; M->bad = bad;
    }
    for (i32 i = 0; i < K0; i++) {
        i32 n = 0; i64 t = 0; const i32 *c = C + (i64)i * NLIT;
        for (i32 s = 0; s < NLIT; s++) if (c[s]) { sy[(i64)i * NLIT + n++] = (u16)s; t += c[s]; }
        ns[i] = n; CT[i] = t; alive[i] = 1; En[i] = ent_np(E, c, 0, tmp);
    }
/* the growth of the code length when i and j merge: only symbols of both count */
#define GROW(i, j, r) { i32 a_ = (i), b_ = (j); if (ns[a_] > ns[b_]) { i32 t_ = a_; a_ = b_; b_ = t_; } \
        const i32 *ca = C + (i64)a_ * NLIT, *cb = C + (i64)b_ * NLIT; const u16 *q_ = sy + (i64)a_ * NLIT; \
        double d_ = xlog(E, (double)(CT[a_] + CT[b_])) - xlog(E, (double)CT[a_]) - xlog(E, (double)CT[b_]); \
        for (i32 e_ = 0; e_ < ns[a_]; e_++) { i32 s_ = q_[e_], y_ = cb[s_]; if (y_) { i32 x_ = ca[s_]; d_ -= xlog(E, (double)(x_ + y_)) - xlog(E, (double)x_) - xlog(E, (double)y_); } } r = d_; }
    for (i32 i = 0; i < K0; i++) {
        double *m = Mx + (i64)i * K0, *x = Ex + (i64)i * K0; rmin[i] = INF;
        for (i32 j = 0; j < K0; j++) { m[j] = INF; x[j] = -INF; }
        for (i32 j = i + 1; j < K0; j++) { GROW(i, j, m[j]) if (m[j] < rmin[i]) rmin[i] = m[j]; }
    }
    for (i32 ncl = K0; ncl > K; ncl--) {
        double lo = INF, be = INF; i32 i = -1, j = -1;
        for (i32 r = 0; r < K0; r++) if (alive[r] && rmin[r] < lo) lo = rmin[r];
        for (i32 r = 0; r < K0; r++) {
            if (!alive[r] || rmin[r] > lo + MARGIN) continue;
            double *m = Mx + (i64)r * K0, *x = Ex + (i64)r * K0;
            for (i32 c = r + 1; c < K0; c++) {
                if (m[c] > lo + MARGIN) continue;
                if (x[c] < -1e200) {                       /* not known yet; the reference takes the merged row away first */
                    double e = ent_np(E, C + (i64)r * NLIT, C + (i64)c * NLIT, tmp); x[c] = x[c] == -INF ? (e - En[r]) - En[c] : (e - En[c]) - En[r];
                }
                if (x[c] < be) { be = x[c]; i = r; j = c; }
            }
        }
        i32 *ci = C + (i64)i * NLIT; const i32 *cj = C + (i64)j * NLIT; i32 n = 0;
        for (i32 s = 0; s < NLIT; s++) { ci[s] += cj[s]; if (ci[s]) sy[(i64)i * NLIT + n++] = (u16)s; }
        ns[i] = n; CT[i] += CT[j]; En[i] = ent_np(E, ci, 0, tmp); alive[j] = 0;
        for (i32 q = 0; q < nu; q++) if (lab[q] == j) lab[q] = i;
        for (i32 c = 0; c < K0; c++) Mx[(i64)j * K0 + c] = INF;
        Mx[(i64)i * K0 + j] = INF; rmin[j] = INF; rmin[i] = INF;
        for (i32 r = 0; r < K0; r++) {
            if (!alive[r] || r == i) continue;
            double v; GROW(i, r, v)
            i32 a = r < i ? r : i, b = r < i ? i : r;
            double was = r < i ? Mx[(i64)a * K0 + b] : INF, gone = r < j ? Mx[(i64)r * K0 + j] : INF;
            Mx[(i64)r * K0 + j] = INF;
            Mx[(i64)a * K0 + b] = v; Ex[(i64)a * K0 + b] = r < i ? -1e300 : -INF;
            if (r > i) { if (v < rmin[i]) rmin[i] = v; }
            else if (v <= rmin[r]) rmin[r] = v;
            if ((r < i && was == rmin[r] && v > was) || (r < j && gone == rmin[r])) {
                const double *m = Mx + (i64)r * K0; double b_ = INF;
                for (i32 c = r + 1; c < K0; c++) if (m[c] < b_) b_ = m[c];
                rmin[r] = b_;
            }
        }
    }
#undef GROW
    i32 n = 0, rm[1024];
    for (i32 i = 0; i < K0; i++) { rm[i] = n; if (alive[i]) n++; }
    for (i32 c = 0; c < NCTX; c++) tmap[c] = K - 1;
    for (i32 i = 0; i < nu; i++) tmap[used[i]] = rm[lab[i]];
    i32 bad = M->bad; *M = save; M->bad = bad;
}

static void lit_lens(Huf *H, const i64 *th, u8 *lens) {
    i64 h[NLIT]; u8 o[NLIT];
    copy(h, th, sizeof h); h[ESC] = 0; prune(H, h, NLIT, ESC, 2, lens, o);
}

/* dsm5._fit_lits; tmap in: the map to refine when refine, out: the map; -> number of tables */
static i32 fit_lits(Enc *E, const i32 *hist, i32 K, i32 *tmap, i32 refine, u8 (*lens)[NLIT]) {
    Mem save = E->mem; Mem *M = &E->mem;
    i32 *used = take(M, 4 * NCTX), *beg = take(M, 4 * (NCTX + 1)); i32 nu = 0, iters = refine ? 4 : 12, nz = 0;
    if (M->bad) return 0;
    for (i32 c = 0; c < NCTX; c++) { const i32 *h = hist + (i64)c * NLIT; i32 any = 0; for (i32 s = 0; s < NLIT; s++) any += h[s] != 0; if (any) { used[nu++] = c; nz += any; } }
    if (nu <= K) { for (i32 c = 0; c < NCTX; c++) tmap[c] = 0; for (i32 i = 0; i < nu; i++) tmap[used[i]] = i; K = nu > 1 ? nu : 1; }
    else if (!refine) merge_init(E, hist, used, nu, K, tmap);
    u16 *sym = take(M, 2 * (i64)nz); i32 *cnt = take(M, 4 * (i64)nz); i64 *th = take(M, 8 * (i64)K * NLIT); i32 *cost = take(M, 4 * 256 * (i64)K), *acc = take(M, 4 * (i64)K);
    if (M->bad) return 0;
    nz = 0;
    for (i32 i = 0; i < nu; i++) { const i32 *h = hist + (i64)used[i] * NLIT; beg[i] = nz; for (i32 s = 0; s < NLIT; s++) if (h[s]) { sym[nz] = (u16)s; cnt[nz++] = h[s]; } }
    beg[nu] = nz;
    for (i32 it = 0; it <= iters; it++) {
        zero(th, 8 * (i64)K * NLIT);
        for (i32 i = 0; i < nu; i++) { i64 *t = th + (i64)tmap[used[i]] * NLIT; for (i32 q = beg[i]; q < beg[i + 1]; q++) t[sym[q]] += cnt[q]; }
        for (i32 k = 0; k < K; k++) lit_lens(&E->H, th + (i64)k * NLIT, lens[k]);
        if (it == iters) break;
        for (i32 k = 0; k < K; k++) { i32 e = lens[k][ESC] ? lens[k][ESC] + 8 : 64; for (i32 s = 0; s < 256; s++) cost[(i64)s * K + k] = lens[k][s] ? lens[k][s] : e; }
        i32 same = 1;
        for (i32 i = 0; i < nu; i++) {
            i32 b = 0;
            for (i32 k = 0; k < K; k++) acc[k] = 0;
            for (i32 q = beg[i]; q < beg[i + 1]; q++) { i32 x = cnt[q]; const i32 *c = cost + (i64)sym[q] * K; for (i32 k = 0; k < K; k++) acc[k] += x * c[k]; }
            for (i32 k = 1; k < K; k++) if (acc[k] < acc[b]) b = k;
            if (tmap[used[i]] != b) same = 0;
            used[i] |= b << 16;
        }
        for (i32 i = 0; i < nu; i++) { i32 b = used[i] >> 16; used[i] &= 0xFFFF; if (!same) tmap[used[i]] = b; }
        if (same) break;
    }
    u8 live[MAXK]; i32 rm[MAXK], n = 0;
    zero(live, sizeof live);
    for (i32 i = 0; i < nu; i++) live[tmap[used[i]]] = 1;
    for (i32 k = 0; k < K; k++) { rm[k] = 0; if (live[k]) { rm[k] = n; if (n != k) copy(lens[n], lens[k], NLIT); n++; } }
    for (i32 c = 0; c < NCTX; c++) tmap[c] = rm[tmap[c]];
    i32 bad = M->bad; *M = save; M->bad = bad;
    return n;
}

/* ---------------------------------------------------------------- the model's bytes (dsm4.build, _fill_single) */
static inline i32 op_entry(i32 op, i32 len, i32 st) {
    return op == OESC ? 0x8000 | st << 8 | len << 4 : op == ZERO ? 0x8000 | st << 8 | len << 4 | 8 : op << 7 | st << 4 | len;
}
static inline i32 lit_entry(i32 s, i32 len) { return s == ESC ? 0x8000 | len << 4 : s << 4 | len; }
static void put16(u8 *p, i32 v) { p[0] = (u8)v; p[1] = (u8)(v >> 8); }
static void put32(u8 *p, i32 v) { put16(p, v & 0xFFFF); put16(p + 2, v >> 16); }

typedef struct { i32 off, sb; } Sub;
/* one table at out + tab; subtables behind *end (offsets from base), shared with the earlier ones of the same kind */
static i32 layout(u8 *out, i32 cap, i32 base, i32 tab, const u8 *lens, i32 n, const i32 *delta, i32 *end, Sub *subs, i32 *nsub) {
    u16 rev[NOPS]; i32 ent[128], pre[64], np = 0; u8 top[64];
    codes_of(lens, n, rev); zero(top, 64);
    for (i32 s = 0; s < n; s++) {
        i32 l = lens[s]; if (!l) continue;
        i32 r = rev[s], e = delta ? op_entry(s, l, delta[s]) : lit_entry(s, l);
        if (l <= P) { for (i32 i = r; i < 64; i += 1 << l) put16(out + tab + 2 * i, e); }
        else { if (!top[r & 63]) pre[np++] = r & 63; if (l > top[r & 63]) top[r & 63] = (u8)l; }
    }
    for (i32 g = 0; g < np; g++) {
        i32 i = pre[g], sb = top[i] - P, m = 1 << sb, found = -1;
        for (i32 j = 0; j < m; j++) ent[j] = -1;
        for (i32 s = 0; s < n; s++) {
            i32 l = lens[s]; if (l <= P || (rev[s] & 63) != i) continue;
            i32 e = delta ? op_entry(s, l, delta[s]) : lit_entry(s, l);
            for (i32 j = rev[s] >> P; j < m; j += 1 << (l - P)) ent[j] = e;
        }
        for (i32 j = 0; j < m; j++) if (ent[j] < 0) return -11;                  /* incomplete Huffman subtable */
        for (i32 q = 0; q < *nsub && found < 0; q++) {
            if (subs[q].sb != sb) continue;
            const u8 *p = out + base + subs[q].off; i32 ok = 1;
            for (i32 j = 0; j < m && ok; j++) ok = (p[2 * j] | p[2 * j + 1] << 8) == ent[j];
            if (ok) found = subs[q].off;
        }
        if (found < 0) {
            *end = (*end + 7) & ~7; found = *end;
            if (base + found + 2 * m + 4 > cap) return -12;
            for (i32 j = 0; j < m; j++) put16(out + base + found + 2 * j, ent[j]);
            subs[*nsub].off = found; subs[*nsub].sb = sb; ++*nsub; *end += 2 << sb;
        }
        if (found >= 0x8000 || sb > 7) return delta ? -13 : -14;                 /* subtable out of range */
        put16(out + tab + 2 * i, 0x8000 | found | sb);
    }
    return 0;
}

static i32 build(Model *m, u8 *out, i32 cap, Sub *subs) {
    i32 Km = m->Km, K = m->K, end = 128 * Km, ns = 0, r;
    zero(out, cap);
    for (i32 k = 0; k < Km; k++) if ((r = layout(out, cap, HDR, HDR + 128 * k, m->olen[k], NOPS, m->delta[k], &end, subs, &ns))) return r;
    end += HDR;
    i32 map = end, lit = end + NCTX; end = 128 * K; ns = 0;
    if (lit + end + 16 > cap) return -12;
    for (i32 k = 0; k < K; k++) if ((r = layout(out, cap, lit, lit + 128 * k, m->llen[k], NLIT, 0, &end, subs, &ns))) return r;
    end += lit; end += -end & 3;
    out[0] = 'D'; out[1] = 'S'; out[2] = 'M'; out[3] = '5';
    put32(out + 8, map); put32(out + 12, lit); put32(out + 16, HDR);
    copy(out + map, m->tmap, NCTX);
    m->mlen = end;
    return lit;
}

/* dsm5._fit: the model of the rows under the ops, and its codes */
static i32 fit(Enc *E, Big *B, const i32 *rid, const u16 *ops, i32 K, i32 Km, const Model *from, Model *m) {
    Mem save = E->mem; Mem *M = &E->mem;
    u8 *st = take(M, E->R); i32 *tmap = take(M, 4 * NCTX); Sub *subs = take(M, sizeof(Sub) * 64 * (MAXK + MAXKM));
    if (M->bad) return -10;
    i32 delta[MAXKM][NOPS], s0; u8 lens[MAXKM][NOPS], esc[MAXKM][NOPS];
    fit_ops(E, B, ops, Km, delta, &s0, lens, esc, st);
    i32 seen[MAXKM], rm[MAXKM], lv[MAXKM], n = 0;
    zero(seen, sizeof seen); zero(rm, sizeof rm);
    for (i32 i = 0; i < E->R; i++) seen[st[i]] = 1;
    lv[n++] = s0; for (i32 k = 0; k < Km; k++) if (seen[k] && k != s0) lv[n++] = k;
    for (i32 i = 0; i < n; i++) rm[lv[i]] = i;
    m->Km = n;
    for (i32 i = 0; i < n; i++) for (i32 s = 0; s < NOPS; s++) { m->delta[i][s] = rm[delta[lv[i]][s]]; m->oesc[i][s] = esc[lv[i]][s]; m->olen[i][s] = lens[lv[i]][s]; }
    /* literals */
    i32 *hist = E->hist; i64 nl = 0;
    zero(hist, (i64)NCTX * NLIT * 4);
    for (i32 i = 0; i < E->R; i++) {
        i32 op = ops[i]; if (op >= 256) continue;
        const Row *w = E->row + rid[i];
        while (op) { i32 c = __builtin_clz((u32)op) - 24; op &= ~(0x80 >> c); hist[(i64)w->ctx[c] * NLIT + w->v[c]]++; nl++; }
    }
    if (nl) {
        if (from) for (i32 c = 0; c < NCTX; c++) tmap[c] = from->table[c];
        m->K = fit_lits(E, hist, K, tmap, from != 0, m->llen);
        if (M->bad) return -10;
    } else { for (i32 c = 0; c < NCTX; c++) tmap[c] = 0; zero(m->llen[0], NLIT); m->K = 1; }
    for (i32 k = 0; k < m->K; k++) for (i32 s = 0; s < 128; s++) { u8 t = m->llen[k][s]; m->llen[k][s] = m->llen[k][255 - s]; m->llen[k][255 - s] = t; }
    for (i32 c = 0; c < NCTX; c++) { m->table[c] = (u8)tmap[c]; m->tmap[NCTX - 1 - c] = (u8)tmap[c]; }
    i32 lit = build(m, E->model, E->model_cap, subs);
    if (lit < 0) return lit;
    /* tables with one symbol: no bits */
    i64 oc[MAXKM][NOPS]; zero(oc, sizeof oc);
    for (i32 i = 0; i < E->R; i++) { i32 k = rm[st[i]]; oc[k][m->oesc[k][ops[i]] ? OESC : ops[i]]++; }
    for (i32 k = 0; k < m->Km; k++) {
        i32 c = 0, s1 = -1;
        for (i32 s = 0; s < NOPS; s++) if (oc[k][s]) { if (!c) s1 = s; c++; }
        m->osole[k] = c == 1 ? s1 : -1;
        if (c == 1) for (i32 i = 0; i < 64; i++) put16(E->model + HDR + 128 * k + 2 * i, op_entry(s1, 0, m->delta[k][s1]));
    }
    i64 *seen2 = take(M, 8 * (i64)m->K * NLIT); if (M->bad) return -10;
    zero(seen2, 8 * (i64)m->K * NLIT);
    if (nl) for (i32 c = 0; c < NCTX; c++) for (i32 s = 0; s < 256; s++) { i32 h = hist[(i64)c * NLIT + s]; if (h) seen2[(i64)tmap[c] * NLIT + (s ^ 255)] += h; }
    for (i32 k = 0; k < m->K; k++) {
        i64 *q = seen2 + (i64)k * NLIT, e = 0; i32 c = 0, s1 = -1, d = nonzero(q, NLIT);
        if (d != 1) for (i32 s = 0; s < 256; s++) if (!m->llen[k][s]) { e += q[s]; q[s] = 0; }
        if (d != 1) q[ESC] = e;
        for (i32 s = 0; s < NLIT; s++) if (q[s]) { if (!c) s1 = s; c++; }
        m->lsole[k] = c == 1 ? s1 : -1;
        if (c == 1) for (i32 i = 0; i < 64; i++) put16(E->model + lit + 128 * k + 2 * i, lit_entry(s1, 0));
    }
    /* codes */
    u16 rev[NOPS];
    for (i32 k = 0; k < m->Km; k++) {
        i32 sole = m->osole[k]; const u8 *L = m->olen[k]; codes_of(L, NOPS, rev);
        i32 has = sole == OESC || (sole < 0 && L[OESC]), el = sole == OESC ? 0 : L[OESC], ec = sole == OESC ? 0 : rev[OESC];
        for (i32 s = 0; s <= ZERO; s++) {
            i32 own = sole < 0 ? L[s] > 0 && !m->oesc[k][s] : s == sole;
            m->op_len[k][s] = own ? (sole < 0 ? L[s] : 0) : has && s < 256 ? el + 8 : NONE;
            m->op_code[k][s] = own ? (sole < 0 ? rev[s] : 0) : has && s < 256 ? ec | s << el : 0;
            m->op_next[k][s] = (u8)(own ? m->delta[k][s] : m->delta[k][OESC]);
        }
    }
    for (i32 k = 0; k < m->K; k++) {
        i32 sole = m->lsole[k]; const u8 *L = m->llen[k]; codes_of(L, NLIT, rev);
        i32 has = sole == ESC || (sole < 0 && L[ESC]), el = sole == ESC ? 0 : L[ESC], ec = sole == ESC ? 0 : rev[ESC];
        for (i32 s = 0; s < 256; s++) {
            i32 own = sole < 0 ? L[s] > 0 : s == sole;
            m->lit_len[k][s ^ 255] = own ? (sole < 0 ? L[s] : 0) : has ? el + 8 : (i32)NONE;
            m->lit_code[k][s ^ 255] = own ? (sole < 0 ? rev[s] : 0) : has ? ec | s << el : 0;
        }
    }
    i32 bad = M->bad; *M = save; M->bad = bad;
    return bad ? -10 : 0;
}

/* ---------------------------------------------------------------- the parse (dsm5._parse) */
/* A priced op is one word: cost << 9 | order, so the smaller word is the cheaper op and among equal costs the first one in the
 * reference's order: the transparent row (0), then the masks upwards (mask + 1).  Something without a code costs FREE or more
 * here.  A strip whose best way costs less than FREE cannot contain such a thing; any other strip goes through slow_strip(),
 * which counts like the reference. */
#define FREE (1 << 19)
#define MASK_OF(x) (((x) & 511) ? ((x) & 511) - 1 : ZERO)
typedef struct { u32 op[ZERO + 1][8]; u8 at[ZERO + 1][8], own[ZERO + 1]; u32 lit[MAXK][256]; const Model *m; i32 repeat; const i32 *wt; } Prices;

static void prices(Prices *P_, const Model *m, i32 repeat, const i32 *wt) {
    P_->m = m; P_->repeat = repeat; P_->wt = wt;
    for (i32 s = 0; s <= ZERO; s++) {
        P_->own[s] = 0;
        for (i32 k = 0; k < 8; k++) {
            i64 x = k < m->Km ? m->op_len[k][s] : NONE;
            P_->op[s][k] = (u32)(x == NONE ? FREE : (i32)x * UNIT) << 9;
            P_->at[s][k] = (u8)(8 * k + (k < m->Km ? m->op_next[k][s] : 7));
            if (k < m->Km && m->olen[k][s] && !m->oesc[k][s]) P_->own[s] = 1;
            if (k < m->Km && m->osole[k] == s) P_->own[s] = 1;
        }
    }
    for (i32 k = 0; k < m->K; k++) for (i32 v = 0; v < 256; v++) { i32 x = m->lit_len[k][v]; P_->lit[k][v] = (u32)(x == (i32)NONE ? FREE : x * UNIT) << 9; }
}

/* cheapest op of every distinct row, per state and next state */
static void price(Enc *E, const Prices *P_) {
    const Model *m = P_->m; const u32 rep = (u32)(P_->repeat * UNIT) << 9; i32 ns = m->Km, odd = 0;
    while (odd < 255 && P_->own[odd]) odd++;                           /* a mask no state has a code for: all of them cost the same */
    for (i32 u = 0; u < E->U; u++) {
        const Row *w = E->row + u; u32 *W = E->W + (i64)u * 64, ks[256], rest = 0xFFFFFFFFu, wgt = (u32)P_->wt[w->w] << 9;
        i32 low = w->mask, n = 1; u32 add[8]; i32 na = 0;
        ks[0] = 1;
        for (i32 c = 0; c < 8; c++) {
            u32 x = P_->lit[m->table[w->ctx[c]]][w->v[c]]; i32 b = 0x80 >> c;
            if (rep && w->v[c] == w->up[c] && x > rep) x = rep;
            x += wgt + (u32)b;
            if (low & b) ks[0] += x; else add[na++] = x;
        }
        for (i32 i = 0; i < na; i++) { u32 x = add[i]; for (i32 q = 0; q < n; q++) ks[n + q] = ks[q] + x; n *= 2; }
        for (i32 i = 0; i < 64; i++) W[i] = 0xFFFFFFFFu;
        if (w->blank) for (i32 k = 0; k < ns; k++) W[P_->at[ZERO][k]] = P_->op[ZERO][k];
        for (i32 q = 0; q < n; q++) {
            u32 x = ks[q]; i32 s = (i32)(x & 511) - 1;
            if (!P_->own[s]) { rest = x < rest ? x : rest; continue; }
            const u32 *o = P_->op[s]; const u8 *at = P_->at[s];
            for (i32 k = 0; k < ns; k++) { u32 *d = W + at[k], y = x + o[k], z = *d; *d = y < z ? y : z; }
        }
        if (rest != 0xFFFFFFFFu) for (i32 k = 0; k < ns; k++) { u32 *d = W + P_->at[odd][k], y = rest + P_->op[odd][k]; if (y < *d) *d = y; }
    }
}

/* one strip as the reference prices it, with everything that has no code */
static void slow_strip(Enc *E, const Prices *P_, const i32 *rid, i32 n, u16 *ops, i64 (*cost)[8], i32 *Ws, u16 *As) {
    const Model *m = P_->m; const i64 FAR = (i64)1 << 60; i32 ns = m->Km;
    for (i32 k = 0; k < 8; k++) cost[0][k] = k ? FAR : 0;
    for (i32 r = 0; r < n; r++) {
        const Row *w = E->row + rid[r]; i32 *W = Ws + (i64)r * 64; u16 *A = As + (i64)r * 64; i32 l[8], ms[256];
        for (i32 c = 0; c < 8; c++) {
            i32 x = m->lit_len[m->table[w->ctx[c]]][w->v[c]];
            x = x == (i32)NONE ? NON : x * UNIT;
            if (P_->repeat && w->v[c] == w->up[c] && x > P_->repeat * UNIT) x = P_->repeat * UNIT;
            l[c] = x + P_->wt[w->w];
        }
        ms[0] = 0;
        for (i32 c = 7; c >= 0; c--) { i32 b = 0x80 >> c, x = l[c]; for (i32 q = 0; q < b; q++) ms[b + q] = ms[q] + x; }
        for (i32 i = 0; i < 64; i++) W[i] = 0x7FFFFFFF;
        for (i32 k = 0; k < ns; k++) {
            i32 *Wk = W + 8 * k; u16 *Ak = A + 8 * k; const u8 *nx = m->op_next[k];
#define OPCOST(s) (m->op_len[k][s] == NONE ? NON : (i32)m->op_len[k][s] * UNIT)
            if (w->blank) { Wk[nx[ZERO]] = OPCOST(ZERO); Ak[nx[ZERO]] = ZERO; }
            for (i32 q = 0; q < 256; q++) {
                if ((q & w->mask) != w->mask) continue;
                i32 x = OPCOST(q) + ms[q], t = nx[q];
                if (x < Wk[t]) { Wk[t] = x; Ak[t] = (u16)q; }
            }
#undef OPCOST
        }
        const i64 *c = cost[r]; i64 *d = cost[r + 1];
        for (i32 q = 0; q < 8; q++) d[q] = FAR;
        for (i32 k = 0; k < ns; k++) {
            if (c[k] >= FAR) continue;
            for (i32 q = 0; q < ns; q++) if (W[8 * k + q] != 0x7FFFFFFF) { i64 x = c[k] + W[8 * k + q]; if (x < d[q]) d[q] = x; }
        }
    }
    i32 k = 0; const i64 *d = cost[n];
    for (i32 q = 0; q < ns; q++) if (d[q] < d[k]) k = q;
    for (i32 r = n - 1; r >= 0; r--) {
        const i32 *W = Ws + (i64)r * 64; const i64 *c = cost[r]; i64 want = cost[r + 1][k];
        for (i32 j = 0; j < ns; j++) if (c[j] < FAR && W[8 * j + k] != 0x7FFFFFFF && c[j] + W[8 * j + k] == want) { ops[r] = As[(i64)r * 64 + 8 * j + k]; k = j; break; }
    }
}

typedef struct { i32 (*cost)[8]; i64 (*cost64)[8]; i32 *Ws; u16 *As; } Room;            /* of the tallest strip */

static void chain(Enc *E, const Prices *P_, const i32 *rid, u16 *ops, i64 *size, i64 *lits, const Room *room) {
    const Model *m = P_->m; i32 ns = m->Km, (*cost)[8] = room->cost;
    for (i32 t = 0; t < E->nt; t++) {
        i32 r0 = E->at[t], e = E->at[t + 1]; i64 sz = 0, nl = 0;
        while (r0 < e) {
            i32 r1 = r0 + 1; while (r1 < e && !E->first[r1]) r1++;
            for (i32 k = 0; k < 8; k++) cost[0][k] = k ? 1 << 29 : 0;
            for (i32 r = r0; r < r1; r++) {
                const u32 *W = E->W + (i64)rid[r] * 64; const i32 *c = cost[r - r0]; i32 d[8];
                for (i32 q = 0; q < 8; q++) d[q] = 1 << 29;
                for (i32 k = 0; k < ns; k++) {
                    const u32 *w = W + 8 * k; i32 a = c[k];
                    for (i32 q = 0; q < 8; q++) { i32 x = a + (i32)(w[q] >> 9); d[q] = x < d[q] ? x : d[q]; }
                }
                for (i32 q = 0; q < 8; q++) cost[r - r0 + 1][q] = d[q];
            }
            i32 k = 0; const i32 *d = cost[r1 - r0];
            for (i32 q = 0; q < ns; q++) if (d[q] < d[k]) k = q;
            if (d[k] >= FREE) slow_strip(E, P_, rid + r0, r1 - r0, ops + r0, room->cost64, room->Ws, room->As);
            else for (i32 r = r1 - 1; r >= r0; r--) {
                const u32 *W = E->W + (i64)rid[r] * 64; const i32 *c = cost[r - r0]; i32 want = cost[r - r0 + 1][k], j = 0;
                while (c[j] + (i32)(W[8 * j + k] >> 9) != want) j++;
                ops[r] = (u16)MASK_OF(W[8 * j + k]); k = j;
            }
            k = 0;
            for (i32 r = r0; r < r1; r++) {
                i32 op = ops[r]; sz += m->op_len[k][op]; k = m->op_next[k][op];
                if (op < 256) { const Row *w = E->row + rid[r]; while (op) { i32 c = __builtin_clz((u32)op) - 24; op &= ~(0x80 >> c); sz += m->lit_len[m->table[w->ctx[c]]][w->v[c]]; nl++; } }
            }
            r0 = r1;
        }
        size[t] = sz; lits[t] = nl;
    }
}

/* ---------------------------------------------------------------- the entry points */
static u64 mix(u64 h, u64 v) { h = (h ^ v) * 0x9E3779B97F4A7C15ULL; return h ^ h >> 32; }

EXPORT i32 d5_work(i32 rows, i32 tiles, i32 K) {          /* bytes of scratch, in KiB */
    i64 K0 = 4 * K > 800 ? 4 * K : 800;
    i64 n = 0;
    n += 2 * (i64)rows * (sizeof(Row) + 64 * 4) + (i64)rows * (2 * 4 + 1 + 2 * 6 + 8 * 4 + 1) + 4 * (i64)rows * 8;
    n += (i64)tiles * (8 * 6 + 8 + 4 * 2);
    n += 3 * (i64)sizeof(Model) + sizeof(Prices) + sizeof(Big) + sizeof(Enc) + (i64)NCTX * NLIT * 4 + 2 * 262144;
    n += 2 * K0 * K0 * 8 + K0 * (NLIT * 14 + 64) + 8 * (i64)NLIT * K0 + 8 * (i64)NCTX * NLIT;
    n += 8 * ((i64)8 * rows + 2) + 8 * 512 * 513 / 2 + 65 * 8 * 1024;
    n += (i64)2 * MAXK * NLIT * 8 + (1 << 20);
    return (i32)((n >> 10) + 4096);
}

/* pix: the distinct tiles end to end; wb: their row bytes; len: their bytes; weight: 1/16 bit per literal, per tile.
 * -> bytes of the section, or < 0; off: tile -> offset; stat: K, model bytes, reversed tiles, literals, distinct rows */
EXPORT i32 d5_encode(const u8 *pix, const i32 *wb, const i32 *len, i32 nt, const i32 *weight, const i32 *Ks, i32 nK, i32 Km,
                     u8 *out, i32 cap, i32 *off, i32 *stat, u8 *work, i32 work_kib) {
    Mem m0 = { work, work + (i64)work_kib * 1024, 0 };
    m0.p = (u8 *)(((uintptr_t)m0.p + 15) & ~(uintptr_t)15);
    Enc *E = take(&m0, sizeof(Enc)); if (!E) return -10;
    zero(E, sizeof(Enc)); E->mem = m0; Mem *M = &E->mem;
    i32 *at = take(M, 4 * (i64)(nt + 1)), *wcls = take(M, 4 * 256); i32 nw = 0, R = 0, tall = 0;
    if (M->bad) return -10;
    for (i32 t = 0; t < nt; t++) { i32 h = len[t] / wb[t]; at[t] = R; R += h * ((wb[t] + 7) / 8); if (h > tall) tall = h; }
    at[nt] = R; E->R = R; E->nt = nt; E->at = at;
    E->first = take(M, R); E->rid[0] = take(M, 4 * (i64)R); E->rid[1] = take(M, 4 * (i64)R);
    i32 hb = 4; while ((1 << hb) < 4 * R) hb++;
    if (M->bad) return -10;
    /* distinct rows; the hash table is given back afterwards (it lies in the pricing tables' space) */
    Row *row = take(M, sizeof(Row) * 2 * (i64)R); if (M->bad) return -10;
    Mem s1 = *M; i32 *tab = take(M, 4 * (i64)1 << hb); if (M->bad) return -10;
    zero(tab, 4 * ((i64)1 << hb));
    i32 U = 0; const u8 *p = pix;
    for (i32 t = 0; t < nt; p += len[t], t++) {
        i32 W = wb[t], h = len[t] / W, wc = 0;
        while (wc < nw && wcls[wc] != weight[t]) wc++;
        if (wc == nw) { if (nw == 256) return -15; wcls[nw++] = weight[t]; }
        for (i32 dir = 0; dir < 2; dir++) {
            i32 i = at[t];
            for (i32 x = 0; x < W; x += 8)
                for (i32 r = 0; r < h; r++, i++) {
                    const u8 *q = p + (i64)(dir ? h - 1 - r : r) * W, *up = r ? p + (i64)(dir ? h - r : r - 1) * W : 0;
                    Row w; zero(&w, sizeof w);
                    for (i32 c = 0; c < 8; c++) if (x + c < W) { w.v[c] = q[x + c] ^ 255; w.up[c] = up ? up[x + c] ^ 255 : 0; }
                    w.left = x ? q[x - 1] ^ 255 : 0; w.w = (u8)wc;
                    i32 slot = (i32)(mix(mix(mix(w.left << 8 | w.w, *(const u64 *)w.v), *(const u64 *)w.up), 0) >> (64 - hb)), id;
                    for (;; slot = (slot + 1) & ((1 << hb) - 1)) {
                        id = tab[slot] - 1; if (id < 0) break;
                        const Row *o = row + id;
                        if (*(const u64 *)o->v == *(const u64 *)w.v && *(const u64 *)o->up == *(const u64 *)w.up && o->left == w.left && o->w == w.w) break;
                    }
                    if (id < 0) {
                        w.blank = 1;
                        for (i32 c = 0; c < 8; c++) {
                            i32 lf = c ? w.v[c - 1] : w.left; w.ctx[c] = (u16)(lf >> 4 << 8 | w.up[c]);
                            if (w.v[c]) w.blank = 0;
                            if (w.v[c] != w.up[c]) w.mask |= (u8)(0x80 >> c);
                        }
                        id = U++; row[id] = w; tab[slot] = U;
                    }
                    E->rid[dir][i] = id; E->first[i] = r == 0;
                }
        }
    }
    *M = s1; E->U = U; E->row = row;
    M->p = (u8 *)row + ((sizeof(Row) * (i64)U + 15) & ~(i64)15);
    E->W = take(M, 256 * (i64)U);
    E->model_cap = 262144; E->model = take(M, E->model_cap); u8 *bmodel = take(M, E->model_cap);
    E->hist = take(M, (i64)NCTX * NLIT * 4);
    E->nxl = 8 * R + 2 > 65536 ? 8 * R + 2 : 65536; E->xl = take(M, 8 * (i64)E->nxl);
    E->nsmall = 512; E->small = take(M, 8 * (i64)512 * 513 / 2);
    Model *cur = take(M, sizeof(Model)), *nxt = take(M, sizeof(Model)), *bst = take(M, sizeof(Model)); Big *B = take(M, sizeof(Big)); u16 *ids = take(M, 2 * (i64)R);
    u16 *ops = take(M, 2 * (i64)R), *oa = take(M, 2 * (i64)R), *ob = take(M, 2 * (i64)R), *on = take(M, 2 * (i64)R), *obest = take(M, 2 * (i64)R);
    i32 *rid = take(M, 4 * (i64)R); Prices *P_ = take(M, sizeof(Prices));
    Room room = { take(M, 32 * (i64)(tall + 1)), take(M, 64 * (i64)(tall + 1)), take(M, 256 * (i64)tall), take(M, 128 * (i64)tall) };
    i64 *sa = take(M, 8 * (i64)nt), *sb = take(M, 8 * (i64)nt), *la = take(M, 8 * (i64)nt), *lb = take(M, 8 * (i64)nt), *szb = take(M, 8 * (i64)nt);
    u8 *rev = take(M, nt), *fl = take(M, nt), *rbest = take(M, nt);
    if (M->bad) return -10;
    B->U.row = ids;
    E->xl[0] = 0; for (i32 i = 1; i < E->nxl; i++) E->xl[i] = (double)i * rough_log2((double)i);
    zero(E->small, 8 * (i64)512 * 513 / 2); zero(rev, nt);
    for (i32 i = 0; i < R; i++) { const Row *w = row + E->rid[0][i]; ops[i] = w->blank && w->mask ? ZERO : w->mask; }
    i64 best = -1; i32 bK = 0;
    for (i32 n = 0; n < nK; n++)
        for (i32 it = 0; it < (n ? 4 : 7); it++) {
            for (i32 t = 0; t < nt; t++) copy(rid + at[t], E->rid[rev[t]] + at[t], 4 * (i64)(at[t + 1] - at[t]));
            i32 keep = n ? it > 0 : it != 0 && it != 2;
            i32 e = fit(E, B, rid, ops, Ks[n], Km, keep ? cur : 0, nxt);
            if (e) return e;
            { Model *t = cur; cur = nxt; nxt = t; }
            for (i32 rp = 0; rp < (n == 0 && it < 2 ? 2 : 1); rp++) {
                prices(P_, cur, rp ? 4 : 0, wcls); price(E, P_);
                chain(E, P_, E->rid[0], oa, sa, la, &room);
                chain(E, P_, E->rid[1], ob, sb, lb, &room);
                i64 total = 0, mx = 0;
                for (i32 t = 0; t < nt; t++) {
                    fl[t] = sb[t] < sa[t]; i64 s = fl[t] ? sb[t] : sa[t], l = fl[t] ? lb[t] : la[t];
                    copy(on + at[t], (fl[t] ? ob : oa) + at[t], 2 * (i64)(at[t + 1] - at[t]));
                    if (s > mx) mx = s;
                    total += ((s + 7) / 8) * 8 * UNIT + l * weight[t]; sa[t] = s;
                }
                total += (i64)cur->mlen * 8 * UNIT;
                if (mx < NONE && (best < 0 || total < best)) {
                    best = total; bK = Ks[n]; copy(bst, cur, sizeof(Model)); copy(bmodel, E->model, cur->mlen);
                    copy(rbest, fl, nt); copy(szb, sa, 8 * (i64)nt); copy(obest, on, 2 * (i64)R);
                }
            }
            copy(rev, fl, nt); copy(ops, on, 2 * (i64)R);
        }
    if (best < 0) return -16;                             /* no model codes every tile */
    i64 o = bst->mlen; i32 nrev = 0, nlit = 0;
    if (o > cap) return -12;
    copy(out, bmodel, o);
    for (i32 t = 0; t < nt; t++) {
        i64 nb = (szb[t] + 7) / 8;
        if (o + 1 + nb + 16 > cap) return -12;
        off[t] = (i32)o; out[o++] = (u8)(wb[t] >> 1 | (rbest[t] ? 128 : 0)); nrev += rbest[t];
        u64 acc = 0; i32 n = 0, k = 0; i64 q = o;
        const i32 *id = E->rid[rbest[t]];
        for (i32 r = at[t]; r < at[t + 1]; r++) {
            i32 op = obest[r]; if (E->first[r]) k = 0;
            acc |= (u64)(u32)bst->op_code[k][op] << n; n += (i32)bst->op_len[k][op]; k = bst->op_next[k][op];
            while (n >= 8) { out[q++] = (u8)acc; acc >>= 8; n -= 8; }
            if (op < 256) {
                const Row *w = row + id[r];
                for (i32 c = 0; c < 8; c++) if (op & 0x80 >> c) {
                    i32 T = bst->table[w->ctx[c]]; acc |= (u64)(u32)bst->lit_code[T][w->v[c]] << n; n += bst->lit_len[T][w->v[c]]; nlit++;
                    while (n >= 8) { out[q++] = (u8)acc; acc >>= 8; n -= 8; }
                }
            }
        }
        if (n) out[q++] = (u8)acc;
        if (q != o + nb) return -17;
        o = q;
    }
    i32 pad = 8 + (i32)(-o & 3);
    for (i32 i = 0; i < pad; i++) out[o++] = 0;
    put32(out + 4, (i32)o);
    stat[0] = bK; stat[1] = bst->mlen; stat[2] = nrev; stat[3] = nlit; stat[4] = U; stat[5] = (i32)((M->p - work) >> 10);
    return (i32)o;
}

/* dsm5._decode for every tile: mem = the section + 16 bytes; out: the tiles end to end -> 0, or -1 - tile */
EXPORT i32 d5_decode(const u8 *mem, i32 n, const i32 *src, const i32 *size, i32 nt, u8 *out) {
#define HALF(o) (mem[o] | mem[(o) + 1] << 8)
#define PEEK(at, b) ((i32)(((u32)(HALF((at) >> 3) | HALF(((at) >> 3) + 2) << 16) >> ((at) & 7)) & ((1u << (b)) - 1)))
    i32 map = (i32)(HALF(8) | (u32)HALF(10) << 16), lit = (i32)(HALF(12) | (u32)HALF(14) << 16), opb = (i32)(HALF(16) | (u32)HALF(18) << 16), len = n - 16;
    for (i32 t = 0; t < nt; out += size[t], t++) {
        i32 head = mem[src[t]], width = (head & 127) * 2, h = width ? size[t] / width : 0, at = (src[t] + 1) * 8;
        if (!width || h * width != size[t]) return -1 - t;
        for (i32 x = 0; x < width; x += 8) {
            i32 row[8], tb = opb; for (i32 c = 0; c < 8; c++) row[c] = 255;
            for (i32 r = 0; r < h; r++) {
                if ((at >> 3) + 8 > n) return -1 - t;
                i32 y = (head & 128 ? h - 1 - r : r) * width, e = HALF(tb + 2 * PEEK(at, P)), mask;
                if (e & 0x8000 && e & 7) e = HALF(opb + (e & 0x7FF8) + 2 * PEEK(at + P, e & 7));
                if (e & 0x8000) {
                    at += e >> 4 & 15; tb = opb + 128 * (e >> 8 & 7);
                    if (e & 8) { for (i32 c = 0; c < 8; c++) row[c] = 255; mask = 0; } else { mask = PEEK(at, 8); at += 8; }
                } else { at += e & 15; tb = opb + 128 * (e >> 4 & 7); mask = e >> 7; }
                for (i32 c = 0; c < 8; c++) if (mask & 0x80 >> c) {
                    if ((at >> 3) + 8 > n) return -1 - t;
                    i32 left = c ? row[c - 1] : x ? out[y + x - 1] : 255, T = lit + 128 * mem[map + (left >> 4 << 8 | row[c])];
                    e = HALF(T + 2 * PEEK(at, P));
                    if (e & 0x8000 && e & 7) e = HALF(lit + (e & 0x7FF8) + 2 * PEEK(at + P, e & 7));
                    if (e & 0x8000) { at += e >> 4 & 15; row[c] = PEEK(at, 8); at += 8; } else { at += e & 15; row[c] = e >> 4 & 255; }
                }
                for (i32 c = 0; c < 8 && x + c < width; c++) out[y + x + c] = (u8)row[c];
            }
        }
        if (((at + 7) >> 3) > len - 8) return -1 - t;
    }
    return 0;
}
