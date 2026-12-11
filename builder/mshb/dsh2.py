"""DSH1 "H8" model layout (mktag --dshfast): the DSH1 tier files with their Huffman model re-laid out in place for the
faster decoder dsh7dec.S (flag 0x4000 in the classes field).  Tile streams, map1, map2, the +4 size field and every
tile offset are unchanged; the converted file has exactly the size of the DSH1 file (zero padding up to the old end
of the records).  Format notes: games/mshvsf/tools/speed/dshfast/dsh2.py, of which this is a copy of conv
(convert_sec0 / convert, with pepa capcom_dsp dsx.records); it produces the same bytes.
"""
import struct
from .dspfile import DSP

MAGIC = 0x31485344                           # 'DSH1'
FLAG = 0x4000
O_TOFS = 12
MAXLEN = 12


def records(s0):
    """(pepa capcom_dsp dsx.records) -> classes, tables, tofs, [(cnt[1..maxlen], symbols)], records start, model end"""
    assert struct.unpack_from("<I", s0, 0)[0] == MAGIC
    classes, tables = struct.unpack_from("<HH", s0, 8)
    tofs = list(struct.unpack_from("<%dH" % tables, s0, O_TOFS))
    m1 = O_TOFS + 2 * tables
    rec_lo = m1 + 4096 + 16 * classes
    recs = []
    for t, o in enumerate(tofs):
        cnt = []; kraft = 0.0; n = 0
        for l in range(1, MAXLEN + 1):
            c = s0[o - l]; cnt.append(c); n += c; kraft += c / (1 << l)
            if kraft >= 1.0 - 1e-12: break
        recs.append((cnt, bytes(s0[o:o + n])))
    order = sorted(range(tables), key=lambda t: tofs[t])
    p = rec_lo
    for t in order:
        cnt, sym = recs[t]
        assert tofs[t] - len(cnt) >= p, ("record overlap", t)
        p = tofs[t] + len(sym)
    return classes, tables, tofs, recs, rec_lo, p


def convert_sec0(s0):
    """DSH1 sec0 bytes -> H8 sec0 bytes (same length)"""
    classes, T, tofs, recs, rec_lo, rec_hi = records(s0)
    assert classes & 0xC000 == 0, "not a plain DSH1 model"
    m1o = 12 + 2 * T
    map12 = s0[m1o:m1o + 4096 + 16 * classes]
    R = 12 + 8 * T + 4096 + 16 * classes
    hdr = bytearray(); body = bytearray()
    for cnt, sym in recs:
        c = list(cnt) + [0] * (12 - len(cnt))
        c1, c2, c3, c4, c5 = c[:5]
        assert c1 <= 1, "two 1-bit codes: not representable"
        K2 = 2 * c1 + c2; K3 = 2 * K2 + c3; K4 = 2 * K3 + c4; K5 = 2 * K4 + c5
        assert K2 <= 4 and K3 <= 8 and K4 <= 16 and K5 <= 32
        body += bytes(reversed(cnt[5:]))                  # cnt[maxlen] .. cnt[6]
        off = len(body)
        assert off < 8192, "record offset %d does not fit 13 bits" % off
        body += sym[4:]
        assert sym[0] < 64
        A = ((1 - c1) << 31) | (K2 << 28) | (K3 << 24) | (K4 << 19) | (off << 6) | sym[0]
        Bs = bytes([K5]) + bytes(sym[1:4]) + bytes(3 - min(3, len(sym) - 1))
        hdr += struct.pack("<I", A) + Bs
    new = bytearray(s0[:12]) + hdr + map12 + body
    assert len(new) == R + len(body)
    assert len(new) <= rec_hi, "H8 model %d > DSH1 model %d" % (len(new), rec_hi)
    new += bytes(rec_hi - len(new))
    struct.pack_into("<H", new, 8, classes | FLAG)
    new += s0[rec_hi:]
    assert len(new) == len(s0)
    return bytes(new)


def convert(data):
    """a DSH1 tier file -> the H8 file (same size)"""
    x = DSP(data)
    s0 = x.sec[0]
    return data[:x.offs[0]] + convert_sec0(s0) + data[x.offs[0] + len(s0):]
