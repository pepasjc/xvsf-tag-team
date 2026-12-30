/* The G4 frame lists: pepa.codec.sprite.groups (g4.pack, g4.unpack, group_tables.range_table), the same bytes. */
#include <stdint.h>
typedef int32_t i32; typedef uint32_t u32; typedef uint8_t u8; typedef uint16_t u16; typedef int64_t i64;

#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#elif defined(__wasm__)
#define EXPORT __attribute__((visibility("default")))
#else
#define EXPORT
#endif

#define FIELDS 5
static const i32 WIDTH[FIELDS] = {12, 12, 8, 8, 8};
enum { FRESH = 4096, NVAL = 4097, HEADER = 16 + 128 * FIELDS };

typedef struct { i32 n, len; u16 v[32]; } Item;                       /* package-merge: weight, the leaves in it */
typedef struct {
    i32 count[NVAL], seq[NVAL], nseq;                                 /* histogram, values in order of appearance */
    i32 code[NVAL], bits[NVAL];
} Hist;
typedef struct {
    Hist h[FIELDS];
    Item it[2][256], leaf[64];
    i32 slot[8192];
} Work;

static void set0(void *p, i64 n) { __builtin_memset(p, 0, (uintptr_t)n); }
static u32 r16(const u8 *p) { return p[0] | (u32)p[1] << 8; }
static void w16(u8 *p, i32 v) { p[0] = (u8)v; p[1] = (u8)(v >> 8); }

static i32 below(const Item *a, const Item *b) {
    if (a->n != b->n) return a->n < b->n;
    for (i32 i = 0; i < a->len && i < b->len; i++) if (a->v[i] != b->v[i]) return a->v[i] < b->v[i];
    return a->len < b->len;
}

static void insert(Item *x, i32 n) {                                  /* the last of n goes to its place (nearly sorted input) */
    Item t = x[n - 1]; i32 j = n - 1;
    while (j > 0 && below(&t, &x[j - 1])) { x[j] = x[j - 1]; j--; }
    x[j] = t;
}

/* group_tables._lengths: keys and weights -> code lengths, at most 6 bits */
static void lengths(Work *W, const i32 *key, const i32 *freq, i32 n, i32 *len) {
    for (i32 i = 0; i < n; i++) len[i] = 0;
    if (n == 1) return;
    Item *leaf = W->leaf;
    for (i32 i = 0; i < n; i++) { leaf[i].n = freq[i]; leaf[i].len = 1; leaf[i].v[0] = (u16)key[i]; insert(leaf, i + 1); }
    Item *cur = leaf; i32 m = n;
    for (i32 r = 0; r < 5; r++) {
        Item *out = W->it[r & 1]; i32 k = 0, np = m / 2, a = 0, b = 0;
        Item *pair = out + 256 - np;                                  /* written behind the merged list, which never catches up */
        for (i32 i = 0; i < np; i++) {
            const Item *x = cur + 2 * i, *y = x + 1; Item *p = pair + i;
            p->n = x->n + y->n; p->len = x->len + y->len;
            for (i32 j = 0; j < x->len; j++) p->v[j] = x->v[j];
            for (i32 j = 0; j < y->len; j++) p->v[x->len + j] = y->v[j];
            insert(pair, i + 1);
        }
        while (a < n || b < np) out[k++] = b == np || (a < n && below(&leaf[a], &pair[b])) ? leaf[a++] : pair[b++];
        cur = out; m = k;
    }
    for (i32 i = 0; i < 2 * n - 2; i++) for (i32 j = 0; j < cur[i].len; j++) for (i32 q = 0; q < n; q++) if (key[q] == cur[i].v[j]) { len[q]++; break; }
}

/* group_tables.range_table: the table's 128 bytes, code[] / bits[] of every value */
static i32 table(Work *W, Hist *h, i32 width, u8 *out) {
    if (!h->nseq) { set0(out, 128); return 0; }
    i32 ranked[NVAL], nr = 0, fresh = h->count[FRESH], bk[66], bl[66], bn = 0; i64 best = -1;
    for (i32 i = 0; i < h->nseq; i++) if (h->seq[i] != FRESH) ranked[nr++] = h->seq[i];
    /* most_common(): by count, ties in order of appearance */
    for (i32 i = 1; i < nr; i++) {
        i32 v = ranked[i], c = h->count[v], lo = 0, hi = i;
        while (lo < hi) { i32 mid = (lo + hi) >> 1; if (h->count[ranked[mid]] >= c) lo = mid + 1; else hi = mid; }
        for (i32 j = i; j > lo; j--) ranked[j] = ranked[j - 1];
        ranked[lo] = v;
    }
    for (i32 extra = 4; extra <= width; extra++) {
        i32 mask = (1 << extra) - 1, key[NVAL], freq[NVAL], n = 0; i64 suffix = 0;
        i32 esc[256];                                                 /* index of the escape of the high bits */
        for (i32 i = 0; i < 256; i++) esc[i] = -1;
        for (i32 i = 0; i < nr; i++) {
            i32 v = ranked[i], g = v >> 4 & ~(mask >> 4);
            if (esc[g] < 0) { esc[g] = n; key[n] = 0x8000 | (v & ~mask) | extra; freq[n++] = 0; }
            freq[esc[g]] += h->count[v]; suffix += (i64)h->count[v] * extra;
        }
        if (fresh) { key[n] = 0x8000; freq[n++] = fresh; }
        for (i32 q = 0; q <= (nr < 64 ? nr : 64); q++) {
            if (n > 64) break;
            i32 len[64]; i64 cost = suffix;
            lengths(W, key, freq, n, len);
            for (i32 i = 0; i < n; i++) cost += (i64)freq[i] * len[i];
            if (best < 0 || cost < best) { best = cost; bn = n; for (i32 i = 0; i < n; i++) { bk[i] = key[i]; bl[i] = len[i]; } }
            if (q == nr) break;
            i32 v = ranked[q], c = h->count[v], g = v >> 4 & ~(mask >> 4), e = esc[g];
            freq[e] -= c; suffix -= (i64)c * extra;
            if (!freq[e]) { n--; for (i32 i = 0; i < 256; i++) if (esc[i] == n) esc[i] = e; key[e] = key[n]; freq[e] = freq[n]; esc[g] = -1; }
            key[n] = v; freq[n++] = c;
        }
    }
    if (best < 0) return -1;
    for (i32 i = 1; i < bn; i++) for (i32 j = i; j > 0 && (bl[j] < bl[j - 1] || (bl[j] == bl[j - 1] && bk[j] < bk[j - 1])); j--) {
        i32 t = bl[j]; bl[j] = bl[j - 1]; bl[j - 1] = t; t = bk[j]; bk[j] = bk[j - 1]; bk[j - 1] = t;
    }
    i32 pos = 0, pre[66];
    for (i32 i = 0; i < bn; i++) {
        i32 d = bl[i], p = 0;
        for (i32 b = 0; b < 6; b++) p |= (pos >> b & 1) << (5 - b);
        pre[i] = p;
        for (i32 q = p; q < 64; q += 1 << d) w16(out + 2 * q, d << 12 | bk[i]);
        pos += 64 >> d;
    }
    if (pos != 64) return -1;
    for (i32 pass = 0; pass < 2; pass++) for (i32 i = 0; i < bn; i++) {        /* ranges first, a value of its own wins */
        i32 k = bk[i], d = bl[i];
        if (k == 0x8000) { h->code[FRESH] = pre[i]; h->bits[FRESH] = d; }
        else if (k & 0x8000) {
            if (pass) continue;
            i32 base = k & 0xff0, extra = k & 15;
            for (i32 low = 0; low < 1 << extra && base + low < NVAL - 1; low++) { h->code[base + low] = pre[i] | low << d; h->bits[base + low] = d + extra; }
        } else if (pass) { h->code[k] = pre[i]; h->bits[k] = d; }
    }
    return 0;
}

typedef struct { u8 *p; i64 cap, bit; } Bw;
static void put(Bw *b, u32 v, i32 n) {
    for (; n > 0; ) { i64 at = b->bit >> 3; i32 sh = (i32)(b->bit & 7), k = 8 - sh < n ? 8 - sh : n; if (at < b->cap) b->p[at] |= (u8)((v & ((1u << k) - 1)) << sh); v >>= k; n -= k; b->bit += k; }
}

EXPORT i32 g4_work(i32 n) { return (i32)((sizeof(Work) + 1023) >> 10) + (i32)(((i64)n / 6 + 2) * (68) >> 10) + 260; }

static i32 hist(Hist *h, i32 v) { if (!h->count[v]++) h->seq[h->nseq++] = v; return v; }

/* -> bytes written, or < 0: -1 the section cannot be packed (the Python version says why), -2 out is too small */
EXPORT i32 g4_pack(const u8 *sec, i32 n, const i32 *starts, i32 ns, u8 *out, i32 cap, u8 *work, i32 kib) {
    Work *W = (Work *)work; u8 *w = work + ((sizeof(Work) + 15) & ~(i64)15), *wend = work + ((i64)kib << 10);
    i32 most = n / 6 + 2;
    if (n > 65535 || w + (i64)most * (24 + 16 + 24 + 4) + 65536 + 128 > wend) return -1;
    i32 *off = (i32 *)w; w += 4 * (i64)most; i32 *cnt = (i32 *)w; w += 4 * (i64)most; i32 *first = (i32 *)w; w += 4 * (i64)most;
    i32 *seeds = (i32 *)w; w += 4 * (i64)most; i32 *end = (i32 *)w; w += 4 * (i64)most; i32 *link = (i32 *)w; w += 4 * (i64)most;
    i32 *sat = (i32 *)w; w += 4 * (i64)most; i32 *val = (i32 *)w; w += 4 * (i64)most * FIELDS; u8 *body = w;
    if (body + 65536 > wend) return -1;
    set0(W->h, sizeof W->h);
    i32 ng = 0, np = 0, pos = 0, k = 0;
    /* split(), histograms */
    seeds[0] = 0;
    for (;;) {
        if (ns >= 0) { if (k == ns) break; i32 o = starts[k++]; if (o < pos || (!ng && o) || o + 6 > n) return -1; pos = o; }
        else if (pos + 6 > n) break;
        i32 c = (i32)r16(sec + pos), pt = 0, px = 0, py = 0, seed = seeds[ng]; if (c > 255 || ng + 2 > most) return -1;
        off[ng] = pos; cnt[ng] = c; first[ng] = np; pos += 6;
        for (i32 i = 0; i < c; i++, np++) {
            if (pos + 6 > n) return -1;
            const u8 *r = sec + pos; i32 v = (i32)r16(r + 1), xm = v >> 12 & 3, ym = v >> 14, t = v & 0xFFF, x, y;
            if (pos + 6 + (xm == 3) + (ym == 3) > n) return -1;
            r += 4; x = *r++; if (xm == 3) x |= *r++ << 8;
            y = *r++; if (ym == 3) y |= *r++ << 8;
            i32 *q = val + (i64)np * FIELDS, dt = (t - pt) & 4095;
            if (t == seed) { dt = FRESH; seed++; }
            q[0] = hist(&W->h[0], sec[pos] | xm << 8 | ym << 10); q[1] = hist(&W->h[1], dt); q[2] = hist(&W->h[2], sec[pos + 3]);
            q[3] = hist(&W->h[3], (x - px) & 255); q[4] = hist(&W->h[4], (y - py) & 255);
            pt = t; px = x; py = y; pos = (i32)(r - sec);
        }
        end[ng++] = pos; seeds[ng] = seed;
    }
    i32 tail = ns >= 0 ? 0 : n - pos, tl = pos;
    if (cap < HEADER + 512) return -2;
    for (i32 j = 0; j < FIELDS; j++) if (table(W, &W->h[j], WIDTH[j], out + 16 + 128 * j)) return -1;
    /* the headers that occur more than once: Counter.most_common(255) */
    i32 nd = 0, *dh = W->slot, *dc = W->slot + 2048, *ord = W->slot + 4096, nc = 0;
    u32 common[256];
    for (i32 i = 0; i < ng; i++) {
        u32 h = r16(sec + off[i] + 2) | r16(sec + off[i] + 4) << 16; i32 j = 0;
        while (j < nd && (u32)dh[j] != h) j++;
        if (j == nd) { if (nd == 2048) return -1; dh[nd] = (i32)h; dc[nd++] = 0; }
        dc[j]++;
    }
    for (i32 i = 0; i < nd; i++) { i32 j = i; while (j > 0 && dc[ord[j - 1]] < dc[i]) { ord[j] = ord[j - 1]; j--; } ord[j] = i; }
    for (i32 i = 0; i < nd && i < 255; i++) if (dc[ord[i]] > 1 && !((u32)dh[ord[i]] >> 16) && nc < 254) common[nc++] = (u32)dh[ord[i]];
    i32 start = HEADER + 2 * nc, na = 6 * ((ng + 15) / 16), base = start + na, len = 0;
    if (base > 65535) return -1;
    for (i32 i = 0; i < nc; i++) w16(out + HEADER + 2 * i, (i32)common[i]);
    if (base > cap) return -2;
    i32 *slot = W->slot; for (i32 i = 0; i < 8192; i++) slot[i] = -1;
    u8 *st = out + base;
    for (i32 i = 0; i < ng; i++) {
        if (len > 65535) return -1;
        if (!(i % 16)) { u8 *a = out + start + 6 * (i / 16); w16(a, off[i]); w16(a + 2, len); w16(a + 4, seeds[i]); }
        const u8 *g = sec + off[i]; u32 h = r16(g + 2), h2 = r16(g + 4); i32 key = -1, nb = 0, c = cnt[i];
        if (!h2) for (i32 j = 0; j < nc; j++) if (common[j] == h) { key = j; break; }
        if (key >= 0) body[nb++] = (u8)key; else { body[nb++] = 255; for (i32 j = 2; j < 6; j++) body[nb++] = g[j]; }
        i32 room = c * 16 + 8; set0(body + nb, room);
        Bw b = {body + nb, room, 0};
        const u8 *r = g + 6;
        for (i32 p = 0; p < c; p++) {
            const i32 *q = val + (i64)(first[i] + p) * FIELDS; i32 xm = q[0] >> 8 & 3, ym = q[0] >> 10; const u8 *xy = r + 4;
            for (i32 j = 0; j < 4; j++) put(&b, (u32)W->h[j].code[q[j]], W->h[j].bits[q[j]]);
            if (xm == 3) put(&b, xy[1], 8);
            put(&b, (u32)W->h[4].code[q[4]], W->h[4].bits[q[4]]);
            if (ym == 3) put(&b, xy[2 + (xm == 3)], 8);
            r = xy + 2 + (xm == 3) + (ym == 3);
        }
        nb += (i32)((b.bit + 7) >> 3);
        i32 span = (i + 1 < ng ? off[i + 1] : end[i]) - off[i] - 6, extra = span - 6 * c, fresh = seeds[i + 1] - seeds[i];
        i32 size = end[i] - off[i] - 2; u32 hv = 2166136261u;
        for (i32 j = 0; j < size; j++) hv = (hv ^ g[2 + j]) * 16777619u;
        i32 *sl = &slot[(hv ^ hv >> 13) & 8191], hit = *sl;
        while (hit >= 0) {
            const u8 *o = sec + off[hit] + 2; i32 j = 0;
            if (end[hit] - off[hit] - 2 == size) { while (j < size && o[j] == g[2 + j]) j++; if (j == size) break; }
            hit = link[hit];
        }
        i32 shared = !fresh && hit >= 0 && nb > 5, at = len, sh;
        if (shared) { body[0] = 254; w16(body + 1, sat[hit] & 0xFFFF); w16(body + 3, seeds[hit]); nb = 5; if (sat[hit] > 65535 || seeds[hit] > 65535) return -1; }
        if (base + (i64)at + nb + 8 + tail + 4 > cap) return -2;
        u8 *s = st + at;
        if (c < 32 && fresh < 16 && nb < 127 && (!extra || (extra <= 8 && nb < 32))) {
            w16(s, (extra ? 127 : nb) | c << 7 | fresh << 12); sh = 2;
            if (extra) s[sh++] = (u8)(nb | (extra - 1) << 5);
        } else {
            if (nb > 65535 || fresh > 255 || span + 6 > 65535) return -1;
            s[0] = 0; w16(s + 1, nb); s[3] = (u8)c; s[4] = (u8)fresh; w16(s + 5, span + 6); sh = 7;
        }
        if (!shared) {
            if (hit >= 0) { sat[hit] = at + sh; seeds[hit] = seeds[i]; }     /* (the later copy is the one that is shared) */
            else { sat[i] = at + sh; link[i] = *sl; *sl = i; }
        }
        for (i32 j = 0; j < nb; j++) s[sh + j] = body[j];
        len = at + sh + nb;
    }
    if (len > 65535) return -1;
    out[0] = 'G'; out[1] = '4'; out[2] = 'P'; out[3] = 'K';
    w16(out + 4, n); w16(out + 6, ng); w16(out + 8, start); w16(out + 10, base); w16(out + 12, tail); w16(out + 14, 0);
    u8 *e = st + len;
    for (i32 i = 0; i < tail; i++) *e++ = sec[tl + i];
    for (i32 i = 0; i < 4; i++) *e++ = 0;
    return (i32)(e - out);
}

/* -> bytes written, or -1 when anything is wrong with the data (the Python version says what) */
EXPORT i32 g4_unpack(const u8 *d, i32 n, u8 *out, i32 cap, i32 *bodies) {
    if (n < HEADER + 4 || d[0] != 'G' || d[1] != '4' || d[2] != 'P' || d[3] != 'K') return -1;
    i32 size = (i32)r16(d + 4), count = (i32)r16(d + 6), anchors = (i32)r16(d + 8), pos = (i32)r16(d + 10), tail = (i32)r16(d + 12), limit = n - 4 - tail, seed = 0, base = pos, len = 0;
    if (!(HEADER <= anchors && anchors <= pos && pos <= limit) || anchors + 6 * ((count + 15) / 16) != pos || (anchors - HEADER) % 2 || size > cap) return -1;
    for (i32 i = 0; i < 4 * 65536; i++) bodies[i] = -1;
    for (i32 i = 0; i < count; i++) {
        if (i % 16 == 0) { const u8 *a = d + anchors + i / 16 * 6; if ((i32)r16(a) != len || (i32)r16(a + 2) != pos - base || (i32)r16(a + 4) != seed) return -1; }
        if (pos + 2 > limit) return -1;
        i32 shape = (i32)r16(d + pos), nb = shape & 127, c, fresh, span;
        if (!nb) { if (pos + 7 > limit) return -1; nb = (i32)r16(d + pos + 1); c = d[pos + 3]; fresh = d[pos + 4]; span = (i32)r16(d + pos + 5); pos += 7; }
        else {
            c = shape >> 7 & 31; fresh = shape >> 12; span = 6 + 6 * c; pos += 2;
            if (nb == 127) { if (pos >= limit) return -1; nb = d[pos] & 31; span += 1 + (d[pos] >> 5); pos++; }
        }
        i32 next = seed + fresh, end = len + span; const u8 *b = d + pos; pos += nb;
        if (pos > limit || end > size || nb < 1) return -1;
        i32 shared = b[0] == 254;
        if (shared) {
            if (nb != 5 || fresh) return -1;
            i32 *q = bodies + 4 * r16(b + 1), s0 = (i32)r16(b + 3);
            if (q[0] < 0 || q[2] != c || q[3] != s0) return -1;
            b = d + q[0]; nb = q[1]; seed = s0;
        } else { i32 at = pos - nb - base; if (at < 65536) { i32 *q = bodies + 4 * at; q[0] = pos - nb; q[1] = nb; q[2] = c; q[3] = seed; } }
        i32 j = 1; u8 hd[4] = {0, 0, 0, 0};
        if (b[0] == 255) { if (nb < 5) return -1; for (i32 q = 0; q < 4; q++) hd[q] = b[1 + q]; j = 5; }
        else { i32 at = HEADER + 2 * b[0]; if (at + 2 > anchors) return -1; hd[0] = d[at]; hd[1] = d[at + 1]; }
        if (len + 6 > end) return -1;
        out[len++] = (u8)c; out[len++] = 0; for (i32 q = 0; q < 4; q++) out[len++] = hd[q];
        i64 bit = 0, avail = 8 * (i64)(nb - j); i32 prev[FIELDS] = {0, 0, 0, 0, 0}; const u8 *z = b + j; i32 nz = nb - j;
        #define PEEK() ({ i32 a_ = (i32)(bit >> 3); u32 v_ = 0; for (i32 q_ = 0; q_ < 4; q_++) if (a_ + q_ < nz) v_ |= (u32)z[a_ + q_] << (8 * q_); v_ >> (bit & 7); })
        for (i32 p = 0; p < c; p++) {
            i32 v[FIELDS];
            for (i32 f = 0; f < FIELDS; f++) {
                i32 e = (i32)r16(d + 16 + 128 * f + 2 * (PEEK() & 63)), dep = e >> 12 & 7, mask = (1 << WIDTH[f]) - 1, x;
                if (dep > 6) return -1;
                bit += dep;
                if (f == 1 && (e & 0x8fff) == 0x8000) { x = seed - prev[1]; seed++; }
                else if (e & 0x8000) { i32 ex = e & 15; if (ex < 4 || ex > WIDTH[f]) return -1; x = (e & 0xff0) | (i32)(PEEK() & ((1u << ex) - 1)); bit += ex; }
                else x = e & mask;
                if (f == 1 || f >= 3) x = prev[f] = (x + prev[f]) & mask;
                if (f >= 3 && (v[0] >> (2 * f + 2) & 3) == 3) { x |= (i32)(PEEK() & 255) << 8; bit += 8; }
                v[f] = x;
            }
            i32 xm = v[0] >> 8 & 3, ym = v[0] >> 10, need = 6 + (xm == 3) + (ym == 3);
            if (len + need > end) return -1;
            out[len++] = (u8)v[0]; w16(out + len, v[1] | xm << 12 | ym << 14); len += 2; out[len++] = (u8)v[2];
            out[len++] = (u8)v[3]; if (xm == 3) out[len++] = (u8)(v[3] >> 8);
            out[len++] = (u8)v[4]; if (ym == 3) out[len++] = (u8)(v[4] >> 8);
        }
        if (shared) seed = next;
        if (seed != next || seed > 4096 || bit > avail) return -1;
        while (len < end) out[len++] = 0;
    }
    if (!tail && size - len > 0 && size - len <= 3) while (len < size) out[len++] = 0;
    if (pos != limit || len + tail != size) return -1;
    for (i32 i = 0; i < tail; i++) out[len++] = d[limit + i];
    return len;
}
