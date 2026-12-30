"""TEAM VERSUS: the KO hand-over theme on the boss stage too (XvSF 1.5, MSHvSF 1.2; MvC: gameplay/onsl.py --onslfix).

Both engines switch the music to the incoming character's theme after a KO with a living partner, and skip it on
battle stage 0 (Apocalypse's stage, the arcade boss fight), so the boss music is never interrupted there:

    XvSF   KO callers 0x80071bf4 (hit handler) / 0x80072a1c (second KO path): stage 0x80042781 == 0 -> no fade
           0x8004d69c(0x16), no switch; the switch 0x8004d950(char): stage == 0 -> return; else task
           0x8004dda8(0x8004d6f0, 60, 0x80050378[char/2]) (stop + play after the 60-frame fade).  (tools/bgmpatch.py calls
           0x80042781 "the BGM option": it is the battle stage.)
    MSHvSF 0x8007c1cc(char)  flag 0x8007fbb8 != 0 -> return; lbu v0,stage 0x80070aa1; beqz -> return;
                             0x8007c084(0x8007d1a0[char/2]) (XA play)

TEAM VERSUS reaches stage 0 without a boss (stage select / RANDOM): the hand-over then kept the first character's theme
(found on hardware in MSHvSF 1.2; XvSF 1.5 the same, tests/test_scenario_bossmus.py).  The patch keeps the early return only when the stage is 0 AND mt_vsmode (the TEAM VERSUS byte,
common/mtap mtcore.c / mtteam.c `.bss.vsmbyte`, fixed EXE slot; 0 in every mode chosen on the main menu except TEAM
VERSUS) is 0, so ARCADE / VERSUS / TRAINING / SURVIVAL keep the stock boss-stage rule.  The words are rewritten in place
(the char / 2 rounding of the stock code `srl 31; addu; sra 1` is a plain `sra 1`: char ids are >= 0), no new space.
The themes are XA tracks streamed from the disc (the same driver call as on every other stage): nothing to reload.
"""
import os
import struct
import sys

VSMODE = {"xvsf": 0x80010008, "mshvsf": 0x800100f0}       # tools/mtap/xvmtap.py VSMODE, games/mshvsf/tools/mtap/mtap4.py


def _r(name):
    return {"zero": 0, "at": 1, "v0": 2, "v1": 3, "a0": 4, "a1": 5, "a2": 6, "sp": 29, "ra": 31}[name]


def lui(rt, imm): return 0x3C000000 | _r(rt) << 16 | imm & 0xFFFF
def lb(rt, off, b): return 0x80000000 | _r(b) << 21 | _r(rt) << 16 | off & 0xFFFF
def lbu(rt, off, b): return 0x90000000 | _r(b) << 21 | _r(rt) << 16 | off & 0xFFFF
def addiu(rt, rs, imm): return 0x24000000 | _r(rs) << 21 | _r(rt) << 16 | imm & 0xFFFF
def ori(rt, rs, imm): return 0x34000000 | _r(rs) << 21 | _r(rt) << 16 | imm & 0xFFFF
def sw(rt, off, b): return 0xAC000000 | _r(b) << 21 | _r(rt) << 16 | off & 0xFFFF
def or_(rd, rs, rt): return _r(rs) << 21 | _r(rt) << 16 | _r(rd) << 11 | 0x25
def addu(rd, rs, rt): return _r(rs) << 21 | _r(rt) << 16 | _r(rd) << 11 | 0x21
def sra(rd, rt, sh): return _r(rt) << 16 | _r(rd) << 11 | sh << 6 | 3
def beqz(rs, pc, target): return 0x10000000 | _r(rs) << 21 | (target - pc - 4) >> 2 & 0xFFFF
def jal(t): return 0x0C000000 | t >> 2 & 0x3FFFFFF


NOP = 0

def _gate(a, vs, skip, n):
    """XvSF KO caller: `if (stage | mt_vsmode) { fade 0x16 }` in n words (the rest nops; v0 / at are free here)"""
    w = [lui("v0", 0x8004), lb("v0", 0x2781, "v0"),                       # stage
         lui("at", vs >> 16), lbu("at", vs & 0xFFFF, "at"), NOP,           # mt_vsmode
         or_("v0", "v0", "at"), beqz("v0", a + 0x18, skip), NOP,
         jal(0x8004d69c), ori("a0", "zero", 0x16)]                        # fade the stream out (60 frames)
    return w + [NOP] * (n - len(w))


# per game: (address of the first word, stock words, patched words (address, mt_vsmode) -> words).  XvSF: the two KO
# callers (hit handler 0x80071be4, second KO path 0x80072a04) test the stage themselves before the fade and the theme
# switch; the words after the fade are bgmpatch's dead mode-flag test (`lb` / `bnez` -> nop / nop): None = either word.
SITES = {
    "xvsf": [
        (0x~~~~~~~~,
         [0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~,
          None, 0x00000000],
         lambda a, vs: _gate(a, vs, 0x80071cb8, 11)),
        (0x~~~~~~~~,
         [0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~,
          0x~~~~~~~~, None, 0x00000000],
         lambda a, vs: _gate(a, vs, 0x80072a58, 12)),
        (0x~~~~~~~~,
         [0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~,
          0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~],
         lambda a, vs: [lui("v0", 0x8004), lb("v0", 0x2781, "v0"),              # stage
                        lui("v1", vs >> 16), lbu("v1", vs & 0xFFFF, "v1"),      # mt_vsmode
                        addiu("sp", "sp", -0x18), or_("v0", "v0", "v1"),
                        beqz("v0", a + 0x18, 0x8004d98c), sw("ra", 0x10, "sp"),
                        sra("v0", "a0", 1), lui("a0", 0x8005), addu("at", "a0", "v0"),
                        lb("a2", 0x378, "at"),                                  # theme 0x80050378[char / 2]
                        ori("a1", "zero", 0x3c), jal(0x8004dda8), addiu("a0", "a0", -0x2910)])],
    "mshvsf": [
        (0x~~~~~~~~,
         [0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~,
          0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~, 0x~~~~~~~~],
         lambda a, vs: [lui("v0", 0x8007), lbu("v0", 0x0aa1, "v0"),           # stage
                        lui("v1", vs >> 16), lbu("v1", vs & 0xFFFF, "v1"),    # mt_vsmode
                        NOP, or_("v0", "v0", "v1"),
                        beqz("v0", a + 0x18, 0x8007c214), sra("v0", "a0", 1),
                        lui("v1", 0x8008), addu("v0", "v0", "v1"),
                        lbu("a0", -0x2e60, "v0"),                             # theme 0x8007d1a0[char / 2]
                        jal(0x8007c084), NOP])],
}


def sites(game):
    """-> [(address, stock words (None = any), patched bytes)]"""
    out = []
    for a, stock, new in SITES[game]:
        nw = new(a, VSMODE[game])
        assert len(nw) == len(stock), (game, hex(a), len(nw), len(stock))
        out.append((a, stock, struct.pack(f"<{len(nw)}I", *nw)))
    return out


def matches(stock, data, lacking=()):
    """the words in `data` are the stock ones (None = any word; lacking: tools/region.py)"""
    got = struct.unpack(f"<{len(stock)}I", data)
    return all(s is None or s == g or i in lacking and not g for i, (s, g) in enumerate(zip(stock, got)))


def patches(game, read=None):
    """-> [(address, bytes)]; read(address, n) -> the current bytes, to assert the stock words"""
    out = []
    sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
    import region
    for a, stock, new in sites(game):
        if read is not None:
            assert matches(stock, read(a, len(new)), region.lacking(a, len(new))), f"{game}: KO music code at {a:#x} is not stock"
        out.append((a, new))
    return out
