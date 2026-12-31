"""Saturn-exclusive extra colours for XvSF 1.5 - mktagdisc.py `--satpal` (docs/SATPAL.md).

The Sega Saturn version has two more colours per character (HP / HK on the select after clearing the game).  On the PS1
they are picked with SELECT + HP (L1) = Saturn extra 1, SELECT + HK (R1) = Saturn extra 2, always available.  Chun-Li:
SELECT + LP / MP / LK / MK is still her alternate costume (id 18); SELECT + HP / HK gives her normal costume in a Saturn
colour.  Every other pick is stock.

Colour data: tools/satpal_cols.py (Saturn colour words + "keep the PS1 word" markers, user-approved).  The PS1 words come
from the stock SELECT.BIN at build time: it holds every character's normal + alternate palette block (0xc0 bytes, the same
bytes as the battle data block 0x80042258[char]; SEL_BLOCKS, checked by sha1).  The build composes literal PS1-ready
48-colour sets (black -> the row's black substitute, bit 15 from the PS1 normal word).

Select (SELECT.BIN copy tail, after RANDOM):
  the colour routine 0x8009c0a8(side struct, 0 main / 1 partner) - called by the main confirm 0x8009d2e0 and the partner
  confirm 0x8009d64c - goes through `satc`: SELECT held (side struct +0x22) and HP (0x40) / HK (0x400) in the side's new
  presses (0x800438ca + 2 * side) -> Saturn extra 0 / 1; Chun-Li's costume id 0x24 back to 0x16 (before the stock routine,
  so the stock duplicate test sees Chun-Li); the stock routine; then the colour col = 2 + extra moves to the next free one
  (wrapping at 4, the Saturn rule) while the other side's main (picked) / partner (picked) plays the same character in
  that colour (the stock routine's own test: picks count +2 of the other side struct, all for a CPU side 0x800438c6).
  col 0 / 1: stock +0x22a; col 2 / 3: +0x22a = col << 4 | seat * 3 (seat = side * 2 + partner; nonzero = the game's
  alternate set, which the tag swap exchanges with the character), the 96-byte set copied to BUF + seat * 0x60, and the
  resident upload code installed (RES).

Battle (resident, every palette upload):
  EXE 0x8002de80 (data, row, count -> 0x8002c554(row, count, data)) is rewritten in place: when RES word 0 (the first
  object pointer, written last by the select code) is nonzero, jump to RES + 16.  The code there: rows 12..23 belong to the objects P1 / P2 / P1 partner / P2 partner (3 rows each);
  if that object's +0x22a >= 0x20 and the data lies in its character's alternate set (0x80042258[char] + 0x60 .. + 0xc0),
  the data pointer moves to the same offset in BUF + (seat * 3) * 32.  Every caller (round start, tag swap, flashes that
  restore, the HUD portrait rows) gets the Saturn colours; other data (effects, stage rows) passes unchanged.

RAM: 0x80021c00-0x80021e00 (512 B) in libetc's interrupt-stack bottom, right above the TEAM VERSUS claim
0x80021074-0x80021c00 (docs/TEAM_VERSUS.md "Space": poison-tested, nothing writes below 0x80021e00 except the boot /
reset zero-fill): RES 128 B (object table + upload code), BUF 384 B (4 seats x 96 B).  The per-frame copy of the 1.5
build is 2,904 B (to 0x80021bcc, more than the doc's 2,752): the build checks the copy's real span against RES
(check_ram); a first candidate with RES at 0x80021bc0 had the copy over RES word 0 and the upload jumped into its code
(TEAM VERSUS hung at NOW LOADING).  docs/CODESPACE.md, docs/SATPAL.md.
"""
import hashlib, os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from mipsasm import Asm, REG
REG.update({"$s4": 20, "$s5": 21, "$s6": 22, "$s7": 23})
import region
import satpal_cols

SEL_BASE = 0x80098000
COLOUR_FN = 0x8009c0a8                              # (side struct, 0 main / 1 partner): stores the stock colour in +0x22a
SITES = (0x8009d2e0, 0x8009d64c)                    # main / partner confirm: jal COLOUR_FN
FIG_SITE = 0x8009e840                               # select sprite palette upload (fn 0x8009e680, s0 = the figure): jal UPLOAD
ART_SITE, ART_STOCK = 0x800a0008, 0x820200b0        # select big art (fn 0x8009fed4): lb v0,0xb0(s0) picks the alternate art
PRESS, PICKS, CPUBITS = 0x800438ca, 0x800438d6, 0x800438c6
OBJ = (0x80042a10, 0x80043178, 0x80042d58, 0x800434b8)   # seat order: P1, P1 partner, P2, P2 partner
OBJ_ROW = (0x80042a10, 0x80042d58, 0x80043178, 0x800434b8)  # CLUT rows 12 / 15 / 18 / 21 (+0x238)
PALTAB = 0x80042258
UPLOAD, UPLOAD_LOW = 0x8002de80, 0x8002c554
UPLOAD_STOCK = "27bdffe8afbf001000801021" "00a0202100c028210c00b155" "004030218fbf001027bd0018" "03e0000800000000"
RES, RES_END = 0x80021c00, 0x80021e00
BUF = RES_END - 4 * 0x60                            # 0x80021c80
HP, HK = 0x40, 0x400
CHUNLI, CHUNLI_ALT, APOC = 0x16, 0x24, 0x10
CHARS = [c for c in range(18) if c != 8]            # table order (no Apocalypse)

# stock SELECT.BIN: each character's normal + alternate palette block (0xc0 bytes); sha1 of each (no game data here)
SEL_BLOCKS = {0: 0x1538c, 1: 0x1544c, 2: 0x155cc, 3: 0x1592c, 4: 0x159ec, 5: 0x15aac, 6: 0x15bac, 7: 0x15ccc,
              9: 0x15eac, 10: 0x1602c, 11: 0x161ac, 12: 0x1626c, 13: 0x1636c, 14: 0x165ec, 15: 0x166ac, 16: 0x1682c,
              17: 0x169ac}
SEL_SHA1 = "916a30fb150f622f64da728b9804c2cd9fd79d10"   # the 17 blocks of the US disc's SELECT.BIN


def jal(t): return 0x0C000000 | (t >> 2 & 0x3ffffff)
def _hi(v): return ((v + 0x8000) >> 16) & 0xFFFF
def _lo(v): return v & 0xFFFF
def _s16(v): v &= 0xFFFF; return v - 0x10000 if v >= 0x8000 else v


def blocks(sel):
    """stock SELECT.BIN -> {char: (normal 48 words, alternate 48 words)}"""
    out = {}
    for c, o in SEL_BLOCKS.items():
        b = sel[o:o + 0xc0]
        w = struct.unpack("<96H", b)
        assert all(w[r * 16 + 15] == 0 for r in range(6)), "satpal: SELECT.BIN %x is not char %d's palette block" % (o, c)
        out[c] = (list(w[:48]), list(w[48:]))
    if SEL_SHA1 is not None:
        h = hashlib.sha1(b"".join(sel[o:o + 0xc0] for o in SEL_BLOCKS.values())).hexdigest()
        assert h == SEL_SHA1, "satpal: SELECT.BIN palette blocks differ from the US disc (%s)" % h
    return out


def compose(sel):
    """-> {(char, extra): 48 PS1 words}"""
    B, out = blocks(sel), {}
    for (c, e), ent in satpal_cols.COLS.items():
        pn, pa = B[c]
        w = []
        for i, v in enumerate(ent):
            if v == satpal_cols.KEEP_N:
                w.append(pn[i])
            elif v == satpal_cols.KEEP_A:
                w.append(pa[i])
            else:
                assert v < 0x8000
                if v == 0:                          # black: 0 is transparent on the PS1 -> the row's black substitute
                    b = pn[i // 16 * 16] & 0x7fff
                    v = b if 0 < b < 0x0c63 else 0x0842
                w.append(v | pn[i] & 0x8000)
        assert len(w) == 48 and all(w[r * 16 + 15] == pn[r * 16 + 15] for r in range(3))
        out[(c, e)] = w
    return out


# ------------------------------------------------------------------------------------------------------- resident code
def _bra(a, op, rs, rt, target):
    """beq (op 4) / bne (op 5) to an absolute address (the EXE stub's tail).  The code runs in RAM, at the same place in every
    region, and the end of a region build does not see such a branch: its distance is counted to the other executable's place
    (a Japanese image without that went into the middle of another routine: the first SELECT + HP / HK stopped the game)"""
    target = region.at(target)
    a._i(lambda pc, L: op << 26 | REG[rs] << 21 | REG[rt] << 16 | (((target - (pc + 4)) >> 2) & 0xFFFF))


OUT = UPLOAD + 7 * 4                                # the stub's tail: a1 = a2; j UPLOAD_LOW; a2 = v0
REST_FIRST = ("sll", "$t0", "$a1", 3)               # rest's first instruction, in the stub's jump delay slot


def build_res():
    """RES block (128 B): words 0..3 = the objects of the row groups (word 0 nonzero = installed: the select code writes
    it last), then the upload code; BUF above.  Entered from the EXE stub with v0 = data, a0 = a1 = row, a2 = count,
    t2 = hi(RES), REST_FIRST done in the stub's delay slot; every path leaves through the stub's tail (OUT)."""
    assert _hi(RES) == _hi(BUF) and _hi(RES) == _hi(RES_END - 4)
    a = Asm(RES)
    a.label("objs")
    for o in OBJ_ROW: a.word(o)
    a.label("rest")
    a.sll("$t1", "$a1", 1)
    a.addu("$t0", "$t0", "$t1")
    a.addu("$t0", "$t0", "$a1")                     # row * 11
    a.srl("$t0", "$t0", 5)                          # rows 12..23 -> 4..7 (row group + 4), rows < 12 -> < 4, > 23 -> > 7
    a.addiu("$t0", "$t0", -4)
    a.sltiu("$t1", "$t0", 4)
    _bra(a, 4, "$t1", "$zero", OUT)
    a.sll("$t0", "$t0", 2)
    a.addu("$t3", "$t2", "$t0")
    a.lw("$t3", _s16(RES), "$t3")                   # the row group's object
    a.lui("$t6", _hi(PALTAB))
    a.lbu("$t4", 0x22a, "$t3")
    a.lb("$t5", 0x54, "$t3")
    a.sltiu("$t1", "$t4", 0x20)
    _bra(a, 5, "$t1", "$zero", OUT)                 # not a Saturn code
    a.sll("$t5", "$t5", 1)                          # id * 2 -> * 4
    a.addu("$t6", "$t6", "$t5")
    a.lw("$t6", _s16(PALTAB), "$t6")                # the character's palette block
    a.andi("$t4", "$t4", 15)                        # seat * 3
    a.subu("$t7", "$v0", "$t6")
    a.addiu("$t7", "$t7", -0x60)                    # offset in the alternate set
    a.sltiu("$t1", "$t7", 0x60)
    _bra(a, 4, "$t1", "$zero", OUT)                 # other data (effects, stage rows, Rogue's absorb sets)
    a.sll("$t4", "$t4", 5)                          # seat * 0x60
    a.addu("$t7", "$t7", "$t4")
    a.addu("$t7", "$t7", "$t2")
    a.j(OUT)
    a.addiu("$v0", "$t7", _s16(BUF))                # BUF + seat * 0x60 + offset
    code = a.assemble()
    L = a.labels()
    assert RES + len(code) <= BUF, "satpal: resident code %d B overlaps BUF" % len(code)
    return code, L


def exe_stub():
    """in place of 0x8002de80 (11 words)"""
    a = Asm(UPLOAD)
    a.lui("$t2", _hi(RES))
    a.lw("$t3", _s16(RES), "$t2")                   # objs[0]: nonzero once installed
    a.addu("$v0", "$a0", "$zero")                   # data (load delay)
    a.beq("$t3", "$zero", "out")
    a.addu("$a0", "$a1", "$zero")                   # row (both paths)
    a.j(build_res()[1]["rest"])
    getattr(a, REST_FIRST[0])(*REST_FIRST[1:])
    a.label("out")
    a.addu("$a1", "$a2", "$zero")
    a.j(UPLOAD_LOW)
    a.addu("$a2", "$v0", "$zero")
    a.nop()
    code = a.assemble()
    assert len(code) == 44 and a.labels()["out"] == OUT
    return code


def check_ram(spans):
    """spans = [(address, length)] of the build's other RAM copies (TEAM VERSUS: mtc["kcram"]): none may reach RES..RES_END"""
    for a, n in spans:
        assert a + n <= RES or a >= RES_END, "satpal: RAM copy %08x-%08x overlaps RES %08x-%08x" % (a, a + n, RES, RES_END)


def stock_bytes():
    """UPLOAD_STOCK (instruction words, as read) -> the EXE's little-endian bytes"""
    w = bytes.fromhex(UPLOAD_STOCK)
    return b"".join(w[i:i + 4][::-1] for i in range(0, len(w), 4))


def exe_patches(exe_read):
    assert exe_read(UPLOAD, 44) == stock_bytes(), "satpal: EXE 0x8002de80 not stock"
    return [(UPLOAD, exe_stub())]


# ------------------------------------------------------------------------------------------------------- select code
def _srlv(a, rd, rt, rs): a._i(lambda pc, L: 0x00000006 | REG[rs] << 21 | REG[rt] << 16 | REG[rd] << 11)
def _blez(a, rs, t): a._i(lambda pc, L: 0x18000000 | REG[rs] << 21 | (((L[t] - (pc + 4)) >> 2) & 0xFFFF))


def build(at, sel, flushcache):
    """select code + data at `at` (4-aligned end of the SELECT.BIN copy) -> code, labels"""
    tab = compose(sel)
    res, RL = build_res()
    a = Asm(at)
    a.label("objt")                                 # seat order: side * 2 + partner
    for o in OBJ: a.word(o)
    a.label("resblob")
    a.blob(res)
    a.label("ptab")                                 # CHARS order, extra 0 then extra 1, 96 B each
    for c in CHARS:
        for e in (0, 1):
            a.blob(struct.pack("<48H", *tab[(c, e)]))
    la = lambda reg, lab: (a._i(lambda pc, L: 0x3C000000 | REG[reg] << 16 | _hi(L[lab])),
                           a._i(lambda pc, L: 0x24000000 | REG[reg] << 21 | REG[reg] << 16 | _lo(L[lab])))

    # satc(a0 = side struct, a1 = 0 main / 1 partner): replaces `jal COLOUR_FN` at the two confirm sites
    a.label("satc")
    a.addiu("$sp", "$sp", -40)
    a.sw("$ra", 36, "$sp")
    a.sw("$s0", 32, "$sp")
    a.sw("$s1", 28, "$sp")
    a.sw("$s2", 24, "$sp")
    a.sw("$s3", 20, "$sp")
    a.sw("$s4", 16, "$sp")
    a.addu("$s0", "$a0", "$zero")
    a.addu("$s1", "$a1", "$zero")
    a.addu("$s2", "$zero", "$zero")                 # s2 = 1 + extra; 0 = no Saturn colour
    a.lh("$t0", 0x22, "$a0")                        # SELECT held
    a.lb("$t1", 1, "$a0")                           # side
    a.beq("$t0", "$zero", "stock")
    a.nop()
    a.sll("$t1", "$t1", 1)
    a.lui("$t2", _hi(PRESS))
    a.addu("$t2", "$t2", "$t1")
    a.lhu("$t2", _s16(PRESS), "$t2")                # the side's new presses
    a.nop()
    a.andi("$t3", "$t2", HP)
    a.beq("$t3", "$zero", "nohp")
    a.nop()
    a.b("sat")
    a.ori("$s2", "$zero", 1)
    a.label("nohp")
    a.andi("$t3", "$t2", HK)
    a.beq("$t3", "$zero", "stock")
    a.nop()
    a.ori("$s2", "$zero", 2)
    a.label("sat")
    a.lh("$t0", 0xc, "$a0")
    a.ori("$t1", "$zero", CHUNLI_ALT)
    a.bne("$t0", "$t1", "stock")
    a.ori("$t1", "$zero", CHUNLI)
    a.sh("$t1", 0xc, "$a0")                         # Chun-Li: the Saturn colours are on her normal costume
    a.label("stock")
    a.jal(COLOUR_FN)                                # a0 / a1 = the caller's
    a.nop()
    a.beq("$s2", "$zero", "ret")
    a.nop()
    a.lh("$s3", 0xc, "$s0")                         # id * 2
    a.nop()
    a.sltiu("$t2", "$s3", 36)
    a.beq("$t2", "$zero", "ret")
    a.ori("$t2", "$zero", APOC)
    a.beq("$s3", "$t2", "ret")
    a.addiu("$s4", "$s2", 1)                        # col = 2 + extra
    # the other side: picks made (both for a CPU side, as the stock routine), its two objects
    a.lb("$t0", 1, "$s0")
    a.nop()
    a.xori("$t4", "$t0", 1)
    a.sll("$t5", "$t4", 5)
    a.sll("$t6", "$t4", 2)
    a.addu("$t5", "$t5", "$t6")                     # * 0x24
    a.lui("$t6", _hi(PICKS))
    a.addu("$t6", "$t6", "$t5")
    a.lb("$t5", _s16(PICKS), "$t6")
    a.lui("$t6", _hi(CPUBITS))
    a.lb("$t6", _s16(CPUBITS), "$t6")
    a.nop()
    _srlv(a, "$t6", "$t6", "$t4")
    a.andi("$t6", "$t6", 1)
    a.beq("$t6", "$zero", "other")
    a.nop()
    a.ori("$t5", "$zero", 2)
    a.label("other")
    la("$a3", "objt")
    a.sll("$t4", "$t4", 3)
    a.addu("$a3", "$a3", "$t4")                     # &objt[other * 2]
    a.label("dupl")
    a.addu("$t7", "$zero", "$zero")
    a.label("dchk")
    a.slt("$t8", "$t7", "$t5")
    a.beq("$t8", "$zero", "dnone")                  # not picked
    a.sll("$t8", "$t7", 2)
    a.addu("$t8", "$a3", "$t8")
    a.lw("$t8", 0, "$t8")
    a.nop()
    a.lb("$t9", 0x54, "$t8")
    a.lbu("$t8", 0x22a, "$t8")
    a.bne("$t9", "$s3", "dnext")
    a.nop()
    a.sltiu("$t9", "$t8", 0x20)
    a.bne("$t9", "$zero", "dcmp")
    a.nop()
    a.srl("$t8", "$t8", 4)                          # our code: col << 4 | seat * 3
    a.label("dcmp")
    a.bne("$t8", "$s4", "dnext")
    a.nop()
    a.addiu("$s4", "$s4", 1)
    a.b("dupl")                                     # taken: the next colour (wrapping at 4), test both again
    a.andi("$s4", "$s4", 3)
    a.label("dnext")
    a.addiu("$t7", "$t7", 1)
    a.sltiu("$t8", "$t7", 2)
    a.bne("$t8", "$zero", "dchk")
    a.nop()
    a.label("dnone")
    # this seat's object
    a.lb("$t0", 1, "$s0")
    a.nop()
    a.sll("$t0", "$t0", 1)
    a.addu("$t0", "$t0", "$s1")                     # seat
    la("$a3", "objt")
    a.sll("$t4", "$t0", 2)
    a.addu("$a3", "$a3", "$t4")
    a.lw("$a3", 0, "$a3")
    a.sltiu("$t2", "$s4", 2)
    a.beq("$t2", "$zero", "ssat")
    a.nop()
    a.b("ret")
    a.sb("$s4", 0x22a, "$a3")                       # the next free colour is a stock one
    a.label("ssat")
    a.sll("$t2", "$t0", 1)
    a.addu("$t2", "$t2", "$t0")                     # seat * 3
    a.sll("$t4", "$s4", 4)
    a.or_("$t4", "$t4", "$t2")
    a.sb("$t4", 0x22a, "$a3")
    # dest BUF + seat * 96 (t2 = seat * 3 -> * 32)
    a.sll("$t2", "$t2", 5)
    a.lui("$a2", _hi(BUF))
    a.addiu("$a2", "$a2", _s16(BUF))
    a.addu("$a2", "$a2", "$t2")
    # source ptab + (index(char) * 2 + col - 2) * 96
    a.srl("$t1", "$s3", 1)
    a.sltiu("$t2", "$t1", 9)
    a.bne("$t2", "$zero", "pidx")
    a.nop()
    a.addiu("$t1", "$t1", -1)                       # (no Apocalypse entry)
    a.label("pidx")
    a.sll("$t1", "$t1", 1)
    a.addu("$t1", "$t1", "$s4")
    a.addiu("$t1", "$t1", -2)
    a.sll("$t2", "$t1", 6)
    a.sll("$t1", "$t1", 5)
    a.addu("$t1", "$t1", "$t2")                     # * 96
    la("$a1", "ptab")
    a.addu("$a1", "$a1", "$t1")
    a.ori("$t3", "$zero", 24)
    a.label("cpal")                                 # 24 words
    a.lw("$t4", 0, "$a1")
    a.addiu("$a1", "$a1", 4)
    a.addiu("$t3", "$t3", -1)
    a.sw("$t4", 0, "$a2")
    a.bne("$t3", "$zero", "cpal")
    a.addiu("$a2", "$a2", 4)
    # install the resident code (words 1.., then the entry word)
    la("$a1", "resblob")
    a.addiu("$a1", "$a1", 4)
    a.lui("$a2", _hi(RES + 4))
    a.addiu("$a2", "$a2", _s16(RES + 4))
    a.ori("$t3", "$zero", len(res) // 4 - 1)
    a.label("cres")
    a.lw("$t4", 0, "$a1")
    a.addiu("$a1", "$a1", 4)
    a.addiu("$t3", "$t3", -1)
    a.sw("$t4", 0, "$a2")
    a.bne("$t3", "$zero", "cres")
    a.addiu("$a2", "$a2", 4)
    a.jal(flushcache)
    a.nop()
    a.lui("$t4", _hi(OBJ_ROW[0]))                   # objs[0] last: the install flag the EXE stub reads
    a.addiu("$t4", "$t4", _s16(OBJ_ROW[0]))
    a.lui("$t5", _hi(RES))
    a.sw("$t4", _s16(RES), "$t5")
    a.label("ret")
    a.lw("$ra", 36, "$sp")
    a.lw("$s0", 32, "$sp")
    a.lw("$s1", 28, "$sp")
    a.lw("$s2", 24, "$sp")
    a.lw("$s3", 20, "$sp")
    a.lw("$s4", 16, "$sp")
    a.jr("$ra")
    a.addiu("$sp", "$sp", 40)

    # satfig(data, row, count), s0 = the select figure (+2 side, +0x27 partner): replaces `jal UPLOAD` at FIG_SITE.  The
    # stock data is the character's block in the SELECT.BIN copy (+0x60 when the seat's +0x22a is nonzero); a Saturn
    # code takes the seat's set in BUF instead (the select's sprite rows: 12 / 15 per side, +1 partner, 1 or 2 rows)
    a.label("satfig")
    a.lb("$t0", 2, "$s0")
    a.lb("$t1", 0x27, "$s0")
    a.sltu("$t0", "$zero", "$t0")
    a.sltu("$t1", "$zero", "$t1")
    a.sll("$t0", "$t0", 1)
    a.addu("$t0", "$t0", "$t1")                     # seat
    a.sll("$t0", "$t0", 2)
    la("$t1", "objt")
    a.addu("$t1", "$t1", "$t0")
    a.lw("$t1", 0, "$t1")
    a.nop()
    a.lbu("$t2", 0x22a, "$t1")
    a.nop()
    a.sltiu("$t3", "$t2", 0x20)
    a.bne("$t3", "$zero", "figgo")
    a.andi("$t2", "$t2", 15)                        # seat * 3
    a.sll("$t2", "$t2", 5)
    a.lui("$t3", _hi(BUF))
    a.addiu("$t3", "$t3", _s16(BUF))
    a.addu("$a0", "$t3", "$t2")                     # BUF + seat * 0x60
    a.label("figgo")
    a.j(UPLOAD)
    a.nop()

    # satart: replaces `lb v0,0xb0(s0)` (delay slot: the stock nop; the caller restores its own ra) -> v0 = the art
    # choice: a Saturn code (>= 0x20) shows the normal art, as on the Saturn (only the full-body sprite takes the colour)
    a.label("satart")
    a.lbu("$v0", 0xb0, "$s0")
    a.nop()
    a.sltiu("$t9", "$v0", 0x20)
    a.jr("$ra")
    a.and_("$v0", "$v0", "$t9")
    code = a.assemble()
    return code, a.labels()


def sites(L):
    """SELECT.BIN copy words: address -> (stock, new)"""
    d = {s: (jal(COLOUR_FN), jal(L["satc"])) for s in SITES}
    d[FIG_SITE] = (jal(UPLOAD), jal(L["satfig"]))
    d[ART_SITE] = (ART_STOCK, jal(L["satart"]))
    return d


def extend_select(cp, sel, flushcache):
    """cp = the SELECT.BIN copy so far (4-aligned); sel = the stock SELECT.BIN -> new copy, labels"""
    assert len(cp) % 4 == 0
    at = SEL_BASE + len(cp)
    code, L = build(at, sel, flushcache)
    b = bytearray(cp + code)
    for s, (o, n) in sites(L).items():
        w = struct.unpack_from("<I", b, s - SEL_BASE)[0]
        assert w == o, "satpal: SELECT.BIN %08x is %08x, expected stock %08x" % (s, w, o)
        struct.pack_into("<I", b, s - SEL_BASE, n)
    return bytes(b), L


if __name__ == "__main__":
    sel = open(os.path.join(HERE, "..", "disc", "files", "P", "P4", "SELECT.BIN"), "rb").read()
    res, RL = build_res()
    code, L = build(0x800c3248, sel, 0x80017000)
    print("resident", len(res), "B (RES %08x..%08x, BUF %08x)" % (RES, RES + len(res), BUF), "select", len(code), "B",
          "satc %08x" % L["satc"])
    print("SEL blocks sha1", hashlib.sha1(b"".join(sel[o:o + 0xc0] for o in SEL_BLOCKS.values())).hexdigest())


# PL01's Optic Blast alternates between two private rows, outside the standard
# palette block. At the upload v1 still holds the costume and v0 the flash bit.
OPTIC = 0x800576c0


def optic_code(code):
    site = 0x3d40
    assert struct.unpack_from("<I", code, site)[0] == 0x0c000000 | (UPLOAD >> 2 & 0x3ffffff)
    return code[:site] + struct.pack("<I", 0x0c000000 | (OPTIC >> 2 & 0x3ffffff)) + code[site+4:]


def optic_flash(sel):
    a = Asm(OPTIC)
    a.sltiu("$t0", "$v1", 0x20)
    a.bne("$t0", "$zero", "upload")
    a.andi("$t0", "$v1", 0x10)
    a.sll("$t0", "$t0", 2)           # Saturn colour * 64
    a.sll("$t1", "$v0", 5)           # flash phase * 32
    a.addu("$t0", "$t0", "$t1")
    a.lui("$a0", _hi(OPTIC))
    a.addu("$a0", "$a0", "$t0")
    a.addiu("$a0", "$a0", _s16(OPTIC + 44))
    a.label("upload")
    a.j(UPLOAD)
    a.nop()
    stub = a.assemble()
    assert len(stub) == 44
    colours = compose(sel)
    for extra in range(2):
        body = colours[1, extra][:16]
        # Cast red light over this costume while retaining the shade ramp,
        # transparency and the semi-transparency bit of each colour.
        lit = [((v & 0x8000) | ((v & 31) + 31) // 2 |
                (((v >> 5) & 31) * 3 // 4 << 5) | (v & 0x7c00)) if v else 0 for v in body]
        stub += struct.pack("<32H", *body, *lit)
    return stub
