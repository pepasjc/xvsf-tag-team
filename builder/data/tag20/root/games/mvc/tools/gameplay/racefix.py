"""Freezes of the fights and loads (#40), in every build (off with --noracefix).  EXE words in place, no free space used.  docs/CODESPACE.md.

1. Task stacks.  The game runs the fight in a second task.  0x80025214 gives its three task slots 512 bytes of stack
   each, below 0x801ff000: slot 0 is never started, slot 1 (the fight) ends at 0x801fee00, slot 2 (Onslaught's change of
   form) at 0x801fec00.  512 bytes are not enough: the music start at the round's beginning waits for the drive in
   CD_sync, whose callbacks run on the same stack, and the lowest word measured is 0x801febd8.  The stock game has
   nothing there.  The hack's sound swap code ends at 0x801febe0: its last instruction was replaced by a hardware counter
   value and the next voice stopped the console (exception 10 at 0x801febd8).  Slot 2's area overlaps the code too; the
   runs measured through Onslaught's change of form left it whole, moving the slot removes the overlap.
   RAM 0x801fee00-0x801ff800 is free (the main stack's lowest word is 0x801ffa30), so the slots get 1 KB each below
   0x801ff800: fight 0x801ff000-0x801ff400, change of form 0x801fec00-0x801ff000.

2. Draw lists.  0x8002b498 clears and rebuilds the GPU primitive pool at the start of every round.  A rematch (START after
   the fight) comes here in the frame after the last picture was sent, because the hack no longer reads the stage from
   the disc again.  The GPU was still drawing: it followed a cleared link into the kernel and never became ready again
   (loop at 0x80013980; always on stage 1 in VERSUS).  The function waits with DrawSync(0) first.  Room: the rounding of
   the ordering table's size handled negative numbers, which do not occur (3 words).

3. File reads.  RD (0x80024684) takes libcd's data-ready callback out and then reads until CdReadSync does not say -1.
   When libcd gave up because no sector came for 20 s, its own callback is still installed, and the next CdRead keeps it
   as the one to put back at its end.  It stays installed with no sectors to read, and the next data sector makes it
   pause the drive.  The loop now goes back to the call that takes the callback out."""
import os, struct
HERE = os.path.dirname(os.path.abspath(__file__))
STOCK_EXE = os.path.join(HERE, "..", "..", "disc", "SLUS_010.59")
DRAWSYNC, POOLBASE, OTCLEAR, OTSIZE = 0x80011864, 0x80020af8, 0x800208c0, 0x8009e184


def jal_(t): return 0x0C000000 | (t >> 2 & 0x03FFFFFF)
def j_(t): return 0x08000000 | (t >> 2 & 0x03FFFFFF)


STACKS = [(0x80025234, 0x3631F000, 0x3631F800),         # ori s1,s1,0xf000 -> 0xf800: end of slot 0
          (0x80025264, 0x2631FE00, 0x2631FC00)]         # addiu s1,s1,-512 -> -1024
POOL_AT = 0x8002b4ac
POOL_OLD = [0xAFB00010, jal_(POOLBASE), 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, jal_(OTCLEAR),
            0x24050046, j_(0x8002b4f8), 0x24020578, jal_(OTSIZE), 0, 0x~~~~~~~~, 0x~~~~~~~~, jal_(OTCLEAR), 0x~~~~~~~~,
            0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~]
POOL_NEW = [0xAFB00010,                                 # sw s0,16(sp)            (0x8002b4a4 lui v0,0x8008 stays, unused)
            jal_(DRAWSYNC), 0x00002021,                 # DrawSync(0)
            0x3C028008,                                 # lui v0,0x8008
            jal_(POOLBASE), 0xAC518A54,                 # sw s1,-0x75ac(v0)       from here on as before
            0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~,         # the mode, 3 = TRAINING
            0x~~~~~~~~, 0x~~~~~~~~,                     # beq v1,v0 ; move a0,s1
            jal_(OTCLEAR), 0x24050046,
            j_(0x8002b504), 0x24020578,                 # li v0,1400
            jal_(OTSIZE), 0, 0x~~~~~~~~, 0x~~~~~~~~, jal_(OTCLEAR), 0x~~~~~~~~,
            0x~~~~~~~~,                                 # li v0,0
            0x000210C3]                                 # sra v0,v0,3


RD_AGAIN = [(0x80024784, 0x1062FFD1, 0x1062FFCB)]       # beq v1,v0: 0x800246cc -> 0x800246b4 (a0 is set again there)


def exe_patches():
    x = open(STOCK_EXE, "rb").read(); t = struct.unpack_from("<I", x, 0x18)[0]
    old = lambda a: struct.unpack_from("<I", x, 0x800 + a - t)[0]
    out = []
    for a, o, n in STACKS + RD_AGAIN + [(POOL_AT + 4 * i, o, n) for i, (o, n) in enumerate(zip(POOL_OLD, POOL_NEW))]:
        assert old(a) == o, "racefix: 0x%08x is %08x, not the stock %08x" % (a, old(a), o)
        out.append((a, struct.pack("<I", n)))
    assert len(POOL_OLD) == len(POOL_NEW)
    return out


if __name__ == "__main__":
    for a, d in exe_patches(): print("%08x %s" % (a, d[::-1].hex()))
