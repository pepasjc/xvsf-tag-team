"""DSM5: DSM4's row masks on 4bpp tiles of any even row width.

A tile is cut into strips of 8 bytes, left to right. Each strip is coded as DSM4 codes
a tile: an op per row (mask of the bytes that differ from the row above, or a transparent
row) and one literal per changed byte. The differences from DSM4:

  - The row above a strip is transparent, 0xFF (pen 15), and the clear row op fills with it.
  - Column 0 of the first strip sees 0xFF to its left. Column 0 of the later strips sees
    the last byte of the strip before, so there is no separate context for column 0.
  - A tile is stored top to bottom or bottom to top, whichever is shorter.
  - A strip under 8 bytes at the right edge is coded as if transparent bytes followed.

Section layout: a DSM4 model with the magic 'DSM5' and the section's byte count at +4, then
the tile streams, then at least 8 bytes of read-ahead. A stream is one byte, row bytes / 2 with
bit 7 set for bottom to top, followed by the bits. The bits run on from strip to strip.
Streams start at any byte. The model layout is in dsm4.py; it holds real pixel bytes (0xFF is
transparent), and its context map has 4096 entries: there is no part for column 0.

Provenance: X-Men vs. Street Fighter codec work, 2026.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass

import numba as nb
import numpy as np

from pepa.codec.sprite import Tile, dsm4
from pepa.codec.sprite.dsm import Encoded, _merge_init
from pepa.codec.sprite.dsm4 import ESC, MAXKM, NLIT, NOPS, OESC, P, ROW, START, ZERO

MAGIC = b"DSM5"
READ_AHEAD = 8
NCTX = 4096            # (left >> 4) << 8 | above


# ----------------------------------------------------------------------------- symbols
@dataclass
class _Rows:
    """Strip rows of many tiles, end to end. Bytes are inverted: transparent is 0."""
    value: np.ndarray      # (rows, 8)
    ctx: np.ndarray        # (rows, 8) literal context
    changed: np.ndarray    # mask of the bytes that differ from the row above
    first: np.ndarray      # row starts a strip
    at: np.ndarray         # tile -> first row, one more entry than tiles

    def take(self, other, use_other):
        """Per tile, the rows of self or of other (the same tiles in the other row order)."""
        pick = np.repeat(use_other, np.diff(self.at))
        return _Rows(np.where(pick[:, None], other.value, self.value), np.where(pick[:, None], other.ctx, self.ctx),
                     np.where(pick, other.changed, self.changed), self.first, self.at)


def _tile_rows(tile, reverse):
    width = tile.width_bytes
    a = np.frombuffer(tile.data, np.uint8).reshape(-1, width) ^ 0xFF
    if reverse:
        a = a[::-1]
    h = len(a)
    a = np.concatenate([a, np.zeros((h, -width % ROW), np.uint8)], 1)
    above = np.concatenate([np.zeros((1, a.shape[1]), np.uint8), a[:-1]])
    left = np.concatenate([np.zeros((h, 1), np.uint8), a[:, :-1]], 1)
    a, above, left = (x.reshape(h, -1, ROW).transpose(1, 0, 2).reshape(-1, ROW).astype(np.int64)
                      for x in (a, above, left))
    return a, (left >> 4) << 8 | above, np.packbits(a != above, axis=1)[:, 0].astype(np.int64), np.arange(len(a)) % h == 0


def _rows(tiles, reverse=False):
    parts = [_tile_rows(t, reverse) for t in tiles]
    return _Rows(*(np.concatenate(x) for x in zip(*parts)), np.concatenate([[0], np.cumsum([len(p[0]) for p in parts])]))


def _literals(rows, ops):
    sel = ((ops[:, None] & 255) * (ops[:, None] < 256) & 0x80 >> np.arange(ROW)) != 0
    return rows.ctx[sel], rows.value[sel]


def _exact(rows):
    """Smallest masks; a row that turns transparent is a clear row."""
    return np.where((rows.value == 0).all(1) & (rows.changed != 0), ZERO, rows.changed)


# ----------------------------------------------------------------------------- fitting
@nb.njit(cache=True)
def _simulate(ops, first, delta, s0, esc):
    """State of every row; every strip starts in s0."""
    st = np.empty(len(ops), np.int64)
    k = s0
    for i in range(len(ops)):
        if first[i]:
            k = s0
        st[i] = k
        k = delta[k, OESC] if esc[k, ops[i]] else delta[k, ops[i]]
    return st


def _fit_ops(ops, first, Km, iters=40):
    """dsm4._fit_ops for strips of any height, given as one run of rows."""
    prev = np.where(first, START, np.roll(ops, 1))
    a = np.nonzero(~first[1:])[0]
    b = a + 1

    def hist(st):
        T = np.zeros((Km, NOPS), np.int64)
        np.add.at(T, (st, ops), 1)
        return T

    def ideal(T):
        return -np.log2((T + 0.02) / (T + 0.02).sum(1, keepdims=True))

    C = np.zeros((START + 1, NOPS), np.int64)
    np.add.at(C, (prev, ops), 1)
    init = (np.argsort(np.argsort(-C.sum(1), kind="stable"), kind="stable") % Km).astype(np.int64)
    cm = dsm4._cluster(C, init, Km, 30)
    delta = np.tile(cm[:NOPS], (Km, 1))
    delta[:, OESC] = cm[0]
    s0 = int(cm[START])
    esc = np.zeros((Km, NOPS), bool)
    best = None
    for _ in range(iters):
        st = _simulate(ops, first, delta, s0, esc)
        T = hist(st)
        bits = dsm4._op_bits(T, esc)
        if best is None or bits < best[0]:
            best = bits, delta.copy(), s0
        cost = ideal(T)
        H = np.zeros((Km, NOPS, NOPS), np.int64)
        np.add.at(H, (st[a], ops[a], ops[b]), 1)
        new = np.einsum("kso,jo->ksj", H, cost).argmin(2)
        unused = H.sum(2) == 0
        new[unused] = delta[unused]
        s0 = int((cost @ np.bincount(ops[first], minlength=NOPS)).argmin())
        if (new == delta).all():
            break
        delta = new
    _, delta, s0 = best
    for _ in range(12):
        T = hist(_simulate(ops, first, delta, s0, esc))
        new = np.stack([dsm4._choose_escapes(T[k]) for k in range(Km)]) | esc
        if (new == esc).all():
            break
        esc = new
    T = hist(_simulate(ops, first, delta, s0, esc))
    return delta, s0, np.stack([dsm4._op_lens(T[k], esc[k]) for k in range(Km)]), esc


def _fit_lits(ctx, lit, K, tmap=None, iters=12):
    """Context -> table, and the lengths of each table. tmap: refine this map instead of
    building one from pairwise merges."""
    hist = np.zeros((NCTX, NLIT), np.int64)
    np.add.at(hist, (ctx, lit), 1)
    used = np.nonzero(hist.sum(1))[0]
    if len(used) <= K:
        tmap, K = np.zeros(NCTX, np.int32), max(1, len(used))
        tmap[used] = np.arange(len(used))
    elif tmap is None:
        tmap = _merge_init(hist, K, max(800, 4 * K)).astype(np.int32)
    else:
        tmap = tmap.copy()
    for it in range(iters + 1):
        th = np.zeros((K, NLIT), np.int64)
        np.add.at(th, tmap[used], hist[used])
        lens = np.stack([dsm4._lit_lens(h) for h in th])
        if it == iters:
            break
        new = (hist[used, :256].astype(np.float64) @ dsm4._lit_cost(lens).T).argmin(1).astype(np.int32)
        if (new == tmap[used]).all():
            break
        tmap[used] = new
    live = np.unique(tmap[used])
    remap = np.zeros(K, np.int32)
    remap[live] = np.arange(len(live))
    return remap[tmap], lens[live]


def _fit(rows, ops, K, Km, tmap=None):
    first = rows.first
    ctx, lit = _literals(rows, ops)
    delta, s0, op_lens, esc = _fit_ops(ops, first, Km)
    st = _simulate(ops, first, delta, s0, esc)
    live = np.unique(st)
    live = np.append(s0, live[live != s0])          # the first table sits at the op base
    remap = np.zeros(len(delta), np.int64)
    remap[live] = np.arange(len(live))
    delta, esc, op_lens, st = remap[delta[live]], esc[live], op_lens[live], remap[st]
    if len(lit):
        tmap, lit_lens = _fit_lits(ctx, lit, K, tmap, 12 if tmap is None else 4)
    else:
        tmap, lit_lens = np.zeros(NCTX, np.int32), np.zeros((1, NLIT), np.uint8)
    # from inverted bytes to pixel bytes
    lit_lens = np.concatenate([lit_lens[:, 255::-1], lit_lens[:, 256:]], 1)
    tmap, ctx, lit = tmap[::-1].copy(), ctx ^ 0xFFF, lit ^ 0xFF
    data = dsm4.build(delta, op_lens, tmap, lit_lens)
    data[:4] = MAGIC
    op_counts = np.zeros((len(op_lens), NOPS), np.int64)
    np.add.at(op_counts, (st, np.where(esc[st, ops], OESC, ops)), 1)
    op_sole, lit_sole = dsm4._fill_single(data, delta, op_counts, dsm4._lit_counts(tmap[ctx], lit, lit_lens))
    return dsm4.Fitted(data, delta, 0, op_lens, esc, tmap, lit_lens, op_sole, lit_sole)


class _Codes:
    """Code, length and next state of every op and literal, escapes included. Length NONE: no code."""

    def __init__(self, m):
        n = len(m.op_lens)
        self.model = m
        self.op_len = np.full((n, ZERO + 1), NONE, np.int64)
        self.op_code = np.zeros((n, ZERO + 1), np.int64)
        self.op_next = np.zeros((n, ZERO + 1), np.int64)
        for k in range(n):
            lens = m.op_lens[k].astype(np.int64)
            own = (lens[:ZERO + 1] > 0) & ~m.op_esc[k, :ZERO + 1] if m.op_sole[k] < 0 else np.arange(ZERO + 1) == m.op_sole[k]
            self._table(self.op_len[k], self.op_code[k], own, lens, m.op_rev[k], int(m.op_sole[k]), OESC)
            self.op_next[k] = np.where(own, m.delta[k, :ZERO + 1], m.delta[k, OESC])
        n = len(m.lit_lens)
        self.lit_len = np.full((n, 256), NONE, np.int64)
        self.lit_code = np.zeros((n, 256), np.int64)
        for t in range(n):
            lens = m.lit_lens[t].astype(np.int64)
            own = lens[:256] > 0 if m.lit_sole[t] < 0 else np.arange(256) == m.lit_sole[t]
            self._table(self.lit_len[t], self.lit_code[t], own, lens, m.lit_rev[t], int(m.lit_sole[t]), ESC)
        self.table = m.tmap[::-1].astype(np.int64)                 # by the context of inverted bytes
        self.lit_len, self.lit_code = self.lit_len[:, ::-1].copy(), self.lit_code[:, ::-1].copy()

    @staticmethod
    def _table(length, code, own, lens, rev, sole, escape):
        size = len(length)
        length[own] = lens[:size][own] if sole < 0 else 0
        code[own] = rev[:size][own] if sole < 0 else 0
        if sole == escape or sole < 0 and lens[escape]:
            esc_len, esc_code = (0, 0) if sole == escape else (int(lens[escape]), int(rev[escape]))
            other = ~own
            other[256:] = False
            length[other] = esc_len + 8
            code[other] = esc_code | np.arange(size)[other] << esc_len

    def arrays(self):
        return self.op_len, self.op_code, self.op_next, self.table, self.lit_len, self.lit_code


# ----------------------------------------------------------------------------- encoder
NONE = 1 << 30


@nb.njit(cache=True)
def _parse(value, ctx, changed, first, at, op_len, op_next, table, lit_len, repeat, weight, ops, size):
    """Ops with the fewest bits. A mask may name unchanged bytes too: a common mask and a literal
    can be shorter than a rare mask. weight: per tile, extra cost of a literal in bits (decode time).
    repeat: cost taken for a byte equal to the one above that has only the escape, 0 to use the
    escape's own cost. The op tables chain rows, so the choice is a shortest path over op states."""
    ns = len(op_len)
    top = 0
    for i in range(len(at) - 1):
        top = max(top, at[i + 1] - at[i])
    back_op = np.zeros((top, ns), np.int64)
    back_st = np.zeros((top, ns), np.int64)
    cost = np.empty(ns)
    nxt = np.empty(ns)
    msum = np.empty(256)
    for i in range(len(at) - 1):
        size[i] = 0
        r0 = at[i]
        while r0 < at[i + 1]:
            r1 = r0 + 1
            while r1 < at[i + 1] and not first[r1]:
                r1 += 1
            cost[:] = np.inf
            cost[0] = 0
            for r in range(r0, r1):
                msum[0] = 0
                blank = True
                for c in range(8):
                    v = value[r, c]
                    blank &= v == 0
                    l = np.float64(lit_len[table[ctx[r, c]], v])
                    if repeat and v == ctx[r, c] & 255:
                        l = min(l, repeat)
                    b = 0x80 >> c
                    # masks whose lowest set bit is b
                    for m in range(b, 256, 2 * b):
                        msum[m] = msum[m - b] + l + weight[i] if m > b else l + weight[i]
                nxt[:] = np.inf
                low = changed[r]
                free = 255 & ~low
                for k in range(ns):
                    if cost[k] == np.inf:
                        continue
                    if blank:
                        x = cost[k] + op_len[k, 256]
                        q = op_next[k, 256]
                        if x < nxt[q]:
                            nxt[q] = x
                            back_op[r - r0, q] = 256
                            back_st[r - r0, q] = k
                    extra = 0
                    while True:
                        m = low | extra
                        x = cost[k] + op_len[k, m] + msum[m]
                        q = op_next[k, m]
                        if x < nxt[q]:
                            nxt[q] = x
                            back_op[r - r0, q] = m
                            back_st[r - r0, q] = k
                        if extra == free:
                            break
                        extra = (extra - free) & free
                cost[:] = nxt
            k = 0
            for q in range(ns):
                if cost[q] < cost[k]:
                    k = q
            for r in range(r1 - 1, r0 - 1, -1):
                ops[r] = back_op[r - r0, k]
                k = back_st[r - r0, k]
            # the real size
            k = 0
            for r in range(r0, r1):
                op = ops[r]
                size[i] += op_len[k, op]
                k = op_next[k, op]
                if op < 256:
                    for c in range(8):
                        if op & 0x80 >> c:
                            size[i] += lit_len[table[ctx[r, c]], value[r, c]]
            r0 = r1


def _literal_count(ops, at):
    """Literals of each tile."""
    masks = np.where(ops < 256, ops, 0).astype(np.uint8)
    return np.add.reduceat(np.unpackbits(masks[:, None], axis=1).sum(1, dtype=np.int64), at[:-1])


def _choose(rows, codes, repeat, weight):
    """-> ops, bits per tile"""
    ops = np.empty(len(rows.changed), np.int64)
    size = np.empty(len(rows.at) - 1, np.int64)
    _parse(rows.value, rows.ctx, rows.changed, rows.first, rows.at, codes.op_len, codes.op_next, codes.table,
           codes.lit_len, float(repeat), weight, ops, size)
    return ops, size


@nb.njit(cache=True)
def _write(value, ctx, first, ops, op_len, op_code, op_next, table, lit_len, lit_code, out):
    acc = 0
    n = 0
    p = 0
    k = 0
    for r in range(len(ops)):
        op = ops[r]
        if first[r]:
            k = 0
        for c in range(-1, 8):
            if c < 0:
                acc |= op_code[k, op] << n
                n += op_len[k, op]
                k = op_next[k, op]
            elif op < 256 and op & 0x80 >> c:
                t = table[ctx[r, c]]
                acc |= lit_code[t, value[r, c]] << n
                n += lit_len[t, value[r, c]]
            while n >= 8:
                out[p] = acc & 255
                p += 1
                acc >>= 8
                n -= 8
    if n:
        out[p] = acc & 255


def encode(tiles, Ks=None, pens=None, *, Km=8, weight=1.0):
    """Encode tiles with one model -> Encoded. Tries each count of literal tables in Ks and
    keeps the smallest section, weights included. weight: bits a literal must save beyond its code before the
    encoder repeats an unchanged byte (0: smallest stream; more: fewer literals to decode).
    One number, or one per tile: give the tiles a game draws often a higher weight.
    pens is accepted for callers of the other DSM formats and unused."""
    tiles = tuple(tiles)
    if not tiles:
        raise ValueError("expected at least one tile")
    if any(t.width_bytes % 2 for t in tiles):
        raise ValueError("DSM5 rows are a whole number of halfwords")
    Ks = tuple(Ks or (48, 32, 64))
    if any(not 1 <= K <= 256 for K in Ks) or not 1 <= Km <= MAXKM:
        raise ValueError(f"expected 1 to 256 literal tables and 1 to {MAXKM} op states")
    weights = np.broadcast_to(np.asarray(weight, np.float64), len(tiles))
    if not (np.isfinite(weights) & (weights >= 0)).all():
        raise ValueError("weights are finite numbers, 0 or more")
    # A weight past every saving changes nothing more. The limit keeps the weights of a strip below NONE,
    # so the parse never takes a symbol without a code to save literals.
    weights = np.minimum(weights, NONE / 16 / max(len(t.data) // t.width_bytes for t in tiles))
    heaviest = {}
    for t, w in zip(tiles, weights):
        heaviest[t] = max(heaviest.get(t, 0.0), w)
    unique, weight = list(heaviest), np.array(list(heaviest.values()))
    down, up = _rows(unique), _rows(unique, reverse=True)
    reverse = np.zeros(len(unique), bool)
    ops = _exact(down)
    best = None
    for n, K in enumerate(Ks):
        rounds = 7 if n == 0 else 4
        for it in range(rounds):
            rows = down.take(up, reverse)
            codes = _Codes(_fit(rows, ops, K, Km, codes.table.astype(np.int32) if it not in (0, 2) or n and it else None))
            # the first rounds price a repeated byte as if it had a code, so it can earn one
            for repeat in (0, 4) if n == 0 and it < 2 else (0,):
                (a_ops, a), (b_ops, b) = (_choose(x, codes, repeat, weight) for x in (down, up))
                flip, size = b < a, np.minimum(a, b)
                new = np.where(np.repeat(flip, np.diff(down.at)), b_ops, a_ops)
                total = len(codes.model.data) + int(((size + 7) // 8).sum())
                total += float(_literal_count(new, down.at) @ weight) / 8     # what the parse minimizes
                if size.max() < NONE and (best is None or total < best[0]):
                    best = total, K, codes, flip, size, new
            reverse, ops = flip, new
    if best is None:
        raise ValueError("no model codes every tile")
    _, K, codes, reverse, size, ops = best
    rows = down.take(up, reverse)
    section = bytearray(codes.model.data)
    offsets = {}
    for i, t in enumerate(unique):
        offsets[t] = len(section)
        r = slice(rows.at[i], rows.at[i + 1])
        out = np.zeros(int(size[i] + 7) // 8, np.uint8)
        _write(rows.value[r], rows.ctx[r], rows.first[r], ops[r], *codes.arrays(), out)
        section.append(t.width_bytes >> 1 | (0x80 if reverse[i] else 0))
        section += out.tobytes()
    section += bytes(READ_AHEAD + -len(section) % 4)
    struct.pack_into("<I", section, 4, len(section))
    return Encoded(bytes(section), tuple(offsets[t] for t in tiles),
                   tuple((t.width_bytes, len(t.data)) for t in tiles),
                   dict(K=K, model=len(codes.model.data), reversed=int(reverse.sum()),
                        literals=int(sum(bin(o).count("1") for o in ops if o < 256))))


# ----------------------------------------------------------------------------- reference decoder
@nb.njit(cache=True, boundscheck=True)
def _decode(mem, src, size, out):
    """Bit-exact model of the PS1 routine. -> bytes read, without the read-ahead"""
    word = lambda o: np.int64(mem[o]) | np.int64(mem[o + 1]) << 8 | np.int64(mem[o + 2]) << 16 | np.int64(mem[o + 3]) << 24
    half = lambda o: np.int64(mem[o]) | np.int64(mem[o + 1]) << 8
    ctx_map, lits, op_base = word(8), word(12), word(16)
    head = np.int64(mem[src])
    width = (head & 127) * 2
    height = size // width
    at = (src + 1) * 8

    def peek(at, n):
        o = at >> 3
        v = half(o) | half(o + 2) << 16
        return v >> (at & 7) & ((1 << n) - 1)

    row = np.empty(ROW, np.int64)
    for x in range(0, width, ROW):
        row[:] = 255
        table = op_base
        for r in range(height):
            y = (height - 1 - r if head & 128 else r) * width
            e = half(table + 2 * peek(at, P))
            if e & 0x8000 and e & 7:
                e = half(op_base + (e & 0x7FF8) + 2 * peek(at + P, e & 7))
            if e & 0x8000:
                at += e >> 4 & 15
                table = op_base + 128 * (e >> 8 & 7)
                if e & 8:
                    row[:] = 255
                    mask = 0
                else:
                    mask = peek(at, 8)
                    at += 8
            else:
                at += e & 15
                table = op_base + 128 * (e >> 4 & 7)
                mask = e >> 7
            for c in range(ROW):
                if mask & 0x80 >> c:
                    if c:
                        left = row[c - 1]
                    else:
                        left = np.int64(out[y + x - 1]) if x else 255
                    t = np.int64(mem[ctx_map + (left >> 4 << 8 | row[c])])
                    e = half(lits + 128 * t + 2 * peek(at, P))
                    if e & 0x8000 and e & 7:
                        e = half(lits + (e & 0x7FF8) + 2 * peek(at + P, e & 7))
                    if e & 0x8000:
                        at += e >> 4 & 15
                        row[c] = peek(at, 8)
                        at += 8
                    else:
                        at += e & 15
                        row[c] = e >> 4 & 255
            for c in range(min(ROW, width - x)):
                out[y + x + c] = row[c]
    return (at + 7 >> 3) - src


def _model_end(data):
    """Offset of the first tile stream: the end of the literal tables and their subtables."""
    ctx_map, lits = struct.unpack_from("<2i", data, 8)
    if dsm4.HDR <= ctx_map and ctx_map + NCTX <= lits < len(data):
        end = lits + 128 * (max(data[ctx_map:ctx_map + NCTX]) + 1)
        if end <= len(data):
            for (e,) in struct.iter_unpack("<H", data[lits:end]):
                if e & 0x8000 and e & 7:
                    end = max(end, lits + (e & 0x7FF8) + (2 << (e & 7)))
            return end + 3 & ~3
    raise ValueError("invalid table offsets")


def decode_section(data, offsets, shapes):
    """Decode trusted encoder output. shapes: (row bytes, decoded byte count) per tile."""
    if data[:4] != MAGIC or struct.unpack_from("<I", data, 4)[0] != len(data):
        raise ValueError("wrong pixel format or section size")
    streams = _model_end(data)
    mem = np.frombuffer(data + bytes(16), np.uint8)
    tiles = []
    for offset, (width, size) in zip(offsets, shapes, strict=True):
        if not streams <= offset < len(data) or (data[offset] & 127) * 2 != width or size <= 0 or size % width:
            raise ValueError("invalid tile offset or dimensions")
        out = np.empty(size, np.uint8)
        if offset + _decode(mem, offset, size, out) > len(data) - READ_AHEAD:
            raise ValueError("tile stream extends beyond section")
        tiles.append(Tile(out.tobytes(), width))
    return tiles


class Format:
    """The interface of dsm.v2 and dsm.v3."""
    magic = MAGIC
    name = "dsm5"
    encode = staticmethod(encode)
    decode_section = staticmethod(decode_section)

    @staticmethod
    def decode(encoded):
        return decode_section(encoded.data, encoded.offsets, encoded.shapes)


v5 = Format()
