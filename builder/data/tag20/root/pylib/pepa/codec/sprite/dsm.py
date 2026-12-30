"""Shared DSM2 and DSM3 sprite encoding and reference decoding."""
from __future__ import annotations

import heapq
import struct
import time
from dataclasses import dataclass

from pepa.codec.sprite import Tile

import numba as nb
import numpy as np

MAGIC_DSM1 = 0x314D5344  # 'DSM1' (old: no row-start context)
MAGIC_DSM2 = 0x324D5344  # 'DSM2'
MAGIC_DSM3 = 0x334D5344
KB = 6
LIMIT = 11


RUNS = np.array(
    [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16,
     20, 24, 28, 32, 40, 48, 56, 64, 80, 96, 112, 128, 192, 256],
    dtype=np.int64,
)
NR = len(RUNS)
ESC = 256 + 2 * NR
NS = ESC + 1
O_RUNS = 12
O_MAP = 76
NCTX = {MAGIC_DSM1: 4096, MAGIC_DSM2: 4352}
ROW_CTX = 16 << 8


def hufflens(freq: np.ndarray, limit: int = LIMIT) -> np.ndarray:
    """Length-limited Huffman code lengths (Huffman tree, then clamp and Kraft-rebalance)."""
    n = len(freq)
    lens = np.zeros(n, dtype=np.uint8)
    nz = [(int(freq[i]), i) for i in range(n) if freq[i] > 0]
    if not nz:
        return lens
    if len(nz) == 1:
        lens[nz[0][1]] = 1
        return lens
    h = [(w, 0, i) for w, i in nz]
    heapq.heapify(h)
    parent = {}
    nxt = n
    while len(h) > 1:
        w1, d1, a = heapq.heappop(h)
        w2, d2, b = heapq.heappop(h)
        parent[a] = nxt
        parent[b] = nxt
        heapq.heappush(h, (w1 + w2, max(d1, d2) + 1, nxt))
        nxt += 1
    depths = {}
    maxd = 0
    for _, i in nz:
        d = 0
        u = i
        while u in parent:
            u = parent[u]
            d += 1
        depths[i] = d
        maxd = max(maxd, d)
    if maxd <= limit:
        for i, d in depths.items():
            lens[i] = d
        return lens
    cap = 1 << limit
    for i in depths:
        depths[i] = min(depths[i], limit)
    kraft = sum(1 << (limit - d) for d in depths.values())
    by_w = sorted(nz)
    while kraft > cap:
        for _, sym in by_w:
            if depths[sym] < limit:
                kraft -= 1 << (limit - depths[sym] - 1)
                depths[sym] += 1
                if kraft <= cap:
                    break
    by_w_desc = sorted(nz, reverse=True)
    while kraft < cap:
        changed = False
        for _, sym in by_w_desc:
            if depths[sym] > 1:
                add = 1 << (limit - depths[sym])
                if kraft + add <= cap:
                    depths[sym] -= 1
                    kraft += add
                    changed = True
                    if kraft == cap:
                        break
        if not changed:
            break
    for i, d in depths.items():
        lens[i] = d
    return lens


def canon(lens: np.ndarray, limit: int = LIMIT) -> np.ndarray:
    """Canonical MSB-first codes per table."""
    K, ns = lens.shape
    codes = np.zeros((K, ns), dtype=np.int64)
    for t in range(K):
        c = 0
        for l in range(1, limit + 1):
            c <<= 1
            for s in np.nonzero(lens[t] == l)[0]:
                codes[t, s] = c
                c += 1
    return codes


@nb.njit(cache=True)
def _parse(S, W, tab, lens, runs, choice, pen):
    n = len(S)
    nr = len(runs)
    up = np.zeros(n + 1, np.int32)
    rep = np.zeros(n + 1, np.int32)
    eq = np.zeros(n + 1, np.int32)
    for i in range(n - 1, -1, -1):
        u = S[i - W] if i >= W else 255
        up[i] = up[i + 1] + 1 if (S[i] == u and i != W - 1) else (1 if S[i] == u else 0)
        eq[i] = eq[i + 1] + 1 if (i + 1 < n and S[i + 1] == S[i] and i != W - 1) else 1
    for i in range(n):
        pv = S[i - 1] if i else 255
        rep[i] = eq[i] if S[i] == pv else 0
    cost = np.zeros(n + 1, np.int64)
    for i in range(n - 1, -1, -1):
        t = tab[i]
        l = lens[t, S[i]]
        if l == 0:
            l = lens[t, 256 + 2 * nr] + 8
        best = cost[i + 1] + 4 * l
        bc = 0
        for r in range(nr):
            if runs[r] > up[i]:
                break
            l = lens[t, 256 + r]
            if l == 0:
                continue
            c = cost[i + runs[r]] + 4 * l + pen
            if c < best:
                best = c
                bc = 1 + r
        for r in range(nr):
            if runs[r] > rep[i]:
                break
            l = lens[t, 256 + nr + r]
            if l == 0:
                continue
            c = cost[i + runs[r]] + 4 * l + pen
            if c < best:
                best = c
                bc = 1 + nr + r
        cost[i] = best
        choice[i] = bc


@nb.njit(cache=True)
def _acc(S, ctx, choice, runs, hist):
    n = len(S)
    i = 0
    nr = len(runs)
    while i < n:
        c = choice[i]
        if c == 0:
            hist[ctx[i], S[i]] += 1
            i += 1
        else:
            hist[ctx[i], 255 + c] += 1
            i += runs[(c - 1) % nr]


@nb.njit(cache=True)
def _emit(S, tab, choice, runs, lens, codes, out):
    """MSB-first bitstream for one strip."""
    n = len(S)
    i = 0
    p = 0
    nr = len(runs)
    acc_ = np.int64(0)
    nb_ = 0
    while i < n:
        t = tab[i]
        c = choice[i]
        raw = -1
        if c == 0:
            sym = S[i]
            i += 1
            if lens[t, sym] == 0:
                raw = sym
                sym = 256 + 2 * nr
        else:
            sym = 255 + c
            i += runs[(c - 1) % nr]
        l = int(lens[t, sym])
        acc_ = (acc_ << l) | codes[t, sym]
        nb_ += l
        if raw >= 0:
            acc_ = (acc_ << 8) | raw
            nb_ += 8
        while nb_ >= 8:
            out[p] = (acc_ >> (nb_ - 8)) & 255
            p += 1
            nb_ -= 8
        acc_ &= (np.int64(1) << nb_) - 1
    if nb_:
        out[p] = (acc_ << (8 - nb_)) & 255
        p += 1
    return p


@nb.njit(cache=True, boundscheck=True)
def ref_decode_dsm(model_mem, src_mem, src_off, W, n, out):
    """Decode logical bytes. Undo DSM3 byte swaps first. Returns bytes read."""
    M = np.int64(0xFFFFFFFF)
    magic = (np.int64(model_mem[0]) | (np.int64(model_mem[1]) << 8) | (np.int64(model_mem[2]) << 16)
             | (np.int64(model_mem[3]) << 24))
    is_v3 = magic == MAGIC_DSM3
    dsm2 = is_v3 or magic == MAGIC_DSM2
    map_offset = 12 if is_v3 else O_MAP
    o_lut = map_offset + (4352 if dsm2 else 4096)
    sub_off = np.int64(model_mem[8]) | (np.int64(model_mem[9]) << 8)
    k_word = np.int64(model_mem[10]) | (np.int64(model_mem[11]) << 8)
    use_sub = (k_word & 0x8000) != 0
    buf = (
        (np.int64(src_mem[src_off]) << 24)
        | (np.int64(src_mem[src_off + 1]) << 16)
        | (np.int64(src_mem[src_off + 2]) << 8)
        | np.int64(src_mem[src_off + 3])
    )
    src = src_off + 4
    c = 16
    P = 255
    ph = ROW_CTX if dsm2 else 15 << 8
    o = 0
    while o < n:
        if dsm2 and o % W == 0:
            ph = ROW_CTX
        U = np.int64(out[o - W]) if o >= W else 255
        t = np.int64(model_mem[map_offset + (ph | U)])
        a = o_lut + (t << (KB + 1)) + ((buf >> (32-KB)) << 1)
        e = np.int64(model_mem[a]) | (np.int64(model_mem[a + 1]) << 8)
        if (e & 0xC000) == 0xC000:
            if use_sub:
                s = ((e >> 11) & 7) + 24
                idx = ((buf << KB) & M) >> s
                j = (e & 0x7FF) << (1 if is_v3 else 2)
                a = sub_off + ((j + idx) << 1)
                e = np.int64(model_mem[a]) | (np.int64(model_mem[a + 1]) << 8)
            else:  # old DSM1 canonical fallback records
                w = buf >> 20
                p = sub_off + (t << 5)
                sh = 5
                while True:
                    lim = np.int64(model_mem[p]) | (np.int64(model_mem[p + 1]) << 8)
                    if w < lim:
                        break
                    p += 4
                    sh -= 1
                adj = np.int64(model_mem[p + 2]) | (np.int64(model_mem[p + 3]) << 8)
                if adj & 0x8000:
                    adj -= 0x10000
                a = adj + ((w >> sh) << 1)
                e = np.int64(model_mem[a]) | (np.int64(model_mem[a + 1]) << 8)
        l = e & 15
        if not l:
            raise ValueError("empty code")
        buf = (buf << l) & M
        c -= l
        if e & 0x8000:
            if e & 0x1000:
                P = buf >> 24
                buf = (buf << 8) & M
                c -= 8
                out[o] = P
                o += 1
            else:
                if is_v3:
                    r = 1 + ((e >> 4) & 255)
                else:
                    a = O_RUNS + ((e >> 3) & 0x3E)
                    r = np.int64(model_mem[a]) | (np.int64(model_mem[a + 1]) << 8)
                if not r or o + r > n:
                    raise ValueError("invalid run length")
                if e & 0x2000:
                    for _ in range(r):
                        out[o] = P
                        o += 1
                else:
                    for _ in range(r):
                        out[o] = out[o - W] if o >= W else 255
                        o += 1
                    P = np.int64(out[o - 1])
        else:
            P = (e >> 4) & 255
            out[o] = P
            o += 1
        ph = (P >> 4) << 8
        if c < 0:
            v = (np.int64(src_mem[src]) << 8) | np.int64(src_mem[src + 1])
            buf = (buf | (v << (-c))) & M
            src += 2
            c += 16
    return src - src_off


def strip_ctx(a: np.ndarray, W: int) -> np.ndarray:
    """DSM2 context of every byte: (P >> 4) << 8 | U, row 16 at column 0."""
    n = len(a)
    P = np.concatenate([[255], a[:-1]])
    U = np.concatenate([np.full(W, 255), a[:-W]]) if n > W else np.full(n, 255)
    ph = np.where(np.arange(n) % W == 0, 16, P >> 4)
    return (ph << 8 | U).astype(np.int32)


def _tab_lens(h: np.ndarray, limit: int, model_bits: int) -> np.ndarray:
    """Code lengths of one table. A literal whose code would be long (> 6 bits, so it needs a
    subtable entry) and saves fewer than `model_bits` bits over the escape is left to the escape."""
    h = h.copy()
    h[ESC] = 0
    hh = h.copy()
    hh[ESC] = 1
    l0 = hufflens(hh, limit).astype(np.int64)
    keep = h > 0
    sav = h[:256] * (16 - l0[:256])
    keep[:256] &= ~((l0[:256] > KB) & (sav < model_bits))
    hh = np.where(keep, h, 0)
    hh[ESC] = max(1, int(h[:256][~keep[:256]].sum()))
    l = hufflens(hh, limit)
    while l[ESC] > 8:
        hh[ESC] *= 2
        l = hufflens(hh, limit)
    return l


def _ent(c: np.ndarray) -> np.ndarray:
    """Ideal code length in bits of the counts in the last axis."""
    n = c.sum(-1, keepdims=True)
    with np.errstate(divide="ignore", invalid="ignore"):
        v = np.where(c > 0, c * np.log2(np.maximum(n, 1) / np.maximum(c, 1e-300)), 0.0)
    return v.sum(-1)


def _merge_init(hist: np.ndarray, K: int, K0: int) -> np.ndarray:
    """Context -> table start point: the K0 busiest contexts as seeds (the rest joined to their
    cheapest seed), merged pairwise by the smallest increase in ideal code length down to K."""
    tot = hist.sum(1)
    used = np.nonzero(tot)[0]
    H = hist[used].astype(np.float64)
    K0 = min(len(used), K0)
    order = np.argsort(-tot[used], kind="stable")
    lab = np.full(len(used), -1)
    lab[order[:K0]] = np.arange(K0)
    C = H[order[:K0]].copy()
    rest = order[K0:]
    if len(rest):
        Pr = (C + 0.5) / (C + 0.5).sum(1, keepdims=True)
        lab[rest] = (H[rest] @ (-np.log2(Pr)).T).argmin(1)
        np.add.at(C, lab[rest], H[rest])
    E = _ent(C)
    alive = np.ones(K0, bool)
    Mx = np.full((K0, K0), np.inf)
    for i in range(K0 - 1):
        j = np.arange(i + 1, K0)
        Mx[i, j] = _ent(C[i] + C[j]) - E[i] - E[j]
    ncl = K0
    while ncl > K:
        i, j = np.unravel_index(np.argmin(Mx), Mx.shape)
        C[i] += C[j]
        E[i] = _ent(C[i])
        alive[j] = False
        lab[lab == j] = i
        Mx[j, :] = np.inf
        Mx[:, j] = np.inf
        idx = np.nonzero(alive)[0]
        idx = idx[idx != i]
        v = _ent(C[i][None, :] + C[idx]) - E[i] - E[idx]
        Mx[idx[idx < i], i] = v[idx < i]
        Mx[i, idx[idx > i]] = v[idx > i]
        ncl -= 1
    remap = np.full(K0, -1)
    remap[np.nonzero(alive)[0]] = np.arange(int(alive.sum()))
    tmap = np.full(hist.shape[0], K - 1, np.int32)
    tmap[used] = remap[lab]
    return tmap


def _cluster(hist: np.ndarray, K: int, limit: int, model_bits: int, iters: int, init: np.ndarray):
    """Refine the context -> table map: give each context the table that codes it cheapest."""
    tot = hist.sum(1)
    used = np.nonzero(tot)[0]
    tmap = init.copy()
    if K >= len(used):
        tmap[:] = 0
        tmap[used] = np.arange(len(used))
        K = max(1, len(used))
    for it in range(iters + 1):
        th = np.zeros((K, NS), np.int64)
        np.add.at(th, tmap[used], hist[used])
        lens = np.stack([_tab_lens(th[k], limit, model_bits) for k in range(K)])
        if it == iters:
            break
        L = lens.astype(np.float64)
        esc = L[:, ESC: ESC + 1] + 8
        Lc = np.where(L > 0, L, 0)
        Lc[:, :256] = np.where(L[:, :256] > 0, L[:, :256], esc)
        Lc[:, 256:ESC] = np.where(L[:, 256:ESC] > 0, L[:, 256:ESC], 40)
        cost = hist[used].astype(np.float64) @ Lc.T
        new = cost.argmin(1).astype(np.int32)
        present = np.zeros(K, bool)
        present[new] = True
        if not present.all():
            cur = cost[np.arange(len(used)), new]
            worst = np.argsort(-cur, kind="stable")
            for wi, k in enumerate(np.nonzero(~present)[0]):
                new[worst[wi]] = k
        if (new == tmap[used]).all():
            break
        tmap[used] = new
    return tmap, lens


def _entry(sym: int, l: int, inline_runs: bool) -> int:
    if sym < 256:
        return l | (sym << 4)
    if inline_runs and sym < ESC:
        run = int(RUNS[(sym - 256) % NR])
        return (0x8000 if sym < 256 + NR else 0xA000) | ((run - 1) << 4) | l
    if sym < 256 + NR:
        return 0x8000 | l | ((sym - 256) << 4)
    if sym < ESC:
        return 0xA000 | l | ((sym - 256 - NR) << 4)
    return 0x9000 | l


def build_model(tmap, lens, fmt, limit=LIMIT):
    """Return tables and codes, or (None, None) on subtable overflow."""
    K = lens.shape[0]
    assert K <= 255 and len(tmap) == NCTX[MAGIC_DSM2]
    codes = canon(lens, limit)
    o_lut = (12 if fmt.inline_runs else O_MAP) + NCTX[MAGIC_DSM2]
    lut = np.zeros((K, 1 << KB), np.int64)
    subs: list[int] = []
    seen: dict[tuple, int] = {}
    for t in range(K):
        longs: dict[int, list] = {}
        for s in np.nonzero(lens[t])[0]:
            l, c = int(lens[t, s]), int(codes[t, s])
            if l <= KB:
                for j in range(1 << (KB - l)):
                    lut[t, (c << (KB - l)) | j] = _entry(int(s), l, fmt.inline_runs)
            else:
                longs.setdefault(c >> (l - KB), []).append((c, l, int(s)))
        for p in sorted(longs):
            L = max(l for _, l, _ in longs[p])
            b = L - KB
            sub = [0] * (1 << b)
            for c, l, s in longs[p]:
                base = (c & ((1 << (l - KB)) - 1)) << (L - l)
                for j in range(1 << (L - l)):
                    sub[base + j] = _entry(s, l, fmt.inline_runs)
            key = tuple(sub)
            if key not in seen:      # identical subtables are stored once
                shift = fmt.subtable_shift
                while len(subs) & ((1 << shift) - 1):
                    subs.append(0)
                if len(subs) >> shift >= 2048:
                    return None, None
                seen[key] = len(subs) >> shift
                subs.extend(sub)
            lut[t, p] = 0xC000 | ((8 - b) << 11) | seen[key]
    o_sub = o_lut + K * (2 << KB)
    runs_list = [int(x) for x in RUNS] + [0] * (32 - NR)
    model = bytearray(
        struct.pack("<IIHH", int.from_bytes(fmt.magic, "little"), 0, o_sub, K | 0x8000)
        + (b"" if fmt.inline_runs else struct.pack("<32H", *runs_list))
        + bytes(int(x) for x in tmap)
        + struct.pack(f"<{lut.size}H", *[int(x) for x in lut.ravel()])
        + struct.pack(f"<{len(subs)}H", *subs)
    )
    while len(model) & 3:
        model.append(0)
    struct.pack_into("<I", model, 4, len(model))
    return bytes(model), codes


@dataclass(frozen=True)
class Encoded:
    data: bytes
    offsets: tuple[int, ...]
    shapes: tuple[tuple[int, int], ...]  # row bytes, decoded byte count
    stats: dict


@dataclass(frozen=True)
class Format:
    magic: bytes
    tables: tuple[int, ...]
    penalties: tuple[int, ...]
    subtable_shift: int
    inline_runs: bool
    reverse_rows: bool
    pair_swapped: bool
    prune_runs: bool

    @property
    def name(self):
        return self.magic.decode("ascii").lower()

    def encode(self, tiles, Ks=None, pens=None):
        return _encode(self, tuple(tiles), self.tables if Ks is None else Ks,
                       self.penalties if pens is None else pens)

    def decode(self, encoded):
        """Decode a trusted encoder result, including duplicate tiles in input order."""
        return self.decode_section(encoded.data, encoded.offsets, encoded.shapes)

    def decode_section(self, data, offsets, shapes):
        return decode_section(self, data, offsets, shapes)


v2 = Format(b"DSM2", (32, 40, 48, 56, 64), (4, 8), subtable_shift=2,
            inline_runs=False, reverse_rows=False, pair_swapped=False, prune_runs=False)
v3 = Format(b"DSM3", (40, 48, 56), (8,), subtable_shift=1,
            inline_runs=True, reverse_rows=True, pair_swapped=True, prune_runs=True)



def _fit(data, K, pen, limit=LIMIT, model_bits=48, passes=5, iters=20, K0=800):
    """Fit with a run penalty, then parse without it -> (tmap, lens, choices)"""
    nctx = NCTX[MAGIC_DSM2]
    tmap = np.zeros(nctx, np.int32)
    lens = np.zeros((1, NS), np.uint8); lens[0, :256] = 7; lens[0, 256:ESC] = 6; lens[0, ESC] = 8
    ch = [np.zeros(len(S), np.int32) for S, _, _ in data]
    for p in range(passes + 1):
        hist = np.zeros((nctx, NS), np.int64)
        for (S, c, W), cc in zip(data, ch):
            _parse(S, W, tmap[c], lens, RUNS, cc, pen if p < passes else 0); _acc(S, c, cc, RUNS, hist)
        if p == passes: break
        init = _merge_init(hist, K, max(K0, 4 * K)) if p == 0 else tmap
        tmap, lens = _cluster(hist, K, limit, model_bits, iters, init)
    return tmap, lens, ch


def _candidates(data, tmap, lens, choices, prune_runs):
    yield lens, choices
    if not prune_runs:
        return
    # A run used only a handful of times can cost more in subtable
    # entries than it saves in the stream. Recount after each reparse.
    for threshold in (8, 12, 16):
        hist = np.zeros(lens.shape, np.int64)
        for (a, ctx, _), choice in zip(data, choices):
            _acc(a, tmap[ctx], choice, RUNS, hist)
        runs = hist[:, 256:ESC]
        runs[runs < threshold] = 0
        lens = np.stack([_tab_lens(row, 10, 40) for row in hist])
        for (a, ctx, width), choice in zip(data, choices):
            _parse(a, width, tmap[ctx], lens, RUNS, choice, 0)
        yield lens, choices


def _prepare(tiles, limit):
    data = []
    for t in tiles:
        a = np.frombuffer(t.data, np.uint8).astype(np.int32)
        data.append((a, strip_ctx(a, t.width_bytes), t.width_bytes))
    if not data:
        raise ValueError("expected at least one tile")
    # A literal takes at most limit code bits and eight escape bits.
    size = (max(len(a) for a, _, _ in data) * (limit + 8) + 7) // 8
    return data, np.empty(size, np.uint8)


def encode_streams(tiles, width, *, K=48, pen=0, limit=LIMIT, model_bits=48,
                   passes=4, iters=14, K0=800) -> tuple[bytes, list[bytes]]:
    """Return DSM2 tables and one unprefixed stream per input tile.

    Each tile is bytes with whole rows of width bytes. Repeated tiles count
    separately during fitting. The caller stores offsets and decoded sizes.
    """
    if any(type(x) is not int for x in (K, pen, limit, model_bits, passes, iters, K0)):
        raise ValueError("expected integer fit settings")
    if not 1 <= K <= 255 or not 9 <= limit <= LIMIT:
        raise ValueError("expected 1..255 tables and a code limit of 9..11 bits")
    if passes < 1 or K0 < 1 or min(pen, model_bits, iters) < 0:
        raise ValueError("expected positive passes and K0 and nonnegative pen, model_bits and iters")
    data, out = _prepare((Tile(raw, width) for raw in tiles), limit)
    tmap, lens, choices = _fit(data, K, pen, limit, model_bits, passes, iters, K0)
    tables, codes = build_model(tmap, lens, v2, limit)
    if tables is None:
        raise ValueError("DSM2 subtable index overflow")
    streams = []
    for (a, ctx, _), choice in zip(data, choices):
        n = _emit(a, tmap[ctx], choice, RUNS, lens, codes, out)
        streams.append(out[:n].tobytes())
    return tables, streams


def _encode(fmt, tiles, Ks, pens):
    t0 = time.time()
    order = list(dict.fromkeys(tiles))
    if not Ks or not pens or any(not 1 <= k <= 255 for k in Ks):
        raise ValueError("choose table counts in 1..255 and at least one penalty")
    data, out = _prepare(order, LIMIT)
    if fmt.reverse_rows:
        reverse = []
        for a, _, width in data:
            b = a.reshape(-1, width)[::-1].flatten()
            reverse.append((b, strip_ctx(b, width), np.empty_like(b)))
    best = None
    tried = {}
    for pen in pens:
        for K in Ks:
            tmap, lens, ch = _fit(data, K, pen)
            for step, (lens, ch) in enumerate(_candidates(data, tmap, lens, ch, fmt.prune_runs)):
                key = f"{K}/p{pen}" + (f"/{step}" if step else "")
                model, codes = build_model(tmap, lens, fmt)
                if model is None:
                    tried[key] = None
                    continue
                sec0 = bytearray(model)
                uoff = []
                for index, ((S, c, W), cc) in enumerate(zip(data, ch)):
                    m = int(_emit(S, tmap[c], cc, RUNS, lens, codes, out))
                    uoff.append(len(sec0))
                    payload = out[:m].tobytes()
                    if fmt.reverse_rows and W < 128:
                        b, ctx, choices = reverse[index]
                        tab = tmap[ctx]
                        _parse(b, W, tab, lens, RUNS, choices, 0)
                        size = _emit(b, tab, choices, RUNS, lens, codes, out)
                        if size < m:
                            W |= 128
                            payload = out[:size].tobytes()
                    elif fmt.reverse_rows:
                        sec0.append(0)
                    sec0.append(W)
                    sec0 += payload
                sec0 += bytes(4 + (-len(sec0) % 4))
                tried[key] = len(sec0)
                if best is None or len(sec0) < len(best[0]):
                    best = (sec0, uoff, len(model), int(lens.shape[0]), K, pen)
    if best is None:
        raise ValueError("no K fits the subtable index")
    sec0, uoff, nmodel, tables, K, pen = best
    if fmt.pair_swapped:
        # Exchange adjacent bytes across stream boundaries. Offsets stay logical.
        sec0[nmodel::2], sec0[nmodel+1::2] = sec0[nmodel+1::2], sec0[nmodel::2]
    struct.pack_into("<I", sec0, 4, len(sec0))
    by_tile = dict(zip(order, uoff, strict=True))
    stats = dict(model=nmodel, tables=tables, K=K, pen=pen, tried=tried,
                 dsm_part=len(sec0), tiles=len(tiles), uniq=len(order),
                 raw=sum(len(t.data) for t in tiles), secs=time.time() - t0)
    return Encoded(bytes(sec0), tuple(by_tile[t] for t in tiles),
                   tuple((t.width_bytes, len(t.data)) for t in tiles), stats)


def decode_section(fmt, data, offsets, shapes):
    """Decode all streams of a trusted DSM section. Offsets are logical byte positions."""
    if data[:4] != fmt.magic:
        raise ValueError("wrong DSM format")
    end = struct.unpack_from("<I", data, 4)[0]
    if end != len(data) or not offsets or min(offsets) < 12 or max(offsets) >= end:
        raise ValueError("invalid section bounds")
    mem = np.frombuffer(data + bytes(16), np.uint8)
    if fmt.pair_swapped:
        start = min(offsets)
        mem = mem.copy()
        mem[start:end] = mem[start:end].reshape(-1, 2)[:, ::-1].copy().ravel()
    result = []
    for offset, (width, size) in zip(offsets, shapes, strict=True):
        backwards = fmt.reverse_rows and mem[offset] >= 128
        if fmt.reverse_rows and not mem[offset]:
            offset += 1
        if mem[offset] != (width | (128 if backwards else 0)):
            raise ValueError("wrong row width")
        out = np.empty(size, np.uint8)
        used = int(ref_decode_dsm(mem, mem, offset + 1, width, size, out))
        if offset + 1 + used > end:
            raise ValueError("tile exceeded section")
        rows = out.reshape(-1, width)
        result.append(Tile((rows[::-1] if backwards else rows).tobytes(), width))
    return result
