"""Hot loops of the MSHvSF sprite encoders (DSM1, DSH1) that builder/xvb/kernels.py does not already have.

Same rules as xvb/kernels.py: restricted Python that numba compiles when it is installed, that runs as it is
without numba (slow but correct), and that is mirrored line by line in patcher/src/kernels_msh.js for the browser
(Pyodide has no numba).  Flat arrays, one call per file, integer arithmetic only (everything fits 32 bits).

The shared pieces (optimal parses xvh_parse_acc / xvm_parse_acc, hufflens_many, argsort_np, cost_argmin) stay in
xvb.kernels; set_backend() here switches both modules.

Algorithms: common/dsp/dsp.py (stock RLE), common/dsp/dsm.py (DSM1 emit / ref_decode), common/dsp/dsh.py (DSH1
enc_tile / ref_decode / written).
"""
import math
import numpy as np
from xvb import kernels as xk


# ---------------------------------------------------------------- stock RLE (game decoder 0x8001bd68)
def dsp_rle_all(mem, base, toff, tn, out, ooff, clen, wlen):
    """Every tile of a stock .DSP: the bytes the game's RLE decoder WRITES for tile i (tn[i] bytes plus its overrun:
    the rest of the last run or literal, and the extra byte an odd literal stores) -> out[ooff[i]:ooff[i] + wlen[i]];
    clen[i] = stream bytes used (without the extra byte).  out[ooff[i]:+tn[i]] = the tile's pixels.
    mem[base + toff[i]:] = the stream (mem extends past the pixel section)."""
    for i in range(len(toff)):
        p = base + toff[i]; n = tn[i]; o = ooff[i]; k = 0; extra = 0
        while k < n:
            b = np.int64(mem[p]); p += 1
            if b & 0xF0:
                v = (b & 15) * 0x11
                for j in range((b >> 4) + 1):
                    out[o + k] = v; k += 1
                extra = 0
            else:
                c = (b & 15) + 1
                for j in range(c):
                    out[o + k] = mem[p + j]; k += 1
                p += c; extra = c & 1
        clen[i] = p - base - toff[i]
        if extra:
            out[o + k] = mem[p]; k += 1
        wlen[i] = k
    return 0


def rle_n(mem, pos, n, out):
    """game RLE decode of n bytes to out[0:n] (overrun dropped) -> source bytes used"""
    p = pos; k = 0
    while k < n:
        b = np.int64(mem[p]); p += 1
        if b & 0xF0:
            v = (b & 15) * 0x11; c = (b >> 4) + 1
            for j in range(c):
                if k < n: out[k] = v
                k += 1
        else:
            c = (b & 15) + 1
            for j in range(c):
                if k < n: out[k] = mem[p + j]
                k += 1
            p += c
    return p - pos


def rle_written(mem, pos, n, out):
    """game RLE decode with everything it writes (overrun, odd-literal extra byte) to out[0:] -> bytes written"""
    p = pos; k = 0; extra = 0
    while k < n:
        b = np.int64(mem[p]); p += 1
        if b & 0xF0:
            v = (b & 15) * 0x11
            for j in range((b >> 4) + 1):
                out[k] = v; k += 1
            extra = 0
        else:
            c = (b & 15) + 1
            for j in range(c):
                out[k] = mem[p + j]; k += 1
            p += c; extra = c & 1
    if extra:
        out[k] = mem[p]; k += 1
    return k


# ---------------------------------------------------------------- DSM1 (byte symbols)
def dsm_emit(S, offs, Ws, tab, choice, RUNS, lens, NS, codes, out, ooffs):
    """Tile streams one after the other in out[]; ooffs[i] = start of tile i.  Per tile: one byte = row width in
    bytes, then the codes MSB first (an escape is followed by 8 raw bits).  -> bytes written"""
    NRr = len(RUNS); ESC = 256 + 2 * NRr; p = 0
    for ti in range(len(Ws)):
        b = offs[ti]; n = offs[ti + 1] - b; W = Ws[ti]
        ooffs[ti] = p
        out[p] = W; p += 1
        acc = 0; nb = 0; i = 0
        while i < n:
            t = tab[b + i] * NS; c = choice[b + i]; raw = -1
            if c == 0:
                sym = S[b + i]; i += 1
                if lens[t + sym] == 0: raw = sym; sym = ESC
            else:
                sym = 255 + c; i += RUNS[(c - 1) % NRr]
            l = lens[t + sym]
            acc = (acc << l) | codes[t + sym]; nb += l
            if raw >= 0:
                acc = (acc << 8) | raw; nb += 8
            while nb >= 8:
                out[p] = (acc >> (nb - 8)) & 255; p += 1; nb -= 8
            acc &= (1 << nb) - 1
        if nb:
            out[p] = (acc << (8 - nb)) & 255; p += 1
    return p


def dsm_ref_decode(mem, src, n, model, out):
    """Model of the MIPS decoder dsm_dec (common/dsp/dsmdec.S): width byte, then a 32-bit MSB-first bit buffer,
    c = bits available - 16, 16-bit refills.  -> source bytes consumed (incl. the width byte)"""
    fbo = model + (np.int64(mem[model + 8]) | (np.int64(mem[model + 9]) << 8))
    W = np.int64(mem[src])
    buf = (np.int64(mem[src + 1]) * 16777216) + ((np.int64(mem[src + 2]) << 16) | (np.int64(mem[src + 3]) << 8) | np.int64(mem[src + 4]))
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
        buf = (buf << l) & 0xFFFFFFFF; c -= l
        if e & 0x8000:
            if e & 0x1000:
                P = buf >> 24
                buf = (buf << 8) & 0xFFFFFFFF; c -= 8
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
            buf = (buf | (v << (-c))) & 0xFFFFFFFF
            src += 2; c += 16
    return src - src0


def dsm_verify(mem, end, woff, tn, raw, roff, scratch):
    """Decode every tile of a finished DSM1 pixel section mem (sec0 + padding) and compare with the stock pixels
    raw[roff[i]:+tn[i]].  woff[i] = the tile's offset in sec0; offsets >= end (= end of the DSM1 part) are stock RLE
    streams.  -> number of bad tiles, or -1 - i when tile i reads past the DSM1 part"""
    bad = 0
    for i in range(len(woff)):
        n = tn[i]
        if woff[i] >= end:
            rle_n(mem, woff[i], n, scratch)
        else:
            used = dsm_ref_decode(mem, woff[i], n, 0, scratch)
            if woff[i] + used > end: return -1 - i
        r = roff[i]
        for k in range(n):
            if scratch[k] != raw[r + k]:
                bad += 1; break
    return bad


# ---------------------------------------------------------------- DSH1 (pixel symbols)
def dsh_emit(S, offs, Ws, tab, choice, RUNS, lens, NS, codes, hv, hl, tail, toff, out, ooffs):
    """Tile streams one after the other in out[]; ooffs[i] = start of tile i.  Per tile: the header bits
    (hv[i], hl[i] bits), the codes MSB first, then the tail bytes tail[toff[i]:toff[i+1]] (8 bits each: the raw
    overrun bytes), padded to a byte.  -> bytes written"""
    p = 0
    for ti in range(len(Ws)):
        b = offs[ti]; n = offs[ti + 1] - b
        ooffs[ti] = p
        acc = hv[ti]; nb = hl[ti]; i = 0
        while i < n:
            t = tab[b + i] * NS; c = choice[b + i]
            if c == 0:
                sym = S[b + i]; i += 1
            else:
                sym = 15 + c; i += RUNS[c - 1]
            l = lens[t + sym]
            acc = (acc << l) | codes[t + sym]; nb += l
            while nb >= 8:
                out[p] = (acc >> (nb - 8)) & 255; p += 1; nb -= 8
            acc &= (1 << nb) - 1
        for k in range(toff[ti], toff[ti + 1]):
            acc = (acc << 8) | tail[k]
            out[p] = (acc >> nb) & 255; p += 1
            acc &= (1 << nb) - 1
        if nb:
            out[p] = (acc << (8 - nb)) & 255; p += 1
    return p


def dsh_ref_decode(mem, src, n, model, RUNS, out, rb):
    """Model of the MIPS decoder (common/dsp/dshdec.S, MSHvSF width code, raw overrun bytes): decodes n + e bytes
    (e from the tile header).  rb = scratch of 260 ints (the row above).  -> (bytes written, source bytes consumed)"""
    for i in range(260): rb[i] = 15
    src0 = src
    m1 = model + 12 + 2 * (np.int64(mem[model + 10]) | (np.int64(mem[model + 11]) << 8))
    buf = 0; nbits = 0
    v = 0; k = 0; wc = 0
    while True:                                        # width code: '0' 0, '10' 1, '11' + 4 bits
        if nbits == 0:
            buf = np.int64(mem[src]); src += 1; nbits = 8
        nbits -= 1; v = v * 2 + ((buf >> nbits) & 1); k += 1
        if (k == 1 and v == 0) or (k == 2 and v == 2):
            wc = v >> 1; break
        if k == 6:
            wc = v & 15; break
    W = (wc + 1) * 16
    v = 0; k = 0; rep = 0; e = 0
    while True:                                        # overrun: '10' none, '0' + 4 bits repeat, '11' + 4 bits raw
        if nbits == 0:
            buf = np.int64(mem[src]); src += 1; nbits = 8
        nbits -= 1; v = v * 2 + ((buf >> nbits) & 1); k += 1
        if k == 2 and v == 2:
            e = 0; break
        if k == 5 and (v >> 4) == 0:
            e = v & 15; rep = 1; break
        if k == 6:
            e = v & 15; break
    x = 0; L = 15; UL = 15; lo = 0; o = 0; run = 0
    while o < n:
        U = rb[x]
        if run == 0:
            c1 = np.int64(mem[m1 + ((L << 8) | (U << 4) | UL)])
            t = np.int64(mem[m1 + 4096 + ((c1 << 4) | rb[x + 1])])
            sp = model + (np.int64(mem[model + 12 + 2 * t]) | (np.int64(mem[model + 13 + 2 * t]) << 8))
            rec = sp - 1
            d = 0
            while True:
                if nbits == 0:
                    buf = np.int64(mem[src]); src += 1; nbits = 8
                nbits -= 1
                d = d * 2 + ((buf >> nbits) & 1)
                c = np.int64(mem[rec]); rec -= 1
                if d < c: break
                d -= c; sp += c
            sym = np.int64(mem[sp + d])
            if sym < 16:
                p = sym
            else:
                run = RUNS[sym - 16] - 1
                p = U
        else:
            run -= 1
            p = U
        rb[x] = p
        if x & 1:
            out[o] = lo | (p << 4); o += 1
        else:
            lo = p
        x += 1
        if x == W:
            x = 0; L = 15; UL = 15
        else:
            L = p; UL = U
    if rep:
        for k in range(e):
            out[n + k] = out[n - 1]
    else:
        for k in range(e):
            v = 0
            for j in range(8):
                if nbits == 0:
                    buf = np.int64(mem[src]); src += 1; nbits = 8
                nbits -= 1; v = v * 2 + ((buf >> nbits) & 1)
            out[n + k] = v
    return n + e, src - src0


def dsh_verify(mem, end, woff, tn, want, wofs, RUNS, scratch, rb):
    """Decode every tile of a finished DSH1 file (mem = the file from its pixel section on, padded) and compare
    with what the stock decoder writes, want[wofs[i]:wofs[i+1]] (pixels + overrun).  woff[i] = the tile's offset;
    offsets >= end (= end of the DSH1 part) are stock RLE streams.  -> number of bad tiles, or -1 - i when tile i
    reads past the DSH1 part"""
    bad = 0
    for i in range(len(woff)):
        n = tn[i]
        if woff[i] >= end:
            m = rle_written(mem, woff[i], n, scratch)
        else:
            r = dsh_ref_decode(mem, woff[i], n, 0, RUNS, scratch, rb)
            m = r[0]
            if woff[i] + r[1] > end: return -1 - i
        w0 = wofs[i]
        if m != wofs[i + 1] - w0:
            bad += 1; continue
        for k in range(m):
            if scratch[k] != want[w0 + k]:
                bad += 1; break
    return bad


# ---------------------------------------------------------------- clustering: cheapest table per context
def cost_argmin_bb(indptr, cols, vals, LT, K, hint, new, cur, bj, acc):
    """For every row r of a sparse integer matrix (columns cols[indptr[r]:indptr[r+1]], counts vals[...] > 0):
    cost(t) = sum(count * LT[column * K + t]) for the K tables t (all LT > 0); new[r] = the FIRST cheapest table,
    cur[r] = its cost: exactly (m @ L.T).argmin(1) and the minimum (xvb.kernels.cost_argmin), without computing
    every cost in full.  The first two entries of the row are summed for every table (acc[K], a streaming loop);
    then branch and bound: table hint[r] (a guess, e.g. the current assignment) is costed in full first, and every
    other table is abandoned as soon as its partial sum can no longer win (the terms are positive, so partial sums
    only grow; on equal cost the lower table wins).  Integer sums: exact in any order (the caller checks they stay
    below 2**31); entries sorted by decreasing count make the bound bite early.  bj = int32 scratch (longest row)."""
    for r in range(len(indptr) - 1):
        j0 = indptr[r]; m = indptr[r + 1] - j0
        for j in range(m): bj[j] = cols[j0 + j] * K
        p = m if m < 2 else 2
        for t in range(K): acc[t] = 0
        for j in range(p):
            b = bj[j]; v = vals[j0 + j]
            for t in range(K): acc[t] += v * LT[b + t]
        bt = hint[r]; bc = acc[bt]
        for j in range(p, m): bc += vals[j0 + j] * LT[bj[j] + bt]
        for t in range(K):
            if t == bt: continue
            s = acc[t]; j = p
            if t < bt:
                if s > bc: continue
                while j < m:
                    s += vals[j0 + j] * LT[bj[j] + t]
                    if s > bc: break
                    j += 1
                if s <= bc:
                    bt = t; bc = s
            else:
                if s >= bc: continue
                while j < m:
                    s += vals[j0 + j] * LT[bj[j] + t]
                    if s >= bc: break
                    j += 1
                if s < bc:
                    bt = t; bc = s
        new[r] = bt; cur[r] = bc
    return 0


# ---------------------------------------------------------------- DSM2 (mshb/dsm2.py; tools/codec13/k97_dsm.py)
def d2_hufflens(counts, NS, K, limit, lens, work):
    """k97_dsm.hufflens of K count rows (counts[k*NS + s] -> lens[k*NS + s]): a Huffman tree built by popping the
    smallest (count, depth, node id) first (leaf id = symbol, depth 0; internal ids count up from NS, depth = deeper
    child + 1), then clamp to `limit` and the Kraft rebalance (lengthen in (count, symbol) order, shorten in the
    reverse order).  work = int64 scratch of 12 * NS entries"""
    WT = 0; DP = 2 * NS; PAR = 4 * NS; HP = 6 * NS; NZ = 8 * NS; DE = 9 * NS; BW = 10 * NS
    for k in range(K):
        base = k * NS
        m = 0
        for s in range(NS):
            lens[base + s] = 0
            if counts[base + s] > 0:
                work[NZ + m] = s; m += 1
        if m == 0: continue
        if m == 1:
            lens[base + work[NZ]] = 1; continue
        for j in range(m):
            s = work[NZ + j]
            work[WT + s] = counts[base + s]; work[DP + s] = 0; work[PAR + s] = -1
            work[HP + j] = s
        hn = m
        for j in range(hn // 2 - 1, -1, -1):                  # heapify (keys are unique: any heap pops the same order)
            q = j
            while True:
                c1 = 2 * q + 1
                if c1 >= hn: break
                x = work[HP + c1]
                if c1 + 1 < hn:
                    y = work[HP + c1 + 1]
                    if work[WT + y] < work[WT + x] or (work[WT + y] == work[WT + x] and (work[DP + y] < work[DP + x] or (work[DP + y] == work[DP + x] and y < x))):
                        c1 = c1 + 1; x = y
                y = work[HP + q]
                if work[WT + x] < work[WT + y] or (work[WT + x] == work[WT + y] and (work[DP + x] < work[DP + y] or (work[DP + x] == work[DP + y] and x < y))):
                    work[HP + q] = x; work[HP + c1] = y; q = c1
                else: break
        nxt = NS
        while hn > 1:
            a = 0; b = 0
            for rep in range(2):
                top = work[HP]
                hn -= 1
                last = work[HP + hn]
                q = 0
                while True:
                    c1 = 2 * q + 1
                    if c1 >= hn: break
                    x = work[HP + c1]
                    if c1 + 1 < hn:
                        y = work[HP + c1 + 1]
                        if work[WT + y] < work[WT + x] or (work[WT + y] == work[WT + x] and (work[DP + y] < work[DP + x] or (work[DP + y] == work[DP + x] and y < x))):
                            c1 = c1 + 1; x = y
                    if work[WT + x] < work[WT + last] or (work[WT + x] == work[WT + last] and (work[DP + x] < work[DP + last] or (work[DP + x] == work[DP + last] and x < last))):
                        work[HP + q] = x; q = c1
                    else: break
                if hn > 0: work[HP + q] = last
                if rep == 0: a = top
                else: b = top
            work[WT + nxt] = work[WT + a] + work[WT + b]
            work[DP + nxt] = (work[DP + a] if work[DP + a] > work[DP + b] else work[DP + b]) + 1
            work[PAR + nxt] = -1
            work[PAR + a] = nxt; work[PAR + b] = nxt
            q = hn; hn += 1
            while q > 0:
                pq = (q - 1) // 2
                y = work[HP + pq]
                if work[WT + nxt] < work[WT + y] or (work[WT + nxt] == work[WT + y] and (work[DP + nxt] < work[DP + y] or (work[DP + nxt] == work[DP + y] and nxt < y))):
                    work[HP + q] = y; q = pq
                else: break
            work[HP + q] = nxt
            nxt += 1
        mx = 0
        for j in range(m):
            s = work[NZ + j]; d = 0; u = s
            while work[PAR + u] >= 0:
                u = work[PAR + u]; d += 1
            work[DE + s] = d
            if d > mx: mx = d
        if mx > limit:
            cap = 1 << limit
            kraft = 0
            for j in range(m):
                s = work[NZ + j]
                if work[DE + s] > limit: work[DE + s] = limit
                kraft += 1 << (limit - work[DE + s])
            for j in range(m): work[BW + j] = work[NZ + j]
            for j in range(1, m):                                  # by (count, symbol)
                x = work[BW + j]; q = j - 1
                while q >= 0:
                    y = work[BW + q]
                    if counts[base + y] > counts[base + x] or (counts[base + y] == counts[base + x] and y > x):
                        work[BW + q + 1] = y; q -= 1
                    else: break
                work[BW + q + 1] = x
            while kraft > cap:
                for j in range(m):
                    s = work[BW + j]
                    if work[DE + s] < limit:
                        kraft -= 1 << (limit - work[DE + s] - 1); work[DE + s] += 1
                        if kraft <= cap: break
            while kraft < cap:
                changed = False
                for j in range(m - 1, -1, -1):
                    s = work[BW + j]
                    if work[DE + s] > 1:
                        add = 1 << (limit - work[DE + s])
                        if kraft + add <= cap:
                            work[DE + s] -= 1; kraft += add; changed = True
                            if kraft == cap: break
                if not changed: break
        for j in range(m):
            s = work[NZ + j]; lens[base + s] = work[DE + s]
    return 0


def d2_log2(x):
    """log2 of a positive finite double in plain double arithmetic (no libm: the same bits from numba, Python, C
    and WebAssembly): x = m 2^e, m in [sqrt(1/2), sqrt(2)), ln m = 2 atanh((m - 1) / (m + 1)) (series to s^23).
    About 1 ulp: the table fitting only compares sums of these (its choices do not move with ulp noise, checked on
    every MSHvSF file against numpy's log2)"""
    m, e = math.frexp(x)                            # x = m 2^e, m in [0.5, 1)
    x = m
    if x < 0.7071067811865476:
        x = x * 2.0; e -= 1
    s = (x - 1.0) / (x + 1.0)
    z = s * s
    p = 1.0 / 23.0
    p = p * z + 1.0 / 21.0
    p = p * z + 1.0 / 19.0
    p = p * z + 1.0 / 17.0
    p = p * z + 1.0 / 15.0
    p = p * z + 1.0 / 13.0
    p = p * z + 1.0 / 11.0
    p = p * z + 1.0 / 9.0
    p = p * z + 1.0 / 7.0
    p = p * z + 1.0 / 5.0
    p = p * z + 1.0 / 3.0
    p = p * z + 1.0
    return e + (2.0 * s * p) * 1.4426950408889634


def d2_blk(t, o, n):
    """numpy's pairwise_sum leaf (n <= 128): 8 accumulators, then the rest in order"""
    if n < 8:
        r = 0.0
        for i in range(n): r += t[o + i]
        return r
    r0 = t[o]; r1 = t[o + 1]; r2 = t[o + 2]; r3 = t[o + 3]; r4 = t[o + 4]; r5 = t[o + 5]; r6 = t[o + 6]; r7 = t[o + 7]
    i = 8
    while i < n - (n % 8):
        r0 += t[o + i]; r1 += t[o + i + 1]; r2 += t[o + i + 2]; r3 += t[o + i + 3]
        r4 += t[o + i + 4]; r5 += t[o + i + 5]; r6 += t[o + i + 6]; r7 += t[o + i + 7]
        i += 8
    r = ((r0 + r1) + (r2 + r3)) + ((r4 + r5) + (r6 + r7))
    while i < n:
        r += t[o + i]; i += 1
    return r


def d2_pw1(t, o, n):
    if n <= 128: return d2_blk(t, o, n)
    n2 = n // 2; n2 -= n2 % 8
    return d2_blk(t, o, n2) + d2_blk(t, o + n2, n - n2)


def d2_pw2(t, o, n):
    if n <= 128: return d2_blk(t, o, n)
    n2 = n // 2; n2 -= n2 % 8
    return d2_pw1(t, o, n2) + d2_pw1(t, o + n2, n - n2)


def d2_pwsum(t, o, n):
    """numpy's float64 add.reduce of t[o:o + n] (pairwise, n <= 512)"""
    if n <= 128: return d2_blk(t, o, n)
    n2 = n // 2; n2 -= n2 % 8
    return d2_pw2(t, o, n2) + d2_pw2(t, o + n2, n - n2)


def d2_ent(a, ao, b, bo, NS, tmp):
    """k97_dsm._ent of the counts a[ao:ao + NS] (+ b[bo:bo + NS] when bo >= 0): sum c log2(n / c) over c > 0"""
    n = 0.0
    for s in range(NS):
        c = a[ao + s]
        if bo >= 0: c += b[bo + s]
        tmp[s] = c; n += c
    if n < 1.0: n = 1.0
    for s in range(NS):
        c = tmp[s]
        tmp[s] = c * d2_log2(n / c) if c > 0.0 else 0.0
    return d2_pwsum(tmp, 0, NS)


def d2_assign(C, K0, NS, H, nr, lab, Lw, tmp):
    """k97_dsm._merge_init seeding: lab[r] = argmin_t sum_s H[r, s] (-log2 P_t(s)), P_t = (C[t] + 0.5) / sum(C[t] + 0.5)"""
    for t in range(K0):
        for s in range(NS): tmp[s] = C[t * NS + s] + 0.5
        S = d2_pwsum(tmp, 0, NS)
        for s in range(NS): Lw[t * NS + s] = -d2_log2(tmp[s] / S)
    for r in range(nr):
        best = 0; bv = 0.0
        for t in range(K0):
            v = 0.0
            for s in range(NS):
                h = H[r * NS + s]
                if h != 0.0: v += h * Lw[t * NS + s]
            if t == 0 or v < bv:
                bv = v; best = t
        lab[r] = best
    return 0


def d2_rowmin(Mx, K0, r, rmin, rarg):
    b = Mx[r * K0]; a = 0
    for c in range(1, K0):
        if Mx[r * K0 + c] < b:
            b = Mx[r * K0 + c]; a = c
    rmin[r] = b; rarg[r] = a


def d2_merge(C, K0, NS, K, alive, lab, nlab, Mx, E, rmin, rarg, tmp):
    """k97_dsm._merge_init's merging: C[K0, NS] the seed counts (float64, merged in place), alive[K0] (1), lab[nlab]
    the seed of every used context (rewritten as seeds merge).  Merge the pair with the smallest increase in ideal
    code length (the first in row-major order on ties, as np.argmin) until K seeds are left"""
    INF = np.inf
    for i in range(K0): E[i] = d2_ent(C, i * NS, C, -1, NS, tmp)
    for i in range(K0 * K0): Mx[i] = INF
    for i in range(K0 - 1):
        for j in range(i + 1, K0):
            Mx[i * K0 + j] = d2_ent(C, i * NS, C, j * NS, NS, tmp) - E[i] - E[j]
    for r in range(K0): d2_rowmin(Mx, K0, r, rmin, rarg)
    ncl = K0
    while ncl > K:
        i = 0; bv = rmin[0]
        for r in range(1, K0):
            if rmin[r] < bv:
                bv = rmin[r]; i = r
        j = rarg[i]
        for s in range(NS): C[i * NS + s] += C[j * NS + s]
        E[i] = d2_ent(C, i * NS, C, -1, NS, tmp)
        alive[j] = 0
        for q in range(nlab):
            if lab[q] == j: lab[q] = i
        for c in range(K0): Mx[j * K0 + c] = INF
        rmin[j] = INF; rarg[j] = 0
        for r in range(K0): Mx[r * K0 + j] = INF
        for r in range(K0):
            if r == i or alive[r] == 0: continue
            v = d2_ent(C, i * NS, C, r * NS, NS, tmp) - E[i] - E[r]
            if r < i: Mx[r * K0 + i] = v
            else: Mx[i * K0 + r] = v
        for r in range(K0):
            if alive[r] == 0: continue
            if r == i or rarg[r] == j or rarg[r] == i:
                d2_rowmin(Mx, K0, r, rmin, rarg)
            elif r < i:
                v = Mx[r * K0 + i]
                if v < rmin[r] or (v == rmin[r] and i < rarg[r]):
                    rmin[r] = v; rarg[r] = i
        ncl -= 1
    return 0


def d2_ref_decode(mem, src_off, W, n, out):
    """bit-exact model of the DSM2 decoder (k97_dsm.ref_decode_dsm with model and source in mem, model at 0):
    src_off = the first code byte (after the width byte) -> source bytes read"""
    M = np.int64(0xFFFFFFFF)
    o_lut = 76 + 4352
    sub_off = np.int64(mem[8]) | (np.int64(mem[9]) << 8)
    buf = (np.int64(mem[src_off]) << 24) | (np.int64(mem[src_off + 1]) << 16) | (np.int64(mem[src_off + 2]) << 8) | np.int64(mem[src_off + 3])
    src = src_off + 4
    c = 16
    P = np.int64(255)
    ph = np.int64(16 << 8)
    o = 0
    while o < n:
        if o % W == 0: ph = 16 << 8
        U = np.int64(out[o - W]) if o >= W else np.int64(255)
        t = np.int64(mem[76 + (ph | U)])
        a = o_lut + (t << 7) + ((buf >> 25) & 0x7E)
        e = np.int64(mem[a]) | (np.int64(mem[a + 1]) << 8)
        if (e & 0xC000) == 0xC000:
            s = ((e >> 11) & 7) + 24
            idx = ((buf << 6) & M) >> s
            j = (e & 0x7FF) << 2
            a = sub_off + ((j + idx) << 1)
            e = np.int64(mem[a]) | (np.int64(mem[a + 1]) << 8)
        l = e & 15
        buf = (buf << l) & M
        c -= l
        if e & 0x8000:
            if e & 0x1000:
                P = buf >> 24
                buf = (buf << 8) & M
                c -= 8
                out[o] = P; o += 1
            else:
                a = 12 + ((e >> 3) & 0x3E)
                r = np.int64(mem[a]) | (np.int64(mem[a + 1]) << 8)
                if e & 0x2000:
                    for q in range(r):
                        out[o] = P; o += 1
                else:
                    for q in range(r):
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
            src += 2
            c += 16
    return src - src_off


def d2_verify(mem, end, woff, tn, raw, roff, scratch):
    """decode every tile of a finished DSM2 pixel section mem (sec0 + padding), compare with raw[roff[i]:+tn[i]].
    Offsets >= end (= end of the DSM2 part) are stock RLE streams.  -> bad tiles, or -1 - i when tile i reads past
    the DSM2 part"""
    bad = 0
    for i in range(len(woff)):
        n = tn[i]
        if woff[i] >= end:
            rle_n(mem, woff[i], n, scratch)
        else:
            W = np.int64(mem[woff[i]])
            used = d2_ref_decode(mem, woff[i] + 1, W, n, scratch)
            if woff[i] + 1 + used > end: return -1 - i
        r = roff[i]
        for k in range(n):
            if scratch[k] != raw[r + k]:
                bad += 1; break
    return bad


# ---------------------------------------------------------------- backends
NAMES = ["dsp_rle_all", "dsm_emit", "dsm_verify", "dsh_emit", "dsh_verify", "cost_argmin_bb", "d2_hufflens", "d2_verify", "d2_assign", "d2_merge"]
_INNER = ["rle_n", "rle_written", "dsm_ref_decode", "dsh_ref_decode", "d2_ref_decode", "d2_log2", "d2_blk", "d2_pw1", "d2_pw2", "d2_pwsum", "d2_ent", "d2_rowmin"]
_py = {n: globals()[n] for n in NAMES + _INNER}
backend = "python"


def set_backend(b, xv=None):
    """b: "numba", "python", or an object/dict with the kernels of this module (the JavaScript MSK object);
    xv: the same for xvb.kernels (default: b when b is a string; an external b needs xv given)"""
    global backend
    g = globals()
    if b == "c":                                         # the C kernels (builder/xvb/ckernels: msk.c + xvk.c, native DLL);
        from xvb import ckernels as CK                   # a name, so a process pool's workers can install them too
        raw = CK.native_raw()
        assert raw, "the C kernels need gcc (C:/w64devkit)"
        set_backend(CK.msh_kernels(raw), CK.sprite_kernels(raw))
        backend = "c"
        return
    if b == "python":
        for n, f in _py.items(): g[n] = f
    elif b == "numba":
        import numba
        for n in _INNER: g[n] = numba.njit(cache=True)(_py[n])        # callees first: the callers bind them at compile time
        for n in NAMES: g[n] = numba.njit(cache=True)(_py[n])
    else:
        for n in NAMES: g[n] = b[n] if isinstance(b, dict) else getattr(b, n)
    backend = b if isinstance(b, str) else "external"
    if xv is None and isinstance(b, str): xv = b
    if xv is not None: xk.set_backend(xv)


def auto_backend():
    try:
        import numba  # noqa: F401
    except Exception:
        return set_backend("python")
    set_backend("numba")


def use_js(msk, xvk):
    """the browser's kernels: msk = MSK.forPyodide() (patcher/src/kernels_msh.js), xvk = XVK.forPyodide()
    (patcher/src/kernels.js).  numpy integers become plain ints on the way (as xvb.web.use_js_kernels)."""
    def wrap(f):
        def call(*args):
            return f(*[int(a) if isinstance(a, np.integer) else a for a in args])
        return call
    # (the DSM2 kernels d2_* have no JavaScript twin: the page runs them in C (WebAssembly); without it, the Python code)
    set_backend({n: wrap(getattr(msk, n)) if hasattr(msk, n) else _py[n] for n in NAMES}, {n: wrap(getattr(xvk, n)) for n in xk.NAMES})
