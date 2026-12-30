"""XvSF: the start of the battle music never waits for the drive (with --defer, docs/LOADTIME.md section 18).

The driver's command 5 "play from where the drive stands" (0x8004e634, one of 0x8004e490's jump table) sends its read with the
blocking CdControlB.  It comes in the first frame of the fight phase, 4 s after the seek to the music on the original disc.
With the partners' files read in the intro the seek starts later, and a seek over the partners' part of the disc takes up
to 56 frames: the fight stood still for what was left of it.  Now a busy drive leaves the command to the driver's tick,
as a refused one always did (0x80050964 = 5): it reads from the track's start once the drive is free.

In place, 43 words of the handler; its own code sets the volume bytes one address at a time.
"""
import struct

from mipsasm import Asm

AT, END, PEND, PLAYS = 0x8004E634, 0x8004E6E0, 0x8004E730, 0x8004E89C
CDMIX, CDSYNC, CDCONTROLB = 0x80012C98, 0x80012880, 0x80012B54


def patches():
    a = Asm(AT)
    a.lui("$s0", 0x8005)
    a.lhu("$v0", 0x3DCA, "$s0")                 # the music's volume
    a.lh("$v1", 0x3DC6, "$s0")                  # 1: mono
    a.ori("$a0", "$zero", 1)
    a.bne("$v1", "$a0", "set")
    a.addu("$v1", "$zero", "$zero")
    a.srl("$v0", "$v0", 1)
    a.addu("$v1", "$v0", "$zero")
    a.label("set")
    a.sb("$v0", 0x868, "$s0")
    a.sb("$v1", 0x869, "$s0")
    a.sb("$v0", 0x86A, "$s0")
    a.addiu("$a0", "$s0", 0x868)
    a.jal(CDMIX)
    a.sb("$v1", 0x86B, "$s0")
    a.ori("$a0", "$zero", 1)
    a.jal(CDSYNC)                               # does not wait: 0 = a command is under way
    a.addu("$a1", "$zero", "$zero")
    a.beq("$v0", "$zero", "later")
    a.nop()
    a.ori("$a0", "$zero", 6)
    a.addiu("$a2", "$s0", 0x3DDE)
    a.jal(CDCONTROLB)
    a.addu("$a1", "$zero", "$zero")
    a.ori("$v1", "$zero", 1)
    a.bne("$v0", "$v1", "later")
    a.nop()
    a.sh("$v1", 0x3DC0, "$s0")
    a.j(PLAYS)
    a.ori("$v0", "$zero", 1)
    a.label("later")                            # the handler's own way out for a refused command
    a.j(PEND)
    a.sll("$v0", "$s2", 16)
    code = a.assemble()
    assert len(code) <= END - AT
    return [(AT, code + bytes(END - AT - len(code)))]


def stock(read):
    """the handler is the original one"""
    w = struct.unpack("<%dI" % ((END - AT) // 4), read(AT, END - AT))
    return w[0] == 0x3C038005 and w[31:33] == (0x~~~~~~~~, 0x~~~~~~~~) and w[34] == 0x0C000000 | CDCONTROLB >> 2 & 0x3FFFFFF
