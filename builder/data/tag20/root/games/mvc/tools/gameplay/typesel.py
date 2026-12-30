"""TAG OFF: the stock "TYPE SELECT" question is back in the select (mktag.py `--typesel`, needs --tagopt --assistsel
--asopt --asselfix --asrepick).  All patches are in DAT/SEL01.ARC.

Stock MvC asks after the main pick for a normal partner (a second fighter, who comes in for his assist move and the
team supers) or a special partner (one of the 22 helpers).  The tag build has both, so it skipped the question, and TAG
OFF gave the special partner only.  With TAG OFF the select now runs the stock states:

  state 0   TAG OFF: on to state 2.  With ASSISTS OFF, or for Onslaught, one fighter alone as before (0x8018fd0c)
            The training dummy has no partner with TAG ON or OFF: one fighter, then his special partner
  state 2   opens the question window (0x80199c34), as stock; TAG ON skips it
  state 4   the question.  Its stock place 0x8018ffd4 holds selscreen.py's code, so a copy runs from the span below
  state 6   special partner: partner = main and on to state 10; normal partner: state 8, the second pick
  state 10  the roulette / grid opens only for a side that asked for it (TAG ON: for both, asbit)

The answer stays in the team words: partner == main means special partner; tagload.c and asrepick.py read them there.

The ARCADE CPU team is the disc's too: before every fight 0x80047134 gives it a special partner (half of the time, table
0x800717e4; after a lost fight the same as before; never for the boss) or none, and 0x800472b4 takes its second fighter
from the arcade table.  TAG ON replaces that at two places of SEL01: the stage screen (selscreen.py CPUTEAM: bits
cleared, vsinit) and the VS screen (assistsel.py vsas).  With TAG OFF the first runs the stock call (CPU below, EXE), the
second returns.  With ASSISTS OFF the CPU team has one fighter alone, as the player's (CPUTEAM as before, tagload.c).

Code: the CROSS OVER branches of the pick state, 0x8018f9c4-0x8018fa6c and 0x8018fbec-0x8018fcf4.  The menu has no
CROSS OVER (menus.py) and nothing outside branches into them.  Both guards `bne mode,2` become `b`.
"""
import os
import struct
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import assistsel
import fix11
import selscreen
from selscreen import Asm, FILE, BASE, J, JAL, lo

TAG, ASSIST = 0x80011768, 0x8001175f
BITS = 0x8007b744
SPANS = ((0x8018fbec, 0x8018fcf4), (0x8018f9c4, 0x8018fa6c))
STAY = 0x801909e0                                        # end of the state machine's step
SOLO = 0x8018fd0c                                        # partner = main, state 10
MAIN = 0x8018fcf4                                        # stock's test for the training dummy, in front of SOLO
ALONE = MAIN + 8                                         # sets the side's assist bit, then SOLO


def tag(a, reg):
    a.lui(reg, TAG >> 16)
    a.lbu(reg, TAG & 0xFFFF, reg)


def build():
    a = Asm(SPANS[0][0])
    # ---- state 4: s2 = the side's pick record, s3 = select record (pads +0x20 / +0x22, time up +0x27, delay +0x26)
    a.label("ask")
    a.lb("$v0", 1, "$s2")
    a.nop()
    a.sll("$v0", "$v0", 1)
    a.addu("$v0", "$v0", "$s3")
    a.lh("$s1", 0x20, "$v0")
    a.nop()
    a.andi("$s0", "$s1", 0xF)
    a.beq("$s0", "$zero", "ask_ok")
    a.lb("$a0", 1, "$s2")
    a.jal(0x80085a7c)                                    # cursor sound
    a.andi("$s0", "$s1", 0xA)
    a.beq("$s0", "$zero", "ask_dn")
    a.andi("$s0", "$s1", 5)
    a.sh("$zero", 0xC, "$s2")                            # normal partner
    a.label("ask_dn")
    a.beq("$s0", "$zero", "ask_ok")
    a.addiu("$v0", "$zero", 2)
    a.sh("$v0", 0xC, "$s2")                              # special partner
    a.label("ask_ok")
    a.lb("$v0", 0x27, "$s3")
    a.lb("$v1", 0x26, "$s3")
    a.beq("$v0", "$zero", "ask_go")                      # time up: the highlighted answer
    a.andi("$s1", "$s1", 0x770)
    a.bne("$v1", "$zero", "ask_stay")
    a.nop()
    a.beq("$s1", "$zero", "ask_stay")
    a.nop()
    a.label("ask_go")
    a.lb("$a0", 1, "$s2")
    a.jal(0x80085ab0)                                    # confirm sound
    a.nop()
    a.lh("$v0", 0xC, "$s2")
    a.lui("$a0", 0x8008)
    a.beq("$v0", "$zero", "ask_next")
    a.lb("$v1", 1, "$s2")
    a.lbu("$v0", lo(BITS), "$a0")
    a.addiu("$v1", "$v1", 1)                             # side 0 -> 1, side 1 -> 2
    a.or_("$v0", "$v0", "$v1")
    a.sb("$v0", lo(BITS), "$a0")
    a.label("ask_next")
    a.lhu("$v0", 4, "$s2")
    a.addiu("$v1", "$zero", 0x20)
    a.j(0x801908c8)                                      # state 6
    a.sh("$v1", 0x10, "$s2")
    a.label("ask_stay")
    a.j(STAY)
    a.nop()
    # ---- state 0, main picked, not the training dummy
    a.label("main")
    tag(a, "$v0")
    a.nop()
    a.beq("$v0", "$zero", 0x8018fda0)                    # TAG ON: the partner pick
    a.nop()
    # ---- state 0, TAG OFF, main picked
    a.label("picked")
    a.lui("$v0", ASSIST >> 16)
    a.lbu("$v0", ASSIST & 0xFFFF, "$v0")
    a.lh("$v1", 0xA, "$s2")
    a.bne("$v0", "$zero", "pick_solo")
    a.addiu("$v0", "$zero", 0x22)
    a.beq("$v1", "$v0", "pick_solo")
    a.nop()
    a.j(0x8018fda0)
    a.nop()
    a.label("pick_solo")
    a.j(SOLO)
    a.nop()
    # ---- v0 = assist bits for the figures on the select and stage screens: TAG ON 0 (every side has a partner to show)
    a.label("figure")
    tag(a, "$t0")
    a.lui("$v0", 0x8008)
    a.lb("$v0", lo(BITS), "$v0")
    a.subu("$t0", "$zero", "$t0")
    a.jr("$ra")
    a.and_("$v0", "$v0", "$t0")
    one = bytes(a.assemble())
    b = Asm(SPANS[1][0])
    # ---- state 2: a0-a2 = arguments of the question window
    b.label("window")
    tag(b, "$v0")
    b.nop()
    b.beq("$v0", "$zero", "win_on")
    b.nop()
    b.jal(0x80199c34)
    b.nop()
    b.j(STAY)
    b.nop()
    b.label("win_on")
    b.j(0x8018ffc0)
    b.nop()
    # ---- state 6 with the side's bit set
    b.label("special")
    tag(b, "$v0")
    b.lbu("$v1", 2, "$s2")
    b.bne("$v0", "$zero", "spec_off")
    b.addiu("$v0", "$zero", 4)
    b.j(0x801900e8)                                      # TAG ON: a bit left by a cancel, always the partner pick
    b.nop()
    b.label("spec_off")
    b.addiu("$v1", "$v1", 1)
    b.sb("$v0", 0, "$s2")
    b.j(SOLO)
    b.sb("$v1", 2, "$s2")
    # ---- state 10: v0 = assist bits, v1 = side
    b.label("bits")
    tag(b, "$t1")
    b.lui("$t0", 0x8008)
    b.beq("$t1", "$zero", "bits_on")
    b.lb("$v0", lo(BITS), "$t0")
    b.jr("$ra")
    b.nop()
    b.label("bits_on")
    b.j(assistsel.build()[1]["asbit"])
    b.nop()
    # ---- state 0, main picked: v1 = mode, v0 = 3, a0 = 0x80080000.  The training dummy fights alone: partner = main and
    #      on to the assist pick.  Onslaught as any other side.
    b.label("dummy")
    b.bne("$v1", "$v0", a.labels()["main"])
    b.lbu("$v0", lo(0x8007bdc9), "$a0")                  # both sides "human": pad 1 picks the dummy
    b.lh("$a1", 0xA, "$s2")
    b.bne("$v0", "$v1", a.labels()["main"])
    b.addiu("$v1", "$zero", 0x22)
    b.beq("$a1", "$v1", a.labels()["main"])
    b.lb("$t1", 1, "$s2")
    b.j(ALONE)
    b.addiu("$t1", "$t1", 1)                             # side 0 -> 1, side 1 -> 2
    two = bytes(b.assemble())
    out = []
    for (at, end), code in zip(SPANS, (one, two)):
        assert at + len(code) <= end, "typesel: %d B at %08x, room %d" % (len(code), at, end - at)
        out.append((at, code))
    return out, {**a.labels(), **b.labels()}


# EXE: the free end of the dead function that holds fix11.py's VCS (class-N span 0x8001797c-0x80017a04)
CPU, CPU_END = 0x800179dc, 0x80017a04
CPU_STOCK = "~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~"


def cpu():
    """ARCADE stage screen (jal at 0x8018ed9c, t9 = 0x80010000): the CPU's team"""
    a = Asm(CPU)
    a.lbu("$t1", TAG & 0xFFFF, "$t9")
    a.lbu("$t2", ASSIST & 0xFFFF, "$t9")
    a.beq("$t1", "$zero", "old")
    a.nop()
    a.bne("$t2", "$zero", "old")
    a.nop()
    a.j(0x800472b4)
    a.nop()
    a.label("old")
    a.j(selscreen.CPUTEAM)
    a.nop()
    code = bytes(a.assemble())
    assert CPU + len(code) <= CPU_END and fix11.VS_AT + len(fix11.vcstart()) <= CPU
    return code


def bnez(at, to):
    return 0x14400000 | ((to - at - 4) >> 2 & 0xFFFF)


def sites():
    """{RAM address: (word before, new word)}"""
    L = build()[1]
    return {
        0x8018ed9c: (JAL(selscreen.CPUTEAM), JAL(CPU)), 0x8018eda0: (0x00000000, 0x3C198001),   # lui t9,0x8001
        0x8018f9bc: (0x1462002C, 0x1000002C),            # CROSS OVER branches of the pick state skipped
        0x8018fbe4: (0x14620043, 0x10000043),
        MAIN: (0x3C028001, J(L["dummy"])),               # in place of solo_patches' TAG check
        MAIN + 4: (0x90421768, 0x3C048008),              # lui a0,0x8008
        MAIN + 8: (0x00000000, 0x90820000 | lo(BITS)),   # ALONE: lbu v0,BITS(a0)
        MAIN + 12: (0x10400027, 0x00000000),
        MAIN + 16: (0x00000000, 0x00491025),             # or v0,v0,t1
        MAIN + 20: (0x00000000, 0xA0820000 | lo(BITS)),  # sb v0,BITS(a0)
        0x8018ffb0: (0x00000000, J(L["window"])),
        0x801900e0: (0x00000000, bnez(0x801900e0, L["special"])),
        0x801902c4: (JAL(assistsel.build()[1]["asbit"]), JAL(L["bits"])),
        0x801b01cc: (0x8018FFD4, L["ask"]),              # state table
        # figures: a side with a special partner shows him in place of the second fighter, as stock.  asselfix.py and
        # asrepick.py switch that off for good; here the bit reads as 0 with TAG ON and the stock branches are back
        0x801955b0: (0x8042B744, JAL(L["figure"])), 0x801955c4: (0x100000C9, 0x104000C9),    # helper
        0x801937b8: (0x8062005C, JAL(L["figure"])), 0x801937d0: (0x00000000, 0x14A000E4),    # second fighter
        0x80193864: (0x8062005C, JAL(L["figure"])), 0x80193888: (0x00000000, 0x144000B6),
        0x80197794: (0x8062005C, JAL(L["figure"])), 0x801977b8: (0x00000000, 0x14400081),    # his name
    }


def exe_patches():
    return [(CPU, cpu())]


def overlay_patches():
    return [(FILE, a - BASE, c) for a, c in build()[0]] + [(FILE, a - BASE, struct.pack("<I", n)) for a, (o, n) in sites().items()]


def check_file(data, stock):
    """data = SEL01 before our patches, stock = the disc's"""
    for a, (o, n) in sites().items():
        w = struct.unpack_from("<I", data, a - BASE)[0]
        assert w == o, f"typesel: {FILE} {a:08x} is {w:08x}, expected {o:08x}"
    for a, e in SPANS:
        assert data[a - BASE:e - BASE] == stock[a - BASE:e - BASE], f"typesel: {FILE} {a:08x} not stock"


if __name__ == "__main__":
    for (at, code), (s, e) in zip(build()[0], SPANS):
        print("%08x %d of %d B" % (at, len(code), e - s))
