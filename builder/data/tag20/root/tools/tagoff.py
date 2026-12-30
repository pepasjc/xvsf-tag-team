"""The battle loader's directory for TAG OFF on a 2 MB console (tools/tagload/off.c, docs/ENGINE_NOTES.md).

Both sides pick two fighters, as on the original disc, and the partner is what the disc makes of him: his short overlay
(P\\P1\\PLxx_11X.BIN) and sprite set (A\\A1\\SP_PLxxX.NSP) with the assist moves only.  Their overlays get a relocation table like
the full ones (tools/reloc.py: the disc has a second link of them, too) and their pixels the faster codec of the other files.  The
point fighters keep the arcade's animations: complete sets, and for the largest fighters smaller ones (tools/ap/offparts.py) for
the teams that need the room.  check() goes through every team and stage."""
import itertools
import struct
import sys
from pathlib import Path

import region
from mipsasm import Asm

HERE = Path(__file__).resolve().parent
BASE = 0x801FE004                                       # tagload.c DIR
SECOND = BASE + 2048
PLAN = 616
FIGHTERS = [c for c in range(19) if c != 8]
PARTNER_LINK, PARTNER_LINK2, MAIN_LINK = 0x801D3000, 0x801E7000, 0x800D1000
INITS = 0x8003D888                                      # start code of the reduced overlays, behind the 19 full ones
PLAIN, FRAMES = 0, 1
TRAINING = 28672 + 0x1000                               # the training module behind the stage's code (docs/CODESPACE.md)


def source(c):
    """number 18 is Chun-Li with other colours"""
    return 11 if c == 18 else c


def reduced(c):
    """the disc's two links of a reduced partner's overlay"""
    files = Path(region.FILES)
    return tuple((files / d / ("PL%02X_%s.BIN" % (source(c), n))).read_bytes() for d, n in (("P/P1", "11X"), ("P/P3", "21X")))


_partners = {}


def partner_code(c):
    """[overlay as if linked at 0x800d1000][relocation table], the loader's format (mktagdisc.code_file)"""
    import mktagdisc
    import reloc
    if c in _partners:
        return _partners[c]
    a, b = reduced(c)
    key = 100 + c
    reloc.OVERRIDE[key, 0], reloc.OVERRIDE[key, 1] = a, b
    kept = reloc.P0_BASE, reloc.P2_BASE
    reloc.P0_BASE, reloc.P2_BASE = PARTNER_LINK, PARTNER_LINK2
    try:
        r = reloc.Reloc(key)
    finally:
        reloc.P0_BASE, reloc.P2_BASE = kept
    # fighter 0x0c: four words of a table point into the full overlay in the main slot; a partner never reads them
    assert not r.unpaired_lo and not r.orphan_hi and len(r.unknown) == (4 if c == 12 else 0), (c, r.unknown)
    words = [*r.ptr, 0xFFFF, *r.j26, 0xFFFF]
    for lo, hi in sorted(r.lo_hi.items(), key=lambda x: x[1]):
        words += [hi, lo]
    table = struct.pack("<%dH" % (len(words) + 1), *words, 0xFFFF)
    code = mktagdisc.apply_table(a, table, MAIN_LINK - PARTNER_LINK & 0xFFFFFFFF)
    assert mktagdisc.apply_table(code, table, PARTNER_LINK - MAIN_LINK) == a
    second = bytearray(mktagdisc.apply_table(code, table, PARTNER_LINK2 - MAIN_LINK & 0xFFFFFFFF))
    for i in (*r.unknown, *r.noise):
        second[4 * i:4 * i + 4] = b[4 * i:4 * i + 4]
    assert second == b, c
    _partners[c] = code + bytes(-len(code) % 4) + table, len(code)
    return _partners[c]


def partner_sprites(c):
    """the disc's reduced sprite set with DSM5 pixels, kept in build/sprite5/partner"""
    import xvsprite3
    src = Path(region.FILES) / "A/A1" / ("SP_PL%02XX.NSP" % c)
    kept = xvsprite3.BUILD / xvsprite3.BANKS / "partner" / src.name
    if kept.exists():
        data = kept.read_bytes()
        try:
            xvsprite3.verify(data, src)
            return data
        except (ValueError, struct.error):
            pass
    data = xvsprite3.encode(src)
    xvsprite3.verify(data, src)
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_bytes(data)
    return data


def pad(b):
    return b + bytes(-len(b) % 8)


def trailer(stock, code, data):
    """the changed halfwords of the overlay behind the sprite file (off.c spr(), tools/tagframes.py patched())"""
    import tagframes
    assert len(stock) == len(code)
    half = [a for a in range(0, len(stock) & ~1, 2) if stock[a:a + 2] != code[a:a + 2]]
    assert stock[len(stock) & ~1:] == code[len(stock) & ~1:]
    data += bytes(-(len(data) + 4 * len(half) + 8) % 16)
    out = data + struct.pack("<2H", 0, 0xFFFF)
    out += b"".join(code[a:a + 2] + struct.pack("<H", a // 2) for a in half) + struct.pack("<I", tagframes.MAGIC)
    assert len(out) % 16 == 0 and tagframes.patched(stock, out) == code
    return out, len(data) + 15 & ~15


def code_room(size):
    return ((size >> 3) + 1) * 8


class Teams:
    """the plan's numbers, and plan() itself (off.c) as a model for the check of every team"""

    def __init__(self, room):
        self.v, self.first = [], []                     # variants: lba, trailer, size, lost, slow, frames; first of each fighter
        self.code, self.part, self.rle = {}, {}, {}     # RAM of the overlays; partner: overlay + DSM5 file; more bytes with the disc's
        self.reserve = room

    def value(self, k):
        _, _, _, lost, slow, kind = self.v[k]
        return lost << 4 | slow << 1 | kind

    def plan(self, a, b, partners, cap, plain):
        room = cap - self.reserve - self.code[a] - (self.code[b] if b is not None else 0) - sum(self.part[p] for p in partners)
        best = None
        for x in range(self.first[a], self.first[a + 1]):
            for y in range(self.first[b], self.first[b + 1]) if b is not None else (None,):
                left, k = room - self.v[x][2], self.value(x)
                f = k
                if y is not None:
                    left -= self.v[y][2]
                    f |= self.value(y)
                    k += self.value(y) & ~1
                if left < 0 or plain and f & 1:
                    continue
                k = k & 15 if plain else k & ~1
                up = 0
                for i, p in enumerate(partners):
                    if self.rle[p] <= left:
                        left -= self.rle[p]
                        up |= 1 << i
                k = k * 4 - bin(up).count("1")
                if best is None or k < best[0]:
                    best = k, x, y, up, left
        return best


def check(t, caps):
    """every team fits on every stage, -> (teams x stages, most frames less, slower files, partners with the disc's pixels).
    caps: per stage the bytes with the packed effects and with the disc's"""
    from collections import Counter
    stages = sorted(set(caps))
    lost, slow, rle = Counter(), Counter(), Counter()
    total = 0
    for a, b in itertools.combinations_with_replacement(FIGHTERS, 2):
        two = None if a == b else b
        others = sorted((p for p in FIGHTERS if p not in (a, b)), key=lambda p: t.part[p])
        for pair in itertools.combinations(others, 2):
            for cap in stages:
                n = caps.count(cap)
                r = t.plan(a, two, pair, cap[0], False)
                assert r, ("no room", a, b, pair, cap)
                total += n
                gone = sum(t.v[k][3] for k in r[1:3] if k is not None)
                if gone:
                    lost[a, b] = max(lost[a, b], gone)
                    lost["teams"] += n
                rle[bin(r[3]).count("1")] += n
                r = t.plan(a, two, pair, cap[1], True)
                assert r, ("no room without the arcade's frames", a, b, pair, cap)
                s = sum(t.v[k][4] for k in r[1:3] if k is not None)
                if s:
                    slow[a, b] = max(slow[a, b], s)
                    slow["teams"] += n
    return total, lost, slow, rle


def variants(c, tiers, sets):
    """[(data or directory entry, trailer, RAM size, lost frames, slowness, kind)] of a point fighter, fastest first"""
    out, whole = [], sets[0][0] if sets else 0
    for frames, code, data in sets:
        stock = (Path(region.FILES) / "P/P0" / ("PL%02X_10.BIN" % c)).read_bytes()
        data, net = trailer(stock, code, data)
        out.append((data, len(data) - net, net, whole - frames, 0, FRAMES))
    last = None
    for slow, (entry, size) in enumerate(tiers):
        if size != last:                                # (mid = base for some fighters)
            out.append((entry, entry[3], size + 15 & ~15, whole, slow, PLAIN))
        last = size
    return out


def prepare(folder, appended, lba, ent, syms, tiers, effects_entry):
    """folder: offparts.py's output.  tiers(c): [(directory entry, size)] of the fighter's files without restored frames,
    fastest first.  -> the directory's file table entry; its files go behind the image (mktagdisc.py RDZ_APPEND)"""
    import solo
    import tagpolicy
    sys.path.insert(0, str(HERE / "ap"))
    import offparts
    sets = offparts.read(folder)

    def put(b, label):
        nonlocal lba
        at = lba
        appended.append((at, b, label))
        lba += (len(b) + 2047) // 2048
        return at + 150

    def bcd_lba(e):
        m, s, f = ((x >> 4) * 10 + (x & 15) for x in e[:3])
        return (m * 60 + s) * 75 + f

    t = Teams(solo.CACHE_ROOM)
    files = Path(region.FILES)
    codes, psprites, part = [], [], []
    for c in range(19):
        t.first.append(len(t.v))
        if c == 8:                                      # the boss is loaded by the boss directory
            codes.append(bytes(8)); psprites.append(bytes(8)); part.append(0)
            continue
        t.code[c] = code_room((files / "P/P0" / ("PL%02X_10.BIN" % source(c))).stat().st_size)
        for data, tail, size, lost, slow, kind in variants(c, tiers(c), sets.get(c, ())):
            at = put(data, "TAG OFF: frames of fighter %d, %d less" % (c, lost)) if kind == FRAMES else bcd_lba(data)
            t.v.append((at, tail, size, lost, slow, kind))
        code, size = partner_code(c)
        codes.append((put(code, "TAG OFF: partner %d, overlay" % c), len(code)))
        dsm, rle = pad(partner_sprites(c)), (files / "A/A1" / ("SP_PL%02XX.NSP" % c)).read_bytes()
        at = put(dsm + bytes(-len(dsm) % 2048) + rle, "TAG OFF: partner %d, sprites" % c)
        part.append(at)
        psprites.append((at, len(dsm)))
        t.part[c] = code_room(size) + len(dsm)
        t.rle[c] = len(rle) + 7 - len(dsm)
    t.first.append(len(t.v))
    msf = lambda at: bytes(x // 10 << 4 | x % 10 for x in (at // 4500, at // 75 % 60, at % 75)) + b"\0"
    entry = lambda e: e if isinstance(e, bytes) else msf(e[0]) + struct.pack("<I", e[1])
    cache = put(solo.cache_sector(syms), "TAG OFF: tile cache")
    d, used = directory(t, syms, [ent(("code", c)) for c in range(19)], [entry(e) for e in codes], [entry(e) for e in psprites], part,
                        msf(cache) + struct.pack("<I", 2048), effects_entry)
    caps = [tuple(tagpolicy.LIMIT - tagpolicy.POOL - tagpolicy.heaptop(s, e) for e in (0, 1)) for s in range(11)]
    assert min(t.part.values()) >= TRAINING, min(t.part.values())      # its module lies where 2P's partner would be
    total, lost, slow, rle = check(t, caps)
    n = lost.pop("teams", 0)
    print("TAG OFF: plan %d of %d bytes, second sector %d of 2040; %d teams x stages, %d with fewer arcade frames; partners with the disc's pixels %s"
          % (*used, total, n, dict(rle)))
    print("  most frames less, per pair of point fighters:", dict(sorted(lost.items(), key=lambda x: -x[1])))
    print("  ARCADE FRAMES OFF, slower files:", slow.pop("teams", 0), dict(slow))
    return msf(put(bytes(d), "TAG OFF: directory")) + struct.pack("<I", len(d)), t


def directory(t, syms, mains, partners, sprites, part, cache, effects):
    """the two sectors (off.c): file entries of the overlays, of the partners' sprites, of the tile cache and the effects"""
    second = bytes(8) + cache + bytes(t.first) + struct.pack("<19I", *part)
    for k, (at, tail, size, *_, kind) in enumerate(t.v):
        tail = tail >> 4 if kind == FRAMES else tail    # (else: the file's number in the table of packed copies)
        assert at < 1 << 20 and size % 16 == 0 and tail < 1 << 12 and size >> 4 < 1 << 16
        second += struct.pack("<I2H", at | tail << 20, size >> 4, t.value(k))
    code, sym, seg = compile_plan(syms, SECOND + len(second))
    assert PLAN + BASE == syms["plan"] and syms["plan"] + len(code) <= syms["effplan"], ("plan", len(code))
    second = struct.pack("<I", sym["spr"]) + second[4:] + seg["hspr"]
    d = bytearray(2048)
    d[:304] = b"".join(mains + partners)
    d[304:456] = b"".join(sprites)
    d[608:616] = effects
    d[PLAN:PLAN + len(code)] = code
    jump = Asm(syms["effplan"])
    jump.j(sym["effplan"])
    jump.nop()
    d[syms["effplan"] - BASE:syms["effplan"] - BASE + 8] = jump.assemble()
    assert len(second) <= 2040, len(second)
    d += second.ljust(2040, b"\0")
    return d + struct.pack("<2I", 0x31445658, sum(struct.unpack("<1022I", d)) & 0xFFFFFFFF), (len(code), syms["effplan"] - syms["plan"], len(second))


def compile_plan(syms, spr_at):
    import solo
    import tagframes
    sys.path.insert(0, str(HERE / "speed/upload"))
    import ulib
    return ulib.cc(str(HERE / "tagload/off.c"), syms["plan"], {"varload": syms["varload"], "tl_dbg": syms["tl_dbg"]},
                   ["-DFTABLE=0x8003d91cu", "-DAFOPT=0x%08xu" % tagframes.AFOPT, "-DCACHE=0x%08xu" % solo.CACHE, "-DROOM=0x%x" % solo.CACHE_ROOM],
                   hot={"hspr": spr_at})


def exe_words():
    """[(address, stock word, new word)]"""
    out = [(0x8002ABBC, 0x8CA5D818, 0x8CA5D814)]         # the stock loader of a partner: start code - the link base of the full overlays
    # the loader's list has -1 for a loaded fighter: the point fighter's number (x 2) from the team's own word instead
    out += [(0x8002B24C, 0x87A20038, 0x8482FBDA), (0x8002B254, 0x00021080, 0x00021040)]
    return out


def install(read, write):
    for at, old, new in exe_words():
        assert struct.unpack("<I", read(at, 4))[0] == old, hex(at)
        write(at, struct.pack("<I", new))
    for c in range(19):                                 # the start code of the reduced overlays, as if linked like the full ones
        v, = struct.unpack("<I", read(INITS + 4 * c, 4))
        if v:
            assert PARTNER_LINK <= v < PARTNER_LINK + 0x14000, (c, hex(v))
            write(INITS + 4 * c, struct.pack("<I", v - PARTNER_LINK + MAIN_LINK))
