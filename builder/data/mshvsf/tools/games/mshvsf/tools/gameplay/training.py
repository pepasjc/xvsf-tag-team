"""TRAINING with real teams - Marvel Super Heroes vs. Street Fighter (USA, SLUS-00793).

Stock: the training dummy gets ONE pick.  The select screen's after-main-pick state (SELECT.BIN state 2 handler
0x80096d24) has a training branch at 0x80096e88: mode 0x800250ac == 2 and the struct is not the player's side
(0x800250ad) -> partner slot (0x800707ec / 0x800707f0) = the main, struct done (0x80097400).  The battle loader
then loads the dummy's "partner" as a cut-down clone of the dummy (assist only).

OPTION SHORT CUT ON (the EXE's text-list select 0x8004e8f8..) has its own copy: pick routine 0x8004ffd4 `bne v1, v0,
0x80050044` (mode != 2 -> normal path) falls into the same partner = main / done code (0x8004ffdc..0x80050040)
in training.

Patch: 0x80096e98 `bne v1, v0, 0x80097494` (not training -> return) becomes `b 0x80097494`: the dummy takes the
normal path - partner pick like the player's side, then done (the after-partner-pick state 0x80097028 already ends
the selection in training).  EXE 0x8004ffd4 -> `b 0x80050044`: the same for SHORT CUT.  The battle loader (tools/tagload/tagload.c, tools/ap8/ap8.c) loads both teams in full
in TRAINING too, and tools/gameplay/tagmode.py gives TRAINING the tag rules when every partner is full.

HUD (GitHub #26): the stock HUD hides the dummy's partner in TRAINING - partner name 0x80052fd0 and partner gauge
0x80053744 skip the non-human side when mode == 2 (P1 partner: `beq humans, 2` at 0x800530e4 / 0x80053910; P2 partner:
`beq humans, 1` at 0x80053150 / 0x80053978).  With a real dummy team those skips are nops: both partners are drawn as in
VERSUS.

    patches()          [(addr, bytes)] for SLUS_007.93
    overlay_patches()  [(file, offset, bytes)] (SEL.ARC, SELECT.BIN)
    ram_overlay_patches()  [(addr, bytes)] while SELECT.BIN is resident
"""
import struct

OVLS = (("SEL.ARC", 0x800947d4), ("SELECT.BIN", 0x80094800))      # as tools/gameplay/cyber.py
AT, ORIG, NEW = 0x80096e98, 0x1462017E, 0x1000017E
EXE_AT, EXE_ORIG, EXE_NEW = 0x8004ffd4, 0x1462001B, 0x1000001B
HUD_SKIPS = ((0x800530e4, 0x1043001F), (0x80053150, 0x10620004),     # partner name: P1 side, P2 side
             (0x80053910, 0x1043001D), (0x80053978, 0x10620003))     # partner gauge: P1 side, P2 side


def patches():
    return [(EXE_AT, struct.pack("<I", EXE_NEW))] + [(a, struct.pack("<I", 0)) for a, _ in HUD_SKIPS]


def check_orig(read32):
    for a, w in ((EXE_AT, EXE_ORIG),) + HUD_SKIPS:
        assert read32(a) == w, "unexpected EXE word at %08x: %08x" % (a, read32(a))


def ram_overlay_patches():
    return [(AT, struct.pack("<I", NEW))]


def overlay_patches():
    return [(f, a - base, d) for f, base in OVLS for a, d in ram_overlay_patches()]


def check_overlay(read32):
    assert read32(AT) == ORIG, "unexpected SELECT.BIN word at %08x: %08x" % (AT, read32(AT))
