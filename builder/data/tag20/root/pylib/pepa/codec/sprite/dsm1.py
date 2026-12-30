"""DSM1 byte streams and the context tables shared with XVM1."""
import os
import struct

import numba as nb
import numpy as np

from pepa.codec.sprite import Bank
from pepa.codec.sprite.bank import decode_streams
from pepa.codec.sprite.huffman import NR, RUNS, canon, hufflens
from pepa.core import ckernels

_CK = ckernels.lib("dsm1")           # pepa/ck/dsm1.c: dsm_parse_acc, dsm_emit_all (PEPA_CK=0: numba / Python)

MAGIC = 0x314D5344                          # 'DSM1'
KB = 6                        # primary LUT bits
LIMIT = 12
ESC = 256 + 2 * NR; NS = ESC + 1
R = RUNS.astype(np.int64)
O_RUNS, O_MAP, O_LUT = 12, 76, 76 + 4096


@nb.njit
def parse(S, W, tab, lens, RUNS, choice, pen):
    """Optimal parse.  Costs in 1/4 bit; `pen` (quarter bits) is added to every run symbol to
    trade size for decode speed."""
    n = len(S); NRr = len(RUNS)
    up = np.zeros(n + 1, np.int32); rep = np.zeros(n + 1, np.int32); eq = np.zeros(n + 1, np.int32)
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
        if l == 0: l = lens[t, 256 + 2 * NRr] + 8
        best = cost[i + 1] + 4 * l; bc = 0
        for r in range(NRr):
            if RUNS[r] > up[i]: break
            l = lens[t, 256 + r]
            if l == 0: continue
            c = cost[i + RUNS[r]] + 4 * l + pen
            if c < best: best = c; bc = 1 + r
        for r in range(NRr):
            if RUNS[r] > rep[i]: break
            l = lens[t, 256 + NRr + r]
            if l == 0: continue
            c = cost[i + RUNS[r]] + 4 * l + pen
            if c < best: best = c; bc = 1 + NRr + r
        cost[i] = best; choice[i] = bc


@nb.njit
def acc(S, ctx, choice, RUNS, hist):
    n = len(S); i = 0
    while i < n:
        c = choice[i]
        if c == 0: hist[ctx[i], S[i]] += 1; i += 1
        else: hist[ctx[i], 255 + c] += 1; i += RUNS[(c - 1) % len(RUNS)]


def tile_ctx(raw, wb):
    a = np.frombuffer(raw, np.uint8).astype(np.int32); n = len(a)
    P = np.concatenate([[255], a[:-1]])
    U = np.concatenate([np.full(wb, 255), a[:-wb]]) if n > wb else np.full(n, 255)
    return a, ((P >> 4) << 8 | U).astype(np.int32)


def tab_lens(h, model_bits=int(os.environ.get("XVM_MB", "16"))):
    """Code lengths for one table.  Literals that are too rare to pay for their 2-byte long-code
    entry are left to the escape (decided once from the unpruned code, against a notional
    16-bit escape, so the choice cannot feed back on itself); escape code <= 8 bits."""
    h = h.copy(); h[ESC] = 0
    hh = h.copy(); hh[ESC] = 1
    l0 = hufflens(hh, LIMIT).astype(np.int64)
    keep = h > 0
    sav = h[:256] * (16 - l0[:256])
    keep[:256] &= ~((l0[:256] > KB) & (sav < model_bits))
    hh = np.where(keep, h, 0); hh[ESC] = max(1, int(h[:256][~keep[:256]].sum()))
    l = hufflens(hh, LIMIT)
    while l[ESC] > 8:
        hh[ESC] *= 2; l = hufflens(hh, LIMIT)
    return l


def cluster(hist, K, iters=8):
    nctx = hist.shape[0]; tot = hist.sum(1); used = np.nonzero(tot)[0]
    order = used[np.argsort(-tot[used], kind="stable")]       # stable: same ties on every CPU
    tmap = np.zeros(nctx, np.int32)
    if K >= len(used):
        tmap[used] = np.arange(len(used)); K = max(1, len(used))
    else:
        tmap[:] = K - 1; tmap[order[:K - 1]] = np.arange(K - 1)
    H = hist[used].astype(np.float64)
    for it in range(iters + 1):
        th = np.zeros((K, NS), np.int64); np.add.at(th, tmap[used], hist[used])
        lens = np.stack([tab_lens(th[k]) for k in range(K)])
        if it == iters: break
        L = lens.astype(np.float64)
        esc = L[:, ESC:ESC + 1] + 8
        Lc = np.where(L > 0, L, 0); Lc[:, :256] = np.where(L[:, :256] > 0, L[:, :256], esc)
        Lc[:, 256:ESC] = np.where(L[:, 256:ESC] > 0, L[:, 256:ESC], 40)
        cost = H @ Lc.T
        new = cost.argmin(1).astype(np.int32)
        present = np.zeros(K, bool); present[new] = True
        if not present.all():
            cur = cost[np.arange(len(used)), new]; worst = np.argsort(-cur, kind="stable"); wi = 0
            for k in np.nonzero(~present)[0]: new[worst[wi]] = k; wi += 1
        if (new == tmap[used]).all(): break
        tmap[used] = new
    return tmap, lens


def entry(sym, l):
    if sym < 256: return l | sym << 4
    if sym < 256 + NR: return 0x8000 | l | (sym - 256) << 4
    if sym < ESC: return 0xA000 | l | (sym - 256 - NR) << 4
    return 0x9000 | l


def make_model(tmap, lens, magic):
    K = lens.shape[0]
    codes, first, cnt, offs, ss = canon(lens)
    lut = np.zeros((K, 1 << KB), np.int64)
    fb = np.zeros((K, 8, 2), np.int64)
    o_fb = O_LUT + K * (2 << KB)
    o_long = o_fb + K * 32
    longs = []
    for t in range(K):
        nlong = 0
        for l in range(1, LIMIT + 1):
            syms = np.nonzero(lens[t] == l)[0]
            f = int(first[t, l])
            if l <= KB:
                for s in syms:
                    c = int(codes[t, s])
                    for j in range(1 << (KB - l)): lut[t, (c << (KB - l)) | j] = entry(int(s), l)
            else:
                for s in syms:
                    c = int(codes[t, s])
                    lut[t, c >> (l - KB)] = 0xC000
                    longs.append(entry(int(s), l))
                adj = o_long + 2 * (len(longs) - len(syms)) - 2 * f
                assert -32768 <= adj < 32768
                fb[t, l - KB - 1] = ((f + len(syms)) << (LIMIT - l), adj & 0xFFFF)
        fb[t, LIMIT - KB - 1, 0] = max(fb[t, LIMIT - KB - 1, 0], 4096)     # the walk always stops here
    runs = [int(x) for x in RUNS] + [0, 0]
    m = struct.pack("<IIHH", magic, 0, o_fb, K) + struct.pack("<32H", *runs) + bytes(int(x) for x in tmap)
    m += struct.pack("<%dH" % lut.size, *[int(x) for x in lut.ravel()])
    m += struct.pack("<%dH" % fb.size, *[int(x) for x in fb.ravel()])
    m += struct.pack("<%dH" % len(longs), *longs)
    assert len(m) == o_long + 2 * len(longs) and len(m) < 32768
    return m, codes


def _flat(data, tmap):
    """data [(S, ctx, W)] -> (S, offs, Ws, tab, ctx) flat int32 arrays (tiles concatenated)"""
    offs = np.zeros(len(data) + 1, np.int64)
    offs[1:] = np.cumsum([len(d[0]) for d in data])
    cat = lambda xs: np.concatenate([np.asarray(x, np.int32) for x in xs]) if xs else np.zeros(0, np.int32)
    S = cat([d[0] for d in data]); ctx = cat([d[1] for d in data])
    return S, offs, np.array([d[2] for d in data], np.int32), np.asarray(tmap, np.int32)[ctx], ctx


def _ck_ok(S, lens, RUNS, n_out=0):
    k = _CK.raw()
    if k is None or len(S) + n_out >= 1 << 28 or (len(S) and (S.min() < 0 or S.max() > 255)):
        return None
    if lens.ndim != 2 or lens.shape[1] != NS or len(RUNS) * 2 + 257 != NS:
        return None
    return k


def parse_acc_all(data, tmap, lens, pen=0, RUNS=None):
    """parse + acc over every tile of `data` [(S, ctx, W)] with one table set -> (choices [int32 array per tile],
    hist int64 [4096, NS]).  C kernel when available; parse_acc_all_py is the reference."""
    RUNS = R if RUNS is None else RUNS
    S, offs, Ws, tab, ctx = _flat(data, tmap)
    lens = np.asarray(lens)
    k = _ck_ok(S, lens, RUNS)
    if k is None or (len(ctx) and (ctx.min() < 0 or ctx.max() >= 4096)) or int(np.max(Ws, initial=1)) < 1:
        return parse_acc_all_py(data, tmap, lens, pen, RUNS)
    choice = np.zeros(len(S), np.int32)
    hist = np.zeros((4096, NS), np.int32)
    cap = int(np.max(np.diff(offs), initial=0))
    scratch = np.zeros(20 * (cap + 1) + 64, np.uint8)
    ckernels.Call().a(S, np.int32).a(offs, np.int32).a(Ws, np.int32).i(len(data)).a(tab, np.int32).a(ctx, np.int32) \
        .a(lens, np.uint8).i(NS).a(RUNS, np.int32).i(len(RUNS)).i(pen).o(choice, np.int32).o(hist, np.int32) \
        .o(scratch, np.uint8).run(k, "dsm_parse_acc")
    return [choice[offs[i]:offs[i + 1]].copy() for i in range(len(data))], hist.astype(np.int64)


def parse_acc_all_py(data, tmap, lens, pen=0, RUNS=None):
    RUNS = R if RUNS is None else RUNS
    ch = [np.zeros(len(d[0]), np.int32) for d in data]
    hist = np.zeros((4096, NS), np.int64)
    for (S, c, W), cc in zip(data, ch):
        parse(S, W, tmap[c], lens, RUNS, cc, pen); acc(S, c, cc, RUNS, hist)
    return ch, hist


def emit_all(data, tmap, choices, lens, codes, RUNS=None):
    """emit() of every tile of `data` [(S, ctx, W)] -> [bytes per tile].  C kernel when available; emit_all_py is
    the reference."""
    RUNS = R if RUNS is None else RUNS
    S, offs, Ws, tab, _ctx = _flat(data, tmap)
    lens = np.asarray(lens)
    k = _ck_ok(S, lens, RUNS, 3 * len(S))
    if k is None or np.asarray(codes).shape != lens.shape:
        return emit_all_py(data, tmap, choices, lens, codes, RUNS)
    choice = np.concatenate([np.asarray(c, np.int32) for c in choices]) if choices else np.zeros(0, np.int32)
    out = np.zeros(3 * len(S) + 2 * len(data) + 16, np.uint8)
    ooffs = np.zeros(len(data) + 1, np.int32)
    ckernels.Call().a(S, np.int32).a(offs, np.int32).a(Ws, np.int32).i(len(data)).a(tab, np.int32).a(choice, np.int32) \
        .a(RUNS, np.int32).i(len(RUNS)).a(lens, np.uint8).i(NS).a(codes, np.int32).o(out, np.uint8).o(ooffs, np.int32) \
        .run(k, "dsm_emit_all")
    b = out.tobytes()
    return [b[ooffs[i]:ooffs[i + 1]] for i in range(len(data))]


def emit_all_py(data, tmap, choices, lens, codes, RUNS=None):
    RUNS = R if RUNS is None else RUNS
    out = np.zeros(3 * max([len(d[0]) for d in data], default=0) + 16, np.uint8)
    res = []
    for (S, c, W), cc in zip(data, choices):
        m = emit(S, W, tmap[c], cc, RUNS, lens, codes, out)
        res.append(out[:m].tobytes())
    return res


@nb.njit
def emit(S, W, tab, choice, RUNS, lens, codes, out):
    n = len(S); i = 0; p = 0; NRr = len(RUNS)
    out[0] = W; p = 1
    acc_ = 0; nb_ = 0
    while i < n:
        t = tab[i]; c = choice[i]; raw = -1
        if c == 0:
            sym = S[i]; i += 1
            if lens[t, sym] == 0: raw = sym; sym = 256 + 2 * NRr
        else:
            sym = 255 + c; i += RUNS[(c - 1) % NRr]
        l = lens[t, sym]
        acc_ = (acc_ << l) | codes[t, sym]; nb_ += l
        if raw >= 0:
            acc_ = (acc_ << 8) | raw; nb_ += 8
        while nb_ >= 8:
            out[p] = (acc_ >> (nb_ - 8)) & 255; p += 1; nb_ -= 8
        acc_ &= (1 << nb_) - 1
    if nb_:
        out[p] = (acc_ << (8 - nb_)) & 255; p += 1
    return p


@nb.njit
def ref_decode(mem, src, n, model, out):
    """Exact model of the MIPS decoder dsm_dec (dsmdec.S): 32-bit MSB-first buffer, c = bits
    available - 16, 16-bit refills; returns source bytes consumed (incl. the width byte)."""
    M = 0xFFFFFFFF
    fbo = model + (np.int64(mem[model + 8]) | (np.int64(mem[model + 9]) << 8))
    W = np.int64(mem[src])
    buf = (np.int64(mem[src + 1]) << 24) | (np.int64(mem[src + 2]) << 16) | (np.int64(mem[src + 3]) << 8) | np.int64(mem[src + 4])
    src0 = src; src += 5
    c = 16
    P = 255; ph = 15 << 8
    o = 0
    while o < n:
        U = np.int64(out[o - W]) if o >= W else 255
        t = np.int64(mem[model + 76 + (ph | U)])
        a = model + 4172 + (t << 7) + ((buf >> 25) & 0x7e)
        e = np.int64(mem[a]) | (np.int64(mem[a + 1]) << 8)
        if (e & 0xC000) == 0xC000:
            w = buf >> 20
            p = fbo + (t << 5); sh = 5
            while True:
                lim = np.int64(mem[p]) | (np.int64(mem[p + 1]) << 8)
                if w < lim: break
                p += 4; sh -= 1
            adj = np.int64(mem[p + 2]) | (np.int64(mem[p + 3]) << 8)
            if adj & 0x8000: adj -= 0x10000
            a = model + adj + ((w >> sh) << 1)
            e = np.int64(mem[a]) | (np.int64(mem[a + 1]) << 8)
        l = e & 15
        buf = (buf << l) & M; c -= l
        if e & 0x8000:
            if e & 0x1000:
                P = buf >> 24
                buf = (buf << 8) & M; c -= 8
                out[o] = P; o += 1
            else:
                a = model + 12 + ((e >> 3) & 0x3e)
                r = np.int64(mem[a]) | (np.int64(mem[a + 1]) << 8)
                if e & 0x2000:
                    for k in range(r):
                        out[o] = P; o += 1
                else:
                    for k in range(r):
                        out[o] = out[o - W] if o >= W else 255
                        o += 1
                    P = np.int64(out[o - 1])
        else:
            P = (e >> 4) & 255
            out[o] = P; o += 1
        ph = (P >> 4) << 8
        if c < 0:
            v = (np.int64(mem[src]) << 8) | np.int64(mem[src + 1])
            buf = (buf | (v << (-c))) & M
            src += 2; c += 16
    return src - src0


def build_model(data, K=64, pen=0, passes=4):
    """data: [(S int32 array, ctx, W)] -> (model bytes, tmap, lens, codes, choices)"""
    tmap = np.zeros(4096, np.int32)
    lens = np.zeros((1, NS), np.uint8); lens[0, :256] = 7; lens[0, 256:ESC] = 6; lens[0, ESC] = 8
    for p in range(passes + 1):
        ch, hist = parse_acc_all(data, tmap, lens, pen)
        if p == passes: break
        tmap, lens = cluster(hist, K)
    th = np.zeros((lens.shape[0], NS), np.int64); np.add.at(th, tmap, hist)
    assert not ((th[:, 256:ESC] > 0) & (lens[:, 256:ESC] == 0)).any() and (lens[:, ESC] > 0).all() and (lens[:, ESC] <= 8).all()
    model, codes = make_model(tmap, lens, MAGIC)
    return bytes(model), tmap, lens, codes, ch, hist



def encode(tiles, K=64, pen=0, passes=4) -> Bank:
    """Compress each tile in order, storing the row width before its codes."""
    tiles = list(tiles)
    if not tiles or not 1 <= K <= 256 or passes < 1:
        raise ValueError("expected tiles, 1..256 tables and at least one pass")
    data = [tile_ctx(t.data, t.width_bytes) + (t.width_bytes,) for t in tiles]
    model, tmap, lens, codes, ch, hist = build_model(data, K, pen, passes)
    sec0 = bytearray(model); uoff = []
    for st in emit_all(data, tmap, ch, lens, codes):
        uoff.append(len(sec0)); sec0 += st
    sec0 += b"\0" * (4 + (-len(sec0) % 4))
    struct.pack_into("<I", sec0, 4, len(sec0))
    return Bank(bytes(sec0), tuple(uoff), tuple(len(t.data) for t in tiles))


def decode(bank: Bank) -> list[bytes]:
    return decode_streams(bank, MAGIC, ref_decode)
