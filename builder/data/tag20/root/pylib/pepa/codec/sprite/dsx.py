"""DSX expands DSH1 tables with a four-bit prefix lookup."""
import struct

O_TOFS = 12
MAXLEN = 12


def records(s0):
    """-> classes, tables, tofs list, [(cnt[1..maxlen], symbols)], model end (offset after the last record)"""
    if s0[:4] != b"DSH1":
        raise ValueError("expected DSH1 data")
    classes, tables = struct.unpack_from("<HH", s0, 8)
    if classes & 0x8000:
        raise ValueError("DSX tables already present")
    tofs = list(struct.unpack_from("<%dH" % tables, s0, O_TOFS))
    m1 = O_TOFS + 2 * tables
    rec_lo = m1 + 4096 + 16 * classes
    # Counts run backwards from the symbol offset to the previous record.
    # A one-symbol table uses just one bit and leaves half the prefixes unused.
    recs = [None] * tables
    p = rec_lo
    for t in sorted(range(tables), key=tofs.__getitem__):
        o = tofs[t]
        if not 0 <= o - p <= MAXLEN or o > len(s0):
            raise ValueError(f"invalid DSH1 record offset for table {t}")
        cnt = list(reversed(s0[p:o]))
        p = o + sum(cnt)
        if p > len(s0):
            raise ValueError(f"truncated DSH1 symbols for table {t}")
        recs[t] = cnt, bytes(s0[o:p])
    return classes, tables, tofs, recs, rec_lo, p


def lut(cnt, sym):
    """-> (LUT 16 bytes, K4, S4)"""
    k4 = sum(cnt[k - 1] << (4 - k) for k in range(1, min(4, len(cnt)) + 1))
    s4 = sum(cnt[:4])
    out = []
    for p in range(16):
        d = 0; sp = 0; e = 0xFF
        for l in range(1, 5):
            d = d * 2 + (p >> (4 - l) & 1)
            c = cnt[l - 1] if l <= len(cnt) else 0
            if d < c:
                e = sym[sp + d] | (l - 1) << 6; break
            d -= c; sp += c
        if e != 0xFF: assert sym[sp + d] < 63
        out.append(e)
    assert all((e == 0xFF) == (p >= k4) for p, e in enumerate(out)), (cnt, k4)
    assert k4 <= 16 and s4 <= 255
    return bytes(out), k4, s4


def expand_tables(s0):
    """Return the unpadded DSX tables and the original stream start."""
    classes, tables, tofs, recs, rec_lo, rec_hi = records(s0)
    m1 = O_TOFS + 2 * tables
    model = bytearray(s0[:m1]) + bytes(16 * tables) + s0[m1:rec_lo]
    ntofs = [0] * tables
    for t in sorted(range(tables), key=lambda t: tofs[t]):
        cnt, sym = recs[t]
        lt, k4, s4 = lut(cnt, sym)
        lo = m1 + 16 * (tables - 1 - t)
        model[lo:lo + 16] = lt
        model += bytes((k4, s4)) + bytes(reversed(cnt + [0] * (MAXLEN - len(cnt)))) + sym
        ntofs[t] = len(model) - len(sym)
    struct.pack_into("<%dH" % tables, model, O_TOFS, *ntofs)
    struct.pack_into("<H", model, 8, classes | 0x8000)       # format flag for dsxdec.S (dshdec.S ignores classes)
    assert len(model) < 0x10000
    return model, rec_hi


def expand(s0, *, offsets=()):
    """Expand a DSH1 section. Add the returned delta to all stream offsets."""
    model, rec_hi = expand_tables(s0)
    dsh_size = struct.unpack_from("<I", s0, 4)[0]
    if not rec_hi <= dsh_size <= len(s0) or any(o < rec_hi for o in offsets):
        raise ValueError("invalid DSH1 section size or stream offset")
    model += bytes((-(len(model) - rec_hi)) % 4)              # delta multiple of 4: alignment of what follows kept
    delta = len(model) - rec_hi
    sec0 = bytearray(model) + s0[rec_hi:]
    struct.pack_into("<I", sec0, 4, dsh_size + delta)
    return bytes(sec0), delta
