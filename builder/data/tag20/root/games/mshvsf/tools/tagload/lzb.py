"""LZ4 block format (no frame, no size header) encoder / decoder for the stock files the loader keeps compressed
on the disc (FACE.TEX, the stage files BG*.ARC; games/mshvsf/docs/LOADTIME12.md).  The PS1 decoder is rdz.c (loader
blob).

The file is decoded IN PLACE: the compressed stream is read so that it ENDS where the stock read of the raw file ends
(the stock read writes whole sectors, raw size rounded up to 2048), and is decoded forwards from the start of the
buffer.  That is safe while the output never passes the input still to be read; `inplace_margin()` proves it for a
given stream (> 0 = the number of bytes it would overrun).  `pack()` compresses the whole stock read (raw file +
the rest of its last sector as it is on the disc), so the decoded buffer is byte for byte what the stock read wrote.

    python lzb.py FILE...     sizes + in-place margin

Encoder: greedy with a hash chain (4-byte keys, CHAIN candidates), lazy step of one byte; deterministic.
"""
import sys

MINMATCH = 4
MAXOFF = 0xffff
LASTLIT = 5            # LZ4 rule: the last 5 bytes are literals
MFLIMIT = 12           # LZ4 rule: no match starts in the last 12 bytes
CHAIN = 48


def _matchlen(d, a, b, lim):
    n = 0
    while b + n < lim and d[a + n] == d[b + n]:
        n += 1
    return n


def compress(d, chain=CHAIN, start=0):
    """start: the stream begins at d[start]; the bytes before it are in the output buffer already (its matches use them)"""
    d = bytes(d)
    n = len(d)
    out = bytearray()
    head = {}
    prev = [0] * n
    lit0 = i = start
    mlim = n

    def insert(p):
        k = d[p:p + 4]
        prev[p] = head.get(k, -1)
        head[k] = p

    def best(p):
        bl, bo = 0, 0
        k = d[p:p + 4]
        c = head.get(k, -1)
        t = chain
        while c >= 0 and t:
            if p - c > MAXOFF:
                break
            if d[c + bl] == d[p + bl] if p + bl < mlim else False:
                l = _matchlen(d, c, p, mlim)
                if l > bl:
                    bl, bo = l, p - c
                    if p + bl >= mlim:
                        break
            c = prev[c]
            t -= 1
        return bl, bo

    def emit(lits, ml, off):
        ll = len(lits)
        tok = (min(ll, 15) << 4) | (min(ml - MINMATCH, 15) if ml else 0)
        out.append(tok)
        if ll >= 15:
            r = ll - 15
            while r >= 255:
                out.append(255); r -= 255
            out.append(r)
        out.extend(lits)
        if ml:
            out.append(off & 0xff); out.append(off >> 8)
            if ml - MINMATCH >= 15:
                r = ml - MINMATCH - 15
                while r >= 255:
                    out.append(255); r -= 255
                out.append(r)

    lim = n - MINMATCH + 1
    for p in range(min(start, n - 4)):
        insert(p)
    while i < lim:
        bl, bo = best(i)
        insert(i)
        if bl >= MINMATCH:
            if i + 1 < lim:
                bl2, bo2 = best(i + 1)
                if bl2 > bl + 1:                # lazy: a better match one byte later
                    i += 1
                    insert(i)
                    bl, bo = bl2, bo2
            emit(d[lit0:i], bl, bo)
            for p in range(i + 1, min(i + bl, n - 4)):
                insert(p)
            i += bl
            lit0 = i
        else:
            i += 1
    if lit0 < n:
        emit(d[lit0:], 0, 0)
    return bytes(out)


def decompress(c, n=None, prefix=b""):
    """prefix: compress()'s bytes before start (in the result too)"""
    out = bytearray(prefix)
    ip = 0
    while ip < len(c):
        t = c[ip]; ip += 1
        ll = t >> 4
        if ll == 15:
            while True:
                b = c[ip]; ip += 1; ll += b
                if b != 255: break
        out += c[ip:ip + ll]; ip += ll
        if ip >= len(c): break
        off = c[ip] | c[ip + 1] << 8; ip += 2
        ml = (t & 15) + MINMATCH
        if t & 15 == 15:
            while True:
                b = c[ip]; ip += 1; ml += b
                if b != 255: break
        assert 0 < off <= len(out)
        for _ in range(ml):
            out.append(out[-off])
    assert n is None or len(out) == n
    return bytes(out)


def inplace_margin(c, size):
    """stream c (decoding to `size` bytes) placed to end at offset `size` of its own output buffer: the largest
    overrun of the output over the unread input after any sequence (<= 0: safe)"""
    base = size - len(c)
    ip = op = 0
    worst = -size
    while ip < len(c):
        t = c[ip]; ip += 1
        ll = t >> 4
        if ll == 15:
            while True:
                b = c[ip]; ip += 1; ll += b
                if b != 255: break
        ip += ll; op += ll
        worst = max(worst, op - (base + ip))
        if ip >= len(c): break
        ip += 2
        ml = (t & 15) + MINMATCH
        if t & 15 == 15:
            while True:
                b = c[ip]; ip += 1; ml += b
                if b != 255: break
        op += ml
        worst = max(worst, op - (base + ip))
    assert op == size
    return worst


def pack(raw_read):
    """raw_read = the bytes the stock read writes (whole sectors) -> dict(file=disc file, soff, dlen) or None.
    The stream decodes the first dlen bytes; the rest (the literal tail of the encoder output) is stored raw after
    it, so it is read straight into its final place.  The disc file = zero bytes + stream + raw tail, a whole number
    of sectors: read to (buffer end - len(file)), the tail ends at the buffer end and the stream starts at soff."""
    n = len(raw_read)
    assert n % 2048 == 0
    c = compress(raw_read)
    assert decompress(c, n) == raw_read
    seqs = list(_seqs(c))                      # (ip, op) at the start of each sequence
    ip0, op0 = seqs[-1]
    if _is_literal_only(c, ip0):               # last sequence = literals only: keep them raw
        stream, dlen = c[:ip0], op0
    else:
        stream, dlen = c, n
    tail = raw_read[dlen:]
    assert decompress_n(stream, dlen) == raw_read[:dlen]
    if inplace_margin(stream, dlen) > 0:
        return None
    body = stream + tail
    pad = -len(body) % 2048
    return dict(file=bytes(pad) + body, soff=pad, dlen=dlen, slen=len(stream), guard=guard(stream))


def guard(c):
    """the longest sequence of stream c in bytes (token to the end of its match length): the PS1 decoder starts a
    sequence only when this many bytes have arrived after it (rdz.c decodes while the CD read goes on)"""
    s = [ip for ip, op in _seqs(c)] + [len(c)]
    return max(b - a for a, b in zip(s, s[1:]))


def _seqs(c):
    ip = op = 0
    while ip < len(c):
        yield ip, op
        t = c[ip]; ip += 1
        ll = t >> 4
        if ll == 15:
            while True:
                b = c[ip]; ip += 1; ll += b
                if b != 255: break
        ip += ll; op += ll
        if ip >= len(c): break
        ip += 2
        ml = (t & 15) + MINMATCH
        if t & 15 == 15:
            while True:
                b = c[ip]; ip += 1; ml += b
                if b != 255: break
        op += ml


def _is_literal_only(c, ip):
    t = c[ip]; ip += 1
    ll = t >> 4
    if ll == 15:
        while True:
            b = c[ip]; ip += 1; ll += b
            if b != 255: break
    return ip + ll == len(c)


def decompress_n(c, n):
    """the PS1 decoder's rule (rdz.c): sequences until n bytes are out (a stream may end with a match)"""
    out = bytearray()
    ip = 0
    while len(out) < n:
        t = c[ip]; ip += 1
        ll = t >> 4
        if ll == 15:
            while True:
                b = c[ip]; ip += 1; ll += b
                if b != 255: break
        out += c[ip:ip + ll]; ip += ll
        if len(out) >= n: break
        off = c[ip] | c[ip + 1] << 8; ip += 2
        ml = (t & 15) + MINMATCH
        if t & 15 == 15:
            while True:
                b = c[ip]; ip += 1; ml += b
                if b != 255: break
        assert 0 < off <= len(out)
        for _ in range(ml):
            out.append(out[-off])
    assert len(out) == n and ip == len(c)
    return bytes(out)


if __name__ == "__main__":
    import os, time
    for f in sys.argv[1:]:
        d = open(f, "rb").read()
        r = d + bytes(-len(d) % 2048)
        t = time.time()
        c = compress(r)
        dt = time.time() - t
        assert decompress(c, len(r)) == r
        p = pack(r)
        print("%-12s %7d -> %7d (%4.1f %%)  sectors %3d -> %3s  raw tail %s  %.1f s" % (
            os.path.basename(f), len(d), len(c), 100.0 * len(c) / len(d), len(r) // 2048,
            len(p["file"]) // 2048 if p else "NOT IN PLACE", len(r) - p["dlen"] if p else "-", dt))
