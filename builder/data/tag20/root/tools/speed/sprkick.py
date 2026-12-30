"""XvSF: the sprites of a frame go to the GPU while the CPU still builds the rest.

The game links every sprite of a frame into one list and sends it when the last one is built. In heavy frames the GPU
then stands idle for 95 to 130 lines and the CPU waits 50 to 70 lines for the drawing afterwards. Here the quad builder
0x80056340 closes the list and sends it when it holds MINQ quads or more and the GPU has nothing left to do; later quads
start a new list. A quad is built after its tile was uploaded, so everything a sent list needs is in VRAM.

Objects with +0x76 = 1 go into a second list (0x80057a70), sent as soon as the object is built, so they always lie
behind the first one: a frame that has one keeps the old order. Menus and some effects draw sprites outside the sprite
list, partly into the second list; early sending is on only while the sprite list 0x8002e6bc runs. The game's rest of the list (0x80057ad8) is unchanged.

    install(read, write)   on the finished executable of a 2 MB or 8 MB build
Test: tests/test_scenario_sprkick.py"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MINQ = 4
KICK, KICK_END = 0x80018E94, 0x80018F20             # end of frame.py's REGION_Q3; 0x80018e90 is a delay slot
DATA, DATA_END = 0x800592A0, 0x800592E8             # end of upload.py's helpers before the stock 0x800592e8
SCAN, SCAN_END = 0x8005B32C, 0x8005B3AC             # 0x8005b328 is a delay slot; end of the old sprite draw 0x80059e60, left empty by speed15/s15.py (--dq)
EXIT = 0x800566BC                                   # jr ra / sw v0, 0x70(a1) at the end of the quad builder
LAYER, SPLIST = 0x8002887C, 0x8002E6BC              # the layer dispatcher's jal of the sprite list
# count of objects and end of the pointer array of the six lists the sprite list walks (frame/src/splist.S, 0x8002e924)
LISTS = ((0x80041E10, 0x800427D8), (0x80041DE8, 0x80042770), (0x80041DE6, 0x80042730), (0x80041DE4, 0x800426C0),
         (0x8004C2AC, 0x80043C88), (0x800420CC, 0x8004C568))
COUNT = DATA + 8 * len(LISTS)

SOURCE = """
        .set    noreorder
        .set    noat
        .equ    HEAD, 0x8005c758
        .equ    TAIL, 0x8005cf70
        .text
"""
KICK_S = SOURCE + """
        lui     $t0, %hi(COUNT)
        lw      $v0, %lo(COUNT)($t0)
        lui     $t1, 0x8002
        addiu   $v0, $v0, 1
        slti    $v1, $v0, MINQ
        bnez    $v1, out
        sw      $v0, %lo(COUNT)($t0)
        lw      $v0, 0x2628($t1)                /* libgpu queue empty, */
        lw      $v1, 0x262c($t1)
        lui     $t1, 0x1f80
        bne     $v0, $v1, out
        lw      $v0, 0x10a8($t1)                /* DMA 2 idle, */
        lui     $v1, 0x0100
        and     $v0, $v0, $v1
        bnez    $v0, out
        lw      $v0, 0x1814($t1)                /* GPU done */
        lui     $v1, 0x0400
        and     $v0, $v0, $v1
        beqz    $v0, out
        lui     $a1, %hi(TAIL)
        lw      $a0, %lo(TAIL)($a1)
        lui     $v1, 0x00ff
        beqz    $a0, out                        /* never an empty list: DrawOTag(0) hangs the GPU */
        ori     $v1, $v1, 0xffff
        lw      $v0, 0($a0)
        sw      $zero, %lo(TAIL)($a1)
        or      $v0, $v0, $v1
        sw      $v0, 0($a0)
        lui     $a1, %hi(HEAD)
        lw      $a0, %lo(HEAD)($a1)
        sw      $zero, %lo(HEAD)($a1)
        j       0x80016a54                      /* DrawOTag, returns to the quad builder's caller */
        sw      $zero, %lo(COUNT)($t0)
out:    jr      $ra
        nop
"""
SCAN_S = SOURCE + """
        addiu   $sp, $sp, -0x18
        sw      $ra, 0x10($sp)
        lui     $t0, %hi(COUNT)
        lui     $a3, %hi(LISTS)
        addiu   $a3, $a3, %lo(LISTS)
        addiu   $t2, $a3, NLISTS * 8
        sw      $zero, %lo(COUNT)($t0)
1:      lw      $a0, 0($a3)
        lw      $a1, 4($a3)
        lh      $a0, 0($a0)
        addiu   $a3, $a3, 8
2:      blez    $a0, 3f
        addiu   $a1, $a1, -4
        lw      $v0, 0($a1)
        addiu   $a0, $a0, -1
        lbu     $v0, 0x76($v0)
        ori     $v1, $zero, 1
        bne     $v0, $v1, 2b
        lui     $v0, 0x8000                     /* far below MINQ for the whole frame */
        b       4f
        sw      $v0, %lo(COUNT)($t0)
3:      bne     $a3, $t2, 1b
        nop
4:      jal     SPLIST
        nop
        lw      $ra, 0x10($sp)
        lui     $t0, %hi(COUNT)
        lui     $v0, 0x8000                     /* sprites drawn outside the list are never sent early */
        sw      $v0, %lo(COUNT)($t0)
        jr      $ra
        addiu   $sp, $sp, 0x18
"""


def build(minq=MINQ):
    """-> [(address, bytes)]"""
    sys.path.insert(0, os.path.join(HERE, "frame"))
    import hazard
    from gas import gas
    defs = dict(COUNT=COUNT, LISTS=DATA, NLISTS=len(LISTS), MINQ=minq, SPLIST=SPLIST)
    out = [(DATA, b"".join(struct.pack("<2I", *x) for x in LISTS) + struct.pack("<I", 1 << 31))]
    for at, end, text in ((KICK, KICK_END, KICK_S), (SCAN, SCAN_END, SCAN_S)):
        code = gas(text, at, defs)[0].rstrip(b"\0")
        code += bytes(-len(code) % 4 + 4)                       # the last delay slot is a nop
        assert at + len(code) <= end, "%08x: %d bytes" % (at, len(code))
        assert not hazard.hazards(code, at), hazard.hazards(code, at)
        out.append((at, code))
    assert DATA + len(out[0][1]) <= DATA_END
    return out


def is_branch(word):
    op = word >> 26
    return op in (1, 2, 3, 4, 5, 6, 7) or op == 0 and word & 0x3F in (8, 9)


def install(read, write, minq=MINQ):
    jump = lambda op, to: struct.pack("<I", op << 26 | to >> 2 & 0x3FFFFFF)
    for at, end in ((KICK, KICK_END), (DATA, DATA_END), (SCAN, SCAN_END)):
        assert read(at, end - at) == bytes(end - at), "%08x is in use" % at
        assert not is_branch(struct.unpack("<I", read(at - 4, 4))[0]), "%08x is the delay slot of the code before it" % at
    assert read(EXIT, 8) == struct.pack("<2I", 0x03E00008, 0xACA20070), "quad builder's exit"
    assert read(LAYER, 4) == jump(3, SPLIST), "sprite list call"
    out = build(minq) + [(EXIT, jump(2, KICK)), (LAYER, jump(3, SCAN))]
    for at, data in out:
        write(at, data)
    return out
