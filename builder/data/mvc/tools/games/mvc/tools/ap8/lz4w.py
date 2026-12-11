"""LZ4 block format (no frame, no size header) for the MvC 8 MB deferred partner records (docs/LOADTIME.md 15).

    compress(data) -> bytes      hash-chain match search (lazy, depth 48): about LZ4-HC's ratio, in pure Python
    decompress(z, n) -> bytes    reference decoder (the build checks every stream with it)
    inplace_reserve(z, n) -> R   bytes a buffer needs when z sits at its end and is decoded forward into its start
                                 (the write position never passes the next unread byte)

sel8.c decodes these streams while the sectors arrive (a sequence at a time, under the frame's deadline): LZ4 decodes
several times faster than DEFLATE, which the fight intro's idle CPU needs.  Compression takes a minute per character
set; mkap8.py caches the streams by content (games/mvc/work/ap8fr/lz4/)."""
from array import array

MINMATCH, MFLIMIT, LASTLITERALS, MAXOFF = 4, 12, 5, 65535


def _matchlen(d, a, b, lim):
    """common length of d[a:] and d[b:], at most lim (slice compares: C speed)"""
    if d[a:a + lim] == d[b:b + lim]: return lim
    lo, hi = 0, lim                                    # d[a:a+lo] == d[b:b+lo], d[a:a+hi] != d[b:b+hi]
    while hi - lo > 1:
        m = (lo + hi) // 2
        if d[a + lo:a + m] == d[b + lo:b + m]: lo = m
        else: hi = m
    return lo


def compress(data, depth=48):
    d = bytes(data)
    n = len(d)
    out = bytearray()
    head = {}
    prev = array("i", [-1]) * n
    nxt_ins = 0

    def insert_to(p):                                  # every position < p in the chains
        nonlocal nxt_ins
        while nxt_ins < p:
            k = d[nxt_ins:nxt_ins + 4]
            prev[nxt_ins] = head.get(k, -1)
            head[k] = nxt_ins
            nxt_ins += 1

    def best(i):
        insert_to(i)
        c = head.get(d[i:i + 4], -1)
        bl, bo, k = 0, 0, 0
        lim = n - LASTLITERALS - i
        while c >= 0 and i - c <= MAXOFF and k < depth:
            if d[c + bl:c + bl + 1] == d[i + bl:i + bl + 1]:
                l = _matchlen(d, c, i, lim)
                if l > bl:
                    bl, bo = l, i - c
                    if l >= lim: break
            c = prev[c]; k += 1
        return (bl, bo) if bl >= MINMATCH else (0, 0)

    def emit(lit_from, lit_to, ml, off):
        ll = lit_to - lit_from
        tok = (min(ll, 15) << 4) | (min(ml - MINMATCH, 15) if ml else 0)
        out.append(tok)
        if ll >= 15:
            r = ll - 15
            while r >= 255: out.append(255); r -= 255
            out.append(r)
        out.extend(d[lit_from:lit_to])
        if ml:
            out.extend((off & 0xff, off >> 8))
            if ml - MINMATCH >= 15:
                r = ml - MINMATCH - 15
                while r >= 255: out.append(255); r -= 255
                out.append(r)

    i = anchor = 0
    limit = n - MFLIMIT
    while i < limit:
        ml, off = best(i)
        if not ml: i += 1; continue
        if i + 1 < limit:                                  # lazy: a longer match one byte later wins
            ml2, off2 = best(i + 1)
            if ml2 > ml + 1: i += 1; ml, off = ml2, off2
        emit(anchor, i, ml, off)
        i += ml; anchor = i
    emit(anchor, n, 0, 0)                                  # the last literals
    return bytes(out)


def _seqs(z):
    """(literal start, literal count, offset, match length, input position after the sequence) per sequence"""
    i, n = 0, len(z)
    while i < n:
        tok = z[i]; i += 1
        ll = tok >> 4
        if ll == 15:
            while True:
                b = z[i]; i += 1; ll += b
                if b != 255: break
        ls = i; i += ll
        if i >= n:
            yield ls, ll, 0, 0, i
            return
        off = z[i] | z[i + 1] << 8; i += 2
        ml = tok & 15
        if ml == 15:
            while True:
                b = z[i]; i += 1; ml += b
                if b != 255: break
        yield ls, ll, off, ml + MINMATCH, i


def decompress(z, n):
    out = bytearray()
    for ls, ll, off, ml, _ in _seqs(z):
        out += z[ls:ls + ll]
        for _ in range(ml): out.append(out[-off])
    assert len(out) == n, (len(out), n)
    return bytes(out)


def inplace_reserve(z, n):
    """smallest R: z at [R - len(z), R) decodes forward into [0, n) without the output reaching unread input (the
    output end of each sequence <= the input position after it; literal bytes are copied front to back, op <= ip)"""
    worst, op = 0, 0
    for ls, ll, off, ml, ip in _seqs(z):
        op += ll + ml
        worst = max(worst, op - ip)
    return max(n, len(z) + worst)
