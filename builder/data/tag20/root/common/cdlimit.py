"""A lost answer of the drive holds a game for one second (a lost seek: four) at most (libcd's CD_sync and CD_cw, all three games).

Stock libcd gives a command 960 vblanks (16 s), counted from every call of CdSync anew.  The music driver asks once per frame
(CdSync(1)), so a command whose end never arrives is never given up: the music stays silent, and the next command the game
sends (the music's stop before a load, the theme of a fighter who comes in after a KO) waits in CdSync(0) with the picture
standing still, 16 s per try and several tries.  Here
    CD_sync counts from the first call that saw the running command unfinished.  A limit per command: 60 vblanks,
            240 for the two seeks, 960 for those that start or stop the motor, reset the drive or read the TOC.  Past it:
            CD_flush, which clears the controller's flags and calls the command done, and the caller gets -1 as before.
            Without vblanks (inside an interrupt) a count of the polls ends it.  The debug text it printed made the room.
    CD_cw   waits 60 vblanks for the first answer to a command it has sent.

    patches(game) -> [(ram address, bytes)];  check_stock(game, exe)
The Japanese discs have the same libcd (tools/regionfinish.py carries the patch over)."""
import hashlib, os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "tools", "speed", "frame")]
from gas import gas

# body: CD_sync's loop behind its first VSync(-1), up to the call behind the time limit; out: its end (v0 = result);
# issue: `addiu v0, v0, 960` of CD_cw's own wait; status: the last interrupt; com: the last command; polls: the count of the polls
GAMES = dict(
    xvsf=dict(body=(0x800134BC, 0x8001357C), out=0x8001369C, issue=0x80013B64, status=0x80022460, com=0x800221A1, polls=0x80023064,
              flush=0x80013E38, sha="5ea93fb2c081728d36c67e4a74e3d9e7d0ce20d6"),
    mshvsf=dict(body=(0x800156FC, 0x800157B4), out=0x800158C4, issue=0x80015D80, status=0x8001E748, com=0x8001E489, polls=0x80020454,
                flush=0x80016050, sha="75c7347c7fc65ae8363ce4b50a276f3bed381ce7"),
    mvc=dict(body=(0x8001540C, 0x800154C4), out=0x800155D4, issue=0x80015A90, status=0x8001E768, com=0x8001E4A9, polls=0x800204A4,
             flush=0x80015D60, sha="0f30354fa87aed9f9f732e2e3bc7c341b0d03df3"))
LIMIT, SEEK, LONG, ISSUE = 60, 240, 960, 60
MASK = lambda *c: sum(1 << k for k in c)
SLOW = MASK(0x07, 0x08, 0x0A, 0x12, 0x1A, 0x1E)         # motor on, stop, reset, session, disc check, TOC

# s2 = &status in all three; v0 = VSync(-1).  The word `since` is the vblank count of the first call that saw the command
# unfinished, 0: none runs.  (A new command goes out only after a CD_sync(0) that saw the last one done or gave it up.)
SRC = r"""
body:   lbu   $v1, 0($s2)
        lui   $a1, %hi(since)
        lw    $a2, %lo(since)($a1)
        addiu $a0, $zero, 2
        move  $a3, $zero
        beq   $v1, $a0, keep            # done
        addiu $a0, $zero, 5
        beq   $v1, $a0, keep            # done, with an error
        nop
        bnez  $a2, run
        move  $a3, $a2
        b     keep
        ori   $a3, $v0, 1
run:    subu  $a2, $v0, $a2
        lui   $a0, %hi(COM)
        lbu   $a0, %lo(COM)($a0)
        lui   $v1, SLOW >> 16
        ori   $v1, $v1, SLOW & 0xffff
        srlv  $v1, $v1, $a0
        andi  $v1, $v1, 1
        bnez  $v1, cmp
        addiu $v0, $zero, LONG
        addiu $a0, $a0, -0x15           # the seeks
        sltiu $a0, $a0, 2
        bnez  $a0, cmp
        addiu $v0, $zero, SEEK
        addiu $v0, $zero, LIMIT
cmp:    lui   $t0, %hi(POLLS)
        lw    $v1, %lo(POLLS)($t0)
        slt   $a2, $a2, $v0
        addiu $v1, $v1, 1
        sw    $v1, %lo(POLLS)($t0)
        beqz  $a2, late
        sll   $v0, $v0, 12              # 4,096 polls take about a vblank
        slt   $v0, $v1, $v0
        bnez  $v0, keep
        nop
late:   jal   FLUSH
        sw    $zero, %lo(since)($a1)
        j     OUT
        addiu $v0, $zero, -1
keep:   j     end
        sw    $a3, %lo(since)($a1)
since:  .word 0
        .align 2
bodyend:
"""


def _stock(game, exe):
    base, g = struct.unpack_from("<I", exe, 0x18)[0], GAMES[game]
    return b"".join(exe[0x800 + a - base:0x800 + b - base] for a, b in (g["body"], (g["issue"], g["issue"] + 4)))


def check_stock(game, exe):
    assert hashlib.sha1(_stock(game, exe)).hexdigest() == GAMES[game]["sha"], "%s: libcd's CD_sync is not the stock code" % game


def patches(game):
    g = GAMES[game]
    org, end = g["body"]
    code, sy = gas(SRC, org, dict(end=end, OUT=g["out"], FLUSH=g["flush"], COM=g["com"], POLLS=g["polls"], LIMIT=LIMIT, SEEK=SEEK, LONG=LONG, SLOW=SLOW))
    code = code[:sy["bodyend"] - org]
    assert len(code) <= end - org, "CD_sync: %d bytes too many" % (len(code) - (end - org))
    return [(org, code + bytes(end - org - len(code))), (g["issue"], struct.pack("<I", 0x24420000 | ISSUE))]


if __name__ == "__main__":
    for name in GAMES: print(name, [(hex(a), len(b)) for a, b in patches(name)])
