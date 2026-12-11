"""MvC 1.1 #17 / #18 (PS2 / PS3) + #21 item 2: resident pieces in four fnscan-dead EXE spans (mktag.py --ps23, --formkeep).

PS2 / PS3 = PS1-mode ROM with a BCD date >= 2001 at 0xbfc00100 (as the ach boot stub and tagload --asps3).  There the
achievements core / menu module are never installed, so the main menu is what OPDEMO.ARC holds on the disc:

  T   0x8002dd40  FK (--formkeep, 116 B = the span): ARCADE BALANCE ON -> each slot's form 0x8007b8e4 + slot = the
                  select-time form of the same character on the same side (SNAP), else 0; battle init's loader calls
                  0x80045f14 / 0x80045f04 (--scart) `jal 0x8002b7a4` -> `jal FK`, FK tail-jumps there (before tl_main,
                  the object init and the Ryu style pick; the 2 MB / 8 MB blobs had 56 / 0 B left).  OFF: nothing.
  G   0x8003d874  TICK (44 B), per frame from mt_tick (tools/mtap/mtgame.h MT_PS23): PS2 / PS3 -> ASSIST byte
                  0x8001175f = 1 (OFF for asopt clr / asvs / onsl oclr / asarc / asrepick; excard never saves it);
                  PS1 ROM date -> pchk (span C): PS2 POPS (COP0 PRid 0x200; POPS_FORCE=1 test twins: always) ->
                  ACHIEVEMENT POPUP 0x8001175d = 1 (OFF), INFINITE SUPER METER 0x80011763 = 0 (OFF) every frame (the
                  runtime is off there; excard loads both raw, a stale ON from a card cannot switch on half an option).
      0x8003d8a0  exguard = main-menu state-table [6] (static menu: EX OPTIONS; the PS1 module points its own entry
                  [7] at exst directly).  The attract intro buffers over the OPDEMO slack (exopt.S) and nothing reads it
                  again on PS2 / PS3 (no core, no --modreload) -> EX OPTIONS froze.  Word sum of the screen code + strings
                  (exst .. ROWS) == build constant -> (PS2 / PS3: compact with a3 = 0; PS2 POPS, PRid 0x200: compact
                  with a3 = 1) `j exst`; else CD idle (0x8007b718,
                  0x8001e7b8 == 0) -> RD(--modreload's private entry, its tail sector) sync and stay in state 6 (the next
                  frame checks again); CD busy -> state 0.
  C   0x800486b4  compact: drop the EX OPTIONS rows that cannot work without the achievements core / assists (ASSISTS
                  0x80011760 (+ ASSIST 0x8001175f without --asrow1), ACHIEVEMENT POPUP 0x8001175d, INFINITE SUPER METER
                  0x80011763: its refill is the ach core's); row count = exopt.S's NR byte; then `j exst`.  Idempotent,
                  re-done after every reload (the table comes back stock).  a3 = 1 (PS2 POPS, mvc_11_a8): only the
                  two achievements-runtime rows go, ASSISTS stays (user 2026-12-01: assists work on POPS).
      0x80048738  pchk (28 B, end of span C): TICK's PS2 POPS part (above).
  K   0x80065904  T7 menu labels, 7 x 13 B "BATTLE VERSUS VERSUS CPU TRAINING GALLERY OPTION EX OPTIONS" (91 B) for the
                  static 7-line main menu menus.py writes with --ps23 (stride 13: a 12-byte "TEAM VERSUS" fits later; a PS1's
                  ach module rewrites those words to its 8-line menu = mvc_11_a2);
      0x80065960  SNAP, 8 B (--formkeep): TEAM ids + forms at each pick (TEAM order), written by the arcbal select hook.
Spans: work/exedead/survey.json class N, no reference in the stock EXE / disc files, unpatched in mvc_11_a2 and
mvc_8_fr18_11a2; trap test (break-filled, mktag MVC_TRAPFILL) recorded in docs/CODESPACE.md.
"""
import os, sys, struct
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
sys.path[:0] = [HERE, os.path.join(ROOT, "tools", "speed", "frame"), os.path.join(ROOT, "tools")]

SPAN_T = (0x8002dd40, 0x8002ddb4)
SPAN_G = (0x8003d874, 0x8003d940)
SPAN_C = (0x800486b4, 0x80048754)
SPAN_K = (0x80065904, 0x80065968)
SPANS = (SPAN_T, SPAN_G, SPAN_C, SPAN_K)
FK = SPAN_T[0]                                     # (--formkeep) restore routine (battle init's loader calls -> FK -> loader)
TICK = SPAN_G[0]                                   # per-frame PS2 / PS3 tick (mt_tick calls it), 44 B
EXGUARD = SPAN_G[0] + 44                           # main-menu state-table [6]
COMPACT = SPAN_C[0]
T7 = SPAN_K[0]                                     # 91 B labels
SNAP = SPAN_K[0] + 92                              # 8 B
LABELS = ("BATTLE", "VERSUS", "TEAM VERSUS" if "--teamvs" in sys.argv else "VERSUS CPU", "TRAINING", "GALLERY", "OPTION", "EX OPTIONS")
NOOP = 0x800a2df8                                  # main-menu dispatcher epilogue (the stock no-op handler)
RD = 0x80024800


def table():
    t = b"".join(l.encode().ljust(13, b"\0") for l in LABELS)
    assert len(t) == 91 and T7 + len(t) <= SNAP and SNAP + 8 <= SPAN_K[1]
    return t


def hide_pops(argv):
    """rows hidden on PS2 / PS3 AND on PS2 POPS: the achievements runtime's (off on both since 6843db6)"""
    import optrows
    h = [optrows.BYTES["ACHIEVEMENT POPUP"]]
    if "--infmeter" in argv: h.append(optrows.BYTES["INFINITE SUPER METER"])   # refill = the ach core's (no room for a resident copy)
    return h


def hide_ps23(argv):
    """rows hidden on PS2 / PS3 only (assists froze the PS3; they work on POPS: user 2026-12-01, mvc_11_a6 on OPL)"""
    import optrows
    if "--asrow1" in argv: return [optrows.BYTES["ASSISTS"]]
    return [optrows.BYTES["ASSIST"], optrows.BYTES["ASSIST MODE"]]


def hide(argv):
    return hide_pops(argv) + hide_ps23(argv)


def prid(reg):
    """COP0 PRid into reg (PS2 POPS: 0x200); env POPS_FORCE=1 (TEST twins, as achbuild / tagload): always 0x200"""
    if os.environ.get("POPS_FORCE"): return "        addiu %s, $zero, 0x200             /* POPS_FORCE test build */\n" % reg
    return "        mfc0  %s, $15                        /* PRid */\n" % reg


G_SRC = r"""
exguard:
        lui   $t0, %hi(CS_LO)
        addiu $t0, $t0, %lo(CS_LO)
        lui   $t1, %hi(CS_HI)
        addiu $t1, $t1, %lo(CS_HI)
        move  $t2, $zero
1:      lw    $t3, 0($t0)
        addiu $t0, $t0, 4
        bne   $t0, $t1, 1b
        addu  $t2, $t2, $t3
        lui   $t3, %hi(CSUM)
        ori   $t3, $t3, %lo(CSUM)
        bne   $t2, $t3, 5f
        lui   $t0, 0xbfc0
        lw    $t0, 0x100($t0)              /* ROM BCD date */
        lui   $t1, 0x2001
PRID2
        sltu  $a3, $t0, $t1                 /* a3 = 1: PS1 ROM date (PS1 or PS2 POPS) */
        beqz  $a3, exguard + (COMPACT - EXGUARD)   /* PS2 / PS3 (a3 = 0): ach rows + ASSISTS out, then exst */
        xori  $t2, $t2, 0x200
        beqz  $t2, exguard + (COMPACT - EXGUARD)   /* PS2 POPS (a3 = 1): ach rows out, ASSISTS kept */
        nop
        j     EXST
        nop
5:      lui   $t0, 0x8008
        lh    $t2, -0x48e8($t0)             /* 0x8007b718: async file read pending */
        lui   $t3, 0x8002
        lw    $t3, -0x1848($t3)             /* 0x8001e7b8: libcd sectors still to come */
        bnez  $t2, 6f
        nop
        bnez  $t3, 6f
        lui   $a0, %hi(RL_INDEX)
        addiu $a0, $a0, %lo(RL_INDEX)
        lui   $a1, %hi(RL_DEST)
        jal   RD                            /* the OPDEMO copy's tail again (sync); next frame: sum again */
        addiu $a1, $a1, %lo(RL_DEST)
        j     NOOP
        nop
6:      j     NOOP
        sb    $zero, -0x4918($t0)           /* CD busy: back to the main menu (state 0) */
"""

C_SRC = r"""
compact:
        lui   $t0, %hi(ROWS)
        addiu $t0, $t0, %lo(ROWS)           /* source record */
        move  $t1, $t0                      /* destination */
        lui   $t9, %hi(NR)
        lbu   $t2, %lo(NR)($t9)             /* rows */
        move  $t3, $zero                    /* kept */
        lui   $t6, 0x8001
1:      beqz  $t2, 9f
        lw    $t4, 0($t0)                   /* the row's value byte address (harmless read at the end) */
        addiu $t2, $t2, -1
HIDES
2:      addu  $t8, $t0, $t7                 /* kept: copy the record (t7 = 0 from a delay slot above) */
        lw    $t9, 0($t8)
        addu  $t8, $t1, $t7
        addiu $t7, $t7, 4
        slti  $t5, $t7, 24
        bnez  $t5, 2b
        sw    $t9, 0($t8)
        addiu $t1, $t1, 24
        addiu $t3, $t3, 1
3:      j     1b
        addiu $t0, $t0, 24
9:      lui   $t9, %hi(NR)
        j     EXST
        sb    $t3, %lo(NR)($t9)

pchk:   xori  $t3, $t3, 0x200               /* (from TICK on a PS1 ROM date) t3 = PRid, t1 = 0x80010000 */
        bnez  $t3, 1f                       /* not POPS: nothing */
        li    $t2, 1
POFF
1:      jr    $ra
        nop
"""

K_SRC = r"""
tick:
        lui   $t0, 0xbfc0
        lw    $t0, 0x100($t0)
        lui   $t1, 0x2001
PRID3
        sltu  $t0, $t0, $t1
        bnez  $t0, tick + (PCHK - TICK)     /* PS1 ROM date: PS2 POPS check (pchk, compact span) */
        lui   $t1, 0x8001
        li    $t2, 1
        sb    $t2, 0x175f($t1)              /* PS2 / PS3: ASSIST = OFF */
        jr    $ra
        nop
"""

FK_SRC = r"""
fk:     lui   $t0, 0x8001
        lbu   $t1, 0x1761($t0)              /* ARCADE BALANCE */
        lui   $t0, 0x8008
        addiu $t1, $t1, -1
        bnez  $t1, 9f                       /* OFF: stock carry-over */
        lui   $t3, %hi(SNAP)
        addiu $t3, $t3, %lo(SNAP)
        li    $t4, 3                        /* slot 3 .. 0 */
1:      andi  $t5, $t4, 1                   /* side */
        sll   $t6, $t5, 2
        andi  $t7, $t4, 2
        addu  $t6, $t6, $t7                 /* TEAM byte of the slot: 0 / 4 / 2 / 6 */
        addu  $t6, $t6, $t0
        lbu   $t6, -0x4756($t6)             /* its id * 2 (0x8007b8aa + ..) */
        sll   $t5, $t5, 1
        addu  $t5, $t5, $t3                 /* SNAP + 2 * side: ids of that side at the select */
        lbu   $t7, 0($t5)
        lbu   $t8, 1($t5)
        bne   $t7, $t6, 2f
        move  $t9, $zero                    /* not picked at the select: form 0 */
        lbu   $t9, 4($t5)
2:      bne   $t8, $t6, 3f
        addu  $t7, $t0, $t4
        lbu   $t9, 5($t5)
3:      addiu $t4, $t4, -1
        bgez  $t4, 1b
        sb    $t9, -0x471c($t7)             /* form 0x8007b8e4 + slot */
9:      j     0x8002b7a4                    /* the battle loader (a0..a3, ra untouched) */
        nop
"""


def _asm(src, org, end, defs, syms=False):
    from gas import gas
    import hazard
    code, sym = gas(src, org, defs)
    assert org + len(code) <= end, "ps23: %d B at %08x, room %d" % (len(code), org, end - org)
    bad = hazard.hazards(code, org)
    assert not bad, bad
    return (code, sym) if syms else code


def screen_sum(code, syms):
    """exopt slack bytes (exopt.build) -> (CS_LO, CS_HI, word sum): exst .. ROWS (code + strings; the rows table and NR
    after it are rewritten by compact)"""
    import optrows
    lo, hi = syms["exst"], syms["ROWS"]
    assert lo == optrows.SLACK and hi % 4 == 0 and hi > lo
    w = struct.unpack_from("<%dI" % ((hi - lo) // 4), code, lo - optrows.SLACK)
    return lo, hi, sum(w) & 0xffffffff


def parts(argv, exopt_code, exopt_syms):
    """--ps23 -> [(addr, bytes)] EXE patches"""
    import optrows
    sys.path.insert(0, os.path.join(HERE, "..", "ach", "core"))
    import mvcore
    lo, hi, cs = screen_sum(exopt_code, exopt_syms)
    assert all(a >> 16 == 0x8001 for a in hide(argv))
    c, csym = _asm(C_SRC.replace("HIDES", hides(argv)).replace("POFF", poff(argv)), COMPACT, SPAN_C[1],
                   dict(ROWS=exopt_syms["ROWS"], NR=exopt_syms["NR"], EXST=exopt_syms["exst"]), True)
    k = _asm(K_SRC.replace("PRID3", prid("$t3")), TICK, EXGUARD, dict(TICK=TICK, PCHK=csym["pchk"]))
    g = _asm(G_SRC.replace("PRID2", prid("$t2")), EXGUARD, SPAN_G[1],
             dict(CS_LO=lo, CS_HI=hi, CSUM=cs, COMPACT=COMPACT, EXGUARD=EXGUARD, EXST=exopt_syms["exst"],
                  RL_INDEX=mvcore.RL_INDEX & 0xffffffff, RL_DEST=mvcore.RL_DEST, RD=RD, NOOP=NOOP))
    return [(TICK, k), (EXGUARD, g), (COMPACT, c), (T7, table())]


def hides(argv):
    """compact's row tests (t4 = the row's byte address, t6 = 0x80010000, a3 = 0 on PS2 / PS3, 1 on PS2 POPS): a match
    -> 3f (row dropped); PS2 POPS skips the PS2 / PS3-only tests (bnez a3).  Every beq's delay slot holds the next
    test's ori or `move t7, zero` (harmless when taken), so every path into 2: has t7 = 0."""
    o = []
    for a in hide_pops(argv): o += ["ori   $t5, $t6, 0x%04x" % (a & 0xffff), "beq   $t4, $t5, 3f"]
    o += ["move  $t7, $zero", "bnez  $a3, 2f"]
    for a in hide_ps23(argv): o += ["ori   $t5, $t6, 0x%04x" % (a & 0xffff), "beq   $t4, $t5, 3f"]
    o.append("move  $t7, $zero")
    return "".join("        %s\n" % l for l in o)


def poff(argv):
    """PS2 POPS, every frame (TICK -> pchk; t1 = 0x80010000, t2 = 1): the hidden rows' bytes OFF, so a stale saved
    value (excard loads them raw, as on PS2 / PS3) cannot switch on half an option"""
    import optrows
    o = ["sb    $t2, 0x%04x($t1)              /* ACHIEVEMENT POPUP = 1 (OFF) */" % (optrows.BYTES["ACHIEVEMENT POPUP"] & 0xffff)]
    if "--infmeter" in argv:
        o.append("sb    $zero, 0x%04x($t1)            /* INFINITE SUPER METER = 0 (OFF) */" % (optrows.BYTES["INFINITE SUPER METER"] & 0xffff))
    return "".join("        %s\n" % l for l in o)


def fk_part():
    """--formkeep: the restore routine + SNAP zeroed"""
    return [(FK, _asm(FK_SRC, FK, SPAN_T[1], dict(SNAP=SNAP))), (SNAP, bytes(8))]


def trapfill(spans):
    """MVC_TRAPFILL test discs: `break` in every word of the spans"""
    return [(a, struct.pack("<I", 0x0000000d) * ((b - a) // 4)) for a, b in spans]


if __name__ == "__main__":
    print(table())
