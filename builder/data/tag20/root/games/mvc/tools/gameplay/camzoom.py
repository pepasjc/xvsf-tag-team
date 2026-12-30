"""CAMERA ZOOM row of EX OPTIONS (Marvel vs. Capcom, mktag.py --tagopt; default OFF).

The disc zooms the camera on throws and strong hits: 0x80023438(obj, type) makes the request, 0x80023750 runs in every pass
and moves the camera while a request is open (byte 0x800255d6 != -1), 0x80023594 tells it when to stop.

    0x80035fe0  `jal 0x80023438` (a1 = 1)  every normal throw: 15 passes at a fixed scale
    0x800512c0  `jal 0x80023438` (a1 = 0)  hit reaction in a combo (+0x138, the hits so far, is not 0) of a move with the property
                                           0x40, for example a launcher: 27 passes after the last hit, the scale grows with the hits

TEAM VERSUS has code at 0x80023438.  The two calls go to REQ here, which returns at once when the row is OFF.  REQ is the
disc's request with the row in front.  Its room comes from 0x80023594, which is written shorter in its own place: the same
tests in the same order of importance, the same words in RAM and the same return values (0 go on, 1 to 5 the reason to stop;
0x80023750 keeps it at 0x8002878c).  tests/test_unit_mvc_camzoom.py runs both against the disc's code.

Reason 4 / 5 comes from the drawn picture (0x800915c4: no part of the figure is on the screen), so with ARCADE FRAMES ON the zoom of
a strong hit can end a few passes earlier or later than on the disc.  With ARCADE FRAMES OFF it ends in the same pass.
"""
import os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
CHECK, END = 0x80023594, 0x80023750
STOCK_REQ = 0x80023438
SITES = (0x80035fe0, 0x800512c0)
BYTE = 0x8001176a                                    # optrows.BYTES["CAMERA ZOOM"]: 0 OFF, 1 ON

SRC = r"""
/* -> v0: 0 = the zoom goes on, 1 time over (or the game stands still), 2 a team attack, 3 both are in the air, 4 / 5 the figure of side 1 / 2 is off the screen */
check:  lui   $t0, 0x8008
        lbu   $v0, -0x4223($t0)             /* 0x8007bddd */
        lb    $t1, -0x48be($t0)             /* 0x8007b742 */
        bnez  $v0, 9f
        addiu $v0, $zero, 1
        addiu $t1, $t1, 1
        bnez  $t1, 9f
        move  $v0, $zero
        lui   $t2, 0x8002
        lb    $t3, 0x55d6($t2)              /* type */
        lbu   $t5, 0x55d4($t2)              /* passes left */
        addiu $t4, $zero, 1
        bne   $t3, $t4, 1f
        addiu $t5, $t5, -1
        sb    $t5, 0x55d4($t2)              /* a throw: only the time counts */
        sll   $v0, $t5, 24
        jr    $ra
        srl   $v0, $v0, 31
1:      lui   $t3, 0x8003
        lw    $a1, -0x7878($t3)             /* the victim */
        lb    $t4, -0x787c($t3)             /* hits in the pass before */
        lh    $t6, 0x138($a1)
        lbu   $t8, 0x138($a1)
        lbu   $t7, -0x7872($t3)             /* time of a hit */
        beq   $t6, $t4, 2f
        sb    $t8, -0x787c($t3)
        addiu $t5, $t7, -1                  /* hit again: the time starts over, the zoom follows the hits */
        sb    $t8, 0x55d5($t2)
2:      sb    $t5, 0x55d4($t2)
        sll   $v0, $t5, 24
        srl   $v0, $v0, 31
        lb    $t4, 0x55d7($t2)
        lb    $t5, 0x55da($t2)
        lbu   $t9, -0x7873($t3)
        and   $t4, $t4, $t5
        addiu $t4, $t4, 1
        beqz  $t4, 3f                       /* both -1: no team attack */
        lh    $t4, 0x10($a1)
        addiu $v0, $zero, 2
3:      lh    $t5, 0x2e8($a1)
        bnez  $t9, 4f
        slt   $t4, $t4, $t5
        beqz  $t4, 5f
        addiu $t9, $zero, 1
        sb    $t9, -0x7873($t3)
4:      lw    $t4, -0x4738($t0)             /* 0x8007b8c8, 0x8007b8d0: the fighters on point */
        lw    $t5, -0x4730($t0)
        lh    $t6, 0x10($t4)
        lh    $t7, 0x2e8($t4)
        lh    $t8, 0x10($t5)
        lh    $t9, 0x2e8($t5)
        slt   $t6, $t6, $t7
        slt   $t8, $t8, $t9
        and   $t6, $t6, $t8
        bnez  $t6, 5f
        nop
        addiu $v0, $zero, 3
5:      lui   $t1, 0x8009
        lw    $t4, 0x2af8($t1)
        lw    $t5, 0x2afc($t1)
        beqz  $t4, 6f
        nop
        addiu $v0, $zero, 4
6:      beqz  $t5, 9f
        nop
        addiu $v0, $zero, 5
9:      jr    $ra
        nop

/* a0 = the victim, a1 = 1 throw, 0 strong hit */
req:    lui   $t0, 0x8001
        lbu   $t0, %lo(BYTE)($t0)           /* CAMERA ZOOM */
        lui   $t1, 0x8008
        beqz  $t0, 9b
        lb    $t2, -0x48e0($t1)             /* 0x8007b720: OPTION, DYNAMIC MODE */
        lui   $t0, 0x8002
        beqz  $t2, 9b
        lb    $t2, 0x55d7($t0)
        lb    $t3, 0x55da($t0)
        lh    $t4, -0x4122($t1)             /* fighter of side 1; Onslaught's first form only with the byte below set */
        and   $t2, $t2, $t3
        addiu $t2, $t2, 1
        bnez  $t2, 9b                       /* a team attack runs */
        lb    $t3, -0x368e($t1)
        addiu $t4, $t4, -0x22
        lh    $t5, -0x3d12($t1)             /* side 2 */
        bnez  $t4, 1f
        addiu $t4, $t5, -0x22
        beqz  $t3, 9b
1:      lb    $t2, -0x47d8($t1)             /* 0x8007b828: phase of the battle */
        bnez  $t4, 2f
        lb    $t3, -0x3286($t1)
        nop
        beqz  $t3, 9b
2:      slti  $t2, $t2, 12
        beqz  $t2, 9b
        lui   $t2, 0x8003
        lbu   $t4, 0x138($a0)
        sb    $zero, 0x55d5($t0)
        sb    $a1, 0x55d6($t0)
        sb    $zero, -0x787c($t2)
        sw    $a0, -0x7878($t2)
        sb    $zero, -0x7873($t2)
        bnez  $a1, 3f
        addiu $t3, $zero, 15
        addiu $t3, $zero, 27
        sb    $t4, -0x787b($t2)             /* hits at the start */
        sb    $t3, -0x7872($t2)
        jr    $ra
        sb    $t3, 0x55d4($t0)
3:      sb    $t3, -0x7872($t2)
        j     0x80085778                    /* the sound of a throw */
        sb    $t3, 0x55d4($t0)
"""


def build():
    """-> (code, symbols): CHECK .. END"""
    sys.path[:0] = [os.path.join(ROOT, "tools", "speed", "frame")]
    from gas import gas
    import hazard
    code, sym = gas(SRC, CHECK, dict(BYTE=BYTE))
    assert CHECK + len(code) <= END, "camera zoom: %d bytes, room for %d" % (len(code), END - CHECK)
    bad = hazard.hazards(code, CHECK)
    assert not bad, bad
    return code, sym


def patches():
    """[(address, bytes)] for the executable"""
    code, sym = build()
    jal = struct.pack("<I", 0x0C000000 | sym["req"] >> 2 & 0x3FFFFFF)
    return [(CHECK, code)] + [(a, jal) for a in SITES]


def check_orig(read32):
    import hashlib
    for a in SITES:
        assert read32(a) == 0x0C000000 | STOCK_REQ >> 2 & 0x3FFFFFF, "camera zoom: %08x is not stock" % a
    stock = b"".join(struct.pack("<I", read32(a)) for a in range(CHECK, END, 4))
    assert hashlib.sha1(stock).hexdigest() == STOCK_SHA1, "camera zoom: 0x80023594 is not the disc's code"


STOCK_SHA1 = "a10dbd34382afb567d182030b0acdfd5b41ed021"
