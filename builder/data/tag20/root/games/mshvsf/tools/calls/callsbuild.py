"""Build side of the announcer's hyper-finish calls on 2 MB (mktag.py --calls; calls.c, docs/SOUND.md).

    code(GCC, CF, out, flushcache, tcache)   -> the two pieces of calls.c (CALLS_A, CALLS_B)
    files()                                  -> per character (COMMON last) the calls file, whole words
    place(img, files)                        -> writes them to the disc
    loader_table(files)                      -> tagload.c tl_callf
    front(data, raw, c)                      -> a sprite file with the tiles of KEEP moved

    python callsbuild.py                     sizes per character
"""
import os, re, struct, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "snd"), os.path.join(HERE, "..", "..", "..", "..", "common", "dsp")]
import dsp as D
import sndbank as S

H = open(os.path.join(HERE, "calls.h")).read()
val = lambda n: int(re.search(r"(?m)^#define %s\s+(\w+?)u?\s" % n, H).group(1), 0)
A, A_N, B, B_N = (val(n) for n in ("CALLS_A", "CALLS_A_N", "CALLS_B", "CALLS_B_N"))
COPIES, FRONT, BACK = (val(n) for n in ("CALLS_COPIES", "CALLS_FRONT", "CALLS_BACK"))
TAB = val("CALLS_TAB")
ENTRIES = 32 + 60                       # calls.h CALLS, struct calls e[]
# MS00.XA (stories and themes, 8 tracks sector by sector): seven tracks end at group 5118, the eighth goes on to 5706.  The
# sectors between its own belong to nothing (submode 0, one filler per group).  (LBA of the file, groups used here)
XA, GROUP, GROUPS = 2117, 5130, 576
# the order of the files in each copy (order.py): characters, 17 = COMMON
ORDERS = (
    "f 15 8 a 17 14 6 4 11 c d 17 7 5 3 9 13 10 12 17 e 1 b 2",
    "e 15 9 f 7 17 5 6 12 4 1 8 17 c 10 13 11 d 14 17 3 b a 2",
    "9 b 4 c 17 3 15 13 e f 1 17 14 6 2 d a 11 17 5 8 12 10 7",
    "f 2 12 10 6 17 d 3 e 4 5 8 17 14 9 15 b 11 a 17 c 1 7 13",
    "4 e 7 d 1 17 5 6 8 3 b 15 17 10 12 f 11 c 14 17 9 13 2 a",
    "b 12 c 14 17 5 e a 9 1 11 d 17 8 15 4 2 3 6 17 7 13 10 f",
    "15 1 b 13 5 17 14 7 a d 10 f 17 9 4 3 11 12 6 17 c 8 e 2",
    "8 b 7 12 17 11 1 13 4 2 e 17 14 d 15 5 f a 17 3 6 c 9 10",
    "a 15 4 1 17 9 d 6 13 e 17 5 11 b f 8 3 14 17 7 c 10 12 2",
    "2 9 11 5 6 17 15 c 10 e b 14 17 7 4 1 f d 12 17 8 3 13 a",
    "a 1 3 e 17 11 7 9 10 8 6 17 14 15 12 13 d b 2 17 c 5 4 f",
    "13 f e 8 11 17 14 6 7 15 c 2 17 1 3 12 9 b 17 d 5 10 4 a",
    "9 13 f c 6 17 d b 8 e a 7 17 12 15 3 5 1 14 17 10 11 2 4",
    "e 9 c d 14 17 1 12 a 6 10 b 17 4 13 8 7 5 2 17 11 3 15 f",
)
# frames (offsets of their groups in the stock file) that are still drawn when the calls lie in the sprites: each fighter's
# last one, on the floor; Captain America's shield and its mark on either side
KEEP = {1: (0x145e,), 3: (0x2394,), 4: (0x2f6a,), 5: (0x1f4a,), 6: (0x19c8,), 7: (0x1b72,), 8: (0x109f,), 9: (0x162c,),
        0xa: (0x16d4,), 0xb: (0x21d2,), 0xc: (0x24da,), 0xd: (0x2430,), 0xe: (0x4e72,), 0xf: (0x1650,), 0x10: (0x233a,),
        0x11: (0x1cb6,), 0x12: (0x148e,), 0x14: (0x18ba,), 0x15: (0x1cec,), 0x16: (0x2616,),
        2: (0x1620, 0x231c, 0x2328, 0x237c, 0x2448, 0x2460, 0x2478, 0x2490, 0x24a8, 0x24c0, 0x24d8, 0x24f0, 0x2508,
        0x251a, 0x252c, 0x2544, 0x2550, 0x2568, 0x257a, 0x258c, 0x2598, 0x25a4, 0x37fe, 0x3858, 0x50ca, 0x50fa,
        0x5112, 0x512a, 0x5136, 0x515a, 0x5166, 0x517e, 0x51ae, 0x51de, 0x51f0, 0x51fc, 0x521a, 0x5226, 0x523e,
        0x5256, 0x5274, 0x5292, 0x52b0, 0x52bc, 0x52c8, 0x52da)}


def files():
    out = []
    for c in range(S.NCHAR + 1):
        ents, data = S.parse(S.se_source(c))
        ents = [e for e in ents if e["id"] >= S.FINISH]
        if not ents:
            out.append(b""); continue
        head = 8 + 24 * len(ents); head += -head % 16
        body, at = b"", {}
        for e in ents:
            if e["off"] not in at:
                s = S.sample_blocks(data, e["off"] * 8)
                at[e["off"]] = (head + len(body)) // 16, len(s) // 16; body += s
        if c == S.COMMON: body += bytes(val("CALLS_COMMON") - len(body))
        rec = b"".join(struct.pack("<2H", *at[e["off"]]) + S.pack([dict(e, bank=0, bits=1, pad=0)]) for e in ents)
        d = struct.pack("<2I", (head + len(body)) // 4, len(ents)) + rec
        d += bytes(head - len(d)) + body
        if c == S.COMMON:                                   # (behind the end of the second one: the Japanese disc's, 0x62f, is shorter)
            assert [e["id"] for e in ents] in ([0x62e, 0x630], [0x62e, 0x62f]) and len(body) == val("CALLS_COMMON") and max(n for a, n in at.values()) * 16 <= val("CALLS_LONG")
        assert len(d) % 4 == 0
        out.append(d)
    return out


def plain(fs):
    """COMMON's samples without the head, and the same with CALLS_BIT bytes in each sector"""
    d, bit = fs[S.COMMON][-val("CALLS_COMMON"):], val("CALLS_BIT")
    return [d, b"".join(d[o:o + bit] + bytes(2048 - bit) for o in range(0, len(d), bit))]


def copies(fs):
    """what lies on the disc, file by file: every copy, then COMMON's samples twice"""
    out = []
    for o in ORDERS:
        o = [int(c, 16) for c in o.split()]
        assert sorted(o) == sorted([c for c in range(S.NCHAR) if fs[c]] + [S.COMMON] * 3)
        out += [fs[c] for c in o]
    return out + plain(fs)


def sectors(fs):
    return sum(-(-len(f) // 2048) for f in fs)


def lba(k):
    """the k-th sector: 7 of each group of 8 (calls.c hand(), tagload.c calls_start())"""
    return XA + 8 * GROUP + 1 + k + k // 7


def place(img, fs):
    cs = copies(fs)
    n = sectors(cs)
    assert n <= 7 * GROUPS and n < 4096
    for g in range((n + 6) // 7):                   # as mastered: marked as nothing (no data, no audio), one filler seven times
        raw = []
        for k in range(7 * g, 7 * g + 7):
            img.f.seek(lba(k) * 2352); raw.append(img.f.read(2352)[16:24 + 2048])
        assert raw[0][:8] == bytes((1, 0, 0, 0)) * 2 and len(set(raw)) == 1, "sectors %d-%d are in use" % (lba(7 * g), lba(7 * g + 6))
    k = 0
    for f in cs:
        for o in range(0, len(f), 2048):
            img.wsectors(lba(k), f[o:o + 2048]); k += 1
    print("calls: %d files %d times and COMMON's samples, sectors %d-%d of MS00.XA's empty ones" % (sum(1 for f in fs if f), len(ORDERS), lba(0), lba(n - 1)))


def loader_table(fs):
    """tagload.c tl_callf"""
    assert len(ORDERS) == COPIES and len(fs) == len(ORDERS[0].split()) == 24
    return struct.pack("<2I", lba(0), sectors(copies(fs)[:-2])) + struct.pack("<24H", *(len(f) // 4 for f in fs)) + b"".join(bytes(int(c, 16) for c in o.split()) for o in ORDERS)


def kept(raw, c):
    """the tiles of the frames KEEP[c] in the sprite file raw (frame groups as the game has them)"""
    h = struct.unpack_from("<5I", raw, 0)
    sec1, out = raw[h[2]:h[3]], set()
    for p in KEEP[c]:
        n, q = struct.unpack_from("<H", sec1, p)[0], p + 6
        assert 0 < n < 200
        for _ in range(n):
            x = D.parse_part(sec1, q); out.add(x.tile); q += x.size
    return out


def raw_free(raw, c):
    """the game's own file has no tile of KEEP[c] in the CALLS_RAW_N bytes from CALLS_RAW_AT(c)"""
    lo = val({8: "CALLS_RAW_8", 0xc: "CALLS_RAW_C"}.get(c, "CALLS_RAW"))
    hi = lo + val("CALLS_RAW_N")
    h = struct.unpack_from("<5I", raw, 0)
    tab = [w & 0x3fffff for w in struct.unpack_from("<%dI" % ((h[4] - h[3]) // 4), raw, h[3])]
    offs = sorted(set(tab)); end = dict(zip(offs, offs[1:] + [h[2] - h[1]]))
    return h[1] <= lo < hi <= h[2] and all(h[1] + end[tab[t]] <= lo or h[1] + tab[t] >= hi for t in kept(raw, c))


def front(data, raw, c):
    """data (raw with whatever done to its frame groups) with the kept tiles first among those of the DSM5 section and
    last among the ones behind it, which are in the game's own RLE"""
    h = struct.unpack_from("<5I", data, 0)
    pix, n = data[h[1]:h[2]], struct.unpack_from("<I", data, h[1] + 4)[0]
    assert pix[:4] == b"DSM5"
    tab = list(struct.unpack_from("<%dI" % ((h[4] - h[3]) // 4), data, h[3]))
    keep = {tab[t] & 0x3fffff for t in kept(raw, c)}
    offs = sorted({w & 0x3fffff for w in tab})
    end = dict(zip(offs, offs[1:] + [len(pix)]))
    for a in offs:
        if a < n < end[a]: end[a] = n
    new, out = {}, bytearray(pix[:offs[0]])
    dsm, rle = [a for a in offs if a < n], [a for a in offs if a >= n]
    for a in [a for a in dsm if a in keep] + [a for a in dsm if a not in keep]:
        new[a] = len(out); out += pix[a:end[a]]
    if keep & set(dsm):
        top = max(new[a] + end[a] - a for a in keep if a < n)
        assert h[1] + top <= FRONT, "CALLS_FRONT %x: %x" % (FRONT, h[1] + top)
    assert len(out) == n
    out += pix[n:rle[0]] if rle else b""
    for a in [a for a in rle if a not in keep] + [a for a in rle if a in keep]:
        new[a] = len(out); out += pix[a:end[a]]
    assert not keep & set(rle) or min(new[a] for a in keep if a >= n) >= len(pix) - BACK, "CALLS_BACK"
    out += pix[len(out):]
    assert len(out) == len(pix)
    tab = [w & ~0x3fffff | new[w & 0x3fffff] for w in tab]
    return data[:h[1]] + bytes(out) + data[h[2]:h[3]] + struct.pack("<%dI" % len(tab), *tab) + data[h[4]:]


def entries(f):
    """the two sound entries of COMMON's file, counted from its first sample"""
    at, r = [], []
    for k in range(2):
        a, n = struct.unpack_from("<2H", f, 8 + 24 * k)
        at.append(a); e = bytearray(f[8 + 24 * k + 4:8 + 24 * k + 24])
        struct.pack_into("<H", e, 4, 2 * (a - at[0])); r.append(bytes(e))
    return b"".join(r)


def code(GCC, CF, out, flushcache, tcache, common):
    o, e, b = (os.path.join(out, "calls" + x) for x in (".o", ".elf", ".bin"))
    subprocess.check_call([GCC + "gcc", "-Os", "-ffreestanding", "-msoft-float", "-Wall"] + CF + ["-DFLUSHCACHE=0x%x" % flushcache, "-DCALLS_ON"] +
                          (["-DTCACHE_AT=0x%xu" % tcache] if tcache else []) + ["-c", os.path.join(HERE, "calls.c"), "-o", o])
    subprocess.check_call([GCC + "ld", "-T", os.path.join(HERE, "calls.ld"), o, "-o", e])
    part = []
    for sec, at, room in ((".calla", A, A_N), (".callb", B, B_N)):
        subprocess.check_call([GCC + "objcopy", "-O", "binary", "-j", sec, e, b])
        d = open(b, "rb").read()
        assert len(d) <= room, "calls.c %s: %d of %d bytes" % (sec, len(d), room)
        print("calls: %s %08x, %d of %d bytes" % (sec, at, len(d), room))
        part.append(d + bytes(room - len(d)))
    assert part[0][:TAB] == bytes(TAB)              # struct ctab: not in the blob
    part[0] = part[0][TAB:]
    e = entries(common)
    assert part[1][ENTRIES:ENTRIES + 60] == bytes(60)
    part[1] = part[1][:ENTRIES] + e + part[1][ENTRIES + len(e):]
    return part


if __name__ == "__main__":
    fs = files()
    for c, f in enumerate(fs): print("%02X" % c, len(f), -(-len(f) // 2048))
    n = sectors(copies(fs))
    print(n, "sectors,", lba(0), "..", lba(n - 1))
