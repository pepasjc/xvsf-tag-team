"""XvSF Tag Hack 1.5 fixes (GitHub issues; notes and tests in work/x15/NOTES.md).  Used by tools/mktagdisc.py.

--txtcap   #11  The game's text sprite buffer (0x80041384, 0x4c sprites of 32 bytes, set up at 0x8002d4a4) is split into
                66 per-frame slots (cap `slti 0x42` at 0x8002cf18 / 0x8002d094), an unused slot 66, 8 direct-draw slots
                67..74 (0x8002cf54: +0x860 + 32 * index 0x8004d919, index < 8) and an unused slot 75.  On the VERSUS
                stage screen the confirm frame adds the two "OK" marks (4 sprites) and the long stage names lose their
                last letters to the cap (SHOWDOWN IN THE PARK, THE TEMPLE OF FISTS, DEAD OR LIVE:THE SHOW; stock bug,
                same in the stock disc); that frame stays on screen during the VS screen load (~40 frames).  The two
                unused slots become per-frame slots: cap 0x44, direct-draw slots 68..75 (+0x880).
--glowfix  #10  The benched partner's life bar regenerates through the port's mode-dependent sparkle test (bar draw
                0x800804e0): the PS1 rule (0x8004278c != 0: sparkle when counter & 0x1f == 0x1f, counter never reset)
                can freeze the counter on 0x1f when the recovery ends, and the sparkle then spawns every frame until a
                tag.  Both tests now read the reduced-partner mask 0x800421bc instead of the PS1 mode flag (as
                tools/tagpatch.py does): full partners take the arcade rule (counter == 0x20, reset each step), the
                reduced-partner boss fight keeps the PS1 rule.
--bisonfx  #24  Bison's afterimage routine (PL0E code) uploads a palette row computed from the owner's slot and runs only
                for effects with +0x74 == 0 (stock: the partner is the assist set, +0x74 = 1, so it never runs for a
                partner).  A full partner has +0x74 = 0, and the row it computes for the P1 partner is wrong (row 0):
                garbled afterimages in a team super with Bison second.  The test now reads the owner's +0x231
                (is-partner-object): skipped for the partner object, unchanged for the point character.
"""
import struct

TXTCAP = [(0x8002cf18, 0x28820042, 0x28820044),     # slti v0,a0,0x42 -> 0x44   (per-frame text sprites)
          (0x8002d094, 0x28a20042, 0x28a20044),     # slti v0,a1,0x42 -> 0x44   (second queue entry)
          (0x8002cf54, 0x24420860, 0x24420880)]     # addiu v0,v0,0x860 -> 0x880 (direct-draw slots 68..75)
GLOWFIX = [(0x800805f8, 0x8063278C, 0x8C6321BC),    # lb v1,0x278c(v1) -> lw v1,0x21bc(v1)
           (0x80080730, 0x8042278C, 0x8C4221BC)]    # lb v0,0x278c(v0) -> lw v0,0x21bc(v0)

# Bison (character 0x0e) code, both links (P0 PL0E_10.BIN / P2 PL0E_20.BIN; the word is not relocated): the afterimage
# routine's  lb v0,0x27(s0) / beqz / lb v0,0x74(s0) / bnez  -> the third word becomes lb v0,0x231(s2) (s2 = lw 0x60(s0) =
# the owner object, loaded a few words before).
BISON = 0x0e
BISON_CTX = [0x82020027, 0, 0x10400017, 0, 0x82020074, 0, 0x14400013]
BISON_NEW = 0x82420231


def exe_patches(argv):
    out = []
    if "--txtcap" in argv: out += TXTCAP
    if "--glowfix" in argv: out += GLOWFIX
    return out


def bison_code(code):
    """the patched Bison overlay (one link); asserts the context is found exactly once"""
    W = list(struct.unpack_from("<%dI" % (len(code) // 4), code))
    hits = [i for i in range(len(W) - len(BISON_CTX)) if W[i:i + len(BISON_CTX)] == BISON_CTX]
    assert len(hits) == 1, "bisonfx: afterimage test not found exactly once (%d)" % len(hits)
    i = hits[0] + 4
    assert W[i - 7] == 0x8E120060, "bisonfx: owner load lw s2,0x60(s0) not where expected"
    b = bytearray(code); struct.pack_into("<I", b, 4 * i, BISON_NEW)
    return bytes(b)
