"""DSM2 encoder: the MSHvSF 1.2 "DSM2-q" sprite codec (format: common/dsp/dsm2tier.py; decoder common/dsp/dsm2dec.S,
EXE patch common/dsp/dsm2patch.py), the codec of the sprite tiers 6-9 (dsm2, dsm2_hot16/32/64) behind mktag --dsm2.

DSM1's decode loop with an own context for the first byte of each row (map 17 x 256), 11-bit codes, 6-bit primary LUT +
subtables (equal subtables stored once), agglomerative table fitting (tools/codec13/k97_dsm.py: _merge_init, then
_cluster).  Encoder settings "q": the table count K and the run penalty are searched (the smallest file wins), the
emitted parse is free of the penalty.  The builder takes the winning (K, penalty) of every character from
data/mshvsf/dsm2_params.json (the search result, recorded like dsh_params.json: the plain tier's search, which the hot
tiers reuse as dsm2tier.py does), so it fits once per file.

A port of common/dsp/dsm2tier.py encode() onto the batched kernels (xvb.kernels.xvm_parse_acc = k97_dsm._parse +
_acc, mshb.kernels.dsm_emit = k97_dsm._emit with the width byte, mshb.kernels d2_* for the clustering and the
reference decoder); it produces the same bytes.
"""
import struct
import numpy as np
from xvb import kernels as xk
from . import kernels as K
from .dspfile import assemble

MAGIC = 0x324D5344                          # 'DSM2'
KB = 6
LIMIT = 11
RUNS = np.array([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 20, 24, 28, 32, 40, 48, 56, 64, 80, 96, 112, 128, 192, 256], np.int32)
NR = len(RUNS)
ESC = 256 + 2 * NR
NS = ESC + 1
O_MAP = 76
NCTX = 4352
MODEL_BITS = 48
PASSES = 5
ITERS = 20
K0 = 800


# ---------------------------------------------------------------- Huffman code lengths (k97_dsm.hufflens)
def hufflens_rows(counts, limit=LIMIT):
    """counts[k, NS] -> lens[k, NS] uint8: k97_dsm.hufflens of every row (heap order (count, depth, id))"""
    counts = np.ascontiguousarray(counts, np.int64)
    k, ns = counts.shape
    lens = np.zeros((k, ns), np.uint8)
    K.d2_hufflens(counts.reshape(-1), ns, k, limit, lens.reshape(-1), np.zeros(12 * ns, np.int64))
    return lens


def tab_lens(th):
    """k97_dsm._tab_lens for every row of th[k, NS]"""
    h = th.astype(np.int64).copy(); h[:, ESC] = 0
    hh = h.copy(); hh[:, ESC] = 1
    l0 = hufflens_rows(hh).astype(np.int64)
    keep = h > 0
    sav = h[:, :256] * (16 - l0[:, :256])
    keep[:, :256] &= ~((l0[:, :256] > KB) & (sav < MODEL_BITS))
    hh = np.where(keep, h, 0)
    hh[:, ESC] = np.maximum(1, np.where(keep[:, :256], 0, h[:, :256]).sum(1))
    l = hufflens_rows(hh)
    while True:
        bad = np.nonzero(l[:, ESC] > 8)[0]
        if not len(bad): return l
        hh[bad, ESC] *= 2
        l[bad] = hufflens_rows(hh[bad])


# ---------------------------------------------------------------- table fitting (k97_dsm._merge_init, _cluster)
def merge_init(hist, k, k0):
    """context -> table start point: the k0 busiest contexts as seeds, the rest joined to their cheapest seed, merged
    pairwise by the smallest increase in ideal code length down to k (k97_dsm._merge_init; the float loops in the
    kernels d2_assign / d2_merge)"""
    tot = hist.sum(1)
    used = np.nonzero(tot)[0]
    H = hist[used].astype(np.float64)
    k0 = min(len(used), k0)
    order = np.argsort(-tot[used], kind="stable")
    lab = np.full(len(used), -1, np.int32)
    lab[order[:k0]] = np.arange(k0)
    C = np.ascontiguousarray(H[order[:k0]])
    rest = order[k0:]
    if len(rest):
        Hr = np.ascontiguousarray(H[rest])
        lr = np.zeros(len(rest), np.int32)
        K.d2_assign(C.reshape(-1), k0, NS, Hr.reshape(-1), len(rest), lr, np.zeros(k0 * NS, np.float64), np.zeros(NS, np.float64))
        lab[rest] = lr
        np.add.at(C, lr, Hr)
    alive = np.ones(k0, np.int32)
    C = np.ascontiguousarray(C).reshape(-1)
    K.d2_merge(C, k0, NS, k, alive, lab, len(lab), np.zeros(k0 * k0, np.float64), np.zeros(k0, np.float64),
               np.zeros(k0, np.float64), np.zeros(k0, np.int32), np.zeros(NS, np.float64))
    remap = np.full(k0, -1, np.int64)
    remap[np.nonzero(alive)[0]] = np.arange(int(alive.sum()))
    tmap = np.full(hist.shape[0], k - 1, np.int32)
    tmap[used] = remap[lab]
    return tmap


def cluster(hist, k, init, iters=ITERS):
    """refine the context -> table map: each context to the table that codes it cheapest (k97_dsm._cluster)"""
    tot = hist.sum(1)
    used = np.nonzero(tot)[0]
    tmap = init.copy()
    if k >= len(used):
        tmap[:] = 0
        tmap[used] = np.arange(len(used))
        k = max(1, len(used))
    from xvb.huff import SparseRows
    Hs = SparseRows(hist[used])
    for it in range(iters + 1):
        th = np.zeros((k, NS), np.int64)
        np.add.at(th, tmap[used], hist[used])
        lens = tab_lens(th)
        if it == iters: break
        L = lens.astype(np.float64)
        esc = L[:, ESC:ESC + 1] + 8
        Lc = np.where(L > 0, L, 0)
        Lc[:, :256] = np.where(L[:, :256] > 0, L[:, :256], esc)
        Lc[:, 256:ESC] = np.where(L[:, 256:ESC] > 0, L[:, 256:ESC], 40)
        new, cur = Hs.cheapest(Lc)                    # = (hist[used] @ Lc.T).argmin(1) and its minimum (exact integers)
        present = np.zeros(k, bool); present[new] = True
        if not present.all():
            worst = np.argsort(-cur, kind="stable")
            for wi, t in enumerate(np.nonzero(~present)[0]): new[worst[wi]] = t
        if (new == tmap[used]).all(): break
        tmap[used] = new
    return tmap, lens


# ---------------------------------------------------------------- model (k97_dsm.canon, build_model)
def canon(lens):
    k, ns = lens.shape
    codes = np.zeros((k, ns), np.int64)
    for t in range(k):
        c = 0
        for l in range(1, LIMIT + 1):
            c <<= 1
            s = np.nonzero(lens[t] == l)[0]
            codes[t, s] = c + np.arange(len(s)); c += len(s)
    return codes


def _entry(sym, l):
    if sym < 256: return l | (sym << 4)
    if sym < 256 + NR: return 0x8000 | l | ((sym - 256) << 4)
    if sym < ESC: return 0xA000 | l | ((sym - 256 - NR) << 4)
    return 0x9000 | l


def build_model(tmap, lens):
    """-> (model bytes, codes), or (None, None) when the subtables do not fit the 11-bit index"""
    k = lens.shape[0]
    assert k <= 255 and len(tmap) == NCTX
    codes = canon(lens)
    o_lut = O_MAP + NCTX
    lut = np.zeros((k, 1 << KB), np.int64)
    subs = []; seen = {}
    for t in range(k):
        longs = {}
        for s in np.nonzero(lens[t])[0]:
            l, c = int(lens[t, s]), int(codes[t, s])
            if l <= KB:
                e = _entry(int(s), l); b = c << (KB - l)
                lut[t, b:b + (1 << (KB - l))] = e
            else:
                longs.setdefault(c >> (l - KB), []).append((c, l, int(s)))
        for p in sorted(longs):
            L = max(l for _, l, _ in longs[p])
            b = L - KB
            sub = [0] * (1 << b)
            for c, l, s in longs[p]:
                base = (c & ((1 << (l - KB)) - 1)) << (L - l)
                e = _entry(s, l)
                for j in range(1 << (L - l)): sub[base + j] = e
            key = tuple(sub)
            if key not in seen:                        # identical subtables are stored once
                while len(subs) & 3: subs.append(0)
                if len(subs) >> 2 >= 2048: return None, None
                seen[key] = len(subs) >> 2
                subs.extend(sub)
            lut[t, p] = 0xC000 | ((8 - b) << 11) | seen[key]
    o_sub = o_lut + k * (2 << KB)
    runs = [int(x) for x in RUNS] + [0] * (32 - NR)
    model = bytearray(struct.pack("<IIHH", MAGIC, 0, o_sub, k | 0x8000) + struct.pack("<32H", *runs)
                      + np.asarray(tmap).astype(np.uint8).tobytes() + lut.astype("<u2").tobytes() + np.array(subs, "<u2").tobytes())
    while len(model) & 3: model.append(0)
    struct.pack_into("<I", model, 4, len(model))
    return bytes(model), codes


# ---------------------------------------------------------------- encoder
class _NoFit(AssertionError):
    pass


def _tiles(x, rle):
    """unique non-hot tiles in tile order -> (order, where, S, offs, Ws, ctx)"""
    x.decode_all()
    uniq = {}; order = []; where = {}
    for i in range(x.n):
        if i in rle: continue
        key = (int(x.wb[i]), x.raw(i))
        j = uniq.get(key)
        if j is None: j = uniq[key] = len(order); order.append(i)
        where[i] = j
    oi = np.array(order, np.int64)
    assert ((x.wb[oi] > 0) & (x.wb[oi] < 256)).all()
    sizes = x.nbytes[oi].astype(np.int64)
    offs = np.concatenate([[0], np.cumsum(sizes)]).astype(np.int32)
    Ws = x.wb[oi].astype(np.int32)
    tot = int(offs[-1])
    S = np.frombuffer(b"".join(x.raw(i) for i in order), np.uint8).astype(np.int32)
    # context per byte (k97_dsm.strip_ctx per tile): (P >> 4) << 8 | U, row 16 at column 0
    start = np.repeat(offs[:-1].astype(np.int64), sizes.astype(np.intp))
    pos = np.arange(tot, dtype=np.int64) - start
    wrep = np.repeat(Ws.astype(np.int64), sizes.astype(np.intp))
    P = np.where(pos > 0, np.concatenate([[255], S[:-1]]), 255)
    U = np.where(pos >= wrep, S[np.maximum(np.arange(tot, dtype=np.int64) - wrep, 0)], 255)
    ph = np.where(pos % wrep == 0, 16, P >> 4)
    ctx = (ph << 8 | U).astype(np.int32)
    return order, where, S, offs, Ws, ctx


def _parse(S, offs, Ws, tmap, ctx, lens, pen, choice):
    hist = np.zeros(NCTX * NS, np.int32)
    tab = np.ascontiguousarray(tmap[ctx], np.int32)
    xk.xvm_parse_acc(S, offs, Ws, tab, ctx, np.ascontiguousarray(lens, np.uint8).reshape(-1), NS, RUNS, pen, choice, hist)
    return hist.reshape(NCTX, NS).astype(np.int64), tab


def fit(S, offs, Ws, ctx, k, pen):
    """dsm2tier._fit with pen_last = 0 -> (tmap, lens, choice, tab)"""
    tmap = np.zeros(NCTX, np.int32)
    lens = np.zeros((1, NS), np.uint8); lens[0, :256] = 7; lens[0, 256:ESC] = 6; lens[0, ESC] = 8
    choice = np.zeros(len(S), np.int32)
    for p in range(PASSES + 1):
        hist, tab = _parse(S, offs, Ws, tmap, ctx, lens, pen if p < PASSES else 0, choice)
        if p == PASSES: break
        init = merge_init(hist, k, max(K0, 4 * k)) if p == 0 else tmap
        tmap, lens = cluster(hist, k, init)
    return tmap, lens, choice, tab


def encode(x, k, pen, rle=(), verify=True):
    """x: dspfile.DSP of a stock file, (k, pen) the file's setting -> (new file bytes, stats) = dsm2tier.encode(x, (k,),
    (pen,), rle)"""
    rle = set(int(i) for i in rle)
    order, where, S, offs, Ws, ctx = _tiles(x, rle)
    tmap, lens, choice, tab = fit(S, offs, Ws, ctx, k, pen)
    model, codes = build_model(tmap, lens)
    if model is None: raise _NoFit("DSM2: K %d does not fit the subtable index" % k)
    out = np.zeros(len(S) * 3 + len(order) * 8 + 16, np.uint8); ooffs = np.zeros(len(order) + 1, np.int32)
    m = K.dsm_emit(S, offs, Ws, tab, choice, RUNS, np.ascontiguousarray(lens).reshape(-1), NS,
                   np.ascontiguousarray(codes, np.int32).reshape(-1), out, ooffs)
    sec0 = bytearray(model) + out[:m].tobytes()
    uoff = ooffs[:len(order)].astype(np.int64) + len(model)
    sec0 += b"\0" * (4 + (-len(sec0) % 4))
    struct.pack_into("<I", sec0, 4, len(sec0))
    dsm_end = len(sec0)
    newoff = np.zeros(x.n, np.int64)
    for i, j in where.items(): newoff[i] = uoff[j]
    done = {}
    for i in range(x.n):                               # stock streams, in tile order, identical ones once
        if i in rle:
            o = int(x.off[i])
            st = x.sec[0][o:o + int(x.clen[i]) + 1]         # +1: an odd literal reads one byte past the stream
            if st not in done: done[st] = len(sec0); sec0 += st
            newoff[i] = done[st]
    sec0 += b"\0" * (-len(sec0) % 4)
    new = assemble(x, sec0, newoff)
    if verify:
        mem = np.frombuffer(bytes(sec0) + b"\0" * 16, np.uint8)
        bad = K.d2_verify(mem, dsm_end, newoff.astype(np.int32), x.nbytes, x.buf, x.ooff, np.zeros(1 << 17, np.uint8))
        assert bad == 0, "DSM2 round trip failed (%d)" % bad
    return new, dict(old=len(x.d), new=len(new), old_pix=x.sizes[0], new_pix=len(sec0), model=len(model),
                     tables=int(lens.shape[0]), K=k, pen=pen, dsm_part=dsm_end, rle_tiles=len(rle), tiles=x.n, uniq=len(order))


def encode_search(x, Ks, pens, rle=(), verify=True):
    """dsm2tier.encode(x, Ks, pens, rle): every (pen, K) in that order, the smallest DSM2 part wins (the first on a
    tie) -> (new file bytes, stats)"""
    best = None
    for pen in pens:
        for k in Ks:
            try:
                new, st = encode(x, k, pen, rle=rle, verify=verify)
            except _NoFit:
                continue
            if best is None or st["dsm_part"] < best[1]["dsm_part"]: best = (new, st)
    assert best is not None, "no K fits the subtable index"
    return best
