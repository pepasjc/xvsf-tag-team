"""MSHvSF 1.2 HERO BATTLE: its NORIMARO team (mktag.py --heronori; the tag rules: --hero) (games/mshvsf/docs/RESTORE12.md "HERO BATTLE").

HERO BATTLE (main menu, mode 0x800250ac = 5; select code in SELECT.BIN / SEL.ARC entry 0, overlay 0x80094800):
  first screen  MARVEL SUPER HEROES / STREET FIGHTER / NORIMARO (choice byte 0x80025084 = 0 / 1 / 2, written on confirm)
  MARVEL / SF   P1 takes that side's roster (Marvel ids 1..8, SF ids 9..0x10 + Dan; the SF list loop maps 0x11 -> 0x12),
                the CPU (or P2) the other one; each fight is a team of two picked from the remaining characters
                (+0x48 / +0x50 of 0x80025040 per side: list positions used / picked, bit = position).  The loser's two
                characters leave the roster, the winner's team stays; "Wins" per side = 0x80025098 / 0x8002509a (u16)
  NORIMARO      P1 = Norimaro + a partner from all 17 characters, the CPU teams from all 17; a lost fight is GAME OVER;
                after P1's 8th win the CPU fields Apocalypse (0x8009a898: CPU cursor 0x11 -> id 0)
  End           when the CPU side has no team left (NORIMARO: after Apocalypse) the last fight is Cyber-Akuma (team
                word 0x26 in both slots); beating him ends the run: GAME OVER screen, score ranking, attract demo
  Stock US disc: the NORIMARO line is drawn and selectable only when byte 0x8002507c (card save byte +0xb, OPDEMO.BIN
  load / save 0x8009b5f4 / 0x8009b4f8) is 3: the choice menu's cursor wrap 0x8009a568 (max 1, or 2 at 3) and its
  line draw 0x800a1c64 (the third line is skipped unless 3).  Nothing on the disc writes 3 there (no store found in the
  EXE or any overlay): the mode is complete on the US disc and unreachable.

Change (--heronori; 2 words in place, both overlay copies; the US disc's own data, nothing added):
  0x8009a570  bne v1,v0 (0x507c != 3 -> max 1)       -> nop   (max = 2: the NORIMARO line can be selected)
  0x800a1c74  beq s5,v0 (third line, 0x507c != 3: skip) -> nop  (the line is always drawn)
Tag rules (--hero): tools/gameplay/tagmode.py build_hero (versus flag 0 in mode 5 too) + tools/tagload/tagload.c HERO (full
partners in mode 5); with them a HERO BATTLE fight is a tag battle like VERSUS (one round, tag, team supers, EX super
cancel with ARCADE BALANCE OFF), and the mode's own flow (rosters, wins, GAME OVER) is unchanged.
"""
import struct

OVLS = (("SEL.ARC", 0x800947d4), ("SELECT.BIN", 0x80094800))      # as norimaro.py / cyber.py
SK = 0x5ec7a11d                                  # stock words stored masked (no game words in the sources; = exsc.SK)
NOP = 0
SITES = {0x8009a570: 0x4aa5a10a ^ SK,            # choice cursor wrap: bne v1,v0 (0x8002507c != 3)
         0x800a1c74: 0x4c65a298 ^ SK}            # choice line draw: beq s5,v0 (NORIMARO line, 0x8002507c != 3)
UNLOCK = 0x8002507c                              # the stock unlock byte (3 = NORIMARO line); left as it is
CHOICE = 0x80025084                              # 0 MARVEL SUPER HEROES, 1 STREET FIGHTER, 2 NORIMARO
WINS = 0x80025098                                # u16 per side
USED, PICKED = 0x80025088, 0x80025090            # u32 per side: list positions out of the roster / in this fight


def overlay_patches(rd):
    """[(file, offset, bytes)] for both overlay copies; rd(name) = the stock file"""
    out = []
    for f, base in OVLS:
        b = rd(f)
        for a, w in SITES.items():
            o = a - base
            assert struct.unpack_from("<I", b, o)[0] == w, "--hero: %s %08x not stock" % (f, a)
            out.append((f, o, struct.pack("<I", NOP)))
    return out
