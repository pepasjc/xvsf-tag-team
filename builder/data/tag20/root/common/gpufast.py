"""MvC, MSHvSF: libgpu LoadImage / MoveImage start at once when the GPU queue is empty.

The sprite path uploads every tile with LoadImage and copies it to / from the VRAM tile cache with MoveImage.  Stock
libgpu sends each call through the debug RECT check, _addque2 (VSync(-1) for the time-out, interrupt mask, queue
test) and _dws (a second time-out, clipping, a pointer reload per register), about 1,500 cycles for a small tile.
Here the same GPU commands go out directly when
    the queue is empty, no DrawSync callback is set, and DMA 2 is idle or finishing a small image (<= 1,024 words);
every other case (draw list still being sent, queued work, a rect outside 1..1024 x 1..512, GPU not ready) takes
the stock _addque2 with the stock arguments.  The debug check (graph debug level 0 in the game: no effect) is a
plain return, its body and the two wrappers hold the new code.

    patches(game) -> [(ram address, bytes)];  check_stock(game, exe)
(XvSF replaced the whole queue and the upload loops in 1.1: tools/speed/frame/src/gpuq*.S, tools/speed/upload/.)"""
import hashlib, os, sys, struct
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "tools", "speed", "frame")]
from gas import gas

# the debug RECT check, LoadImage, StoreImage, MoveImage, the end of MoveImage; libgpu's data against MvC's; sha1 of
# the bytes this replaces (US executables)
GAMES = dict(mvc=(0x800118cc, 0, "531f3f465903947d720e807743643041d0f1948a"),
             mshvsf=(0x80010c4c, -4560, "d063b19acdac98cae6c096380a3f5efa6f1932b0"))
CHKLEN, LOAD, STORE, MOVE, MOVE_END = 0x11c, 0x244, 0x2a4, 0x304, 0x3bc      # from the check


def ranges(game):
    chk = GAMES[game][0]
    return [(chk, chk + CHKLEN), (chk + LOAD, chk + MOVE_END)]


SRC = r"""
        .equ DRV, LIB -7524                 # driver table pointer; all below lui 0x8002
        .equ CB, LIB -7504                  # DrawSync callback
        .equ BUSYF, LIB -7508               # "GPU was used" flag (stock _addque2 sets it on every call)
        .equ QW, LIB -7220
        .equ QR, LIB -7216
        .equ PRIM, LIB -7356                # MoveImage's static primitive (+0 source)
chk:    jr    $ra
        nop
# acq: v0 = 1: interrupts masked (t4 = old mask), GPU idle and ready, t1 = 0x1f800000; v0 = 0: use the stock queue
acq:    lui   $t1, 0x1f80
        lui   $t0, 0x8002
        lhu   $t4, 0x1074($t1)
        lw    $t2, CB($t0)
        sh    $zero, 0x1074($t1)
        lw    $v0, QW($t0)
        lw    $v1, QR($t0)
        bnez  $t2, no
        lui   $t5, 0x0100
        bne   $v0, $v1, no
1:      lw    $v0, 0x10a8($t1)
        lw    $t2, 0x10a4($t1)
        and   $v1, $v0, $t5
        beqz  $v1, 2f
        andi  $v0, $v0, 0x200           # image transfer (a draw list has 0x400)?
        beqz  $v0, no
        srl   $t2, $t2, 22              # 64 blocks or more
        beqz  $t2, 1b
        nop
no:     sh    $t4, 0x1074($t1)
        jr    $ra
        move  $v0, $zero
2:      lui   $t5, 0x0400
        lui   $t6, 1
3:      lw    $v0, 0x1814($t1)
        beqz  $t6, no
        and   $v0, $v0, $t5
        beqz  $v0, 3b
        addiu $t6, $t6, -1
        sw    $t5, 0x1814($t1)          # GP1(04): DMA off
        li    $v0, 1
        jr    $ra
        sw    $v0, BUSYF($t0)
load2:  sw    $v1, 0x1810($t1)          # x, y
        lw    $v1, 4($a0)
        mflo  $t2
        sw    $v1, 0x1810($t1)
        addiu $t2, $t2, 1
        srl   $t3, $t2, 1
        andi  $t3, $t3, 15
        beqz  $t3, 2f
        srl   $t2, $t2, 5
1:      lw    $v0, 0($a1)
        addiu $a1, $a1, 4
        addiu $t3, $t3, -1
        bnez  $t3, 1b
        sw    $v0, 0x1810($t1)
2:      beqz  $t2, 3f
        ori   $v0, $t5, 2
        sw    $v0, 0x1814($t1)
        sw    $a1, 0x10a0($t1)
        sll   $t2, $t2, 16
        ori   $t2, $t2, 16
        sw    $t2, 0x10a4($t1)
        lui   $v0, 0x0100
        ori   $v0, $v0, 0x201
        sw    $v0, 0x10a8($t1)
3:      sh    $t4, 0x1074($t1)
        jr    $ra
        move  $v0, $zero
chkend:
        .org  LOAD
load:   lhu   $a2, 4($a0)
        lhu   $a3, 6($a0)
        addiu $v0, $a2, -1
        sltiu $v0, $v0, 1024
        addiu $v1, $a3, -1
        beqz  $v0, stk
        sltiu $v1, $v1, 512
        beqz  $v1, stk
        move  $t9, $ra
        bal   acq
        mult  $a2, $a3
        beqz  $v0, stk
        move  $ra, $t9
        lui   $v0, 0x0100
        sw    $v0, 0x1810($t1)
        lw    $v1, 0($a0)
        lui   $v0, 0xa000
        b     load2
        sw    $v0, 0x1810($t1)
stk:    b     stkq
        addiu $t0, $zero, 32
        .org  STORE
store:  addiu $t0, $zero, 28
stkq:   move  $a3, $a1
        move  $a1, $a0
        addiu $a2, $zero, 8
        lui   $v0, 0x8002
        lw    $v0, DRV($v0)
        nop
        addu  $t0, $t0, $v0
        lw    $v0, 8($v0)
        lw    $a0, 0($t0)
        jr    $v0
        nop
        .org  MOVE
move:   lh    $a3, 4($a0)
        lh    $v1, 6($a0)
        beqz  $a3, bad
        move  $t9, $ra
        beqz  $v1, bad
        sll   $a2, $a2, 16
        andi  $a1, $a1, 0xffff
        bal   acq
        or    $a2, $a2, $a1             # destination
        move  $ra, $t9
        lui   $a3, 0x8002
        lw    $t2, 0($a0)
        lw    $t3, 4($a0)
        beqz  $v0, mstk
        lui   $v0, 0x8000
        sw    $v0, 0x1810($t1)
        sw    $t2, 0x1810($t1)
        sw    $a2, 0x1810($t1)
        sw    $t3, 0x1810($t1)
        sh    $t4, 0x1074($t1)
        jr    $ra
        move  $v0, $zero
mstk:   sw    $t2, PRIM($a3)
        sw    $a2, PRIM+4($a3)
        sw    $t3, PRIM+8($a3)
        addiu $a1, $a3, PRIM-8
        lw    $a3, DRV($a3)
        addiu $a2, $zero, 20
        lw    $a0, 24($a3)
        lw    $v0, 8($a3)
        move  $a3, $zero
        jr    $v0
        nop
bad:    jr    $ra
        addiu $v0, $zero, -1
moveend:
"""


def check_stock(game, exe):
    base = struct.unpack_from("<I", exe, 0x18)[0]
    old = b"".join(exe[0x800 + a - base:0x800 + b - base] for a, b in ranges(game))
    assert hashlib.sha1(old).hexdigest() == GAMES[game][2], "%s: libgpu LoadImage / MoveImage are not the stock code" % game


def patches(game):
    chk, lib = GAMES[game][:2]
    code, sy = gas(SRC.replace("LIB", "%d + " % lib), chk, dict(LOAD=LOAD, STORE=STORE, MOVE=MOVE))
    at = {n: sy[n] - chk for n in ("load", "store", "move", "chkend", "moveend")}
    assert (at["load"], at["store"], at["move"]) == (LOAD, STORE, MOVE)
    assert at["chkend"] <= CHKLEN and at["moveend"] <= MOVE_END, at
    return [(chk, code[:at["chkend"]]), (chk + LOAD, code[LOAD:])]


if __name__ == "__main__":
    for g in GAMES:
        print(g, [(hex(a), len(b)) for a, b in patches(g)])
