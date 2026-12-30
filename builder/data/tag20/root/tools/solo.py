"""XvSF: the battle loader's directory for TAG OFF, the names at the life bars and the start of TAG OFF's rules (stockrules.py)."""

import struct

import region
from mipsasm import Asm


def apply(select, symbols, read, write):
    """-> SELECT.BIN's copy, as it is: with TAG OFF both sides pick two fighters, as on the original disc"""
    import stockrules

    flag = symbols["ex_opt"]
    redirect(symbols, flag, read, write)
    stockrules.install(flag, read, write)
    names(flag, read, write)
    return select


NAMES = 0x80080154                                      # draws the names at the life bars, once a round


def names(flag, read, write):
    """The partner's name stands under the life bar only when there is a partner.

    In the arcade's fight after Apocalypse (hudpatch.py FINAL) the partner's number is the fighter's own, so with TAG ON his name
    was drawn a second time.  With TAG OFF he is there and can be called, as on the original disc.  The routine copies three tables to its stack with unaligned loads (63 words) in
    every frame; a loop, only when it draws, and the test of both cases fit in their place."""
    start, end, none, partners, test = NAMES + 0x1C, NAMES + 0x118, 0x800804BC, 0x8008038C, 0x80080378
    stock = {start: 0x3C058007, start + 4: 0x24A5A450, end: 0x27B20030, NAMES + 0x11C: 0x3C058009, NAMES + 0x120: 0x24A57D55,
             test: 0x3C028004, test + 4: 0x8042239A, test + 12: 0x1440004D, partners: 0x86820000, none: 0x8FBF007C}
    for addr, word in stock.items(): assert struct.unpack("<I", read(addr, 4))[0] == word, hex(addr)
    a = Asm(start)
    a.lui("$a1", 0x8009)
    a.lb("$v0", 0x7D55, "$a1")                          # already drawn this round: the routine's own test, before the copy
    a.lui("$a1", 0x8007)
    a.bne("$v0", "$zero", "none")
    a.addiu("$a1", "$a1", 0xA450)
    for at, words in ((0x20, 9), (0x48, 5)):            # 16 + 20 bytes, then 20
        a.addiu("$t0", "$sp", at)
        a.addiu("$t1", "$zero", words)
        a.label("copy%d" % words)
        a.lw("$v0", 0, "$a1")
        a.addiu("$a1", "$a1", 4)
        a.addiu("$t1", "$t1", -1)
        a.sw("$v0", 0, "$t0")
        a.bne("$t1", "$zero", "copy%d" % words)
        a.addiu("$t0", "$t0", 4)
    a.j(end)
    a.nop()
    a.label("gate")                                     # v0: the game's own switch, s4: the numbers of the four fighters
    a.lui("$v1", (flag + 0x8000) >> 16)
    a.lbu("$v1", flag & 0xFFFF, "$v1")                  # 1: TAG OFF
    a.lb("$a0", 0x218C - 0x23B2, "$s4")                 # 1: arcade
    a.bne("$v0", "$zero", "none")
    a.xori("$a0", "$a0", 1)
    a.or_("$a0", "$a0", "$v1")
    a.bne("$a0", "$zero", "partners")
    a.lh("$v0", 0, "$s4")
    a.lh("$v1", 2, "$s4")
    a.lh("$a0", 4, "$s4")
    a.lh("$a1", 6, "$s4")
    a.subu("$v0", "$v0", "$v1")
    a.subu("$a0", "$a0", "$a1")
    a.or_("$v0", "$v0", "$a0")
    a.bne("$v0", "$zero", "partners")
    a.nop()
    a.label("none")
    a.j(none)
    a.nop()
    a.label("partners")
    a.j(partners)
    a.nop()
    code = a.assemble()
    assert len(code) <= end - start
    write(start, code.ljust(end - start, b"\0"))
    back = Asm(test)
    back.j(a.labels()["gate"])
    back.lb("$v0", 0x239A - 0x23B2, "$s4")
    write(test, back.assemble().ljust(0x14, b"\0"))


# Decoded tiles stay in the RAM a pair leaves free (common/dsp/tilecache.S): one sector with a zero word, the key word and
# the code, read by the alternate directory's plan; the table of the cache lies below it and the ring starts at the
# loader's end of data (tl_dbg.end).  A battle load clears the key first.
CACHE = 0x801FD000
CACHE_CHECK = CACHE + 8 + 0x240                          # behind the cache's code
BOOTCLEAR = 0x800BE000                                  # clears the key at boot (common/bootclear.py); zero in the EXE
CACHE_ROOM = 0x6000                                     # free bytes a pair must leave: sector, table and a 16 KB ring


def cache_sector(syms):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common/dsp"))
    import tilecache

    code = tilecache.code(CACHE + 8, 0x8001B5B8, 0x80042774, syms["tl_dbg"] + 8)
    out = (struct.pack("<2I", 0, CACHE + 8) + code).ljust(CACHE_CHECK - CACHE, b"\0")
    assert len(out) == CACHE_CHECK - CACHE
    return (out + cache_check()).ljust(2048, b"\0")


def cache_check():
    """When a tile may be kept: the gate in the EX module's tail comes here while the key word is set"""
    a = Asm(CACHE_CHECK)
    a.lui("$t1", 0x8004)
    a.lw("$t9", 0x2774, "$t1")                          # scene 8 (fight), step 4 (running): the select and VS screens use
    a.lb("$t1", 0x21AD, "$t1")                          # the cache's RAM before the next load clears its key
    a.xori("$t9", "$t9", 8)
    a.lui("$t8", 4)
    a.bne("$t9", "$t8", "decode")
    a.addiu("$t9", "$zero", 1)                          # 1 = the game proper: the scene word stays 8 after some fights
    a.bne("$t1", "$t9", "decode")
    a.lui("$t1", 0x8007)
    a.lw("$t1", 0xA354, "$t1")                          # the 4 KB buffer of tiles from the CD or sound RAM: new pixels at
    a.nop()                                             # the same address
    a.subu("$t1", "$a0", "$t1")
    a.sltiu("$t1", "$t1", 4096 + 8)
    a.bne("$t1", "$zero", "decode")
    a.nop()
    a.blez("$a2", "decode")
    a.nop()
    a.j(CACHE + 8)
    a.nop()
    a.label("decode")
    a.j(0x8001B5B8)
    a.nop()
    return region.code(a.assemble(), CACHE_CHECK)


_frame_entry = None                                     # TAG OFF's directory (tools/tagoff.py): file table entry, the loader's symbols


def validate_frames(folder):
    """Reject missing or changed files before writing the disc."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent / "ap"))
    import offparts

    offparts.read(folder)


def prepare(folder, appended, lba, ent, syms, tiers, effects):
    global _frame_entry
    import tagoff

    _frame_entry = tagoff.prepare(folder, appended, lba, ent, syms, tiers, effects)[0], syms


def redirect(symbols, flag, read, write):
    """With TAG OFF the loader reads its own directory; a kept tile (tile cache) skips the decoder"""
    if not _frame_entry:
        return
    import expatch
    import tagoff

    tagoff.install(read, write)
    entry, syms = _frame_entry
    start = symbols["ex_end"]
    at = ((start + 36 + 3) & ~7) + 4                   # 4 mod 8, as the entries of the game's file table
    a = Asm(start)
    a.lui("$t3", (CACHE + 4 + 0x8000) >> 16)
    a.lui("$t0", (flag + 0x8000) >> 16)
    a.lbu("$t1", flag & 65535, "$t0")
    a.lui("$t2", (at + 0x8000) >> 16)
    a.beq("$t1", "$zero", "normal")
    a.sw("$zero", (CACHE + 4) & 65535, "$t3")            # no tile cache until this battle's plan reads it
    a.addiu("$a0", "$t2", at & 65535)
    a.label("normal")
    a.j(syms["dirload"])
    a.nop()
    code = a.assemble()
    assert start + len(code) <= at, (hex(start), len(code), hex(at))
    symbols["ex_end"] = at + 8
    write(start, code.ljust(at - start, b"\0") + entry)
    jal = lambda dst: struct.pack("<I", 0x0C000000 | (dst >> 2 & 0x3FFFFFF))
    site = syms["effhook"]
    off = read(site, 160).index(jal(syms["dirload"]))
    write(site + off, jal(start))
    stub = Asm(symbols["ex_end"])                       # every byte counts: the 8 MB image's EX module is larger
    stub.lui("$t8", (CACHE + 8 + 0x8000) >> 16)
    stub.lw("$t9", (CACHE + 4) & 65535, "$t8")
    stub.addiu("$t8", "$t8", (CACHE + 8) & 65535)
    stub.bne("$t9", "$t8", "decode")
    stub.nop()
    stub.j(CACHE_CHECK)
    stub.nop()
    stub.label("decode")
    stub.j(0x8001B5B8)
    stub.nop()
    assert read(0x8001B5B0, 4) == struct.pack("<I", 0x08006D6E)
    write(0x8001B5B0, struct.pack("<I", 0x08000000 | (symbols["ex_end"] >> 2 & 0x3FFFFFF)))
    write(symbols["ex_end"], stub.assemble())
    symbols["ex_end"] += stub.size()
    assert symbols["ex_end"] <= expatch.RDF_FIX
