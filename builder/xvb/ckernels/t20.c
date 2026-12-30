/* Kernels of the voice fit (games/mvc/tools/snd/voicefit.py, sn8build.py): the few scipy functions they use.
 * builder/tag20/scipy_lite.py is the Python side.  Every sum runs in scipy's order, so the results agree to the last
 * bits; there is no call of a math library (sqrt is an instruction), so C and WebAssembly agree exactly. */
#include <stdint.h>

#if defined(_WIN32)
#define API __declspec(dllexport)
#else
#define API __attribute__((visibility("default")))
#endif
typedef double f64;

/* scipy.signal.resample_poly after the filter design: h (nh taps, padded in front already), n_in samples of x, factors
 * up / down; writes samples first .. first+nout-1 of upfirdn(h, x, up, down) */
API int32_t t20_upfirdn(const f64 *h, int32_t nh, const f64 *x, int32_t n, int32_t up, int32_t down, int32_t first, int32_t nout, f64 *out)
{
    int32_t per = (nh + up - 1) / up;
    for (int32_t i = 0; i < nout; i++) {
        int64_t p = (int64_t)(first + i) * down; int64_t at = p / up; int32_t t = (int32_t)(p % up);
        f64 y = 0;
        for (int32_t k = per - 1; k >= 0; k--) {                 /* oldest sample first */
            int64_t xi = at - k; int32_t hi = k * up + t;
            if (xi < 0 || xi >= n || hi >= nh) continue;
            y += x[xi] * h[hi];
        }
        out[i] = y;
    }
    return 0;
}

/* scipy.linalg.solveh_banded, lower form with 3 diagonals under the main one: a[d][j] = A[j+d][j], n columns.  a is
 * overwritten with the Cholesky factor, b with the solution.  -> 0, or 1 + the column that is not positive */
API int32_t t20_band_solve(f64 *a, int32_t n, f64 *b)
{
    f64 *a0 = a, *a1 = a + n, *a2 = a + 2 * n, *a3 = a + 3 * n;
    for (int32_t j = 0; j < n; j++) {
        if (!(a0[j] > 0)) return j + 1;
        f64 d = __builtin_sqrt(a0[j]), r = 1.0 / d;
        a0[j] = d; a1[j] *= r; a2[j] *= r; a3[j] *= r;
        f64 l1 = a1[j], l2 = a2[j], l3 = a3[j];
        if (j + 1 < n) { a0[j + 1] -= l1 * l1; if (j + 2 < n) a1[j + 1] -= l2 * l1; if (j + 3 < n) a2[j + 1] -= l3 * l1; }
        if (j + 2 < n) { a0[j + 2] -= l2 * l2; if (j + 3 < n) a1[j + 2] -= l3 * l2; }
        if (j + 3 < n) a0[j + 3] -= l3 * l3;
    }
    for (int32_t j = 0; j < n; j++) {
        f64 t = b[j] / a0[j]; b[j] = t;
        if (j + 1 < n) b[j + 1] -= t * a1[j];
        if (j + 2 < n) b[j + 2] -= t * a2[j];
        if (j + 3 < n) b[j + 3] -= t * a3[j];
    }
    for (int32_t j = n - 1; j >= 0; j--) {
        f64 t = b[j];
        if (j + 3 < n) t -= a3[j] * b[j + 3];
        if (j + 2 < n) t -= a2[j] * b[j + 2];
        if (j + 1 < n) t -= a1[j] * b[j + 1];
        b[j] = t / a0[j];
    }
    return 0;
}

/* scipy.signal.correlate(x, y, "valid") of two real signals, nx >= ny */
API int32_t t20_correlate(const f64 *x, int32_t nx, const f64 *y, int32_t ny, f64 *out)
{
    for (int32_t i = 0; i + ny <= nx; i++) {
        f64 s = 0;
        for (int32_t k = 0; k < ny; k++) s += x[i + k] * y[k];
        out[i] = s;
    }
    return 0;
}

static inline f64 edge(const f64 *x, int32_t n, int32_t i) { return x[i < 0 ? 0 : i >= n ? n - 1 : i]; }

/* scipy.ndimage.minimum_filter1d(x, size, mode="nearest") */
API int32_t t20_min_filter(const f64 *x, int32_t n, int32_t size, f64 *out)
{
    int32_t left = size / 2, right = size - 1 - left;
    for (int32_t i = 0; i < n; ) {                               /* the minimum of a window, kept while it stays inside */
        int32_t at = i - left; f64 m = edge(x, n, at);
        for (int32_t k = i - left; k <= i + right; k++) { f64 v = edge(x, n, k); if (v <= m) { m = v; at = k; } }
        out[i++] = m;
        while (i < n && at >= i - left) { f64 v = edge(x, n, i + right); if (v <= m) { m = v; at = i + right; } out[i++] = m; }
    }
    return 0;
}

/* scipy.ndimage.uniform_filter1d(x, size, mode="nearest"): a running sum, like scipy's */
API int32_t t20_uniform_filter(const f64 *x, int32_t n, int32_t size, f64 *out)
{
    int32_t left = size / 2; f64 s = 0;
    for (int32_t k = 0; k < size; k++) s += edge(x, n, k - left);
    if (n) out[0] = s / size;
    for (int32_t i = 1; i < n; i++) { s += edge(x, n, i - left + size - 1) - edge(x, n, i - left - 1); out[i] = s / size; }
    return 0;
}

/* sndhq.py release(): the gain follows gm down at once and up slowly */
API int32_t t20_release(const f64 *gm, int32_t n, const f64 *a, f64 *env)
{
    f64 cur = 1, up = a[0], rest = 1 - a[0];
    for (int32_t i = 0; i < n; i++) { cur = gm[i] < cur ? gm[i] : up * cur + rest * gm[i]; if (cur > gm[i]) cur = gm[i]; env[i] = cur; }
    return 0;
}

/* ---------------------------------------------------------------- voicefit.py project() and the search loop of improve() */
typedef int32_t v4 __attribute__((vector_size(16)));

/* the input whose interpolated playback best fits ref: the normal equations, summed as numpy.bincount does, and their
 * solution.  taps[4][256] = kernel(rate); work = 9 * (count + 4) doubles; out = count doubles */
API int32_t t20_project(const f64 *ref, int32_t nref, int32_t step, const f64 *taps, int32_t count, f64 *work, f64 *out)
{
    int32_t m = count + 4; f64 *rhs = work, *gram = work + m, *tmp = work + 5 * m, *band = work + 5 * m;
    for (int32_t k = 0; k < 5 * m; k++) work[k] = 0;
    for (int32_t i = 0; i < 4; i++) for (int32_t j = i - 1; j < 4; j++) {          /* j = i-1: the right-hand side */
        f64 *to = j < i ? rhs : gram + (j - i) * m; const f64 *a = taps + 256 * i, *b = taps + 256 * (j < i ? i : j);
        for (int32_t k = 0; k < m; k++) tmp[k] = 0;
        for (int32_t k = 0; k < nref; k++) {
            int64_t p = (int64_t)k * step; int32_t f = (int32_t)(p >> 4) & 255; int32_t x = (int32_t)(p >> 12) + i;
            tmp[x] += a[f] * (j < i ? ref[k] : b[f]);
        }
        for (int32_t k = 0; k < m; k++) to[k] += tmp[k];
    }
    for (int32_t k = 0; k < m; k++) gram[k] += .002;
    for (int32_t d = 0; d < 4; d++) for (int32_t k = 0; k < count; k++) band[d * count + k] = gram[d * m + 3 + k];
    for (int32_t k = 0; k < count; k++) out[k] = rhs[3 + k];
    return t20_band_solve(band, count, out);
}

/* sndhq.py play_pcm() of rint(x), n samples, all inside 16 bits; pad = n + 4 words of work.  sum[0] = the squares */
static void play(const f64 *x, int32_t n, int32_t step, const int32_t *row, int32_t *pad, int32_t *out, int32_t nout, f64 *sum)
{
    const f64 r = 6755399441055744.0;                            /* adding and taking it away rounds to the nearest even integer */
    pad[0] = pad[1] = pad[2] = 0;
    for (int32_t k = 0; k < n; k++) { f64 u = x[k] + r; pad[3 + k] = (int32_t)(u - r); }
    pad[3 + n] = 0;
    int64_t s = 0;
    for (int32_t j = 0; j < nout; j++) {
        int64_t c = (int64_t)j * step; v4 a, t;
        __builtin_memcpy(&a, pad + (c >> 12), 16); __builtin_memcpy(&t, row + 4 * ((c >> 4) & 255), 16);
        a = (a * t) >> 15; int32_t v = a[0] + a[1] + a[2] + a[3];
        v = v < -32768 ? -32768 : v > 32767 ? 32767 : v; out[j] = v; s += (int64_t)v * v;
    }
    sum[0] = (f64)s;
}

/* one candidate of improve(): old + mix * (delta + (hf - 1) * high), clipped, scaled to the loudness `level` in at most
 * three rounds.  G = sndhq.G as rows of 4 taps per phase; work = n + 4 words.
 * par = {hf, mix, level} ; stat = {ratio, sum of squares, largest value, sum of squared errors against ref} */
API int32_t t20_candidate(const f64 *old, const f64 *delta, const f64 *high, int32_t n, const f64 *par, const f64 *ref, int32_t nout,
                          int32_t step, const int32_t *row, int32_t *work, f64 *cand, int32_t *out, f64 *stat)
{
    f64 hf = par[0] - 1, mix = par[1], level = par[2], ratio = 1;
    for (int32_t k = 0; k < n; k++) cand[k] = old[k] + mix * (delta[k] + hf * high[k]);
    for (int32_t round = 0; round < 3; round++) {
        for (int32_t k = 0; k < n; k++) cand[k] = cand[k] < -30000 ? -30000 : cand[k] > 30000 ? 30000 : cand[k];
        play(cand, n, step, row, work, out, nout, stat + 1);
        f64 rms = __builtin_sqrt(stat[1] / nout); ratio = level / (rms > 1 ? rms : 1);
        f64 off = 1 - ratio; if (off < .0005 && off > -.0005) break;
        for (int32_t k = 0; k < n; k++) cand[k] *= ratio;
    }
    f64 e[4] = {0, 0, 0, 0}; int32_t top = 0;
    for (int32_t j = 0; j < nout; j++) { f64 d = out[j] - ref[j]; e[j & 3] += d * d; int32_t v = out[j] < 0 ? -out[j] : out[j]; if (v > top) top = v; }
    stat[0] = ratio; stat[2] = top; stat[3] = (e[0] + e[1]) + (e[2] + e[3]);
    return 0;
}
