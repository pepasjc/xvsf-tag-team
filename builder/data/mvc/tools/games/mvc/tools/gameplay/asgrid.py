"""Special-partner (assist) grid picker fixes, MvC 1.1 r8 (tester requests on r7).  All patches in DAT/SEL01.ARC (the
panel object, kind 6, SEL01 code 0x8019881c..; asopt.py describes it).  Each part has its own mktag.py flag.

--asdown   Shadow / Sentinel by DOWN on the grid (stock PS1 EX Edition).  The picker input 0x801994b0 moves DOWN from
           index 0x11 (Iceman) to the secret 0x14 (Shadow) and from 0x12 (Colossus) to 0x15 (Sentinel) only when the
           memory-card unlock word 0x8007b730 is non-zero (0x8019957c `lw v0,-0x48d0(v0)`; UP back from the secrets is
           not gated).  The tag build never sets that word (selscreen.py opens the secret CHARACTERS the same way), so
           only the ROULETTE START codes reached them.  0x8019957c -> `li v0,-1`: always open, as the six secret cells.
           ROULETTE mode never runs the picker input (asopt.aspick), so it is unchanged.

--trpick   TRAINING: pad 1 also picks the training dummy's (P2's) assist, as it picks its characters.  The panel object
           reads the pad of its side (+2) directly (0x80085040 / 0x80085042, previous frame 0x80085030 / 32) in four
           places: picker input 0x801994c8, roulette stop 0x80199390, START code reader 0x801993dc, code-window close
           0x80199468 (also the START bit 0x80084e55 >> side).  Those four `lb rX,2(base)` read +0x7e instead (a byte no
           panel code uses), and the panel's first state (0x80198854) sets +0x7e = side, or 0 in TRAINING (mode
           0x8007b740 == 3): 0x80198868 `lui v0,0x8008` -> `j PSIDE` (its delay slot, the stock 0x8019886c, runs
           first); PSIDE redoes the `lui`, sets +0x7e and jumps back to 0x80198870.  Side +2 itself (panel position, the
           id written to 0x8007b8d8 / da) is untouched.  Code (8 words): the free tail 0x8018e114-0x8018e134 of the
           stock function span 0x8018e0f8 that rndsel.py (--random) made dead and uses 28 B of; needs --random.
"""
import os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from selscreen import Asm, FILE, BASE

DOWN_SITE, DOWN_OLD, DOWN_NEW = 0x8019957c, 0x8C42B730, 0x2402FFFF     # lw v0,-0x48d0(v0) -> li v0,-1
FIELD = 0x7e
READS = {0x80199390: 0x80820002, 0x801993dc: 0x80830002, 0x80199468: 0x80850002, 0x801994c8: 0x82420002}
INIT_SITE, INIT_OLD = 0x80198868, 0x3C028008                            # lui v0,0x8008
INIT_BACK = 0x80198870
PS_AT, PS_END = 0x8018e114, 0x8018e134          # free tail of rndsel's DEAD[0] span (0x8018e0f8.., its data uses 28 B)
MODE = 0x8007b740


def pside():
    a = Asm(PS_AT)
    a.lui("$v0", 0x8008)                             # the replaced stock word (0x80198868); v0 is the state's base
    a.lb("$t1", MODE - 0x80080000, "$v0")            # 3 = TRAINING
    a.lb("$t2", 2, "$s2")                            # side
    a.xori("$t1", "$t1", 3)
    a.sltu("$t1", "$zero", "$t1")                    # 1 unless TRAINING
    a.and_("$t2", "$t2", "$t1")
    a.j(INIT_BACK)
    a.sb("$t2", FIELD, "$s2")
    c = a.assemble()
    assert PS_AT + len(c) <= PS_END, len(c)
    return bytes(c)


def _j(t): return 0x08000000 | (t >> 2 & 0x3FFFFFF)


def ram_patches(argv):
    p = []
    if "--asdown" in argv:
        p.append((DOWN_SITE, struct.pack("<I", DOWN_NEW)))
    if "--trpick" in argv:
        p.append((PS_AT, pside()))
        p.append((INIT_SITE, struct.pack("<I", _j(PS_AT))))
        for a, w in READS.items():
            p.append((a, struct.pack("<I", (w & 0xFFFF0000) | FIELD)))
    return p


def overlay_patches(argv):
    """[(file, offset, bytes)] for DAT/SEL01.ARC"""
    return [(FILE, a - BASE, d) for a, d in ram_patches(argv)]


def check_file(data, argv):
    """data = SEL01 (padded to whole sectors) before our patches"""
    w = lambda a: struct.unpack_from("<I", data, a - BASE)[0]
    if "--asdown" in argv:
        assert w(DOWN_SITE) == DOWN_OLD, f"asgrid: {DOWN_SITE:08x} not stock"
    if "--trpick" in argv:
        assert w(INIT_SITE) == INIT_OLD, f"asgrid: {INIT_SITE:08x} not stock"
        for a, o in READS.items():
            assert w(a) == o, f"asgrid: {a:08x} not stock"
        # PS_AT..PS_END: stock words of the function rndsel made dead (rndsel.check_file hashed the whole span)


if __name__ == "__main__":
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_MIPS, capstone.CS_MODE_MIPS32)
    for a, d in ram_patches(["--asdown", "--trpick"]):
        for i in md.disasm(d, a): print("%08x  %s %s" % (i.address, i.mnemonic, i.op_str))
