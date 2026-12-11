"""RANDOM stage (and random character, see below) for MvC 1.1 - mktag.py `--random` (docs/RANDOM_SELECT.md).

Stage (VERSUS STAGE SELECT / HANDICAP screen, SEL01 overlay; addresses from docs/RANDOM_SELECT.md "MvC"):
  cursor 0x8007b780 (struct 0x8007b6e8 + 0x98): 0..8 = the VERSUS stages, 9 = Onslaught's arena (default with him),
  **10 = RANDOM** (new).  UP / DOWN cycle 0..8, RANDOM (DOWN from 8 -> RANDOM -> 0, UP from 0 -> RANDOM -> 8); value 9
  is skipped by the steps (it stays reachable only as Onslaught's default, as in MvC 1.1).
  S1 0x80191ac4 / 0x80191af0 (UP / DOWN step: `lbu v0,0x98(v1)`) -> `jal rup` / `jal rdn`; the stock +-1 in
     0x80191ad0 / 0x80191af8 -> nop (the stub steps and skips 9)
  S2 wrap 0x80191bac `li v0,8` -> `li v0,10` (< 0 -> RANDOM), 0x80191bb8 `slti v0,v1,9` -> `slti v0,v1,11` (>= 11 -> 0)
  S3 name 0x80191dec / 0x80191df8 / 0x80191e04 (length) and 0x80191e78 / 0x80191e84 / 0x80191e90 (draw): the pointer table 0x801b01f8 -> our 11-entry copy (entries 0..9 stock,
     10 -> "RANDOM"), same instruction count (the `addiu` folded into the `lw` offset, its slot = the lb load delay)
  S4 screen exit 0x8018f070 `lbu v1,-0x4880(v0)` (copy to the battle stage byte 0x8007bdd9) -> `jal rres`: cursor 10 ->
     (rand() & 0x7fff + frame counter 0x8007b748) % 9: uniform over 0..8 with the game's RNG 0x8003bc88; the counter
     makes the confirm frame count (the RNG alone does not move while the screen waits).  Else the cursor.  The cursor
     stays 10 (RANDOM).
  S5 default on entering the screen: 0x8018eef4 `sb a0,0x98(s0)` (cursor = (rand() & 7) + 1, stock) -> `jal rdef`
     (its delay slot = the stock `lh v0` next word): the store is skipped when the cursor is RANDOM from the last select.
     rand() is still called (same RNG phase as stock).  The stock Onslaught override (-> 9) follows, unchanged.  The
     clamp 0x8018ef3c `slti v0,v0,9` -> `slti v0,v0,11` keeps 10.
  E1 EXE 0x800470c8 (VERSUS branch of the battle-stage routine 0x80047074: `lbu v1,0x98(a0)` = the cursor) ->
     `lbu v1,0x6f1(a0)` = the battle stage byte itself: never 10.  0x80047074 runs at the screen init 0x8018ef7c (before
     S4, which then sets the byte) and from the battle setup 0x80046d84 (after S4).
Code + data: SEL01 last-sector slack 0x801edbe0..0x801edcac (between arcbal's hook and onsl's oclr; CODESPACE.md).
"""
import hashlib, os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "..", "tools"))
from selscreen import FILE, BASE
from mipsasm import Asm, REG

RAND = 0x8003bc88
AT, END = 0x801edbe0, 0x801edcac              # slack claim (onsl.OCLR_AT = 0x801edcac)
RANDOM = 10
NAMES = 0x801b01f8                            # stock stage-name pointer table (0..9)
EXE_SITE = (0x800470c8, 0x90830098, 0x908306f1)   # lbu v1,0x98(a0) -> lbu v1,0x6f1(a0)


def jal(t): return 0x0C000000 | (t >> 2 & 0x3ffffff)
def _hi(v): return ((v + 0x8000) >> 16) & 0xFFFF
def _divu(a, rs, rt): a.word(0x0000001B | REG[rs] << 21 | REG[rt] << 16)
def _mfhi(a, rd): a.word(0x00000010 | REG[rd] << 11)


def _br(a, op, rs, rt, target):
    """beq (4) / bne (5) to an absolute address"""
    a._i(lambda pc, L: op << 26 | REG[rs] << 21 | REG[rt] << 16 | (((target - (pc + 4)) >> 2) & 0xFFFF))


def build(sel=None):
    """sel = SEL01 bytes (for the stock name pointers); None = placeholders (size only)"""
    a = Asm(AT)
    # rup / rdn: v1 = 0x8007b6e8; v0 = cursor -+ 1, value 9 skipped (t0 / t1 free in 0x801919a0)
    a.label("rup")
    a.b("rstep")
    a.addiu("$t1", "$zero", -1)
    a.label("rdn")
    a.addiu("$t1", "$zero", 1)
    a.label("rstep")
    a.lbu("$v0", 0x98, "$v1")
    a.ori("$t0", "$zero", 9)
    a.addu("$v0", "$v0", "$t1")
    a.bne("$v0", "$t0", "rstep_r")
    a.nop()
    a.addu("$v0", "$v0", "$t1")                  # 9 -> 8 (UP) / 10 (DOWN)
    a.label("rstep_r")
    a.jr("$ra")
    a.nop()
    # rres: v1 = battle stage for the cursor; v0 = 0x80080000 on return (the caller's delay-slot lui)
    a.label("rres")
    a.lui("$v1", 0x8008)
    a.lbu("$v1", -0x4880, "$v1")
    a.ori("$t0", "$zero", RANDOM)
    a.bne("$v1", "$t0", "rres_r")
    a.addiu("$sp", "$sp", -8)
    a.sw("$ra", 0, "$sp")
    a.jal(RAND)
    a.nop()
    a.lui("$t1", 0x8008)
    a.lhu("$t1", -0x48b8, "$t1")                 # 0x8007b748: game frame counter (the confirm frame varies the roll;
    a.andi("$v0", "$v0", 0x7fff)                 # the RNG alone is fixed between two rand() calls)
    a.ori("$t0", "$zero", 9)
    a.addu("$v0", "$v0", "$t1")
    _divu(a, "$v0", "$t0")
    _mfhi(a, "$v1")
    a.lw("$ra", 0, "$sp")
    a.label("rres_r")
    a.addiu("$sp", "$sp", 8)
    a.jr("$ra")
    a.lui("$v0", 0x8008)
    # rdef: s0 = 0x8007b6e8, a0 = the stock random default; keep RANDOM
    a.label("rdef")
    a.lbu("$t0", 0x98, "$s0")
    a.ori("$t1", "$zero", RANDOM)
    a.beq("$t0", "$t1", "rdef_r")
    a.nop()
    a.sb("$a0", 0x98, "$s0")
    a.label("rdef_r")
    a.jr("$ra")
    a.nop()
    # name pointer table (11 entries) + string
    a.label("names")
    ptr = [struct.unpack_from("<I", sel, NAMES - BASE + 4 * i)[0] if sel else 0 for i in range(10)]
    for p in ptr: a.word(p)
    a._i(lambda pc, L: L["str"])
    a.label("str")
    a.blob(b"RANDOM\0\0")
    code = a.assemble()
    assert AT + len(code) <= END, "rndsel: stage code %d B > slack %d B" % (len(code), END - AT)
    return code, a.labels()


def sites(L):
    """{RAM address: (stock word, new word)} in SEL01"""
    T = L["names"]
    return {
        0x80191ac4: (0x90620098, jal(L["rup"])), 0x80191ad0: (0x2442ffff, 0),
        0x80191af0: (0x90620098, jal(L["rdn"])), 0x80191af8: (0x24420001, 0),
        0x80191bac: (0x24020008, 0x2402000a), 0x80191bb8: (0x28620009, 0x2862000b),
        0x80191dec: (0x3c03801b, 0x3c030000 | _hi(T)),          # lui v1,hi(T)
        0x80191df8: (0x246301f8, 0),                             # (lb load delay)
        0x80191e04: (0x8c440000, 0x8c440000 | (T & 0xFFFF)),    # lw a0,lo(T)(v0)   (length / centring)
        0x80191e78: (0x3c03801b, 0x3c030000 | _hi(T)),          # the same three words at the draw call 0x80020f10
        0x80191e84: (0x246301f8, 0),
        0x80191e90: (0x8c440000, 0x8c440000 | (T & 0xFFFF)),
        0x8018f070: (0x9043b780, jal(L["rres"])),
        0x8018eef4: (0xa2040098, jal(L["rdef"])),
        0x8018ef3c: (0x28420009, 0x2842000b),
    }


def check_file(data):
    """SEL01 as the earlier patches left it: our sites stock, the slack span free, stock name table"""
    code, L = build(data)
    for a, (o, n) in sites(L).items():
        w = struct.unpack_from("<I", data, a - BASE)[0]
        assert w == o, "rndsel: %s +%x (%08x) is %08x, expected stock %08x" % (FILE, a - BASE, a, w, o)
    assert data[AT - BASE:END - BASE] == bytes(END - AT), "rndsel: SEL01 slack %08x-%08x not free" % (AT, END)
    for i in range(10):
        p = struct.unpack_from("<I", data, NAMES - BASE + 4 * i)[0]
        assert BASE <= p < AT, "rndsel: stage name pointer %d = %08x" % (i, p)
    for lo, hi in DEAD:                              # roulette spans: the stock function words (sha1 of the stock spans)
        assert hashlib.sha1(data[lo - BASE:hi - BASE]).hexdigest() == DEAD_SHA[lo], "rndsel: SEL01 %08x-%08x not stock" % (lo, hi)


# random character (roulette) spans: SEL01 functions with no static reference (scratchpad deadsel.py: no jal / j / branch /
# data word / lui+lo pair from SEL01 or the EXE), stock in mvc_11_a7; break-fill trap test before use (RNDTRAP=1)
DEAD = [(0x8018e0f8, 0x8018e134), (0x801930cc, 0x80193110), (0x8019bcd4, 0x8019bd50)]
DEAD_SHA = {0x8018e0f8: "c617b3d18f5643693d4d615b6b90a0e8c89c8ebe",
            0x801930cc: "60d6ee03ad15dc5a55cd364fb9c5e6b498887ac9",
            0x8019bcd4: "33d9d5bcd2ce7f49fc70b98f75401082b271ba9c"}


def trap_patches():
    return [(FILE, lo - BASE, struct.pack("<I", 0x0000000D) * ((hi - lo) // 4)) for lo, hi in DEAD]


def overlay_patches(data):
    """data = SEL01 bytes (stock name pointers)"""
    code, L = build(data)
    out = [(FILE, AT - BASE, code)]
    if os.environ.get("RNDTRAP") == "1":             # TEST builds: the roulette spans break-filled, no roulette
        out += trap_patches()
    else:
        out += roul_patches(data)
    out += [(FILE, a - BASE, struct.pack("<I", n)) for a, (o, n) in sorted(sites(L).items())]
    return out


def exe_patches(rd):
    """rd(addr) -> EXE word; [(addr, bytes)]"""
    a, o, n = EXE_SITE
    assert rd(a) == o, "rndsel: EXE %08x is %08x, expected stock %08x" % (a, rd(a), o)
    return [(a, struct.pack("<I", n))]


if __name__ == "__main__":
    code, L = build()
    print(len(code), "B of", END - AT, {k: hex(v) for k, v in L.items()})


# ---- random character: hold START = roulette (user decision 2026-12-01) -------------------------------------------
# The cursor-move call of the select (main pick 0x8018fac4 and partner pick 0x80190e50: `jal 0x80190ba0`, a0 = the
# side's select object, +1 side, +0xa cursor = character code = id * 2; returns the new cursor) -> `jal rroul`:
#   raw pad word 0x800287b0 + 2 * side (as 0x80190f60 reads it: 0x800 START, low byte + 0x100 = buttons / SELECT)
#   cnt[side]: START up -> 0; START + any button / SELECT -> 0x80 (blocked until START is released); START alone -> +1
#   cnt in 12..0x7f (START held alone for 12 frames) -> roulette: every 4th frame (game frame counter 0x8007b748)
#   a random code of POOL (rand() % 21), other frames the cursor stays; else the stock move.
# Rule for MvC's stock START + confirm variants (Ryu / Zangief): START and the confirm within 12 frames never roll,
# and a button press blocks the roulette until START is released (the partner pick after a START + confirm main does
# not roll).  The stock code then moves the hover figure / name (compares ids each frame), confirm is stock: colour by
# button, SELECT variants, the partner loop 0x80190e28 re-asks when the roll equals the main (same-character rule).
# POOL: the 15 grid cells + Roll's cell + the 5 hidden secret cells (Red Venom, Orange Hulk, Gold War Machine, Shadow
# Lady, Lilith; nav table 0x801b011c, all open since selscreen.py 2); not Onslaught (0x22).
POOL = [0x02, 0x04, 0x06, 0x08, 0x0a, 0x0c, 0x0e, 0x10, 0x12, 0x14, 0x16, 0x18, 0x1a, 0x1c, 0x1e, 0x20,
        0x24, 0x26, 0x28, 0x2a, 0x2c]
MOVE = 0x80190ba0
ROUL_SITES = (0x8018fac4, 0x80190e50)
DATA_AT, CODE_A, CODE_B = DEAD[0][0], DEAD[2][0], DEAD[1][0]
HOLD = 12


def build_roul():
    """[(addr, bytes)] of the three spans; labels"""
    st, pool = DATA_AT, DATA_AT + 4
    d = bytes(4) + bytes(POOL) + bytes(-(4 + len(POOL)) % 4)
    b = Asm(CODE_B)
    b.label("roll")                              # v0 = POOL[rand() % 21]
    b.addiu("$sp", "$sp", -8)
    b.sw("$ra", 0, "$sp")
    b.jal(RAND)
    b.nop()
    b.andi("$v0", "$v0", 0x7fff)
    b.ori("$t0", "$zero", len(POOL))
    _divu(b, "$v0", "$t0")
    _mfhi(b, "$t1")
    b.lui("$t2", _hi(pool))
    b.addu("$t2", "$t2", "$t1")
    b.lbu("$a1", pool & 0xFFFF, "$t2")
    b.lw("$ra", 0, "$sp")
    b.addu("$v0", "$a1", "$zero")                # v0 = a1 = the new cursor, as 0x80190ba0 returns it (the caller's
    b.jr("$ra")                                  # next call 0x801917a8 reads a1)
    b.addiu("$sp", "$sp", 8)
    cb = b.assemble()
    a = Asm(CODE_A)
    a.label("rroul")
    a.lb("$t0", 1, "$a0")                        # side
    a.lui("$t2", 0x8003)
    a.sll("$t1", "$t0", 1)
    a.addu("$t2", "$t2", "$t1")
    a.lhu("$t1", -0x7850, "$t2")                 # raw pad word
    a.lui("$t3", _hi(st))
    a.addu("$t3", "$t3", "$t0")
    a.lbu("$t2", st & 0xFFFF, "$t3")             # cnt[side]
    a.andi("$t4", "$t1", 0x800)
    a.beq("$t4", "$zero", "set")
    a.addu("$t6", "$zero", "$zero")              # START up -> 0
    a.andi("$t5", "$t1", 0x1ff)
    a.bne("$t5", "$zero", "set")
    a.ori("$t6", "$zero", 0x80)                  # + a button / SELECT -> blocked
    a.sltiu("$t5", "$t2", 0x7f)
    a.addu("$t6", "$t2", "$t5")                  # +1, saturates at 0x7f; 0x80 stays
    a.label("set")
    a.sb("$t6", st & 0xFFFF, "$t3")
    a.sltiu("$t5", "$t6", HOLD)
    _br(a, 5, "$t5", "$zero", MOVE)              # bne -> the stock move (held < 12 frames)
    a.srl("$t5", "$t6", 7)
    _br(a, 5, "$t5", "$zero", MOVE)              # blocked -> the stock move
    a.lui("$t1", 0x8008)
    a.lhu("$t1", -0x48b8, "$t1")                 # frame counter
    a.nop()
    a.andi("$t1", "$t1", 3)
    _br(a, 4, "$t1", "$zero", CODE_B)            # beq: every 4th frame a roll
    a.nop()
    a.lh("$a1", 0xa, "$a0")                      # other roulette frames: the cursor stays (v0 = a1, as the stock move)
    a.nop()
    a.jr("$ra")
    a.addu("$v0", "$a1", "$zero")
    ca = a.assemble()
    for at, c, (lo, hi) in ((DATA_AT, d, DEAD[0]), (CODE_A, ca, DEAD[2]), (CODE_B, cb, DEAD[1])):
        assert at == lo and at + len(c) <= hi, "rndsel roulette: %d B at %08x > span %d B" % (len(c), at, hi - lo)
    return [(DATA_AT, d), (CODE_A, ca), (CODE_B, cb)], a.labels()


def roul_patches(data):
    """SEL01: spans stock (checked), code + data, the two call sites"""
    parts, L = build_roul()
    stock_sel = data
    out = []
    for at, c in parts:
        out.append((FILE, at - BASE, c))
    for s in ROUL_SITES:
        w = struct.unpack_from("<I", stock_sel, s - BASE)[0]
        assert w == jal(MOVE), "rndsel roulette: %08x is %08x, not jal %08x" % (s, w, MOVE)
        out.append((FILE, s - BASE, struct.pack("<I", jal(L["rroul"]))))
    return out
