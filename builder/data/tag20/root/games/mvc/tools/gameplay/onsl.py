"""Playable Onslaught (form 1) - mktag.py `--onsl` (prototype, 2026-11-21).  Patches in DAT/SEL01.ARC (selscreen.BASE)
+ tagload.c ONSL.  Without the flag nothing changes.

Stock facts (Beetle, work/onsl probes p1-p3; SEL01 code):
* The PS1 port already has a playable Onslaught: hidden cell Wolverine DOWN (cursor table 0x801b011c: cell 8 down ->
  0x22), open when ANY unlock bit of the memory-card word 0x8007b72c is set (0x80190ce0 `lw v0,-0x48d4(v0)`), blocked
  in CROSS OVER and when both sides are human and the other one already picked Onslaught (0x80190d18..).  Picking him
  (state 2, 0x8018fda0: cursor 0x22) skips the partner (+4 += 8; TEAM partner word = 0x22 = main) and the select sets
  stage 9 (his arena).  Stock VERSUS on the stock disc: he walks / attacks / specials under P1 input, 1v1 rules.
* rc4.10 (cell locked unless the card has a bit): picking him there -> tag loader declined 0xfc (slot 0) -> stock
  loading under the tag build -> NOW LOADING hang (Beetle, p2.py).  Latent for players whose card unlocked anything.

Patch (only with the flag):
  O1 0x80190ce0 `lw v0,-0x48d4(v0)` -> `li v0,-1`: the Onslaught cell is always open (like selscreen's six secrets).
  tagload.c ONSL: Onslaught accepted as P1 or P2 main (solo: his partner word shares his slot, like the arcade boss);
  the stage-9 RAM top (TOP_ONSL) is chosen by the stage byte (9 only with Onslaught) instead of "P2 main == 0x11".
"""
import os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "..", "..", "tools")]
import region
from selscreen import FILE, BASE, HOOK_LIMIT

FIXED = {    # RAM address: (stock word, new word)
    0x80190ce0: (0x8C42B72C, 0x2402FFFF),     # O1 Onslaught cell: `lw v0,-0x48d4(v0)` (unlock word) -> `li v0,-1`
}


def overlay_patches(argv=()):
    """[(file, offset, bytes)] for DAT/SEL01.ARC (after selscreen / assistsel / asopt)"""
    out = [(FILE, a - BASE, struct.pack("<I", n)) for a, (o, n) in sorted(FIXED.items())]
    if "--onslfix" in sys.argv:                      # F3 select hover: his figure + name plate on the hidden cell (below)
        out += [(FILE, a - BASE, struct.pack("<I", n)) for a, (o, n) in sorted(FIX_SEL.items())]
    if "--assistsel" in argv:                        # R: no special-partner roulette / picker for an Onslaught side
        code, site = oclr(argv)
        out += [(FILE, OCLR_AT - BASE, code), (FILE, ROU_SITE - BASE, struct.pack("<I", site))]
    return out


# F3 (--onslfix) select hover: the big figure object (SEL01 0x80193740 state machine) stores the id and stops when the
# cursor is the hidden cell 0x22 (0x8019394c), and the name plate that follows it waits while the figure's id is 0x22
# (0x801978a4) -> nothing on hover, his figure / name only after the pick.  Both branches made unconditional: the stock
# figure + name animations for id 0x22 (the ones the pick shows) run on hover like every other character.
FIX_SEL = {0x8019394c: (0x14430004, 0x10000004),     # bne v0,v1,+4 (cursor != 0x22 -> setup) -> b (always set up)
           0x801978a4: (0x14620006, 0x10000006),     # bne v1,v0,+6 (id != 0x22 -> show)    -> b (always show)
# F6 (MvC 1.1, issue #14) VERSUS stage select with Onslaught: the STAGE SELECT / HANDICAP input 0x801919a0 first sets
# 0x8007b780 = 9 and skips the input when either main word (0x8007bede / 0x8007c2ee) is 0x22, every frame -> the stage
# was locked to his arena (SEL01 0x8018f070 copies 0x8007b780 to the stage byte at the exit, after 0x80047074).  Both
# tests dropped: the default stays 9 (set by the select end 0x8018ef00), UP / DOWN then cycles 0..8 like every pick (9
# is not reachable again until the next select).  On a normal stage the F1 follow-up / FIX_STG9 rules apply as in ARCADE.
           0x80191a84: (0x10450005, 0x00000000),     # beq v0,a1,0x80191a9c (P1 main 0x22 -> force 9) -> nop
           0x80191a94: (0x14450005, 0x10000005)}     # bne v0,a1,0x80191aac (P2 main != 0x22 -> input) -> b (always input)


def check_file(data):
    if "--onslfix" in sys.argv:
        for a, (o, n) in FIX_SEL.items():
            assert struct.unpack_from("<I", data, a - BASE)[0] == o, f"{FILE} +{a - BASE:x}: not stock (onslfix)"
    for a, (o, n) in FIXED.items():
        assert struct.unpack_from("<I", data, a - BASE)[0] == o, f"{FILE} +{a - BASE:x}: not stock (onsl)"


# ---- form 1 only for a HUMAN Onslaught (static RE helper 2026-11-21; obj+3 = 1 human / 0 CPU, so the arcade boss is stock)
# PL11 code (tag-loaded item only: mktag a0_item patches the code part after the relocation check; offsets = A0 file
# offsets, same in PL11_10 / PL11_20; RAM = file + 0x80161cdc in the P2 slot)
PL11 = {
    0x41F0: (0x00000000, 0x82080003),   # A1 0x80165ecc hit handler: nop -> lb t0,3(s0) (human flag)
    0x4204: (0x00000000, 0x15000016),   # A2 0x80165ee0 nop -> bnez t0,0x80165f3c: human life 0 = normal KO (no clamp to 1,
                                        #    no fight state 4 = no transformation into form 2)
    # D life bonus (balance): human Onslaught takes half damage = the defender multiplier obj+0x12c (x N/32, 0 = off, read
    #   by the common damage calc 0x8003a28c at 0x8003a494) set to 16 in his hit handler 0x80165e18 before the damage call
    #   0x80165e8c; CPU boss: 0 (stock).  His own defence row is already ~0.75x an average character, so human = ~0.37x:
    #   one bar ~ the arcade boss's two forms.  Throws (0x8003a608 branch) are not halved.
    0x4160: (0x00000000, 0x82080003),   # D1 0x80165e3c nop -> lb t0,3(s0)
    0x416C: (0x00000000, 0x00084100),   # D2 0x80165e48 nop -> sll t0,t0,4
    0x4190: (0x00000000, 0xA208012C),   # D3 0x80165e6c nop -> sb t0,0x12c(s0)
    0x103C: (0x00000000, 0x82280003),   # B1 0x80162d18 nop -> lb t0,3(s1)
    0x1050: (0x24020002, 0x25020002),   # B2 0x80162d2c li v0,2 -> addiu v0,t0,2: human never sees "state 2" (timer < 31 ->
                                        #    transform request) as 2 (compares with 3)
}
# ONSLCPU (--onslcpu, MvC 1.1 r8, GitHub #28): a CPU Onslaught OFF his arena (VERSUS CPU / TEAM VERSUS let the stage be
# chosen since #14; the tester's case: VERSUS CPU, Lilith + Morrigan vs CPU Onslaught on stage 2).  His form-1 code
# clamps a CPU Onslaught's life at 1 and starts the form-2 transformation, and the timer path asks for it too; that
# sequence needs stage 9 -> endless loop (no HUD, Onslaught alternating two poses, garbage text).  The match end (EXE
# 0x8004bfb0) also sets b828+0x39 = -1 for a CPU Onslaught loser (= wait for the stage-9 death sequence).
#   L  tagload.c ONSLCPU, when an Onslaught item loads and the stage byte 0x8007bdd9 != 9 (after the relocation, before
#      the loader's I-cache flush): the human-flag reads A1 / B1 (`lb t0,3(sX)`, file offsets STG_WORDS) -> `ori t0,zero,1`
#      in that loaded copy: the playable KO rules (normal KO, no transformation request).  Damage stays the boss's (D1 is
#      not changed: the loader blob had room for two words only).
#   X  EXE 0x8004bfb0 `lh v1,0x4e(s0)` (loser id) -> `j ONSX` (its delay slot, the stock `addiu v0,zero,0x22`, runs
#      first); ONSX: the stock load, then off stage 9 v1 = -2 (never 0x22: no death wait); `j 0x8004bfb8`.  Code: EXE
#      0x80032830.. (r7's fix11 VCE span, stageanim chunk B, fnscan dead; free again since r8's --vcmusic).
# Stage 9 (ARCADE boss, VERSUS default with him) keeps the stock boss.
STG_WORDS = tuple(region.file_at("DAT/PL11_10.A0", x) for x in (0x41F0, 0x103C))                             # PL11 file offsets of A1, B1 (lb t0,3(s0 / s1) after PL11)
ONSX_SITE, ONSX_OLD, ONSX_AT, ONSX_END = 0x8004bfb0, 0x8603004E, 0x80032830, 0x80032864


def cpu_exe_patches(exe_read=None):
    """--onslcpu EXE words (X above); exe_read(addr, n) of the image being built (else the stock EXE)"""
    sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "..", "tools"))
    import mipsasm
    from mipsasm import Asm
    mipsasm.REG.setdefault("$s4", 20)                # (mipsasm lists s0-s3 only)
    stock = open(os.path.join(HERE, "..", "..", "disc", "SLUS_010.59"), "rb").read()
    st = lambda a, n: stock[a - 0x80010000 + 0x800:a - 0x80010000 + 0x800 + n]
    rd = exe_read or st
    a = Asm(ONSX_AT)
    a.lh("$v1", 0x4e, "$s0")                         # the replaced word: the loser's id * 2
    a.lbu("$t0", 0x5b1, "$s4")                       # stage 0x8007bdd9 (s4 = 0x8007b828)
    a.addiu("$t1", "$zero", 9)
    a.beq("$t0", "$t1", "back")                      # his arena: stock
    a.nop()
    a.addiu("$v1", "$zero", -2)                      # off it: never the 0x22 test -> no stage-9 death wait
    a.label("back")
    a.j(ONSX_SITE + 8)
    a.nop()
    c = a.assemble()
    assert ONSX_AT + len(c) <= ONSX_END
    assert struct.unpack("<I", rd(ONSX_SITE, 4))[0] == ONSX_OLD, "onslcpu: EXE %08x not stock" % ONSX_SITE
    assert rd(ONSX_AT, len(c)) == st(ONSX_AT, len(c)), "onslcpu: EXE %08x not stock (used by another flag)" % ONSX_AT
    return [(ONSX_SITE, struct.pack("<I", 0x08000000 | (ONSX_AT >> 2 & 0x3ffffff))), (ONSX_AT, bytes(c))]


# DEATH (--onsldeath, MvC 1.1 r10, GitHub #28 follow-up): an Onslaught KO'd off his arena (or a human one anywhere) kept
# shaking through the KO, the win screen and PERFECT.  Stock facts (Beetle, ARCADE boss vs Lilith + Morrigan, mvc_11_r9):
# * form 1 has no knock-down / KO fall.  His stock "defeat" is the transformation pose: routine POSE (PL11 0x10C4; set-up
#   once: anim 4/6, sound 0x3f5, aura effect, +0x394 = -1; then STEP every frame: a two-frame loop, 0x11e = 0x7fff)
#   under the pink hit flash; ~74 frames later the stage-9 module hides him (obj+1 = 0) behind a white-out and builds the
#   giant (form 2), whose own death is a stage-9 white-out + energy bubbles (stage module, not portable).
# * his neutral handler (dispatch on obj+0xc8, case 0 = CASE0) calls POSE for the loser from phase 12 on (POSEBLK, the
#   `jal POSE` / `j exit` pair); nothing ever hides him off stage 9 -> the endless shake.  Phase 10 (KO): plain stand.
# Patch (item code appended before the time-over stub; branches are PC-relative; the two redirected words are relocated
# by the loader like the stock ones: a PTR (case table) and a J26 (jal)):
#   H2  case-0 table entry -> h2: stage != 9 or human (obj+3) and life <= 0 -> POSEBLK (the pose from the KO on, as the
#       stock form-1 KO does), else CASE0 (stock)
#   H1  POSE's per-frame `jal STEP` -> h1: same gate, life <= 0: +0x394 counts down from -1; after DTH_N calls obj+1 = 0
#       (he is gone, as stock form 1 leaves), then STEP (stock)
# CPU Onslaught on stage 9 (the ARCADE boss: form 1 -> form 2 -> death) never takes the new paths.
DTH_TAB0 = 0xEE50       # PL11 case table entry obj+0xc8 == 0 (PTR, -> CASE0)
DTH_CASE0 = 0x17EC
DTH_POSEBLK = 0x1820    # jal POSE ; move a0,s1 ; j exit
DTH_POSE = 0x10C4
DTH_S1 = 0x10E4         # in POSE: jal STEP (after the set-up)
DTH_STEP = 0x11A0
DTH_TAB0, DTH_CASE0, DTH_POSEBLK, DTH_POSE, DTH_S1, DTH_STEP = (region.file_at("DAT/PL11_10.A0", x) for x in (DTH_TAB0, DTH_CASE0, DTH_POSEBLK, DTH_POSE, DTH_S1, DTH_STEP))
DTH_N = 74              # POSE calls until he is gone (stock form 1: ~74 frames of pose before the white-out)


def _br(a, op, rs, rt, target):
    """branch to an absolute item offset (org = item offsets)"""
    R = __import__("mipsasm").REG
    a._i(lambda pc, L: op << 26 | R[rs] << 21 | rt << 16 | (((target - (pc + 4)) >> 2) & 0xFFFF))


def death_hook(at):
    """--onsldeath code at item offset `at` (h2, h1)"""
    sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "..", "tools"))
    from mipsasm import Asm
    a = Asm(at)

    def gate(o):                                     # t1 = 0 only for a CPU Onslaught on stage 9 (stock)
        a.lui("$t1", 0x8008)
        a.lbu("$t1", -0x4227, "$t1")                 # stage 0x8007bdd9
        a.lb("$t2", 3, o)                            # human flag
        a.addiu("$t1", "$t1", -9)
        a.or_("$t1", "$t1", "$t2")
    a.label("h2")                                    # s1 = obj (neutral handler)
    gate("$s1")
    _br(a, 4, "$t1", 0, DTH_CASE0)                   # beq t1,zero,CASE0
    a.lh("$t0", 0x294, "$s1")                        # life
    a.nop()
    a.addiu("$t0", "$t0", -1)
    _br(a, 1, "$t0", 0, DTH_POSEBLK)                 # bltz: life <= 0 -> the loser pose now
    a.nop()
    _br(a, 4, "$zero", 0, DTH_CASE0)                 # b CASE0
    a.nop()
    a.label("h1")                                    # a0 = obj (POSE, per frame)
    gate("$a0")
    _br(a, 4, "$t1", 0, DTH_STEP)
    a.lb("$t0", 0x394, "$a0")                        # -1 after the set-up
    a.lh("$t4", 0x294, "$a0")
    a.addiu("$t3", "$t0", DTH_N)
    a.addiu("$t4", "$t4", -1)
    _br(a, 1, "$t4", 1, DTH_STEP)                    # bgez: life > 0 (time-over loser): stock
    a.nop()
    a.bltz("$t3", "hide")
    a.addiu("$t0", "$t0", -1)
    _br(a, 4, "$zero", 0, DTH_STEP)
    a.sb("$t0", 0x394, "$a0")
    a.label("hide")
    _br(a, 4, "$zero", 0, DTH_STEP)
    a.sb("$zero", 1, "$a0")                          # gone
    code = a.assemble()
    L = a.labels()
    return region.code(code), L["h2"], L["h1"]


def death_patch(part, at, r):
    """part = mktag partA with death_hook(at) appended; r = the PL11 relocation (reloc.Reloc)"""
    b = bytearray(part)
    w = lambda o: struct.unpack_from("<I", b, o)[0]
    j26 = lambda x: (x & 0x3FFFFFF) << 2
    assert w(DTH_POSEBLK) >> 26 == 3 and w(DTH_S1) >> 26 == 3, "onsldeath: PL11 pose call sites not jal"
    link = j26(w(DTH_POSEBLK)) - DTH_POSE                             # link address of item offset 0 (low 28 bits)
    assert j26(w(DTH_S1)) == link + DTH_STEP, "onsldeath: PL11 STEP call not stock"
    assert w(DTH_TAB0) & 0x0FFFFFFF == link + DTH_CASE0, "onsldeath: PL11 case table not stock"
    assert DTH_TAB0 // 4 in r.ptr and DTH_S1 // 4 in r.j26, "onsldeath: redirected words not relocated"
    _, h2, h1 = death_hook(at)
    struct.pack_into("<I", b, DTH_TAB0, w(DTH_TAB0) + h2 - DTH_CASE0)
    struct.pack_into("<I", b, DTH_S1, (w(DTH_S1) & 0xFC000000) | ((link + h1) >> 2 & 0x3FFFFFF))
    return bytes(b)


# EXE: match end 0x8004ba38 sets b828+0x39 = -1 for an Onslaught loser -> phase 10 waits for the stage-9 death sequence,
# which never starts on a time over (life > 0): endless phase 10.  Human losers skip the flag.
EXE = {
    0x8004bf54: (0x14400016, 0x1440001B),   # C bnez v0,0x8004bfb0 -> bnez v0,0x8004bfc4
}


# F2 (--onslfix) damage dealt: measured (work/onslfix onsko.py --dmgout / dmgctl.py, same 60 s scripted attack loop vs
# team 9,a, ARCADE BALANCE OFF or ON = the same) a human Onslaught dealt 228 per minute, normal characters 390-690 (median
# ~580).  The common damage calc 0x8003a28c multiplies by the ATTACKER's +0x12b (x N/32, 0 = off; never written by the game)
# -> for a human Onslaught +0x12b = 4 x his +0x12c (= 16, D above) = 64: his hits x2.  Three free slots of his hit handler,
# after D (no call in between): set the first time he is hit, kept for the match.  CPU boss: +0x12c = 0 -> 0 (stock).
FIX_PL11 = {
    0x41E0: (0x00000000, 0x9208012C),   # E1 0x80165ebc nop -> lbu t0,0x12c(s0)  (16 human / 0 CPU)
    0x4270: (0x00000000, 0x00084880),   # E2 0x80165f4c nop -> sll t1,t0,2       (load-delay slot of lhu v1: no v1 use)
    0x4284: (0x00000000, 0xA209012B),   # E3 0x80165f60 nop -> sb t1,0x12b(s0)   (load-delay slot of lb v0: no v0 use)
    # F  his copy of the opponent (it takes his partner's seat, stage 9).  The set-up 0x80165b88 names the opponent who fights
    #   (+0xd8), then the common object reset 0x8002d2f8 puts the other side's first fighter there, and the copy takes the number
    #   of his sprite files (+0x73) from that one.  With the other two changed over: the partner's body with the first fighter's
    #   sprites, a part count out of nowhere, the drawing list runs through address 0 and the picture stops.  Taken from
    #   Onslaught's own +0xd8 (s4): the same fighter on the original disc.
    0x3FE4: (0x8E4200D8, 0x8E8200D8),   # F  0x80165cc0 lw v0,0xd8(s2) -> lw v0,0xd8(s4)
}


def pl11_patch(part):
    """part = mktag a0_item partA of char 0x11 (file offsets) -> patched bytes"""
    b = bytearray(part)
    for o, (old, new) in (list(PL11.items()) + (list(FIX_PL11.items()) if "--onslfix" in sys.argv else [])):
        o = region.file_at("DAT/PL11_10.A0", o)
        assert struct.unpack_from("<I", b, o)[0] == old, f"PL11 +{o:x}: not stock (onsl)"
        struct.pack_into("<I", b, o, new)
    return bytes(b)


# Japanese disc: the 4th section of PL11_10.A0 (the pointer 0x80078a4c, "giant-form block" in the older notes) is the font of
# his speech between the forms: 16x16 glyphs, 4 bits per pixel, pages of 256 x 256.  The US file has three pages, the
# Japanese one five (kanji), of which the 67 lines and the 23 names use 264 glyphs.  Those move together (one page and one
# row) and the text gets the new numbers: 35 KB instead of 160, which the battle's sprite files need (US: 96 KB).
# Text codes (PL11 code): 0x900 + page * 256 + glyph; 0x20 space, 0 the other team's name.
FONT_TEXT = {"jp": ((0x11c38, 23 * 16), (0x11f30, 67 * 38))}        # offsets in the code section, codes: names, lines
FONT_BASE = 0x900


def _glyph(blk, k, put=None):
    rows = [(k >> 8) * 0x8000 + (k >> 4 & 15) * 0x800 + (k & 15) * 8 + 0x80 * r for r in range(16)]
    if put is None: return b"".join(bytes(blk[o:o + 8]) for o in rows)
    for r, o in enumerate(rows): blk[o:o + 8] = put[8 * r:8 * r + 8]


def font(code, blk, lang):
    """(code section, font) -> ({offset in the code section: new code}, the font with only the glyphs the text uses)"""
    words = {o + 2 * i: struct.unpack_from("<H", code, o + 2 * i)[0] for o, n in FONT_TEXT[lang] for i in range(n)}
    top = FONT_BASE + (len(blk) >> 7)
    assert all(w in (0, 0x20) or FONT_BASE <= w < top for w in words.values()), "onsl: not the text of this disc"
    used = sorted({w for w in words.values() if w >= FONT_BASE}); num, out = {}, bytearray(0x8000 * (len(used) + 255 >> 8))
    seen = {}
    for w in used:
        g = _glyph(blk, w - FONT_BASE); k = seen.setdefault(g, len(seen)); num[w] = FONT_BASE + k; _glyph(out, k, g)
    last = len(seen) - 1; size = (last >> 8) * 0x8000 + ((last >> 4 & 15) + 1) * 0x800      # (whole rows of glyphs)
    return {o: num[w] for o, w in words.items() if w in num}, bytes(out[:size])


def exe_patches():
    exe = open(os.path.join(HERE, "..", "..", "disc", "SLUS_010.59"), "rb").read()
    for a, (o, n) in EXE.items():
        assert struct.unpack_from("<I", exe, a - 0x80010000 + 0x800)[0] == o, f"onsl: EXE {a:08x} not stock"
    return [(a, struct.pack("<I", n)) for a, (o, n) in EXE.items()]


# ---- round 2 (2026-11-22, rc4.11 base) -------------------------------------------------------------------------------
# T time over vs a solo Onslaught: the tag-rules branch of 0x8004b544 sums main + partner life per side
# (0x8004b674..0x8004b698; his partner object is the eliminated dummy, life 0) -> 144 vs up to 288.  Stub (verified words,
# static RE): adds a HUMAN Onslaught main's life once more (P1 and P2), then `j 0x8004b6d8`.  It is appended to his tag
# code item so that it ENDS at the giant-form block (mktag a0_item); tagload.c ONSL writes `j stub` into 0x8004b694 when
# he loads (h->xoff) and puts the stock `j 0x8004b6d8` back at the start of every tl_main.  Resident exactly while his
# code is: no EXE / kernel span needed.  CPU boss (+3 = 0): stub adds nothing.
TO_SITE, TO_STOCK = 0x8004b694, 0x08012DB6
TO_WORDS = [0x3c098008, 0x852abede, 0x240b0022, 0x154b0006, 0x812abe93, 0x00000000, 0x11400003, 0x852ac124,
            0x00000000, 0x00ca3021, 0x852ac2ee, 0x00000000, 0x154b0006, 0x812ac2a3, 0x00000000, 0x11400003,
            0x852ac534, 0x00000000, 0x008a2021, 0x08012db6, 0x00000000, 0x00000000]      # 22 words = 88 B (8-aligned)


def to_stub():
    return region.code(b"".join(struct.pack("<I", w) for w in TO_WORDS))


# R roulette skip (needs --assistsel; with --asopt it chains to asopt's `clr`): state 10 of the select machine calls
# asbit (bit set -> roulette / picker) then, at 0x801902cc, asopt's `clr` (delay slot `srav v0,v0,v1`, v1 = side).
# oclr: the side's TEAM main word 0x8007b8aa + 4 * side == 0x22 (Onslaught) -> clear the side's bit, v0 = 0 -> stock
# "no special partner" path; else tail-jump to clr (or return).  Code at the END of SEL01's hook area
# (0x801bd98c-0x801bdcec, before the texture; arcbal hooks start at its FRONT).
ROU_SITE = 0x801902cc
SLACK_END = HOOK_LIMIT
OCLR_LEN = 64
OCLR_AT = SLACK_END - OCLR_LEN                       # 0x801bdcac


def oclr(argv=()):
    sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "..", "tools"))
    from mipsasm import Asm
    clr = None
    if "--asopt" in argv:
        import asopt
        clr = asopt.build(asopt.rou(argv))[1]["clr"]
    a = Asm(OCLR_AT)
    a.label("oclr")
    a.sll("$t0", "$v1", 2)
    a.lui("$t1", 0x8008)
    a.addu("$t0", "$t0", "$t1")
    a.lh("$t0", -0x4756, "$t0")                     # 0x8007b8aa + 4 * side: the side's main (id * 2)
    a.ori("$t2", "$zero", 0x22)
    a.bne("$t0", "$t2", "other")
    a.addiu("$t2", "$v1", 1)                         # side 0 -> bit 1, side 1 -> bit 2
    a.lbu("$t0", -0x48bc, "$t1")                    # 0x8007b744 assist bits
    a.nop()                                          # load delay
    a.and_("$t3", "$t0", "$t2")
    a.subu("$t0", "$t0", "$t3")                      # bits & ~side bit
    a.sb("$t0", -0x48bc, "$t1")
    a.jr("$ra")
    a.ori("$v0", "$zero", 0)                         # no special partner for him
    a.label("other")
    if clr is not None:
        a.j(clr)
        a.nop()
    else:
        a.jr("$ra")
        a.nop()
    code = a.assemble()
    assert len(code) <= OCLR_LEN, len(code)
    code = code + bytes(OCLR_LEN - len(code))
    return code, 0x0C000000 | (OCLR_AT >> 2 & 0x3ffffff)


def check_slack(data, argv=()):
    """SEL01 bytes before our patch: the slack end must be zero, the site asopt's `jal clr` (or the stock nop)"""
    o = OCLR_AT - BASE
    assert data[o:o + OCLR_LEN] == bytes(OCLR_LEN), "onsl: SEL01 slack end not free"
    w = struct.unpack_from("<I", data, ROU_SITE - BASE)[0]
    if "--asopt" in argv:
        import asopt
        assert w == 0x0C000000 | (asopt.build(asopt.rou(argv))[1]["clr"] >> 2 & 0x3ffffff), "onsl: %08x not asopt's jal clr" % ROU_SITE
    else:
        assert w == 0, "onsl: %08x not the stock nop" % ROU_SITE
    if "--arcbal" in argv:                           # arcbal hooks grow from the slack FRONT
        import arcbal
        assert arcbal.HOOK_AT + len(arcbal.hook("--arcspeed" in argv)[0]) <= OCLR_AT, "onsl: arcbal hook reaches the oclr stub"


# ---- --onslfix (2026-11-24, user HW reports on playable Onslaught) ----------------------------------------------------
# F1 stage: 0x80047074 (stage choice, called by every select / stage screen) sets stage 9 when EITHER main word is 0x22
# (Onslaught) before its ARCADE rotation -> an ARCADE run as Onslaught was all stage 9.  The test block 0x80047078..0x800470a0
# is rewritten so that ARCADE (mode 0x8007b740 == 0) skips it (rotation as for every character); the final boss fight still
# gets stage 9 from the fight counter (SEL01 0x8018ed8c); VERSUS / other modes keep his arena.  11 words, same frame.
FIX_STAGE_AT = 0x80047078
FIX_STAGE_SHA = None                                  # (stock words checked by value below)
FIX_STAGE_OLD = [0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~,
                 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~]
FIX_STAGE_NEW = [0x3c028008,                          # lui  v0,0x8008
                 0x8043b740,                          # lb   v1,-0x48c0(v0)      mode
                 0xafbf0014,                          # sw   ra,0x14(sp)
                 0x1060000b,                          # beqz v1,0x800470b4        ARCADE: rotation
                 0xafb00010,                          # sw   s0,0x10(sp)
                 0x8444bede,                          # lh   a0,-0x4122(v0)      P1 main
                 0x8445c2ee,                          # lh   a1,-0x3d12(v0)      P2 main
                 0x24030022,                          # li   v1,0x22
                 0x10830002,                          # beq  a0,v1,0x800470a4     -> stage 9
                 0x00000000,                          # nop
                 0x14a30004]                          # bne  a1,v1,0x800470b4  (delay: 0x800470a4 lui v1)


# F4 music: a KO fades the BGM (sound 0x16c, EXE 0x80036d2c) and schedules 0x80086754 = switch to the incoming
# character's theme; that routine returns at once on stage 9 (the boss stage keeps its music) -> any stage-9 match that is
# not the stock boss fight (whose music the fight-counter path 0x80031e20 restarts) stayed silent until it ended, e.g.
# VERSUS with a playable Onslaught.  The stage-9 return is dropped: stage 9 switches themes like every stage.
FIX_MUSIC = {0x80086780: (0x10620015, 0x00000000)}   # beq v1,v0,0x800867d8 (stage 9 -> return) -> nop

# F1 follow-up (arcade freeze at a KO on a normal stage, mvc_1_0e arc 0 fight 7): three EXE sites (round start / KO /
# round end) call stage-9 module code (0x800a11ec(2), 0x800a2338(1)) whenever 0x8003d410(0x22) finds Onslaught in a slot.
# Stock: Onslaught always fights on stage 9.  With F1 he plays normal stages, whose module occupies 0x800a.... -> the call
# jumps into that stage's data.  The sites now call a 6-word helper "v0 = (stage == 9)" (stage 9 battles always have
# Onslaught) in the free tail of CODESPACE span H (0x80049d84-0x80049dbc: --excard uses 32 B, fnscan dead code).
FIX_STG9_AT = 0x80049da4
FIX_STG9 = [0x3c028008,                               # lui   v0,0x8008
            0x9042bdd9,                               # lbu   v0,-0x4227(v0)    stage
            0x00000000,                               # nop
            0x38420009,                               # xori  v0,v0,9
            0x03e00008,                               # jr    ra
            0x2c420001]                               # sltiu v0,v0,1
FIX_STG9_SITES = (0x80023a00, 0x80023c2c, 0x80023e0c,  # jal 0x8003d410 (a0 = 0x22 in the delay slot stays, unused)
                  # (MvC 1.1, issue #13 investigation) the hyper cut-in start / per-frame / end sites were missed: on a
                  # normal stage a human Onslaught's hyper took the stage-9 branch (BG on, layers 1,3,4 off = white
                  # background).  Same boolean use (`beqz v0` after the call) as the three above.
                  0x80023928, 0x80023aac, 0x80023e80)

# F5 (MvC 1.1, issue #25 "Onslaught's first form freezes after SHORT CUT"): F1 leaves the ARCADE boss stage to SEL01
# (0x8018ed6c: fight counter 0x8007b888 >= boss index 0x8007b6e0 -> stage 9), but SHORT CUT (START at the win quote /
# tally) takes the EXE quick path 0x80046c90.., which calls the stage choice at 0x80046d84 and never runs SEL01 -> the
# boss fight got a rotation stage, and on a non-9 stage nothing drives his transformation (form 1 frozen in the KO pose).
# The quick path's `jal 0x80047074` -> `jal SC_HELPER`: ARCADE (mode 0x8007b740 == 0) and counter >= boss index ->
# stage 9 and return (= what stock 0x80047074 does when a main is 0x22: no rotation step); else tail-jump to 0x80047074.
# Home: EXE 0x80032964-0x80032998 (52 B = exactly the 13 words), stageanim chunk A = a fnscan-dead stock function (no
# reference; twin of 0x80032830).  Its other claimants (stageanim A without --fs05, the --fs05 PAUSE row piece, DIAG EXTRA
# "SA" only when stock) are not in the 1.x recipe; mktag's EXE patch overlap asserts catch a combination.  (CODESPACE.md)
SC_SITE = 0x80046d84
SC_AT = 0x80032964
SC_HELPER = [0x3c028008,                              # lui   v0,0x8008
             0x8043b740,                              # lb    v1,-0x48c0(v0)    mode (0 = ARCADE)
             0x8444b6e0,                              # lh    a0,-0x4920(v0)    boss index
             0x14600007,                              # bnez  v1,out
             0x8045b888,                              # lb    a1,-0x4778(v0)    fight counter (delay slot)
             0x00000000,                              # nop                     (load delay)
             0x00a4182a,                              # slt   v1,a1,a0
             0x14600003,                              # bnez  v1,out            counter < boss index: normal choice
             0x24030009,                              # li    v1,9              (delay slot)
             0x03e00008,                              # jr    ra
             0xa043bdd9,                              # sb    v1,-0x4227(v0)    stage 9
             0x08011c1d,                              # out: j 0x80047074
             0x00000000]                              # nop


def fix_exe_patches(exe_read=None):
    """--onslfix EXE words; exe_read(addr, n) of the image being built (else the extracted stock EXE)"""
    if exe_read is None:
        exe = open(os.path.join(HERE, "..", "..", "disc", "SLUS_010.59"), "rb").read()
        exe_read = lambda a, n: exe[a - 0x80010000 + 0x800:a - 0x80010000 + 0x800 + n]
    old = list(struct.unpack("<11I", exe_read(FIX_STAGE_AT, 44)))
    assert old == FIX_STAGE_OLD, "onslfix: stage choice 0x80047078 not stock"
    new_ = list(FIX_STAGE_NEW)
    if "--onslstg" in sys.argv:          # (2026-11-25 TEST discs only, user: stress Onslaught hypers on normal stages) every mode
        new_[3] = 0x1000000b             # skips the stage-9 force (b 0x800470b4 = the rotation path), not just ARCADE
    out = [(FIX_STAGE_AT, b"".join(struct.pack("<I", w) for w in new_))]
    for a, (o, n) in sorted(FIX_MUSIC.items()):
        assert struct.unpack("<I", exe_read(a, 4))[0] == o, "onslfix: music gate %08x not stock" % a
        out.append((a, struct.pack("<I", n)))
    jal_ = lambda t: 0x0C000000 | (t >> 2 & 0x03FFFFFF)
    for a in FIX_STG9_SITES:
        assert struct.unpack("<I", exe_read(a, 4))[0] == jal_(0x8003d410), "onslfix: stage-9 call site %08x not stock" % a
        out.append((a, struct.pack("<I", jal_(FIX_STG9_AT))))
    stock = open(os.path.join(HERE, "..", "..", "disc", "SLUS_010.59"), "rb").read()
    o_ = FIX_STG9_AT - 0x80010000 + 0x800
    assert exe_read(FIX_STG9_AT, 24) == stock[o_:o_ + 24], "onslfix: span H tail %08x not stock (used by another flag)" % FIX_STG9_AT
    out.append((FIX_STG9_AT, b"".join(struct.pack("<I", w) for w in FIX_STG9)))
    # F5 SHORT CUT boss stage
    assert struct.unpack("<I", exe_read(SC_SITE, 4))[0] == jal_(0x80047074), "onslfix: quick-path stage call %08x not stock" % SC_SITE
    o_ = SC_AT - 0x80010000 + 0x800
    assert exe_read(SC_AT, 4 * len(SC_HELPER)) == stock[o_:o_ + 4 * len(SC_HELPER)], "onslfix: %08x not stock" % SC_AT
    out.append((SC_SITE, struct.pack("<I", jal_(SC_AT))))
    out.append((SC_AT, b"".join(struct.pack("<I", w) for w in SC_HELPER)))
    return out
