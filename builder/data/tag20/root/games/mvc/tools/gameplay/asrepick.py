"""ARCADE, ASSISTS = ROULETTE or NORMAL: the human's assist is picked again before every fight (MvC 1.1, user decision
2026-11-30 on games/mvc/work/i25_assist/NOTES.md item 1; mktag.py `--asrepick`, needs --assistsel --asopt --asrou
--asrow1).  ROULETTE rolls the roulette, NORMAL (r6, tester on 1.1 r5: "with ASSIST ON the assist selection does not show
up between ARCADE matches") opens the stock grid picker (the panel object picks picker / roulette from the same byte,
asopt.aspick), as stock PS1 does between ARCADE fights.  r5 kept 1.0's NORMAL (one pick at the select, no panel between
fights = --askeep).  OFF stays off.  All code in DAT/SEL01.ARC (resident on the ARCADE stage screen: SEL01 is not
reloaded between fights).

Stock: the stage-screen setup calls SEL01 0x801909fc (only caller 0x8018ed64): for the human side (0x8007bdc9 bit 0
= P1) with record 0x8007cf68 +0x1d clear and main object +0x2eb == 0 it sets record +0x3c / +0x3d, resets the id to
0x10 when the versus flag is set and spawns the special-partner panel 0x801980f4(record, side, 0x600); that object
removes itself unless the side's bit in 0x8007b744 is set.  1.0 (`--askeep`) nops the call: the hack's post-battle
restore leaves the bits 0 and CPUTEAM (selscreen 5) clears both, so the panel died at once and the id stayed 0x10
(rc4.10 "assist became Cyclops").

Patch (the stock function 0x801909fc-0x80190b14, 70 words, is rewritten in place; nothing else calls into it):
  A  0x801909fc (called from 0x8018ed64, the stock `jal` kept): ASSISTS byte 0x80011760 == 2 (OFF) -> return
     (= --askeep; r5 returned for NORMAL too).  Human side Onslaught (TEAM main 0x22) -> return (no assist, as onsl.py oclr in the select).
     Else the stock body for the human side (record +0x1d / main +0x2eb tests, record +0x3c / +0x3d bits, panel spawn,
     0x8007cfa6 = 3) WITHOUT the id reset to 0x10: the roulette rolls a new id; a START skip keeps the previous pick.
     The side's bit in 0x8007b744 is set before the spawn (the object's first step runs inside 0x801980f4 and removes
     it when the bit is clear) and its mask is left in PEND (a data word at the end of the span).
  B  0x8018eda4 `jal 0x800476d0` (the card-history call right after CPUTEAM 0x8018ed9c, which clears both bits) ->
     `jal B` (delay slot 0x8018eda8 `lui t0,0x8008`, as selscreen's --cardfix): PEND != 0 -> the human's bit is set
     again (the panel object sees it on its first frame) and PEND = 0; then `j` the --cardfix stub (or 0x800476d0).
  F  0x801937d0 / 0x80193888: stage-screen partner figure kept while the bit is set (FIG below).
"""
import os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from selscreen import Asm, FILE, BASE, JAL
import selscreen

AT, END = 0x801909fc, 0x80190b14
SITE_A, SITE_A_STOCK = 0x8018ed64, 0x0C06427F           # jal 0x801909fc (kept; --askeep's nop is not applied)
SITE_B, SITE_B_STOCK = 0x8018eda4, 0x0C011DB4           # jal 0x800476d0
SITE_D, SITE_D_STOCK = 0x8018eda8, 0x00000000           # its delay slot -> lui t0,0x8008
AMODE = 0x80011760                                       # optrows ASSISTS (--asrow1): 0 ROULETTE / 1 NORMAL / 2 OFF
TYPESEL = "--typesel" in sys.argv
PS23 = "--ps23" in sys.argv                              # (MvC 1.1 #17) A also returns when ASSIST 0x8001175f != 0 (PS2 / PS3)
# F stage-screen partner figure (the select's figure object 0x80193740, also on the ARCADE stage screen): with the versus
# flag (+0x75) and the side's bit set, a partner figure removes itself (stock: a side with a special partner has no
# partner) -> while the roulette's bit is set the human's partner vanished from the stage screen.  Both exits dropped
# (as asselfix F2 for the name label): every side has a partner in the tag build; Onslaught's bit is never set.
FIG = {0x801937d0: (0x14A000E4, 0x00000000),            # bnez a1,0x80193b64 (state 0: partner + bit -> gone) -> nop
       0x80193888: (0x144000B6, 0x00000000)}            # bnez v0,0x80193b64 (+0x2d partner + bit -> gone)  -> nop


def build(card):
    """card: --cardfix stub address (B tail-jumps there) or None (-> 0x800476d0)"""
    a = Asm(AT)
    a.label("A")
    a.lui("$t0", AMODE >> 16)
    if PS23: a.lbu("$t7", (AMODE - 1) & 0xFFFF, "$t0")   # (--ps23) ASSIST 0x8001175f: forced 1 (OFF) on PS2 / PS3 (ps23 tick)
    a.lbu("$t0", AMODE & 0xFFFF, "$t0")
    a.lui("$t1", 0x8008)
    a.xori("$t0", "$t0", 2)
    a.sltiu("$t0", "$t0", 1)                        # (r6) 1 = OFF; ROULETTE and NORMAL both get the panel
    if PS23: a.or_("$t0", "$t0", "$t7")
    a.bne("$t0", "$zero", "ret")                    # OFF (or PS2 / PS3 ASSIST off): nothing
    a.lbu("$t2", -0x4237, "$t1")                    # 0x8007bdc9: bit 0 = P1 is the human side
    a.addiu("$sp", "$sp", -24)
    a.sw("$ra", 16, "$sp")
    a.andi("$t2", "$t2", 1)
    a.xori("$t3", "$t2", 1)                         # side: 0 P1, 1 P2
    a.sll("$t4", "$t3", 2)
    a.addu("$t4", "$t4", "$t1")
    if TYPESEL:
        a.lhu("$t8", -0x4754, "$t4")                # TEAM partner
        a.lui("$t9", 0x8001)
        a.lbu("$t9", 0x1768, "$t9")                 # TAG OFF
    a.lh("$t4", -0x4756, "$t4")                     # TEAM main of the human side 0x8007b8aa + 4 * side (id * 2)
    if TYPESEL:
        a.beq("$t9", "$zero", "ask")
        a.nop()
        a.bne("$t8", "$t4", "out")                  # TAG OFF with a normal partner (typesel.py): no special partner
                                                    # (delay slot: t5 below)
        a.label("ask")
    a.addiu("$t5", "$zero", 0x22)
    a.beq("$t4", "$t5", "out")                      # Onslaught: no assist
    a.addiu("$a0", "$t1", -0x3098)                  # record 0x8007cf68
    a.lbu("$v0", 0x1d, "$a0")
    a.addiu("$t6", "$t3", 1)                        # side mask 1 / 2
    a.and_("$v0", "$v0", "$t6")
    a.bne("$v0", "$zero", "tail")                   # stock: record +0x1d side bit -> no panel
    a.sll("$t7", "$t3", 10)
    a.sll("$t8", "$t3", 4)
    a.addu("$t7", "$t7", "$t8")                     # side * 0x410 (P2 object - P1 object)
    a.addu("$t7", "$t7", "$t1")
    a.lb("$v0", -0x3e85, "$t7")                     # main object +0x2eb (0x8007c17b / 0x8007c58b)
    a.nop()
    a.bne("$v0", "$zero", "tail")                   # stock: 3-button hold -> no panel
    a.nop()
    a.lbu("$v0", 0x3c, "$a0")
    a.lbu("$v1", 0x3d, "$a0")
    a.or_("$v0", "$v0", "$t6")
    a.or_("$v1", "$v1", "$t6")
    a.sb("$v0", 0x3c, "$a0")
    a.sb("$v1", 0x3d, "$a0")
    a.lbu("$v1", -0x48bc, "$t1")                    # the human's bit 0x8007b744 BEFORE the spawn: the panel object's
    a.nop()                                         # first step runs inside 0x801980f4 and removes it when clear
    a.or_("$v1", "$v1", "$t6")
    a.sb("$v1", -0x48bc, "$t1")
    a.lui("$v0", 0)                                 # PEND (hi patched below)
    a.label("pend_hi")
    a.sw("$t6", 0, "$v0")                           # PEND = side mask (lo patched below)
    a.label("pend_lo")
    a.addu("$a1", "$t3", "$zero")                   # side
    a.jal(0x801980f4)                               # panel (roulette) object, as stock
    a.addiu("$a2", "$zero", 0x600)
    a.lui("$t1", 0x8008)
    a.label("tail")
    a.addiu("$v0", "$zero", 3)
    a.sb("$v0", -0x305a, "$t1")                     # 0x8007cfa6 = 3 (stock tail)
    a.label("out")
    a.lw("$ra", 16, "$sp")
    a.addiu("$sp", "$sp", 24)
    a.label("ret")
    a.jr("$ra")
    a.nop()
    a.label("B")                                    # t0 = 0x80080000 (site delay slot)
    a.lui("$t1", 0)                                 # PEND hi (patched)
    a.label("bp_hi")
    a.lw("$t2", 0, "$t1")                           # PEND (lo patched)
    a.label("bp_lo")
    a.lbu("$t3", -0x48bc, "$t0")                    # assist bits 0x8007b744 (CPUTEAM just cleared them)
    a.beq("$t2", "$zero", "b_out")
    a.nop()
    a.sw("$zero", 0, "$t1")                         # PEND = 0 (lo patched)
    a.label("bp_lo2")
    a.or_("$t3", "$t3", "$t2")
    a.sb("$t3", -0x48bc, "$t0")                     # the human's bit: the panel object stays
    a.label("b_out")
    a.j(card if card else 0x800476d0)
    a.nop()
    a.label("PEND")
    a.word(0)
    code = bytearray(a.assemble()); L = a.labels()
    p = L["PEND"]; hi = (p + 0x8000) >> 16 & 0xFFFF; lo = p & 0xFFFF
    for lab, kind in (("pend_hi", "hi"), ("pend_lo", "lo"), ("bp_hi", "hi"), ("bp_lo", "lo"), ("bp_lo2", "lo")):
        i = L[lab] - 4 - AT
        w = struct.unpack_from("<I", code, i)[0]
        struct.pack_into("<I", code, i, w | (hi if kind == "hi" else lo))
    assert AT + len(code) <= END, f"asrepick: {len(code)} B, room {END - AT}"
    return bytes(code), L


def ram_patches(card):
    code, L = build(card)
    out = [(AT, code + bytes(END - AT - len(code))), (SITE_B, struct.pack("<I", JAL(L["B"]))),
           (SITE_D, struct.pack("<I", 0x3C088008))]
    out += [(a, struct.pack("<I", n)) for a, (o, n) in sorted(FIG.items())]
    return out


def overlay_patches(card):
    return [(FILE, a - BASE, d) for a, d in ram_patches(card)]


def check_file(data):
    """SEL01 before our patches (selscreen / assistsel / asopt / asselfix applied; --askeep NOT applied)"""
    stock = open(os.path.join(HERE, "..", "..", "work", "gpw", "files", FILE), "rb").read()
    assert data[AT - BASE:END - BASE] == stock[AT - BASE:END - BASE], "asrepick: SEL01 0x801909fc span not stock"
    for a, o in ((SITE_A, SITE_A_STOCK), (SITE_B, SITE_B_STOCK), (SITE_D, SITE_D_STOCK)):
        assert struct.unpack_from("<I", data, a - BASE)[0] == o, f"asrepick: {FILE} {a:08x} not stock"
    for a, (o, n) in FIG.items():
        assert struct.unpack_from("<I", data, a - BASE)[0] == o, f"asrepick: {FILE} {a:08x} not stock"


if __name__ == "__main__":
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_MIPS, capstone.CS_MODE_MIPS32 + capstone.CS_MODE_LITTLE_ENDIAN)
    code, L = build(0x80010b18)
    print(len(code), "of", END - AT, {k: hex(v) for k, v in L.items()})
    for i in md.disasm(code, AT): print("   %08x  %s %s" % (i.address, i.mnemonic, i.op_str))
