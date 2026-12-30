"""RANDOM stage + hold-START character roulette for XvSF 1.5 - mktagdisc.py `--random` (docs/RANDOM_SELECT.md "XvSF").

Code + data live in the SELECT.BIN copy (DMY.DAT tail, file table entry 1; tools/mtap/xvmtap.py select_copy_m): appended
after the TEAM VERSUS module (+ its copy source), 4-aligned.  The select loads that copy whole, so the code is in RAM
whenever the select / stage screen runs; the select heap starts after the file's end and moves up with it.

Stage (VERSUS stage + handicap screen; addresses docs/RANDOM_SELECT.md "XvSF"):
  cursor 0x800421e6: 1..10 = the VERSUS stages (0 = Apocalypse, forced), **11 = RANDOM** (new).  UP / DOWN cycle
  1..10, RANDOM (DOWN from 10 -> RANDOM -> 1, UP from 1 -> RANDOM -> 10).
  E1 EXE clamps (per frame 0x80086d78.., screen init 0x80086e8c..): `slti v0,v0,11` -> 12, `li v0,10` -> 11 (4 words).
     The overlay's init clamp 0x8009cf58.. only maps 0 -> 1 (stock).
  E2 EXE name slot 11 (0x8003d70c + 11 * 22 = 0x8003d7fe, 22 B, zero in the stock EXE): "       RANDOM        " (the
     game-font draw 0x800867b0, 0x80086b08..).  RNDTRAP=1 (write-trap test disc): 22 x 0xA5 instead of the string;
     tests/random/xvsf_slotw.py checks the bytes never change through the regress flows.
  E3 EXE screen exit 0x80086f74 `lbu v1,0x21e6(v1)` (copy to the battle stage byte 0x80042781) -> `jal rres`
  O1 overlay screen exit 0x8009d118 (same copy, the select's own stage screen 0x8009c7c8) -> `jal rres`
     rres: cursor 11 -> (rand() & 0x7fff + frame counter 0x800421b8) % 10 + 1 (uniform over 1..10, the game's RNG
     0x80031c04; the counter makes the confirm frame count: the RNG alone does not move while the screen waits); else the
     cursor.  v0 / a0 preserved (the callers' delay slots set v0).  The cursor stays 11, so the next select and every
     rematch roll again.
  O2 overlay name (stylised font, 21 glyphs, table 0x800bfa50 x 42 B; 0x800a3ca4, VERSUS reads the cursor at
     0x800a3e4c): 0x800a3e70 `lui s6,0x800c` -> `jal rname`, 0x800a3e74 `addiu s6,s6,-1456` -> nop; rname: s6 = the stock
     table, or for cursor 11 our "RANDOM" entry - 11 * 42.
  O3 picture (0x8009e4a8, VERSUS reads the cursor at 0x8009e5a4): palette set 0x8009e5bc `sll a3,s0,3` -> `jal rpal`
     (cursor 11 -> set QSET = 8, CODE RED, whose CLUT 3 has the yellow ramp); UV 0x8009e5e8 / 0x8009e5f0 / 0x8009e5fc /
     0x8009e604 (`lui at,0x800b` / `lh ..,0x474c(at)` / `0x474e`) -> our 12-entry copy (11 = (152, 200), the empty slot
     of image 0 of SCR0/DEB.SCR).
  D1 SCR0/DEB.SCR (disc file, same size): "?" glyph (24 x 40 px, 10 tiles of 8 x 8, 4 bpp, CLUT 0x19e3) in free cells
     of the sheet (row 29: all-zero texels, no map entry of image 0 points there) + the map entries of the slot.

Random character (hold START = roulette, user decision 2026-12-01):
  select per-side handler 0x8009d150: main pick `jal 0x8009d9dc` (cursor move by the nav table 0x800b4bb8) at 0x8009d1c4,
  partner pick `jal 0x8009da8c` (the same move, skipping the side's main) at 0x8009d598 -> `jal rroulm` / `jal rroulp`
  (a0 = the side struct 0x800438d4 + side * 0x24, +1 side, +0xc cursor = id * 2; return v0 = the new cursor).
    raw pad word 0x80043984 + 2 * side (TEAM VERSUS: mtteam.c writes the picking seat's pad there): 0x800 START,
    0x1ff = buttons + SELECT.  cnt[side]: START up -> 0; START + a button / SELECT -> 0x80 (blocked until START is
    released); START alone -> +1 (saturates at 0x7f).  cnt in 12..0x7f -> roulette: every 4th frame (0x800421b8 & 3)
    POOL[rand() % 17] (partner: a roll on the side's main - or Chun-Li when the main is her alternate costume 0x24 - takes
    the next pool entry), other frames the cursor stays; else the stock move.  START + confirm within 12 frames never
    rolls; START + confirm after a roll confirms the shown cell.  Confirm stays stock (colour, SELECT + confirm on
    Chun-Li = her alternate costume id 18), the game's hover figure / name follow the cursor (its own hold-direction
    cycle 0x8009db38 jumps the same way).
  POOL (17): every grid cell = ids 0..7, 9..17 (Akuma's cell 0x1e included); not Apocalypse (8, boss) and not id 18
  (Chun-Li's alternate costume: a SELECT + confirm variant of her cell, no cell of its own).
"""
import os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from mipsasm import Asm, REG
REG.update({"$s4": 20, "$s5": 21, "$s6": 22, "$s7": 23})

SEL_BASE = 0x80098000
RAND, FRAME, CURSOR, RAW = 0x80031c04, 0x800421b8, 0x800421e6, 0x80043984
RANDOM, NSTAGE = 11, 10
QSET, QCLUT = 8, 3                                  # palette set / CLUT of the "?" picture (DEB.SCR palette block 2)
MOVE_M, MOVE_P = 0x8009d9dc, 0x8009da8c
ROUL_SITES = {0x8009d1c4: (MOVE_M, "rroulm"), 0x8009d598: (MOVE_P, "rroulp")}
HOLD = 12
POOL = [2 * i for i in range(18) if i != 8]         # ids 0..7, 9..17
UV_STOCK, NAMES_STOCK = 0x800b474c, 0x800bfa50
NAME_SLOT = 0x8003d70c + RANDOM * 22                # 0x8003d7fe
NAME_EXE = b"       RANDOM        \0"
NAME_OVL = "       RANDOM        "                  # 21 glyphs (0x09xx: 0x90 space, 0xb0 + letter)


def jal(t): return 0x0C000000 | (t >> 2 & 0x3ffffff)
def _hi(v): return ((v + 0x8000) >> 16) & 0xFFFF
def _lo(v): return v & 0xFFFF
def _divu(a, rs, rt): a.word(0x0000001B | REG[rs] << 21 | REG[rt] << 16)
def _mfhi(a, rd): a.word(0x00000010 | REG[rd] << 11)


def glyphs(s):
    out = b""
    for ch in s:
        out += struct.pack("<H", 0x990 if ch == " " else 0x9b0 + ord(ch) - 64)
    return out


# ---------------------------------------------------------------------------------------------------------- overlay
def build(at, sel):
    """code + data at `at` (the 4-aligned end of the SELECT.BIN copy); sel = stock SELECT.BIN bytes (tables)"""
    rd16 = lambda a: sel[a - SEL_BASE:a - SEL_BASE + 2]
    a = Asm(at)
    a.label("cnt")
    a.word(0)                                       # cnt[0], cnt[1] (bytes); zero on every load of the select
    a.label("pool")
    a.blob(bytes(POOL) + bytes(-len(POOL) % 4))
    a.label("uvt")                                  # picture UV table: entries 0..10 stock, 11 = the empty slot (152, 200)
    a.blob(sel[UV_STOCK - SEL_BASE:UV_STOCK - SEL_BASE + 44] + struct.pack("<hh", 152, 200))
    a.label("rnam")
    a.blob(glyphs(NAME_OVL) + bytes(2))

    # rres: v1 = the battle stage for the cursor; v0 / a0 preserved
    a.label("rres")
    a.lui("$v1", 0x8004)
    a.lbu("$v1", CURSOR & 0xFFFF, "$v1")
    a.ori("$t0", "$zero", RANDOM)
    a.bne("$v1", "$t0", "rres_r")
    a.nop()
    a.addiu("$sp", "$sp", -16)
    a.sw("$ra", 0, "$sp")
    a.sw("$v0", 4, "$sp")
    a.sw("$a0", 8, "$sp")
    a.jal(RAND)
    a.nop()
    a.lui("$t1", 0x8004)
    a.lhu("$t1", FRAME & 0xFFFF, "$t1")
    a.andi("$v0", "$v0", 0x7fff)
    a.addu("$v0", "$v0", "$t1")
    a.ori("$t0", "$zero", NSTAGE)
    _divu(a, "$v0", "$t0")
    _mfhi(a, "$v1")
    a.lw("$ra", 0, "$sp")
    a.lw("$v0", 4, "$sp")
    a.lw("$a0", 8, "$sp")
    a.addiu("$sp", "$sp", 16)
    a.addiu("$v1", "$v1", 1)
    a.label("rres_r")
    a.jr("$ra")
    a.nop()

    # rpal: a3 = palette set * 8 (s0 = the cursor / battle stage)
    a.label("rpal")
    a.ori("$t0", "$zero", RANDOM)
    a.bne("$s0", "$t0", "rpal_r")
    a.sll("$a3", "$s0", 3)
    a.ori("$a3", "$zero", QSET * 8)
    a.label("rpal_r")
    a.jr("$ra")
    a.nop()

    # rname: s6 = the stylised name table (v1 = the cursor / battle stage)
    a.label("rname")
    a.lui("$s6", _hi(NAMES_STOCK))
    a.ori("$t0", "$zero", RANDOM)
    a.bne("$v1", "$t0", "rname_r")
    a.addiu("$s6", "$s6", _lo(NAMES_STOCK) - 0x10000 if _lo(NAMES_STOCK) >= 0x8000 else _lo(NAMES_STOCK))
    a._i(lambda pc, L: 0x3C160000 | _hi(L["rnam"] - RANDOM * 42))              # lui s6
    a._i(lambda pc, L: 0x26D60000 | _lo(L["rnam"] - RANDOM * 42))              # addiu s6,s6
    a.label("rname_r")
    a.jr("$ra")
    a.nop()

    # roulette: rroulm (main pick) / rroulp (partner pick), a0 = the side struct
    a.label("rroulm")
    a.b("rroul")
    a.ori("$t7", "$zero", 0)
    a.label("rroulp")
    a.ori("$t7", "$zero", 1)
    a.label("rroul")
    a.lb("$t0", 1, "$a0")                           # side
    a.lui("$t2", 0x8004)
    a.sll("$t1", "$t0", 1)
    a.addu("$t2", "$t2", "$t1")
    a.lhu("$t1", RAW & 0xFFFF, "$t2")               # raw pad word of the side
    a._i(lambda pc, L: 0x3C0B0000 | _hi(L["cnt"]))  # lui t3,hi(cnt)
    a.addu("$t3", "$t3", "$t0")
    a._i(lambda pc, L: 0x916A0000 | _lo(L["cnt"]))  # lbu t2,lo(cnt)(t3)
    a.andi("$t4", "$t1", 0x800)
    a.beq("$t4", "$zero", "set")
    a.addu("$t6", "$zero", "$zero")                 # START up -> 0
    a.andi("$t5", "$t1", 0x1ff)
    a.bne("$t5", "$zero", "set")
    a.ori("$t6", "$zero", 0x80)                     # + a button / SELECT -> blocked
    a.sltiu("$t5", "$t2", 0x7f)
    a.addu("$t6", "$t2", "$t5")                     # +1, saturates at 0x7f; 0x80 stays
    a.label("set")
    a._i(lambda pc, L: 0xA16E0000 | _lo(L["cnt"]))  # sb t6,lo(cnt)(t3)
    a.sltiu("$t5", "$t6", HOLD)
    a.bne("$t5", "$zero", "stock")                  # held < 12 frames
    a.srl("$t5", "$t6", 7)
    a.bne("$t5", "$zero", "stock")                  # blocked
    a.lui("$t1", 0x8004)
    a.lhu("$t1", FRAME & 0xFFFF, "$t1")
    a.nop()
    a.andi("$t1", "$t1", 3)
    a.beq("$t1", "$zero", "roll")
    a.nop()
    a.lh("$v0", 0xc, "$a0")                         # other roulette frames: the cursor stays
    a.jr("$ra")
    a.nop()
    a.label("stock")
    a.bne("$t7", "$zero", "stock_p")
    a.nop()
    a.j(MOVE_M)
    a.nop()
    a.label("stock_p")
    a.j(MOVE_P)
    a.nop()
    a.label("roll")                                 # v0 = POOL[rand() % 17] (partner: never the side's main)
    a.addiu("$sp", "$sp", -16)
    a.sw("$ra", 0, "$sp")
    a.sw("$a0", 4, "$sp")
    a.sw("$t7", 8, "$sp")
    a.jal(RAND)
    a.nop()
    a.lw("$a0", 4, "$sp")
    a.lw("$t7", 8, "$sp")
    a.andi("$v0", "$v0", 0x7fff)
    a.ori("$t0", "$zero", len(POOL))
    _divu(a, "$v0", "$t0")
    _mfhi(a, "$t1")
    a._i(lambda pc, L: 0x3C0A0000 | _hi(L["pool"]))  # lui t2,hi(pool)
    a.addu("$t2", "$t2", "$t1")
    a._i(lambda pc, L: 0x914C0000 | _lo(L["pool"]))  # lbu t4,lo(pool)(t2)
    a.beq("$t7", "$zero", "roll_r")
    a.lb("$t0", 1, "$a0")                           # side
    a.nop()                                         # (load delay)
    a.sll("$t0", "$t0", 2)
    a.lui("$t3", 0x8004)
    a.addu("$t3", "$t3", "$t0")
    a.lh("$t3", 0x23b2, "$t3")                      # the side's main (0x800423b2 P1, 0x800423b6 P2)
    a.ori("$t5", "$zero", 0x24)
    a.bne("$t3", "$t5", "pchk")
    a.nop()
    a.ori("$t3", "$zero", 0x16)                     # main = Chun-Li's alternate costume: no Chun-Li partner
    a.label("pchk")
    a.bne("$t4", "$t3", "roll_r")
    a.addiu("$t1", "$t1", 1)                        # the roll is the main: the next pool entry
    a.sltiu("$t5", "$t1", len(POOL))
    a.bne("$t5", "$zero", "pnext")
    a.nop()
    a.addu("$t1", "$zero", "$zero")
    a.label("pnext")
    a._i(lambda pc, L: 0x3C0A0000 | _hi(L["pool"]))
    a.addu("$t2", "$t2", "$t1")
    a._i(lambda pc, L: 0x914C0000 | _lo(L["pool"]))
    a.label("roll_r")
    a.lw("$ra", 0, "$sp")
    a.addu("$v0", "$t4", "$zero")
    a.jr("$ra")
    a.addiu("$sp", "$sp", 16)
    code = a.assemble()
    return code, a.labels()


def sites(L):
    """{SELECT.BIN RAM address: (stock word, new word)}"""
    out = {0x8009d118: (0x906321e6, jal(L["rres"])),
           0x8009e5bc: (0x001038c0, jal(L["rpal"])),
           0x8009e5e8: (0x3c01800b, 0x3c010000 | _hi(L["uvt"])),
           0x8009e5f0: (0x8422474c, 0x84220000 | _lo(L["uvt"])),
           0x8009e5fc: (0x3c01800b, 0x3c010000 | _hi(L["uvt"] + 2)),
           0x8009e604: (0x8423474e, 0x84230000 | _lo(L["uvt"] + 2)),
           0x800a3e70: (0x3c16800c, jal(L["rname"])),
           0x800a3e74: (0x26d6fa50, 0)}
    for s, (t, lab) in ROUL_SITES.items():
        out[s] = (jal(t), jal(L[lab]))
    return out


def site_addrs():
    """SELECT.BIN RAM addresses of the in-place words extend_select changes (tools/mkap8disc.py: the 8 MB select check)"""
    import collections
    return sorted(sites(collections.defaultdict(lambda: SEL_BASE)))


def extend_select(cp, sel):
    """cp = the SELECT.BIN copy (stock file + pad + TEAM VERSUS module); sel = the stock SELECT.BIN -> new copy, labels"""
    assert cp[:len(sel)] != b"" and len(cp) % 4 == 0
    at = SEL_BASE + len(cp)
    code, L = build(at, sel)
    b = bytearray(cp + code)
    for s, (o, n) in sites(L).items():
        w = struct.unpack_from("<I", b, s - SEL_BASE)[0]
        assert w == o, "rndsel: SELECT.BIN %08x is %08x, expected stock %08x" % (s, w, o)
        struct.pack_into("<I", b, s - SEL_BASE, n)
    return bytes(b), L


# ---------------------------------------------------------------------------------------------------------- EXE
EXE_WORDS = [(0x80086d7c, 0x2842000b, 0x2842000c), (0x80086d84, 0x3402000a, 0x3402000b),     # per-frame clamp
             (0x80086e90, 0x2842000b, 0x2842000c), (0x80086e98, 0x3402000a, 0x3402000b)]     # screen-init clamp


def exe_patches(exe_read, L):
    out = []
    for a, o, n in EXE_WORDS:
        assert struct.unpack("<I", exe_read(a, 4))[0] == o, "rndsel: EXE %08x not stock" % a
        out.append((a, struct.pack("<I", n)))
    assert exe_read(NAME_SLOT, 22) == bytes(22), "rndsel: stage name slot 11 not free"
    assert exe_read(NAME_SLOT - 22, 22) == b"     MALL MAYHEM     \0", "rndsel: stage name slot 10 not stock"
    out.append((NAME_SLOT, bytes([0xA5]) * 22 if os.environ.get("RNDTRAP") == "1" else NAME_EXE))
    assert struct.unpack("<I", exe_read(0x80086f74, 4))[0] == 0x906321e6, "rndsel: EXE 0x80086f74 not stock"
    out.append((0x80086f74, struct.pack("<I", jal(L["rres"]))))
    return out


# ---------------------------------------------------------------------------------------------------------- DEB.SCR
DEB = "SCR0/DEB.SCR"
PIX, MAP0, SLOT = 0xc078, 0x44 + 12, (152, 200)
QX0 = 7                                             # first tile column of the glyph inside the 142 x 40 picture
CELL_ROW = 29                                       # sheet row of the free cells (texels all zero, no map entry)


def qglyph():
    """24 x 40 '?' (indices of the CLUT; 15 = transparent)"""
    W, H = 24, 40
    m = [[0] * W for _ in range(H)]
    cx, cy, ro, ri = 11.5, 11.5, 10.5, 4.6
    for y in range(H):
        for x in range(W):
            dx, dy = x - cx, y - cy
            r = (dx * dx + dy * dy) ** 0.5
            ring = ri <= r <= ro and (dy <= 0.5 or (dx >= 0 and dy < 8.5) or (dx < -2 and dy < 2.5))
            neck = 9 <= x <= 14 and 16 <= y <= 27
            dot = 9 <= x <= 14 and 31 <= y <= 37 and not (x in (9, 14) and y in (31, 37))
            if ring or neck or dot: m[y][x] = 1
    g = [[15] * W for _ in range(H)]
    for y in range(H):
        for x in range(W):
            if m[y][x]:
                t = y / H
                g[y][x] = 0 if t < 0.3 else 1 if t < 0.55 else 2 if t < 0.75 else 3
            elif any(0 <= y + j < H and 0 <= x + i < W and m[y + j][x + i] for j in (-1, 0, 1) for i in (-1, 0, 1)):
                g[y][x] = 13
    for y in range(H):
        for x in range(W):
            if g[y][x] < 3 and y + 1 < H and x + 1 < W and g[y + 1][x + 1] == 13: g[y][x] += 1
    return g


def deb_patches(deb):
    """deb = stock DEB.SCR bytes -> [(offset, bytes)]"""
    g = qglyph()
    tiles, cells, out = [], {}, []
    texel = lambda u, v: (deb[PIX + v * 1024 + u // 2] >> (4 * (u & 1))) & 15
    used = {struct.unpack_from("<I", deb, MAP0 + 4 * i)[0] >> 16 for i in range(64 * 32)}
    for ty in range(5):
        for tx in range(3):
            t = tuple(tuple(g[ty * 8 + y][tx * 8:tx * 8 + 8]) for y in range(8))
            if all(v == 15 for r in t for v in r): continue
            if t not in cells:
                cu = len(cells)
                u, v = cu * 8, CELL_ROW * 8
                assert (u | v << 8) not in used and all(texel(u + x, v + y) == 0 for x in range(8) for y in range(8)), \
                    "rndsel: DEB.SCR sheet cell (%d, %d) not free" % (cu, CELL_ROW)
                cells[t] = (u, v)
                for y in range(8):
                    row = bytes(t[y][2 * k] | t[y][2 * k + 1] << 4 for k in range(4))
                    out.append((PIX + (v + y) * 1024 + u // 2, row))
            u, v = cells[t]
            mx, my = SLOT[0] // 8 + QX0 + tx, SLOT[1] // 8 + ty
            o = MAP0 + 4 * (my * 64 + mx)
            assert struct.unpack_from("<I", deb, o)[0] == 0x19e0, "rndsel: DEB.SCR map entry (%d, %d) not blank" % (mx, my)
            out.append((o, struct.pack("<I", (0x19e0 + QCLUT) | (u | v << 8) << 16)))
    assert len(cells) <= 18
    return out


if __name__ == "__main__":
    sel = open(os.path.join(HERE, "..", "disc", "files", "P", "P4", "SELECT.BIN"), "rb").read()
    code, L = build(0x800c3000, sel)
    print(len(code), "B", {k: hex(v) for k, v in L.items()})
    deb = open(os.path.join(HERE, "..", "disc", "files", "SCR0", "DEB.SCR"), "rb").read()
    print(len(deb_patches(deb)), "DEB.SCR patches")
