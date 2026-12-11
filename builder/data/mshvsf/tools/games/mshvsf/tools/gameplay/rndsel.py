"""RANDOM stage + hold-START character roulette for MSHvSF 1.2 - mktag.py `--random` (docs/RANDOM_SELECT.md).

Same design as MvC 1.1 (games/mvc/tools/gameplay/rndsel.py); MSHvSF addresses (US SLUS-00793, select overlay SEL.ARC
loaded to 0x800947d4: entry 0 = the SELECT.BIN code at 0x80094800, entry 1 = KANJI.TEX at 0x800bf200, 2 SP_SEL0,
3 SELECT.SE, 4 SEL.SCR; the VERSUS stage screen is overlay code and so is its picture).

Stage (VERSUS stage / handicap screen): cursor 0x800250ea (game block 0x80025040 + 0xaa), stages 1..11, **12 = RANDOM**.
  E1 0x80050f3c `li v0,0xb` -> 0xc       UP from stage 1 (cursor 0) -> RANDOM (stock: -> 11)
  E2 0x80050f48 `slti v0,v0,0xc` -> 0xd  DOWN from 11 -> RANDOM, DOWN from RANDOM (13) -> 1
  E3 0x8005106c `slti v0,v0,0xc` -> 0xd  screen-init clamp keeps 12: RANDOM persists to the next select / rematch
     (the stock init sends 0 = an Apocalypse fight's cursor to 11, unchanged)
  The grid select's VERSUS stage screen is overlay code (0x800962bc..): init calls the battle-stage routine 0x8004d744
  (VERSUS: battle stage 0x80070aa1 = the cursor) and copies the battle stage back to the cursor (0x800963a4, a jal
  delay slot); the exit copies the cursor to the battle stage itself (0x800964ac / 0x800964b8, no 0x8004d744).  The
  EXE has a second stage screen (0x80050fcc, exit 0x80051188 -> 0x8004d744; init clamp 0x80051028).  Both use the EXE
  input routine 0x80050d38.  Battle stage 12 (0xC) is TRAINING's stage (0x8004d744 mode 2): RANDOM never reaches it.
  O7 0x800964ac `lbu v1,0xaa(s0)` (overlay exit) -> `jal rres2`: cursor 12 -> (rand() & 0x7fff + game frame counter
     0x800250b8) % 11 + 1, uniform over 1..11 with the game's RNG 0x80049a74; the frame counter makes the confirm frame
     count (rand() alone does not move while the screen waits).  The cursor stays 12, so every fight rolls again.
  O6 0x80096398 `lbu v0,0xaa1(v0)` (overlay init, the copy-back source) -> `jal rkeep`: a RANDOM cursor stays RANDOM.
  E4 0x8004d870 `lbu v0,0xaa(a0)` (the VERSUS branch of 0x8004d744) -> `jal rres`: the same roll for every path that
     ends in 0x8004d744 (the EXE stage screen, the select ends), so the battle stage is never 12 from RANDOM.  rres
     lives in the EXE (0x8004d744 is EXE code, called with or without the overlay): the free tail of the TEAM VERSUS
     block 0x80010554-0x800105f8 (Psy-Q debug strings, unread since the printf / puts stubs; --teamvs only).
  "?" picture (overlay draw 0x800959a4: on a cursor change it uploads the stage palette 0x800b5224 + stage * 0x200
     (16 CLUTs -> CLUT rows 480..495, 0x8004c45c) and draws a 128 x 48 cut of SCR image 0 (SEL.SCR = SEL.ARC entry 4,
     copied to 0x800f1780; a 512 x 256 map of 8 x 8 tiles: u32 = CLUT row | tpage << 10 | (u | v << 8) << 16, 0x80 = empty) at the pixel
     position of the 12-entry table 0x800a3a54):
  O1 0x80095a04 `lui a0,0x800b` -> `jal rpal` (+ 0x80095a08 -> nop): cursor 12 -> our palette PAL, else the stock base
  O2 0x80095a28 / 0x80095a2c (table base 0x800a3a54) -> TAB13: the 12 stock entries + (272, 104)
  SEL.SCR image 0 map cells (34..49, 13..18) (empty in stock, inside the unused sheet slot) -> the picture: three
     "?" of the big system font (VRAM page (896, 0) = tpage 14, glyph u 159..190, v 224..255, present on the stage
     screen) on the plain background (a blank font cell, index 15) in CLUT row 480 = PAL's CLUT 0 (our colours).
     No pixel is stored here: the font is the game's own, we only place it and colour it.

Roulette (character select, both sides, main and partner pick; per-side select objects 0x80071af4 + 0x2c * side:
  +1 side, +0xa cursor = character code id * 2; the hover / name / figure follow the cursor by the stock code):
  O3 0x80096b90 main pick `jal 0x800974b0` (d-pad nav) -> `jal rroul`; O4 0x80096f08 partner `jal 0x80097554` (nav +
     the stock same-character skip) -> `jal rroulp`; O5 0x80097574 (nav call inside 0x80097554) -> `jal rnav`.
  raw pad word 0x80027d60 + 2 * side (TEAM VERSUS writes the picking seat's pad there: common/mtap/mtteam.c MT_WRITE):
  0x800 START, low byte + 0x100 = buttons / SELECT.  cnt[side]: START up -> 0; START + a button / SELECT -> 0x80
  (blocked until START is released); START already held when the pick starts (no call the game frame before: ARCADE
  join, the partner pick after a START + confirm main) -> blocked; START alone -> +1.  12..0x7f -> roulette: every 4th
  game frame (counter 0x800250b8) the cursor jumps to POOL[(rand() & 0x7fff) % N]; other frames it stays; release
  stops it.  START + confirm within 12 frames never rolls.  The confirm is stock (SELECT + confirm variants work on the
  rolled cell).
  POOL: the 18 grid cells (ids 1..0x12; Norimaro 0x11 with --nori) + the six SELECT secrets as their own codes (Mech-
  Zangief 0x14, Dark Sakura 0x15, Shadow 0x16, U.S. Agent 0x17, Mephisto 0x18, Armored Spider-Man 0x19: the stock
  select shows them on hover and the stock pick keeps them); no Apocalypse (0) / Cyber-Akuma (0x13).  Partner pick:
  never the side's main (0x800707ea + 4 * side), never Spider-Man under an Armored Spider-Man main (the stock rules).
  rnav: a secret's code has no nav entry (table 0x800a4060 ends at 0x12): the d-pad moves from its grid cell
  (Blackheart, Hulk, Dhalsim, Bison, Omega Red, Spider-Man), no move keeps the secret.
Code + data: SEL.ARC entry 1, RAM 0x800dd000-0x800dd500 (below the TEAM VERSUS module 0x800dd500; the 0xA5 poison
range 0x800bf200-0x800df200 the select never reads), EXE 0x80010554-0x800105f8.  CODESPACE.md; trap disc RNDTRAP=1.
Hook words go to SEL.ARC only (the file the game loads; SELECT.BIN = entry 0's bytes alone, never loaded, has no
entry 1 to jump to).
"""
import os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "..", "tools"))
from mipsasm import Asm, REG

ARC, ARC_BASE = "SEL.ARC", 0x800947d4
SP0 = "SEL.SCR"                                     # SEL.ARC entry 4 (+0xdf5e4) and DAT/SEL.SCR; the select copies it
SP0_IN_ARC = 0xdf5e4                                # to RAM 0x800f1780 (over SP_SEL0's uploaded pages)
RAND = 0x80049a74
FRAME = 0x800250b8                                  # game frame counter (u16)
RANDOM = 12
ZONE, ZONE_END = 0x800dd000, 0x800dd500             # SEL.ARC entry 1 claim
EXE_AT, EXE_END = 0x80010554, 0x800105f8            # EXE claim (--teamvs block tail)
NAV, MOVE = 0x800974b0, 0x80097554
PAL_STOCK, TAB_STOCK = 0x800b5224, 0x800a3a54
SCR = 0x800f1780                                    # SCR set in RAM (image 0 = stage pictures)
IMG0 = 0x24                                         # (file offsets in SEL.SCR)
MAP0 = IMG0 + 0xc                                   # 64 x 32 u32
PIC_UV = (272, 104)                                 # sheet position of the RANDOM picture (cells 34..49 x 13..18)
GLYPH_U, GLYPH_V = 159, 224                         # "?" of the big font in tpage 14 (VRAM (896, 0))
BLANK_UV = (192, 224)                               # an all-15 cell of the same page
TPAGE = 14
CLUT_ROW = 0x1e0                                    # palette slot 0x40 = VRAM (32, 480): PAL's CLUT 0
GRID = list(range(0x02, 0x26, 2))                   # ids 1..0x12
SECRETS = [0x28, 0x2a, 0x2c, 0x2e, 0x30, 0x32]      # 0x14..0x19
BASE = [0x10, 0x06, 0x18, 0x1c, 0x0c, 0x0e]         # their grid cells (stock pick routine 0x800977b4)
HOLD = 12

EXE_SITES = {0x80050f3c: (0x2402000b, 0x2402000c), 0x80050f48: (0x2842000c, 0x2842000d),
             0x8005106c: (0x2842000c, 0x2842000d)}
RRES_SITE = (0x8004d870, 0x908200aa)


def jal(t): return 0x0C000000 | (t >> 2 & 0x3ffffff)
def _hi(v): return ((v + 0x8000) >> 16) & 0xFFFF
def _lo(v): return v & 0xFFFF
def _divu(a, rs, rt): a.word(0x0000001B | REG[rs] << 21 | REG[rt] << 16)
def _mfhi(a, rd): a.word(0x00000010 | REG[rd] << 11)


def _br(a, op, rs, rt, target):
    """beq (4) / bne (5) to an absolute address"""
    a._i(lambda pc, L: op << 26 | REG[rs] << 21 | REG[rt] << 16 | (((target - (pc + 4)) >> 2) & 0xFFFF))


def pool(nori=True):
    return [c for c in GRID if nori or c != 0x22] + SECRETS


def rgb(r, g, b): return (b >> 3) << 10 | (g >> 3) << 5 | (r >> 3) | 0       # PS1 15-bit (non-zero: opaque)


# PAL CLUT 0 (font indices: 15 background, 11 outer outline, 10 inner outline, 12 / 13 its corners, 7 .. 1 top-down
# gradient, 0 the lower fill)
COLOURS = {15: (24, 32, 96), 11: (8, 8, 32), 10: (56, 16, 0), 12: (40, 24, 64), 13: (120, 56, 8),
           7: (255, 255, 232), 6: (255, 248, 176), 5: (255, 236, 128), 4: (255, 222, 88), 3: (255, 204, 56),
           2: (255, 180, 40), 1: (250, 156, 28), 0: (236, 124, 16), 8: (255, 255, 255), 9: (255, 255, 255), 14: (8, 8, 32)}


def palette():
    c0 = struct.pack("<16H", *[rgb(*COLOURS[i]) or 0x0421 for i in range(16)])
    return c0 * 16                                  # all 16 CLUTs (the upload writes 16 rows; only row 480 is drawn)


def picture_cells():
    """{(cx, cy): u32 map entry} for cells 0..15 x 0..5 of the RANDOM picture"""
    def ent(u, v): return (CLUT_ROW | TPAGE << 10) | (u | v << 8) << 16
    out = {}
    for cy in range(6):
        for cx in range(16):
            out[(cx, cy)] = ent(*BLANK_UV)
    for gx in (1, 6, 11):                          # three "?" (32 x 32) at x 8 / 48 / 88, y 8
        for j in range(4):
            for i in range(4):
                out[(gx + i, 1 + j)] = ent(GLYPH_U + 8 * i, GLYPH_V + 8 * j)
    return out


# ----------------------------------------------------------------------------------------------- EXE: rres
def build_exe():
    a = Asm(EXE_AT)
    a.label("rres")                                 # a0 = 0x80025040, a1 = 0x80070a90 (kept), v0 = battle stage
    a.lbu("$v0", 0xaa, "$a0")
    a.ori("$t0", "$zero", RANDOM)
    a.bne("$v0", "$t0", "r")
    a.nop()
    a.addiu("$sp", "$sp", -16)
    a.sw("$ra", 8, "$sp")
    a.sw("$a1", 4, "$sp")
    a.jal(RAND)
    a.nop()
    a.lui("$t1", _hi(FRAME))
    a.lhu("$t1", _lo(FRAME) - (0x10000 if _lo(FRAME) >= 0x8000 else 0), "$t1")
    a.andi("$v0", "$v0", 0x7fff)
    a.addu("$v0", "$v0", "$t1")
    a.ori("$t0", "$zero", 11)
    _divu(a, "$v0", "$t0")
    _mfhi(a, "$v0")
    a.lw("$ra", 8, "$sp")
    a.lw("$a1", 4, "$sp")
    a.addiu("$v0", "$v0", 1)
    a.addiu("$sp", "$sp", 16)
    a.label("r")
    a.jr("$ra")
    a.nop()
    code = a.assemble()
    assert EXE_AT + len(code) <= EXE_END, "rndsel: rres %d B > %d" % (len(code), EXE_END - EXE_AT)
    return code, a.labels()


def exe_patches(rd):
    """rd(addr) -> EXE word (as the earlier patches left it); [(addr, bytes)]"""
    code, L = build_exe()
    out = []
    for at, (o, n) in sorted(EXE_SITES.items()):
        assert rd(at) == o, "rndsel: EXE %08x is %08x, expected stock %08x" % (at, rd(at), o)
        out.append((at, struct.pack("<I", n)))
    at, o = RRES_SITE
    assert rd(at) == o, "rndsel: EXE %08x is %08x, expected stock %08x" % (at, rd(at), o)
    if os.environ.get("RNDTRAP") == "1":            # TEST builds: the EXE span break-filled, no stage hooks
        return [(EXE_AT, struct.pack("<I", 0x0000000D) * ((EXE_END - EXE_AT) // 4))]
    out.append((at, struct.pack("<I", jal(L["rres"]))))
    out.append((EXE_AT, code))
    return out


# ----------------------------------------------------------------------------------------------- SEL.ARC
def _lo16(v):
    """signed 16-bit offset of a lui/hi pair"""
    lo = v & 0xFFFF
    return lo - 0x10000 if lo >= 0x8000 else lo


def build_ovl(tab_stock, nori=True):
    """tab_stock = the 12 stock (u, v) entries (48 B); -> code + data bytes at ZONE, labels"""
    P = pool(nori)
    a = Asm(ZONE)
    # ---- rroul / rroulp (a0 = the side's select object); t9 = 0 main, 1 partner
    a.label("rroulp")
    a.b("rr")
    a.ori("$t9", "$zero", 1)
    a.label("rroul")
    a.ori("$t9", "$zero", 0)
    a.label("rr")
    a.lb("$t0", 1, "$a0")                           # side
    a.lui("$t2", 0x8002)
    a.sll("$t1", "$t0", 1)
    a.addu("$t2", "$t2", "$t1")
    a.lhu("$t1", 0x7d60, "$t2")                     # raw pad word
    a.sll("$t4", "$t0", 2)
    a.lui("$t3", 0)                                 # (patched below: hi(ST))
    a.items[-1] = ("ins", lambda pc, L: 0x3C000000 | REG["$t3"] << 16 | _hi(L["st"]))
    a.addu("$t3", "$t3", "$t4")
    a._i(lambda pc, L: 0x90000000 | REG["$t3"] << 21 | REG["$t2"] << 16 | (_lo16(L["st"]) & 0xFFFF))       # lbu t2,cnt
    a._i(lambda pc, L: 0x94000000 | REG["$t3"] << 21 | REG["$t5"] << 16 | ((_lo16(L["st"]) + 2) & 0xFFFF)) # lhu t5,last
    a.lui("$t6", _hi(FRAME))
    a.lhu("$t6", _lo16(FRAME), "$t6")               # game frame
    a.nop()
    a._i(lambda pc, L: 0xA4000000 | REG["$t3"] << 21 | REG["$t6"] << 16 | ((_lo16(L["st"]) + 2) & 0xFFFF)) # sh t6,last
    a.subu("$t5", "$t6", "$t5")
    a.addiu("$t5", "$t5", -1)
    a.andi("$t5", "$t5", 0xffff)                    # 0 = called the game frame before
    a.andi("$t4", "$t1", 0x800)
    a.beq("$t4", "$zero", "set")
    a.addu("$t7", "$zero", "$zero")                 # START up -> 0
    a.andi("$t4", "$t1", 0x1ff)
    a.bne("$t4", "$zero", "set")
    a.ori("$t7", "$zero", 0x80)                     # START + a button / SELECT -> blocked
    a.beq("$t2", "$zero", "first")                  # START held, count 0: a fresh press only
    a.nop()
    a.label("count")
    a.sltiu("$t4", "$t2", 0x7f)
    a.b("set")
    a.addu("$t7", "$t2", "$t4")                     # +1, saturates at 0x7f; 0x80 stays
    a.label("first")
    a.bne("$t5", "$zero", "set")                    # START already held when the pick started -> blocked (t7 = 0x80)
    a.nop()
    a.b("count")
    a.nop()
    a.label("set")
    a._i(lambda pc, L: 0xA0000000 | REG["$t3"] << 21 | REG["$t7"] << 16 | (_lo16(L["st"]) & 0xFFFF))       # sb t7,cnt
    a.sltiu("$t4", "$t7", HOLD)
    a.bne("$t4", "$zero", "stock")                  # held < 12 frames -> stock
    a.srl("$t4", "$t7", 7)
    a.bne("$t4", "$zero", "stock")                  # blocked -> stock
    a.andi("$t6", "$t6", 3)
    a.beq("$t6", "$zero", "roll")                   # every 4th game frame a roll
    a.nop()
    a.lh("$v0", 0xa, "$a0")                         # other roulette frames: the cursor stays
    a.jr("$ra")
    a.nop()
    a.label("stock")
    a.beq("$t9", "$zero", "rnav")
    a.nop()
    a.j(MOVE)
    a.nop()
    # ---- roll: v0 = POOL[rand() % N], partner: not the main, not Spider-Man under Armored Spider-Man
    a.label("roll")
    a.addiu("$sp", "$sp", -24)
    a.sw("$ra", 16, "$sp")
    a.sw("$a0", 20, "$sp")
    a.sw("$t9", 12, "$sp")
    a.jal(RAND)
    a.nop()
    a.lw("$a0", 20, "$sp")
    a.lw("$t9", 12, "$sp")
    a.andi("$v0", "$v0", 0x7fff)
    a.ori("$t0", "$zero", len(P))
    _divu(a, "$v0", "$t0")
    _mfhi(a, "$t1")                                 # idx
    a.lb("$t2", 1, "$a0")
    a.lui("$t3", 0x8007)
    a.sll("$t2", "$t2", 2)
    a.addu("$t3", "$t3", "$t2")
    a.lh("$t4", 0x7ea, "$t3")                       # the side's main (code)
    a._i(lambda pc, L: 0x3C000000 | REG["$t5"] << 16 | _hi(L["pool"]))
    a.label("loop")
    a.addu("$t6", "$t5", "$t1")
    a._i(lambda pc, L: 0x90000000 | REG["$t6"] << 21 | REG["$v0"] << 16 | (_lo16(L["pool"]) & 0xFFFF))     # lbu v0,pool
    a.beq("$t9", "$zero", "done")                   # main pick: any
    a.nop()
    a.beq("$v0", "$t4", "next")
    a.ori("$t7", "$zero", 0x0e)
    a.bne("$v0", "$t7", "done")
    a.ori("$t7", "$zero", 0x32)
    a.bne("$t4", "$t7", "done")
    a.nop()
    a.label("next")
    a.addiu("$t1", "$t1", 1)
    a.sltiu("$t7", "$t1", len(P))
    a.bne("$t7", "$zero", "loop")
    a.nop()
    a.b("loop")
    a.addu("$t1", "$zero", "$zero")
    a.label("done")
    a.lw("$ra", 16, "$sp")
    a.nop()
    a.jr("$ra")
    a.addiu("$sp", "$sp", 24)
    # ---- rnav: the stock d-pad nav; a secret's code moves from its grid cell
    a.label("rnav")
    a.lh("$t0", 0xa, "$a0")
    a.nop()
    a.addiu("$t1", "$t0", -0x28)
    a.sltiu("$t2", "$t1", 11)
    a.bne("$t2", "$zero", "sec")
    a.srl("$t1", "$t1", 1)
    a.j(NAV)                                        # not a secret: the stock nav
    a.nop()
    a.label("sec")
    a._i(lambda pc, L: 0x3C000000 | REG["$t3"] << 16 | _hi(L["base"]))
    a.addu("$t3", "$t3", "$t1")
    a._i(lambda pc, L: 0x90000000 | REG["$t3"] << 21 | REG["$t1"] << 16 | (_lo16(L["base"]) & 0xFFFF))    # lbu t1,base
    a.addiu("$sp", "$sp", -24)
    a.sw("$ra", 16, "$sp")
    a.sw("$a0", 20, "$sp")
    a.sw("$t0", 12, "$sp")
    a.sw("$t1", 8, "$sp")
    a.jal(NAV)
    a.sh("$t1", 0xa, "$a0")                         # (delay) the grid cell for the stock nav
    a.lw("$a0", 20, "$sp")
    a.lw("$t0", 12, "$sp")
    a.lw("$t1", 8, "$sp")
    a.lw("$ra", 16, "$sp")
    a.sh("$t0", 0xa, "$a0")                         # the secret's code back
    a.bne("$v0", "$t1", "nr")
    a.nop()
    a.addu("$v0", "$t0", "$zero")                   # no move: stays the secret
    a.label("nr")
    a.jr("$ra")
    a.addiu("$sp", "$sp", 24)
    # ---- rpal (picture change, s0 = cursor, v0 = cursor << 9): a0 so that the stock `addu a0,v0,a0` = the palette
    a.label("rpal")
    a.ori("$a1", "$zero", RANDOM)
    a.bne("$s0", "$a1", "rp")
    a.lui("$a0", 0x800b)
    a._i(lambda pc, L: 0x3C000000 | REG["$a0"] << 16 | _hi(L["pal"]))
    a._i(lambda pc, L: 0x24000000 | REG["$a0"] << 21 | REG["$a0"] << 16 | (_lo16(L["pal"]) & 0xFFFF))
    a.jr("$ra")
    a.subu("$a0", "$a0", "$v0")
    a.label("rp")
    a.jr("$ra")
    a.addiu("$a0", "$a0", _lo16(PAL_STOCK))
    # ---- rkeep (stage-screen init 0x80096398, after 0x8004d744: v0 = the battle stage, copied back to the cursor by
    # the stock delay-slot store): a RANDOM cursor stays RANDOM (rres rolled the battle stage)
    a.label("rkeep")
    a.lui("$v0", 0x8007)
    a.lbu("$v0", 0x0aa1, "$v0")
    a.lbu("$t0", 0xaa, "$s0")
    a.ori("$t1", "$zero", RANDOM)
    a.bne("$t0", "$t1", "rk")
    a.nop()
    a.addu("$v0", "$t0", "$zero")
    a.label("rk")
    a.jr("$ra")
    a.nop()
    # ---- rres2 (stage-screen exit 0x800964ac `lbu v1,0xaa(s0)`, then the stock `sb v1,0xaa1(v0)`; a0 = 0x3c and
    # v0 = 0x80070000 must survive): RANDOM -> (rand() & 0x7fff + frame) % 11 + 1
    a.label("rres2")
    a.lbu("$v1", 0xaa, "$s0")
    a.ori("$t0", "$zero", RANDOM)
    a.bne("$v1", "$t0", "r2")
    a.nop()
    a.addiu("$sp", "$sp", -24)
    a.sw("$ra", 16, "$sp")
    a.sw("$a0", 20, "$sp")
    a.jal(RAND)
    a.nop()
    a.lui("$t1", _hi(FRAME))
    a.lhu("$t1", _lo16(FRAME), "$t1")
    a.andi("$v0", "$v0", 0x7fff)
    a.addu("$v0", "$v0", "$t1")
    a.ori("$t0", "$zero", 11)
    _divu(a, "$v0", "$t0")
    _mfhi(a, "$v1")
    a.lw("$ra", 16, "$sp")
    a.lw("$a0", 20, "$sp")
    a.addiu("$v1", "$v1", 1)
    a.addiu("$sp", "$sp", 24)
    a.label("r2")
    a.jr("$ra")
    a.lui("$v0", 0x8007)
    # ---- data
    a.label("st")
    a.word(0); a.word(0)                            # side 0 / 1: cnt u8, -, last frame u16
    a.label("base")
    a.blob(bytes(BASE) + bytes(-len(BASE) % 4))
    a.label("pool")
    a.blob(bytes(P) + bytes(-len(P) % 4))
    a.label("tab")
    assert len(tab_stock) == 48
    a.blob(tab_stock + struct.pack("<2h", *PIC_UV))
    a.label("pal")
    a.blob(palette())
    code = a.assemble()
    assert ZONE + len(code) <= ZONE_END, "rndsel: SEL.ARC part %d B > %d" % (len(code), ZONE_END - ZONE)
    return code, a.labels()


def ovl_sites(L):
    """{RAM address: (stock word, new word)} in SEL.ARC entry 0 (the select / stage-picture code)"""
    T = L["tab"]
    return {0x80095a04: (0x3c04800b, jal(L["rpal"])), 0x80095a08: (0x24845224, 0),
            0x80095a28: (0x3c03800a, 0x3c030000 | _hi(T)), 0x80095a2c: (0x24633a54, 0x24630000 | (T & 0xFFFF)),
            0x80096b90: (jal(NAV), jal(L["rroul"])), 0x80096f08: (jal(MOVE), jal(L["rroulp"])),
            0x80097574: (jal(NAV), jal(L["rnav"])),
            0x80096398: (0x90420aa1, jal(L["rkeep"])), 0x800964ac: (0x920300aa, jal(L["rres2"]))}


def overlay_patches(arc, sp0, nori=True):
    """arc / sp0 = SEL.ARC / SP_SEL0.DSP bytes as the earlier patches left them -> [(file, offset, bytes)]"""
    w = lambda a: struct.unpack_from("<I", arc, a - ARC_BASE)[0]
    assert arc[SP0_IN_ARC:SP0_IN_ARC + len(sp0)] == sp0, "rndsel: SEL.ARC entry 4 != SEL.SCR"
    tab = arc[TAB_STOCK - ARC_BASE:TAB_STOCK - ARC_BASE + 48]
    code, L = build_ovl(tab, nori)
    out = []
    if os.environ.get("RNDTRAP") == "1":            # TEST builds: the SEL.ARC span break-filled, no hooks
        return [(ARC, ZONE - ARC_BASE, struct.pack("<I", 0x0000000D) * ((ZONE_END - ZONE) // 4))]
    for at, (o, n) in sorted(ovl_sites(L).items()):
        assert w(at) == o, "rndsel: SEL.ARC %08x is %08x, expected stock %08x" % (at, w(at), o)
        out.append((ARC, at - ARC_BASE, struct.pack("<I", n)))
    out.append((ARC, ZONE - ARC_BASE, code))
    hdr = struct.unpack_from("<6h", sp0, IMG0)
    assert hdr == (0, 8, 124, 48, 512, 256), "rndsel: SCR image 0 header %s" % (hdr,)
    for (cx, cy), e in sorted(picture_cells().items()):
        x, y = PIC_UV[0] // 8 + cx, PIC_UV[1] // 8 + cy
        o = MAP0 + 4 * (64 * y + x)
        old = struct.unpack_from("<I", sp0, o)[0]
        assert old & 0x3ff == 0x80, "rndsel: SCR image 0 cell (%d, %d) not empty (%08x)" % (x, y, old)
        d = struct.pack("<I", e)
        out.append((SP0, o, d)); out.append((ARC, SP0_IN_ARC + o, d))
    return out


def zone_ok(arc_stock, arc_now):
    """the claimed SEL.ARC span still holds the disc's bytes (no other patch wrote it)"""
    a, b = ZONE - ARC_BASE, ZONE_END - ARC_BASE
    return arc_stock[a:b] == arc_now[a:b]


if __name__ == "__main__":
    c, L = build_exe(); print("EXE rres %d B of %d" % (len(c), EXE_END - EXE_AT))
    c, L = build_ovl(bytes(48)); print("SEL.ARC %d B of %d" % (len(c), ZONE_END - ZONE), {k: hex(v) for k, v in L.items()})
