"""TRAINING with real teams - Marvel Super Heroes vs. Street Fighter (USA, SLUS-00793).

Stock: the training dummy gets ONE pick.  The select screen's after-main-pick state (SELECT.BIN state 2 handler
0x80096d24) has a training branch at 0x80096e88: mode 0x800250ac == 2 and the struct is not the player's side
(0x800250ad) -> partner slot (0x800707ec / 0x800707f0) = the main, struct done (0x80097400).  The battle loader
then loads the dummy's "partner" as a cut-down clone of the dummy (assist only).

OPTION SHORT CUT ON (the EXE's text-list select 0x8004e8f8..) has its own copy: pick routine 0x8004ffd4 `bne v1, v0,
0x80050044` (mode != 2 -> normal path) falls into the same partner = main / done code (0x8004ffdc..0x80050040)
in training.

A TRAINING fight of 2.0 has three fighters (tools/training): the dummy keeps its one pick, its partner slot is the dummy
again, and the battle loader finds that number loaded already, so the fight has the memory of three.  With --tagopt the
question that decides it is asked in place (TRAINING and not the player's side), and the HUD leaves out the partner that
is not there.  TAG OFF picks two, as the original disc does (docs/TAGOFF.md).
  SELECT.BIN / SEL.ARC 0x80096e88  after the main pick: yes -> stock one-pick code 0x80096eb4, no -> partner pick 0x80097494
                       0x8009dcc4  cursors: the partner cursor of a side nobody plays is drawn (#36), but not the dummy's
  EXE 0x8004ffd4  the same as the first for SHORT CUT ON, with the one-pick code written shorter behind it
  EXE 0x800530c8, 0x80053134, 0x800538f4, 0x8005395c  HUD: no name and no gauge for a partner that is not there
Without --tagopt (1.0 / 1.1 recipes) the dummy picks a partner like the player's side, as before.

    patches()          [(addr, bytes)] for SLUS_007.93
    overlay_patches()  [(file, offset, bytes)] (SEL.ARC, SELECT.BIN)
    ram_overlay_patches()  [(addr, bytes)] while SELECT.BIN is resident
"""
import struct, sys

OVLS = (("SEL.ARC", 0x800947d4), ("SELECT.BIN", 0x80094800))      # as tools/gameplay/cyber.py
# The stock select discards the non-human partner cursor at creation (#36).
CURSOR_SKIP, CURSOR_ORIG = 0x8009dcec, 0x14400630
AT, ORIG, NEW = 0x80096e98, 0x1462017E, 0x1000017E
EXE_AT, EXE_ORIG, EXE_NEW = 0x8004ffd4, 0x1462001B, 0x1000001B
HUD_SKIPS = ((0x800530e4, 0x1043001F), (0x80053150, 0x10620004),     # partner name: P1 side, P2 side
             (0x80053910, 0x1043001D), (0x80053978, 0x10620003))     # partner gauge: P1 side, P2 side


# Registers and words of the replaced code
V0, V1, A0, A1, T0, T1, T2, S0, S1, S2 = 2, 3, 4, 5, 8, 9, 10, 16, 17, 18
NOP = 0


def _i(op, rs, rt, imm):
    return op << 26 | rs << 21 | rt << 16 | imm & 0xffff


def _lui(r, v): return _i(0x0f, 0, r, v)
def _lb(r, o, b): return _i(0x20, b, r, o)
def _lbu(r, o, b): return _i(0x24, b, r, o)
def _lhu(r, o, b): return _i(0x25, b, r, o)
def _sh(r, o, b): return _i(0x29, b, r, o)
def _xori(r, s, v): return _i(0x0e, s, r, v)
def _li(r, v): return _i(0x09, 0, r, v)
def _sll(r, s, n): return s << 16 | r << 11 | n << 6
def _xor(r, a, b): return a << 21 | b << 16 | r << 11 | 0x26
def _and(r, a, b): return a << 21 | b << 16 | r << 11 | 0x24
def _sltu(r, a, b): return a << 21 | b << 16 | r << 11 | 0x2b
def _beqz(r, at, to): return _i(0x04, r, 0, (to - at - 4) >> 2)
def _bnez(r, at, to): return _i(0x05, r, 0, (to - at - 4) >> 2)
def _j(to): return 0x08000000 | to >> 2 & 0x3ffffff


DUMMY = 0x102           # mode | player's side << 8 (u16 0x800250ac) ^ side << 8 is this for the dummy's side


def _partner(side):
    """T0 = 1: the side whose struct is in register `side` (+1: number) picks a partner.  V1 = its number, V0 = 0x80020000."""
    return [_lhu(T1, 0x50ac, V0), _lb(V1, 1, side), NOP, _sll(T0, V1, 8), _xor(T0, T0, T1), _xori(T0, T0, DUMMY)]


def _short_cut():
    a = EXE_AT
    w = [_lui(V0, 0x8002)] + _partner(S0)
    w += [_bnez(T0, a + 4 * len(w), 0x80050044), _lui(V0, 0x8007)]
    w += [_bnez(V1, a + 4 * len(w), a + 4 * (len(w) + 7)), NOP]
    for main, choice in ((0xb9e, 0x7ea), (0xf5e, 0x7ee)):               # partner = main, chosen number too
        w += [_lhu(A0, main, V0), _lhu(A1, choice, V0), _sh(A0, main + 0x7c0 - 8 * (main == 0xf5e), V0),
              _j(0x80050728), _sh(A1, choice + 2, V0)]
    return w + [NOP] * (28 - len(w))


def _hud(at, end, dummy, a1):
    """Partner's name or gauge: skip it in TRAINING for the dummy."""
    return [(at, struct.pack("<9I", _lhu(V1, 0x50ac, V0), NOP, _xori(V0, V1, dummy), _beqz(V0, at + 12, end), _li(A1, a1),
                             NOP, NOP, NOP, NOP))]


def patches():
    if "--tagopt" in sys.argv:
        out = [(EXE_AT, struct.pack("<28I", *_short_cut()))]
        # P1's partner is the dummy's when the player sits on the second pad, P2's in the other case
        for at, end, dummy, a1 in ((0x800530c8, 0x80053164, 0x102, 0x3a), (0x80053134, 0x80053164, 0x002, 0x3e),
                                   (0x800538f4, 0x80053988, 0x102, 0x88), (0x8005395c, 0x80053988, 0x002, 0x98)):
            out += _hud(at, end, dummy, a1)
        return out
    return [(EXE_AT, struct.pack("<I", EXE_NEW))] + [(a, struct.pack("<I", 0)) for a, _ in HUD_SKIPS]


def check_orig(read32):
    for a, w in ((EXE_AT, EXE_ORIG),) + HUD_SKIPS:
        assert read32(a) == w, "unexpected EXE word at %08x: %08x" % (a, read32(a))


def ram_overlay_patches():
    if "--tagopt" in sys.argv:
        pick = _partner(S2) + [NOP, NOP, _bnez(T0, AT + 20, 0x80097494), NOP]
        cursor = [_lhu(V1, 0x50ac, V0), _lbu(T0, 2, S1), _lb(V0, 0x2d, S1), _sll(T0, T0, 8), _xor(V1, V1, T0),
                  _xori(V1, V1, DUMMY), _i(0x0b, V1, V1, 1), _sltu(V0, 0, V0), _and(V0, V0, V1),
                  _bnez(V0, CURSOR_SKIP - 4, 0x8009f5b0), NOP]
        return [(AT - 12, struct.pack("<10I", *pick)), (CURSOR_SKIP - 40, struct.pack("<11I", *cursor))]
    return [(AT, struct.pack("<I", NEW)), (CURSOR_SKIP, bytes(4))]


def overlay_patches():
    return [(f, a - base, d) for f, base in OVLS for a, d in ram_overlay_patches()]


def check_overlay(read32):
    assert read32(AT) == ORIG, "unexpected SELECT.BIN word at %08x: %08x" % (AT, read32(AT))
    assert read32(CURSOR_SKIP) == CURSOR_ORIG, "unexpected dummy cursor branch"
