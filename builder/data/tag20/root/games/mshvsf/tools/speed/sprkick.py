"""MSHvSF: finished sprites go to the GPU while the CPU builds the rest (the XvSF side is tools/speed/sprkick.py).

The game links the sprites of a frame into list 0 and sends it after the last object.  In the heavy frames of a team
super the GPU stands idle meanwhile and the CPU waits about 50 lines for the drawing afterwards.  Here the routine that
links a finished object (0x80083c84) sends list 0 when the GPU has nothing left to do; later objects start a new list.
Lists are sent in the order they were built, so the drawing order stays the same.

FLUSH 0x80083e58 (send list a0 and empty it) is rewritten in fewer words; KICK, ARM and the flag use the rest of it.
The flag is set only while the main loop's sprite list 0x80048e1c runs: menus and the per-player lists are as before.
ARM stores the main loop's counter s0, which is 4 there.  Every FLUSH clears the flag, KICK enters behind that.

    patches(read) -> [(address, bytes)]    read(address, n) = stock executable
Test: tests/test_unit_mshkick.py, tests/test_scenario_mshkick.py"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FLUSH, FLUSH_END = 0x80083E58, 0x80083F08
FLAG = FLUSH_END - 4
LINK_EXIT = 0x80083D30                              # lw ra / addiu sp / jr ra / nop at the end of 0x80083c84
SPRITES, SPLIST = 0x80020BC0, 0x80048E1C            # the main loop's jal of the sprite list
STOCK = {LINK_EXIT: (0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0), SPRITES: (0x0C000000 | SPLIST >> 2 & 0x3FFFFFF, 0)}
FLUSH_HEAD = (0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~)   # first words of the stock FLUSH

SOURCE = """
        .set    noreorder
        .set    noat
        .text
flush:  sll     $a0, $a0, 2
        lui     $v1, 0x8008
        sw      $zero, FLAG($v1)
send:   addu    $v1, $v1, $a0
        lw      $a1, 0x7de0($v1)                /* tail */
        lw      $a0, 0x7d28($v1)                /* head */
        beqz    $a1, 1f
        lui     $v0, 0x00ff
        lw      $a2, 0($a1)
        ori     $v0, $v0, 0xffff
        or      $a2, $a2, $v0
        sw      $a2, 0($a1)
1:      sw      $zero, 0x7de0($v1)
        beqz    $a0, out
        sw      $zero, 0x7d28($v1)
        j       0x800111d8                      /* DrawOTag */
        nop
kick:   lui     $v1, 0x8008
        lw      $v0, FLAG($v1)
        lui     $t1, 0x8002
        beqz    $v0, out
        lw      $v0, -0x2e04($t1)               /* libgpu queue empty, */
        lw      $a0, -0x2e00($t1)
        lui     $t1, 0x1f80
        bne     $v0, $a0, out
        lw      $v0, 0x10a8($t1)                /* DMA 2 idle, */
        lui     $a0, 0x0100
        and     $v0, $v0, $a0
        bnez    $v0, out
        lw      $v0, 0x1814($t1)                /* GPU done */
        lui     $a0, 0x0400
        and     $v0, $v0, $a0
        bnez    $v0, send
        move    $a0, $zero
out:    jr      $ra
        nop
arm:    lui     $t1, 0x8008
        j       0x80048e1c
        sw      $s0, FLAG($t1)
"""


def build():
    """-> code of FLUSH_END - FLUSH bytes, {name: address}"""
    sys.path.insert(0, os.path.join(HERE, *[".."] * 4, "tools", "speed", "frame")); sys.path.append(os.path.join(HERE, *[".."] * 4, "tools"))
    from gas import gas
    import region
    source = SOURCE.replace("send:   addu", "send:   lui     $v1, 0x8008\n        addu") if region.PORT else SOURCE     # (a region build: flag and lists have other upper halves)
    code, sym = gas(source, FLUSH, dict(FLAG=FLAG & 0xFFFF))
    assert len(code) % 4 == 0 and FLUSH + len(code) <= FLAG, len(code)
    return code + bytes(FLUSH_END - FLUSH - len(code)), sym


def patches(read):
    words = lambda at, n: struct.unpack("<%dI" % n, read(at, 4 * n))
    for at, want in STOCK.items():
        assert words(at, len(want)) == want, "%08x is not stock" % at
    assert words(FLUSH, 3) == FLUSH_HEAD, "FLUSH is not stock"
    code, sym = build()
    jump = lambda op, to: op << 26 | to >> 2 & 0x3FFFFFF
    return [(FLUSH, code), (SPRITES, struct.pack("<I", jump(3, sym["arm"]))),
            (LINK_EXIT, struct.pack("<4I", 0x8FBF0010, jump(2, sym["kick"]), 0x27BD0018, 0))]
