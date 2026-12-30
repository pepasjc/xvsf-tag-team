"""MSHvSF, Japanese disc: the win quotes' letters, packed (--vspre builds; tools/regionfinish.py calls patch()).

After an ARCADE win the quote scene loads SEL.ARC again and draws the quote and the fighters' names with entry 1 of that file,
KANJI.TEX (0x800c1198..0x800e9198).  The hack's select code and the first sectors of the VS jingle are in the same place, and
the next opponent's VS screen runs from the same load, so both have to be in the file.  The US quotes need 16 rows of that font
(mshjg.quote_font moves them); the Japanese ones use 621 letters all over it, 79 KB, and 35 KB are free.

So the letters are packed: 4 bits per pixel, every pixel as its place in a list of the pixels that follow (left, above) in
this font, most frequent first, written as so many 1 bits and a 0.  The text routine 0x8009d404 copies a letter's 16 lines
from the font into a buffer on its stack, at two places (a quote's letter, a name's letter); both now call qglyph(offset in
the font, buffer), which unpacks the letter there.  The texts and the rest of the routine are the disc's own."""
import collections, os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "..", "tools"))
from mipsasm import Asm, REG

BASE = 0x800947d4                                               # where the game loads SEL.ARC
FONT, FONT_END = 0x800c1198, 0x800e9198
TEXT = [(0x800a41ec, 0x800ab8ac), (0x800ac090, 0x800aca10), (0x800bf15c, 0x800bf49c)]       # u16 codes: quotes, names
SITES = (0x8009d518, 0x8009d5f8)                                # the letter's address and its 16 memcpys of 8 bytes
STOCK = (0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~)
FREE = [(0x800c1198, 0x800c1f98), (0x800e1198, 0x800e9198)]     # of the font, not used by the hack: code and tables, letters
ROWS = 80


def code(c):
    """the letter a text's code stands for (the routine's own two ranges for half-width letters); None: a space, a name"""
    if 0x301 <= c < 0x500: c += 0x880
    if 0x1e0 <= c < 0x1f0: c += 0xa80
    return None if c in (0, 0x20) else c


def codes(arc):
    s = {code(c) for a, b in TEXT for c in struct.unpack_from("<%dH" % ((b - a) // 2), arc, a - BASE)} - {None}
    assert min(s) >= 0x800 and max(s) < 0xd00
    return sorted(s)


def offset(c): return (c - 0x800 >> 8) << 15 | (c >> 4 & 15) << 11 | (c & 15) << 3


def letter(arc, c):
    o = FONT - BASE + offset(c)
    return b"".join(arc[o + 0x80 * k:o + 0x80 * k + 8] for k in range(16))


def pack(letters):
    """[128 bytes] -> (lists: 256 x u16 offset by left << 4 | above and the lists' bytes, [bytes of a letter])"""
    P = [[b >> k & 15 for b in g for k in (0, 4)] for g in letters]; n = collections.defaultdict(collections.Counter)
    ctx = lambda p, i: (p[i - 1] if i & 15 else 0) << 4 | (p[i - 16] if i > 15 else 0)
    for p in P:
        for i, x in enumerate(p): n[ctx(p, i)][x] += 1
    rank = {c: [x for x, _ in sorted(v.items(), key=lambda t: (-t[1], t[0]))] for c, v in n.items()}
    at, lists = [0] * 256, b""
    for c, r in sorted(rank.items()): at[c] = len(lists); lists += bytes(r)
    out = []
    for p in P:
        s = "".join("1" * rank[ctx(p, i)].index(x) + "0" for i, x in enumerate(p)); s += "0" * (-len(s) % 8)
        out.append(int(s, 2).to_bytes(len(s) // 8, "big"))
    return struct.pack("<256H", *at) + lists, out


def unpack(tables, d):
    """what qglyph does (tests)"""
    at, lists, p = struct.unpack_from("<256H", tables), tables[512:], []
    bits = (b >> k & 1 for b in d for k in range(7, -1, -1))
    for i in range(256):
        k = at[(p[i - 1] if i & 15 else 0) << 4 | (p[i - 16] if i > 15 else 0)]
        while next(bits): k += 1
        p.append(lists[k])
    return bytes(p[i] | p[i + 1] << 4 for i in range(0, 256, 2))


def _hi(a): return a + 0x8000 >> 16


def routine(org, rows, lens, data, lists):
    """qglyph(a0 = offset in the font, a1 = 128 bytes): only $v0-$v1, $a0-$a3, $t0-$t9 change"""
    a = Asm(org)
    a.srl("$t0", "$a0", 11)                                     # row 0..79
    a.srl("$t1", "$a0", 3)
    a.andi("$t1", "$t1", 15)                                    # column
    a.sll("$t0", "$t0", 3)
    a.lui("$v0", _hi(rows)); a.addiu("$v0", "$v0", rows)
    a.addu("$v0", "$v0", "$t0")
    a.lhu("$t2", 0, "$v0")                                      # columns the texts use
    a.lhu("$t3", 2, "$v0")                                      # number of the row's first letter
    a.lhu("$a0", 4, "$v0")                                      # where it is
    a.lui("$t4", _hi(lens)); a.addiu("$t4", "$t4", lens)
    a.addu("$t4", "$t4", "$t3")
    a.label("find")
    a.beq("$t1", "$zero", "found")
    a.andi("$v0", "$t2", 1)
    a.beq("$v0", "$zero", "next")
    a.srl("$t2", "$t2", 1)
    a.lbu("$v0", 0, "$t4")
    a.addiu("$t4", "$t4", 1)
    a.addu("$a0", "$a0", "$v0")
    a.label("next")
    a.b("find")
    a.addiu("$t1", "$t1", -1)
    a.label("found")
    a.lui("$v0", _hi(data)); a.addiu("$v0", "$v0", data)
    a.addu("$a0", "$a0", "$v0")
    a.lui("$t8", _hi(lists)); a.addiu("$t8", "$t8", lists)
    a.addiu("$t9", "$t8", 512)
    a.lui("$a3", 0); a.items[-1] = ("ins", lambda pc, L: 0x3C000000 | REG["$a3"] << 16 | _hi(L["zero"]))      # the line above the first one
    a._i(lambda pc, L: 0x24000000 | REG["$a3"] << 21 | REG["$a3"] << 16 | L["zero"] & 0xFFFF)
    a.addiu("$a2", "$zero", 16)
    a.addiu("$t6", "$zero", 0)                                  # bits left in t0
    a.label("line")
    a.addiu("$t4", "$zero", 0)                                  # the pixel on the left
    a.addiu("$t7", "$zero", 1)
    a.label("word")
    a.lw("$t1", 0, "$a3")                                       # 8 pixels above
    a.addiu("$a3", "$a3", 4)
    a.addiu("$t3", "$zero", 8)
    a.label("pixel")
    a.andi("$v0", "$t1", 15)
    a.srl("$t1", "$t1", 4)
    a.sll("$t4", "$t4", 4)
    a.or_("$v0", "$v0", "$t4")
    a.sll("$v0", "$v0", 1)
    a.addu("$v0", "$v0", "$t8")
    a.lhu("$t5", 0, "$v0")
    a.srl("$t2", "$t2", 4)
    a.addu("$t5", "$t5", "$t9")                                 # the list for (left, above)
    a.label("bit")
    a.bne("$t6", "$zero", "have")
    a.addiu("$t6", "$t6", -1)
    a.lbu("$t0", 0, "$a0")
    a.addiu("$a0", "$a0", 1)
    a.sll("$t0", "$t0", 24)
    a.addiu("$t6", "$zero", 7)
    a.label("have")
    a.addu("$v1", "$t0", "$zero")
    a.bltz("$v1", "bit2")
    a.sll("$t0", "$t0", 1)
    a.lbu("$t4", 0, "$t5")
    a.addiu("$t3", "$t3", -1)
    a.sll("$v0", "$t4", 28)
    a.bne("$t3", "$zero", "pixel")
    a.or_("$t2", "$t2", "$v0")
    a.sw("$t2", 0, "$a1")
    a.addiu("$a1", "$a1", 4)
    a.bne("$t7", "$zero", "word")
    a.addiu("$t7", "$t7", -1)
    a.addiu("$a2", "$a2", -1)
    a.bne("$a2", "$zero", "line")
    a.addiu("$a3", "$a1", -8)
    a.jr("$ra")
    a.nop()
    a.label("bit2")
    a.b("bit")
    a.addiu("$t5", "$t5", 1)
    a.label("zero")
    a.word(0); a.word(0)
    return a.assemble()


def patch(arc, stock):
    """the finished Japanese SEL.ARC -> the same with packed letters; stock = the disc's file"""
    cs = codes(stock); tables, L = pack([letter(stock, c) for c in cs]); data = b"".join(L)
    rows, k, at = b"", 0, 0
    for r in range(ROWS):
        n = [i for i, c in enumerate(cs) if c - 0x800 >> 4 == r]; rows += struct.pack("<4H", sum(1 << (cs[i] & 15) for i in n), k, at, 0); k += len(n); at += sum(len(L[i]) for i in n)
    lens = bytes(len(x) for x in L); lens += bytes(-len(lens) % 4)
    (org, end), (da, dend) = FREE; size = len(routine(org, 0, 0, 0, 0))
    ra = org + size; la = ra + len(rows); ta = la + len(lens); first = routine(org, ra, la, da, ta) + rows + lens + tables
    assert at < 0x10000 and org + len(first) <= end and da + len(data) <= dend, "jpquote: %d + %d B" % (len(first), len(data))
    d = bytearray(arc); put = lambda a, b: d.__setitem__(slice(a - BASE, a - BASE + len(b)), b)
    put(org, first); put(da, data)
    for a in SITES:
        w = struct.unpack_from("<10I", stock, a - BASE)
        assert w == STOCK and arc[a - BASE:a - BASE + 40] == stock[a - BASE:a - BASE + 40], "jpquote: %08x is not the letter's copy" % a
        put(a, struct.pack("<10I", 0x00402021, 0x0C000000 | org >> 2 & 0x3FFFFFF, 0x02402821, 0x10000006, *[0] * 6))     # move a0,v0; jal; move a1,s2; b
    assert all(arc[a - BASE:b - BASE] == stock[a - BASE:b - BASE] for a, b in TEXT) and len(d) == len(arc)
    print("jpquote: %d letters, %d B at %08x, %d B at %08x (free: %d, %d)" % (len(cs), len(first), org, len(data), da, end - org - len(first), dend - da - len(data)))
    return bytes(d)
