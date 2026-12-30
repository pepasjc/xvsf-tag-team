"""DSM4: row-mask sprite tiles for 16-pixel 4bpp rows (8 bytes per row).

Each row starts with an op: the bit mask of the bytes that differ from the row
above, or a zero row. Every changed byte is a literal; an unchanged byte costs no
decode step. A literal's Huffman table comes from a context map indexed by the
high nibble of the byte to its left and the byte above, as in DSM2. The op tables
form a state machine: each op entry names the table of the next row's op.

Rare symbols go through an escape and follow in 8 plain bits. For every table the
encoder keeps the escape choice with the fewest stream bits plus 8 bits per byte of
subtable (_prune), since the model travels with the bank.

The bitstream is LSB-first. The decoder peeks the low six bits of a 32-bit buffer
and refills it with little-endian halfwords, so a stream may start at any byte and
the bytes stay in order. Streams of different tiles never share bytes.

Model layout, offsets in bytes from the magic (signed offsets may point outside the
model: borrow() makes the header of a bank that uses a model stored elsewhere):

    +0   'DSM4'
    +4   u32  free for the container (COTA stores its index offset there)
    +8   s32  context map (4352 bytes, (left >> 4) << 8 | above, 0x1000 | above in column 0)
    +12  s32  literal tables (K tables of 64 halfwords, then subtables)
    +16  s32  op base: op table of the first row, the other op tables (64 halfwords
              each, 128 bytes apart), then op subtables
    +20  op tables, op subtables, map, literal tables, literal subtables

Op entry (s16): [3:0] code length, [6:4] next op table, [14:7] mask (bit 14 =
column 0). Special op entries have bit 15 set: [2:0] subtable bits, [14:3]
subtable offset from the op base. With [2:0] = 0: [7:4] code length, [10:8] next
op table, [3] zero row; [3] clear is the escape, then the mask in 8 plain bits.

Literal entry (s16): [3:0] code length, [11:4] byte. Special literal entries have
bit 15 set: [2:0] subtable bits, [14:3] subtable offset from the literal tables.
With [2:0] = 0 the entry is the escape: code length in [7:4], then the byte in 8
plain bits.

Codes are at most 12 bits, primary lookups 6 bits. Up to 8 op tables.

Provenance: X-Men COTA codec work (DSM4), 2026.
"""
from __future__ import annotations

import struct

import numba as nb
import numpy as np

from pepa.codec.sprite.dsm import hufflens, _merge_init

MAGIC = b"DSM4"
P = 6                 # primary lookup bits
LIMIT = 12            # longest code
ROW = 8               # bytes per row
NOP = 257             # 256 masks + zero row
ZERO = 256
START = 257           # previous op of row 0
ESC = 256             # literal escape
NLIT = 257
HDR = 20
NCTX = 4352            # (left >> 4) << 8 | above; 0x1000 | above in column 0
MAXKM = 8              # op states: 3 bits in an op entry


# ----------------------------------------------------------------------------- symbols
def symbols(tiles):
    """-> ops (n, rows), previous ops (n, rows), literals (tile, row, context, byte)."""
    t = np.frombuffer(b"".join(tiles), np.uint8).reshape(len(tiles), -1, ROW)
    n, h, _ = t.shape
    above = np.concatenate([np.zeros((n, 1, ROW), np.uint8), t[:, :-1]], 1)
    left = np.concatenate([np.full((n, h, 1), 256, np.int32), t[:, :, :-1].astype(np.int32)], 2)
    ch = t != above
    zero = (t == 0).all(2) & ch.any(2)
    mask = np.packbits(ch, axis=2)[:, :, 0].astype(np.int32)
    ops = np.where(zero, ZERO, mask)
    prev = np.concatenate([np.full((n, 1), START, np.int32), ops[:, :-1]], 1)
    sel = ch & ~zero[:, :, None]
    ti, ri, _ = np.nonzero(sel)
    ctx = ((left[sel] >> 4) << 8) | above[sel].astype(np.int32)
    return ops, prev, (ti, ri, ctx, t[sel].astype(np.int32))


# ----------------------------------------------------------------------------- fitting
@nb.njit(cache=True)
def _ent(row):
    n = 0
    for x in row:
        n += x
    if n == 0:
        return 0.0
    s = 0.0
    for x in row:
        if x > 0:
            s += x * np.log2(n / x)
    return s


@nb.njit(cache=True)
def _cluster(C, cm, K, iters):
    """Move each row of counts to the class whose ideal code length grows least."""
    nk, ns = C.shape
    T = np.zeros((K, ns), np.int64)
    for v in range(nk):
        T[cm[v]] += C[v]
    tot = C.sum(1)
    order = np.argsort(-tot)
    tmp = np.zeros(ns, np.int64)
    for _ in range(iters):
        changed = 0
        for v in order:
            if tot[v] == 0:
                continue
            T[cm[v]] -= C[v]
            best = cm[v]
            bc = 1e300
            for k in range(K):
                for s in range(ns):
                    tmp[s] = T[k, s] + C[v, s]
                c = _ent(tmp) - _ent(T[k])
                if c < bc - 1e-9:
                    bc = c
                    best = k
            if best != cm[v]:
                changed += 1
            cm[v] = best
            T[best] += C[v]
        if changed == 0:
            break
    return cm


def _lens(counts, limit=LIMIT):
    """Huffman lengths; a table with one symbol codes it in zero bits."""
    if np.count_nonzero(counts) <= 1:
        return np.zeros(len(counts), np.uint8)
    return hufflens(counts.astype(np.int64), limit)


def _sub_bytes(lens, size):
    """Bytes of the subtables that codes longer than P bits need."""
    rev = _codes(lens)
    top = {}
    for x in np.nonzero(lens > P)[0]:
        k = int(rev[x]) & 63
        top[k] = max(top.get(k, 0), int(lens[x]))
    return sum(size << (t - P) for t in top.values())


def _prune(h, esc, size, escapable, limits=(0, 8, 16, 32, 64, 128, 256, 512, 1024, 4096)):
    """Huffman lengths of counts h where some symbols go to the escape esc (then 8 plain bits).

    A code longer than P bits needs a subtable entry. For each limit, every escapable
    symbol with a long code that would save fewer than limit bits over the escape goes to
    the escape. The limit with the fewest stream bits plus 8 bits per subtable byte wins.
    -> (lengths, escaped symbols)."""
    h = h.astype(np.int64)
    if np.count_nonzero(h) <= 1:
        return _lens(h), np.zeros(len(h), bool)
    probe = h.copy()
    probe[esc] = 1
    l0 = hufflens(probe, LIMIT).astype(np.int64)
    sav = h * (l0[esc] + 8 - l0)
    long_ = escapable & (h > 0) & (l0 > P)
    best = None
    for limit in limits:
        out = long_ & (sav < limit)
        hh = np.where(out, 0, h)
        hh[esc] = h[esc] + int(h[out].sum())
        lens = _lens(hh)
        L = lens.astype(np.int64)
        bits = int((hh * L).sum()) + 8 * int(h[out].sum())
        cost = bits + 8 * _sub_bytes(lens, size)
        if best is None or cost < best[0]:
            best = (cost, lens, out)
        if not out.any() and limit:
            continue
    return best[1], best[2]


_LIT_ESCAPABLE = np.r_[np.ones(256, bool), False]


def _lit_lens(h):
    """Literal lengths, rare bytes through the escape."""
    h = h.astype(np.int64).copy()
    h[ESC] = 0
    return _prune(h, ESC, 2, _LIT_ESCAPABLE)[0]


def _lit_cost(lens):
    L = lens.astype(np.float64)
    esc = np.where(L[:, ESC:ESC + 1] > 0, L[:, ESC:ESC + 1] + 8, 64)
    return np.where(L[:, :256] > 0, L[:, :256], esc)


def _fit_lits(ctx, S, K, iters=12):
    hist = np.zeros((NCTX, NLIT), np.int64)
    np.add.at(hist, (ctx, S), 1)
    used = np.nonzero(hist.sum(1))[0]
    if len(used) <= K:
        tmap = np.zeros(NCTX, np.int32)
        tmap[used] = np.arange(len(used))
        K = max(1, len(used))
    else:
        tmap = _merge_init(hist, K, max(800, 4 * K)).astype(np.int32)
    for it in range(iters + 1):
        th = np.zeros((K, NLIT), np.int64)
        np.add.at(th, tmap[used], hist[used])
        lens = np.stack([_lit_lens(th[k]) for k in range(K)])
        if it == iters:
            break
        cost = hist[used, :256].astype(np.float64) @ _lit_cost(lens).T
        new = cost.argmin(1).astype(np.int32)
        if (new == tmap[used]).all():
            break
        tmap[used] = new
    # drop empty tables
    live = np.unique(tmap[used])
    remap = np.full(K, 0, np.int32)
    remap[live] = np.arange(len(live))
    tmap = remap[tmap]
    lens = lens[live]
    return tmap, lens


OESC = 257             # op escape: a plain 8-bit mask follows
NOPS = 258


def _op_lens(h, esc):
    """Op lengths; ops flagged in esc are coded as the escape and a plain mask."""
    h = h.astype(np.int64).copy()
    h[OESC] = int(h[:256][esc[:256]].sum())
    h[:256][esc[:256]] = 0
    return _lens(h)


_OP_ESCAPABLE = np.r_[np.ones(256, bool), False, False]


def _choose_escapes(h):
    """Masks that go through the op escape (then 8 plain bits)."""
    h = h.astype(np.int64).copy()
    h[OESC] = 0
    return _prune(h, OESC, 4, _OP_ESCAPABLE)[1]


def _simulate(ops, delta, s0, esc):
    """State of every row. An escaped op takes the state's escape transition."""
    n, h = ops.shape
    st = np.empty((n, h), np.int64)
    cur = np.full(n, s0, np.int64)
    for r in range(h):
        st[:, r] = cur
        sym = np.where(esc[cur, ops[:, r]], OESC, ops[:, r])
        cur = delta[cur, sym]
    return st


def _op_bits(T, esc):
    tot = 0
    for k in range(len(T)):
        l = _op_lens(T[k], esc[k]).astype(np.int64)
        h = T[k].copy()
        h[OESC] = int(h[:256][esc[k, :256]].sum())
        h[:256][esc[k, :256]] = 0
        tot += int((h * l).sum()) + 8 * int(h[OESC])
    return tot


def _fit_ops(ops, prev, Km, iters=40):
    """Op state machine: Km states, a table each, next state = delta[state, op].
    Starts from classes of the previous op, then moves each transition to the state
    that codes the ops after it most cheaply. -> delta, first state, lengths, escapes."""
    C = np.zeros((START + 1, NOPS), np.int64)
    np.add.at(C, (prev.ravel(), ops.ravel()), 1)
    init = (np.argsort(np.argsort(-C.sum(1), kind="stable"), kind="stable") % Km).astype(np.int64)
    cm = _cluster(C, init, Km, 30)
    delta = np.tile(cm[:NOPS], (Km, 1))
    delta[:, OESC] = cm[0]
    s0 = int(cm[START])
    noesc = np.zeros((Km, NOPS), bool)
    best = None
    for _ in range(iters):
        st = _simulate(ops, delta, s0, noesc)
        T = np.zeros((Km, NOPS), np.int64)
        np.add.at(T, (st.ravel(), ops.ravel()), 1)
        bits = _op_bits(T, noesc)
        if best is None or bits < best[0]:
            best = (bits, delta.copy(), s0)
        p = (T + 0.02) / (T + 0.02).sum(1, keepdims=True)
        Lc = -np.log2(p)
        H = np.zeros((Km, NOPS, NOPS), np.int64)
        np.add.at(H, (st[:, :-1].ravel(), ops[:, :-1].ravel(), ops[:, 1:].ravel()), 1)
        new = np.einsum("kso,jo->ksj", H, Lc).argmin(2)
        unused = H.sum(2) == 0
        new[unused] = delta[unused]
        h0 = np.bincount(ops[:, 0], minlength=NOPS)
        s0 = int((Lc @ h0).argmin())
        if (new == delta).all():
            break
        delta = new
    _, delta, s0 = best
    # escapes: decide per state, route escaped ops through the state's escape transition
    esc = np.zeros((Km, NOPS), bool)
    for _ in range(8):
        st = _simulate(ops, delta, s0, esc)
        T = np.zeros((Km, NOPS), np.int64)
        np.add.at(T, (st.ravel(), ops.ravel()), 1)
        new = np.stack([_choose_escapes(T[k]) for k in range(Km)])
        new |= esc
        if (new == esc).all():
            break
        esc = new
        # escape transition: the state that codes the successors of escaped ops best
        st = _simulate(ops, delta, s0, esc)
        T = np.zeros((Km, NOPS), np.int64)
        np.add.at(T, (st.ravel(), ops.ravel()), 1)
        Lc = -np.log2((T + 0.02) / (T + 0.02).sum(1, keepdims=True))
        nxt = np.zeros((Km, NOPS), np.float64)
        e = esc[st[:, :-1], ops[:, :-1]]
        np.add.at(nxt, (st[:, :-1][e], ops[:, 1:][e]), 1)
        for k in range(Km):
            if nxt[k].sum():
                delta[k, OESC] = int((Lc @ nxt[k]).argmin())
    st = _simulate(ops, delta, s0, esc)
    T = np.zeros((Km, NOPS), np.int64)
    np.add.at(T, (st.ravel(), ops.ravel()), 1)
    lens = np.stack([_op_lens(T[k], esc[k]) for k in range(Km)])
    return delta, s0, lens, esc


# ----------------------------------------------------------------------------- tables
def _codes(lens):
    """Canonical codes, bit-reversed for the LSB-first stream."""
    rev = np.zeros(len(lens), np.int64)
    c = 0
    for l in range(1, LIMIT + 1):
        c <<= 1
        for s in np.nonzero(lens == l)[0]:
            r, v = 0, c
            for _ in range(l):
                r = (r << 1) | (v & 1)
                v >>= 1
            rev[s] = r
            c += 1
    return rev


def _layout(lens, rev, entry, size):
    """-> primary entries (64) and long groups {prefix: (sb, [entries])}."""
    prim = [None] * 64
    groups = {}
    nz = np.nonzero(lens)[0]
    if len(nz) == 0:
        return prim, groups
    for s in nz:
        l, r = int(lens[s]), int(rev[s])
        if l <= P:
            for i in range(r, 64, 1 << l):
                prim[i] = entry(int(s), l)
        else:
            groups.setdefault(r & 63, []).append((int(s), l, r >> P))
    subs = {}
    for i, g in groups.items():
        sb = max(l for _, l, _ in g) - P
        sub = [None] * (1 << sb)
        for s, l, rest in g:
            for j in range(rest, 1 << sb, 1 << (l - P)):
                sub[j] = entry(s, l)
        if None in sub:
            raise ValueError("incomplete Huffman subtable")
        subs[i] = (sb, sub)
    return prim, subs


def op_entry(op, length, state):
    if op == OESC:
        return 0x8000 | (state << 8) | (length << 4)
    if op == ZERO:
        return 0x8000 | (state << 8) | (length << 4) | 8
    return (op << 7) | (state << 4) | length


def lit_entry(sym, length):
    if sym == ESC:
        return 0x8000 | (length << 4)
    return (sym << 4) | length


def build(delta, op_lens, tmap, lit_lens):
    """-> model bytes."""
    halves = {}
    Km = len(op_lens)
    if Km > MAXKM:
        raise ValueError(f"at most {MAXKM} op states")
    end = 128 * Km                       # from the op base, HDR
    op_rev = [_codes(l) for l in op_lens]
    sub_cache = {}
    for k in range(Km):
        prim, subs = _layout(op_lens[k], op_rev[k], lambda s, l, k=k: op_entry(s, l, int(delta[k, s])), 2)
        for i, (sb, sub) in subs.items():
            key = (0, tuple(sub))
            if key not in sub_cache:
                end = (end + 7) & ~7
                sub_cache[key] = end
                for j, e in enumerate(sub):
                    halves[HDR + end + 2 * j] = e
                end += 2 << sb
            if sub_cache[key] >= 0x8000 or sb > 7:
                raise ValueError("op subtable out of range")
            prim[i] = 0x8000 | sub_cache[key] | sb
        for i, e in enumerate(prim):
            if e is not None:
                halves[HDR + 128 * k + 2 * i] = e
    end += HDR
    map_off = end
    end += len(tmap)
    lit_off = end
    K = len(lit_lens)
    end += 128 * K
    lit_rev = [_codes(l) for l in lit_lens]
    for k in range(K):
        prim, subs = _layout(lit_lens[k], lit_rev[k], lit_entry, 2)
        for i, (sb, sub) in subs.items():
            key = (1, tuple(sub))
            if key not in sub_cache:
                end = lit_off + ((end - lit_off + 7) & ~7)
                sub_cache[key] = end
                for j, e in enumerate(sub):
                    halves[end + 2 * j] = e
                end += 2 << sb
            rel = sub_cache[key] - lit_off
            if rel >= 0x8000 or sb > 7:
                raise ValueError("literal subtable out of range")
            prim[i] = 0x8000 | rel | sb
        for i, e in enumerate(prim):
            if e is not None:
                halves[lit_off + 128 * k + 2 * i] = e
    out = bytearray(end + (-end % 4))
    out[:4] = MAGIC
    struct.pack_into("<3i", out, 8, map_off, lit_off, HDR)
    for o, h in halves.items():
        struct.pack_into("<H", out, o, h)
    if tmap.min() < 0 or tmap.max() >= min(K, 256):
        raise ValueError(f"context map index {int(tmap.max())} does not fit {K} tables of a byte map")
    if Km > MAXKM or delta.min() < 0 or delta.max() >= Km:
        raise ValueError("op state out of range")
    out[map_off:map_off + len(tmap)] = bytes(tmap.astype(np.uint8))
    return bytearray(out)


class Fitted:
    """A fitted model: data (the bytes) and what the encoder needs. op_sole[k] / lit_sole[k]:
    the one symbol a zero-bit table codes (OESC / ESC: the escape), or -1."""

    def __init__(self, data, delta, s0, op_lens, op_esc, tmap, lit_lens, op_sole, lit_sole):
        self.data = bytes(data)
        self.op_sole, self.lit_sole = op_sole, lit_sole
        self.delta, self.s0, self.op_lens, self.op_esc = delta, s0, op_lens, op_esc
        self.op_rev = [_codes(l) for l in op_lens]
        self.tmap = tmap
        self.lit_lens = lit_lens
        self.lit_rev = [_codes(l) for l in lit_lens]


def _lit_counts(table, lit, lit_lens):
    """Uses of every symbol of every table, bytes without a code counted as the escape. A table whose codes
    have no length holds one symbol: its byte when there is only one, else the escape of all its bytes."""
    seen = np.zeros((len(lit_lens), NLIT), np.int64)
    np.add.at(seen, (table, lit), 1)
    own = (lit_lens > 0) | ((seen > 0).sum(1) == 1)[:, None]
    counts = np.where(own, seen, 0)
    counts[:, ESC] = np.where(own, 0, seen).sum(1)
    return counts


def _fill_single(model, delta, op_counts, lit_counts):
    """Tables with one symbol code it in zero bits: fill all 64 entries.
    -> (op_sole, lit_sole): that symbol per table, -1 for the others."""
    lit_off = struct.unpack_from("<i", model, 12)[0]
    op_sole = np.full(len(op_counts), -1, np.int64)
    lit_sole = np.full(len(lit_counts), -1, np.int64)
    for k, counts in enumerate(op_counts):
        nz = np.nonzero(counts)[0]
        if len(nz) == 1:
            s = op_sole[k] = int(nz[0])
            for i in range(64):
                struct.pack_into("<H", model, HDR + 128 * k + 2 * i, op_entry(s, 0, int(delta[k, s])))
    for k, counts in enumerate(lit_counts):
        nz = np.nonzero(counts)[0]
        if len(nz) == 1:
            lit_sole[k] = int(nz[0])
            for i in range(64):
                struct.pack_into("<H", model, lit_off + 128 * k + 2 * i, lit_entry(int(nz[0]), 0))
    return op_sole, lit_sole


def fit(tiles, *, K=64, Km=8):
    """Fit the tables to the distinct tiles: K literal tables (1..256, the context map holds
    bytes), Km op states (1..8). -> Fitted."""
    if not isinstance(K, (int, np.integer)) or not 1 <= K <= 256:
        raise ValueError(f"K must be 1..256 literal tables, not {K}")
    if not isinstance(Km, (int, np.integer)) or not 1 <= Km <= MAXKM:
        raise ValueError(f"Km must be 1..{MAXKM} op states, not {Km}")
    ops, prev, (ti, ri, ctx, S) = symbols(tiles)
    delta, s0, op_lens, esc = _fit_ops(ops, prev, Km)
    # keep the states the tiles visit
    st = _simulate(ops, delta, s0, esc)
    live = np.unique(st.ravel())
    live = np.append(s0, live[live != s0])     # the first table sits at the op base
    remap = np.full(len(delta), -1, np.int64)
    remap[live] = np.arange(len(live))
    delta = remap[delta[live]]
    delta[delta < 0] = 0
    esc, op_lens, s0 = esc[live], op_lens[live], int(remap[s0])
    st = remap[st]
    tmap, lit_lens = _fit_lits(ctx, S, K)
    data = build(delta, op_lens, tmap, lit_lens)
    op_counts = np.zeros((len(op_lens), NOPS), np.int64)
    sym = np.where(esc[st, ops], OESC, ops)
    np.add.at(op_counts, (st.ravel(), sym.ravel()), 1)
    op_sole, lit_sole = _fill_single(data, delta, op_counts, _lit_counts(tmap[ctx], S, lit_lens))
    return Fitted(data, delta, s0, op_lens, esc, tmap, lit_lens, op_sole, lit_sole)


# ----------------------------------------------------------------------------- encoder
def encode_tile(model, tile):
    ops, prev, (ti, ri, ctx, S) = symbols([tile])
    acc = 0
    n = 0

    def put(code, length):
        nonlocal acc, n
        acc |= int(code) << n
        n += int(length)

    def escape(code, lengths, sole, esc):
        """Put the escape code of a table, or fail when it has none."""
        if sole == esc:
            return True                    # zero-bit escape table
        if sole < 0 and lengths[esc]:
            put(code[esc], lengths[esc])
            return True
        return False

    j = 0
    k = model.s0
    for r in range(ops.shape[1]):
        op = int(ops[0, r])
        sole = int(model.op_sole[k])
        if sole >= 0 and sole == op:
            k = int(model.delta[k, op])    # zero-bit table of this op
        elif sole < 0 and not model.op_esc[k, op] and model.op_lens[k][op]:
            put(model.op_rev[k][op], model.op_lens[k][op])
            k = int(model.delta[k, op])
        elif op < 256 and escape(model.op_rev[k], model.op_lens[k], sole, OESC):
            put(op, 8)
            k = int(model.delta[k, OESC])
        else:
            what = "zero row" if op == ZERO else f"row mask {op:#04x}"
            raise ValueError(f"op table {k} cannot code the {what}")
        while j < len(S) and ri[j] == r:
            t = int(model.tmap[ctx[j]])
            s = int(S[j])
            sole = int(model.lit_sole[t])
            if sole == s:
                pass                       # zero-bit table of this byte
            elif sole < 0 and model.lit_lens[t][s]:
                put(model.lit_rev[t][s], model.lit_lens[t][s])
            elif escape(model.lit_rev[t], model.lit_lens[t], sole, ESC):
                put(s, 8)
            else:
                raise ValueError(f"literal table {t} cannot code the byte {s:#04x}")
            j += 1
    return acc.to_bytes((n + 7) // 8, "little") if n else b""


def encode_streams(tiles, *, K=64, Km=8):
    """-> (model bytes, [stream per tile]). Tiles: equal-size bytes of whole 8-byte rows."""
    tiles = [bytes(t) for t in tiles]
    if not tiles or any(len(t) != len(tiles[0]) or not t or len(t) % ROW for t in tiles):
        raise ValueError("expected tiles of equal size in whole 8-byte rows")
    model = fit(list(dict.fromkeys(tiles)), K=K, Km=Km)
    cache = {}
    for t in tiles:
        if t not in cache:
            cache[t] = encode_tile(model, t)
    return model.data, [cache[t] for t in tiles]


def borrow(model, distance):
    """Header of a bank that decodes with a model stored elsewhere: distance is the address
    of that model's magic minus the address of this header (signed, 32-bit)."""
    rel = struct.unpack_from("<3i", model, 8)
    out = bytearray(HDR)
    out[:4] = MAGIC
    struct.pack_into("<3i", out, 8, *(r + distance for r in rel))
    return bytes(out)


# ----------------------------------------------------------------------------- reference decoder
def decode(mem, hdr, src, nbytes=128):
    """Bit-exact model of the PS1 routine. mem holds the model header at hdr, the tables it
    points to and the stream at src (reads past the stream end are harmless, as on the
    console). For a self-contained model: decode(model + stream, 0, len(model))."""
    map_off, lit_off, op_base = (hdr + v for v in struct.unpack_from("<3i", mem, hdr + 8))
    s16 = lambda o: struct.unpack_from("<h", mem, o)[0]
    model = mem
    st = {"B": 0, "N": 0, "p": src}

    def byte(i):
        return mem[i] if 0 <= i < len(mem) else 0

    def refill():
        if st["N"] < 16:
            st["B"] |= (byte(st["p"]) | byte(st["p"] + 1) << 8) << st["N"]
            st["N"] += 16
            st["p"] += 2

    if src & 1:
        st["B"] = byte(src)
        st["N"] = 8
        st["p"] = src + 1
    refill()

    def take(n):
        st["B"] >>= n
        st["N"] -= n
        refill()

    rb = bytearray(ROW)
    out = bytearray()
    opt = op_base
    while len(out) < nbytes:
        e = s16(opt + 2 * (st["B"] & 63))
        if e < 0 and e & 7:
            sb = e & 7
            e = s16(op_base + (e & 0x7FF8) + 2 * ((st["B"] >> P) & ((1 << sb) - 1)))
        if e < 0:
            take((e >> 4) & 15)
            opt = op_base + 128 * ((e >> 8) & 7)
            if e & 8:
                rb = bytearray(ROW)
                out += rb
                continue
            m = st["B"] & 255
            take(8)
        else:
            take(e & 15)
            opt = op_base + 128 * ((e >> 4) & 7)
            m = (e >> 7) & 0xFF
        for c in range(ROW):
            if m & (0x80 >> c):
                key = ((rb[c - 1] >> 4) << 8 if c else 0x1000) | rb[c]
                t = model[map_off + key]
                base = lit_off + 128 * t
                e = s16(base + 2 * (st["B"] & 63))
                if e < 0 and e & 7:
                    sb = e & 7
                    rel = e & 0x7FF8
                    e = s16(lit_off + rel + 2 * ((st["B"] >> P) & ((1 << sb) - 1)))
                if e < 0:
                    take((e >> 4) & 15)
                    s = st["B"] & 255
                    take(8)
                else:
                    take(e & 15)
                    s = (e >> 4) & 255
                rb[c] = s
        out += rb
    return bytes(out)
