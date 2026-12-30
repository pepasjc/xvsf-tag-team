"""TAG OFF plays by the original disc's rules (X-Men vs. Street Fighter, SLUS-00627).

The battle loader keeps a word with one bit per fighter who was loaded as the disc's reduced assist partner (0x800421bc).  Every
rule the hack changes for tag matches already asks that word, or the "assist only" byte (+0x74) of the partner's object, because
the disc's fight against Apocalypse can load such partners: life regeneration, team super, counter, life bars, the computer's
tag.  With TAG OFF the loader sets the word's highest bit in every battle, also when a partner shares the data of a point fighter
and no other bit is set, and the partners' objects are always "assist only".  The places below had no such test yet:

  round start      0x8006b1ac  a partner is assist only, and without life, when his own bit or the highest bit is set
  rounds           0x80081cf8  the OPTION screen's number (tools/roundpatch.py: one round)
  end of a round   0x800828dc  the disc's best-of-N rule
  round call       0x80034d30  ROUND n
  perfect          0x8003b774  the life of the fighter alone (the partner's is 0)
  swap             0x8006b340  a fighter who comes back after a counter keeps the red part of his life

They read the sign of the word: with TAG ON, also in the fight against Apocalypse, nothing changes.
"""
import struct

import region
import roundpatch
import tagpatch
from mipsasm import Asm

MASK = 0x800421BC
SETMASK, SETMASK_END = 0x8002B068, 0x8002B0A0           # dead words of the battle loader behind the late reader's job list
STORE = 0x8002B1B4                                      # the loader clears the word: lui, addiu, move s0, sw zero
WORDS = {                                               # address: (stock or the hack's word, new word)
    0x8002AF80: (0x34050013, 0x34050018),               # the loader clears 19 flags on its stack: and the word behind them
    STORE: (0x3C028004, 0x08000000 | SETMASK >> 2 & 0x03FFFFFF),
    STORE + 4: (0x244221BC, 0),
    0x800828E0: (0x8042278C, 0x8C4221BC),               # lw v0,mask
    0x800828E8: (0, 0x0440000F),                        # bltz v0,0x80082928
    0x80034D34: (0x8042278C, 0x8C4221BC),
    0x80034D3C: (0x10000016, 0x04410016),               # bgez v0,0x80034d98
    0x8003B778: (0x8042278C, 0x8C4221BC),
    0x8003B780: (0, 0x04400011),                        # bltz v0,0x8003b7c8
    0x8006B340: (0x80620000, 0x8C62FA30),               # lw v0,-0x5d0(v1), v1 = 0x8004278c
    0x8006B348: (0, 0x04400008),                        # bltz v0,0x8006b36c
    0x8006B1B4: (0, 0x30420001),                        # andi v0,v0,1
    0x8006B1BC: (0, 0xA2020074),                        # sb v0,0x74(s0)
}


def setmask(flag):
    """v0 = TAG OFF << 31 | the partners the loader's plan marked (sp + 0x34), stored in the word; back into the loader"""
    a = Asm(SETMASK)
    a.lui("$v0", (flag + 0x8000) >> 16)
    a.lbu("$v0", flag & 0xFFFF, "$v0")
    a.lw("$v1", 0x34, "$sp")
    a.sll("$v0", "$v0", 31)
    a.or_("$v0", "$v0", "$v1")
    a.lui("$s0", MASK >> 16)
    a.addiu("$s0", "$s0", MASK & 0xFFFF)
    a.j(STORE + 16)
    a.sw("$v0", 0, "$s0")
    return a.assemble()


def round_life():
    """tools/tagpatch.py's stub at the start of a round, in its 32 bytes; the caller keeps bit 0 and writes +0x74"""
    a = tagpatch.A(tagpatch.ROUND_LIFE_ORG)
    a.lb("$t0", 0x54, "$s0")
    a.lui("$v0", MASK >> 16)
    a.lw("$v0", MASK & 0xFFFF, "$v0")
    a.srl("$t0", "$t0", 1)
    a.srlv("$t0", "$v0", "$t0")
    a.srl("$v0", "$v0", 31)
    a.jr("$ra")
    a.or_("$v0", "$v0", "$t0")
    return a.assemble()


def rounds():
    """rounds needed - 1: the OPTION screen's number with TAG OFF and in the fight against Apocalypse, else 0"""
    a = Asm(roundpatch.ORG)
    a.lui("$t0", 0x8004)
    a.lw("$t3", MASK & 0xFFFF, "$t0")
    a.lbu("$v0", 0x21A6, "$t0")
    a.bltz("$t3", "ret")
    a.lh("$t1", 0x23B2, "$t0")
    a.lh("$t2", 0x23B6, "$t0")
    a.xori("$t1", "$t1", 0x10)
    a.beq("$t1", "$zero", "ret")
    a.xori("$t2", "$t2", 0x10)
    a.beq("$t2", "$zero", "ret")
    a.nop()
    a.addu("$v0", "$zero", "$zero")
    a.label("ret")
    a.jr("$ra")
    a.nop()
    code = a.assemble()
    assert len(code) <= roundpatch.LIMIT - roundpatch.ORG
    return code


def patches(flag):
    """[(address, what is there now or None, new bytes)] in US addresses"""
    out = [(at, struct.pack("<I", old), struct.pack("<I", new)) for at, (old, new) in WORDS.items()]
    code = setmask(flag)
    assert len(code) <= SETMASK_END - SETMASK
    return out + [(SETMASK, None, code), (tagpatch.ROUND_LIFE_ORG, tagpatch.round_life_stub(), round_life()),
                  (roundpatch.ORG, roundpatch.build().assemble(), rounds())]


def install(flag, read, write):
    for at, old, new in patches(flag):
        assert old is None or read(at, len(old)) == old, hex(at)
        write(at, new)
