"""MSHvSF 1.2 EX super cancel in tag battles (mktag.py --exsc, needs --exopt --arcbal; GitHub #26, games/mshvsf/docs/BALANCE.md).

The stock PS1 lets a super start while the character is still in a super / special (state obj+0xac == 0x2a) once it has
hit ("EX super cancel", super -> super chaining), draws the chained super's background in another colour (purple ->
green -> ...), and scales the chained super's damage.  All three read the versus flag 0x800250c7 (1 = stock VERSUS /
ARCADE / TRAINING, 0 = CROSS OVER).  The tag hack runs every tag battle at flag 0 (tagmode.py), so 1.0 / 1.1 / 1.2 never
had them; the arcade does not have them either (work/arcbal/MSH_REPORT.md, cancel.py).

  gate 1   0x80042660  move check 0x800425c0 (command matcher): flag 0 -> a busy (0x2a) character takes no super
  gate 2   0x800428fc  the same in 0x80042824
  counter  0x8003c6f0  super start: flag 1 -> obj+0x330 += 1 (and the PARTNER's += 1); the background colour index
                       0x800245aa = table 0x80066a70[obj+0x330] = 0 / 2 / 3 (BG palette rows, 0x80021898..);
                       obj+0x330 = 0 again when the state is no longer 0x2a (0x8002ead8)
  damage   0x80045804  hit: flag 1 and owner obj+0x330 > 0 -> damage x table 0x80068b9b[obj+0x330] / 32 (32, 25, 19)

Change (static, in place; the EX OPTIONS row needs no word swap): each of the four flag reads `lb rX, flag` becomes
`jal exsc` (the load-delay nop is its delay slot), and the counter's branch tests v1.  exsc (7 words, dead tagmode range):
    v1 = flag | !ARCADE BALANCE (OPTB + 6),  at = flag
  * ARCADE BALANCE OFF (default): every battle runs the stock flag-1 path of these four reads: chaining, colour, damage
    scaling (= the stock VERSUS rules for the super cancel)
  * ARCADE BALANCE ON: the read is the flag, as before (tag battles: no chaining = the arcade)
  * the partner's counter (+0x330 of obj+0x268) is counted only at flag 1 (`beqz at` at 0x8003c714 / 0x8003c740, both
    were load-delay nops): in a tag battle the partner is a full character with its own supers (Variable Combination),
    and the stock assist-mode partner count would start its supers with the chained colour and damage scaling.
No per-frame code: 4 jal per super command check / super start / hit, 7 instructions each.
"""
import struct

FLAG = 0x800250c7
SK = 0x5ec7a11d                                  # stock words stored masked (no game words in the sources; = arcbal.SK)
SITES = {0x80042660: 0xdea4f1da ^ SK,            # gate 1, lb v1 (delay 0x80042664 nop)
         0x800428fc: 0xdea4f1da ^ SK,            # gate 2, lb v1 (delay 0x80042900 nop)
         0x80045804: 0xdcc4a19a ^ SK,            # damage, lb v1,0x87(s0) (s0 = 0x80025040; delay 0x80045808 nop)
         0x8003c6f0: 0xde85f1da ^ SK}            # counter, lb v0 (delay 0x8003c6f4 nop)
NOP = 0
BRANCH = {0x8003c6f8: (0x4e87a109 ^ SK, 0x10600014),   # beqz v0,0x8003c74c -> beqz v1,0x8003c74c
          0x8003c714: (NOP, 0x10200002),               # nop -> beqz at,0x8003c720 (partner count only at flag 1)
          0x8003c740: (NOP, 0x10200002)}               # nop -> beqz at,0x8003c74c (the >= 4 branch's partner count)
DELAY = (0x80042664, 0x80042900, 0x80045808, 0x8003c6f4)   # must stay nops (the jal delay slots)
EXSC_AT, EXSC_END = 0x8003d978, 0x8003d9c0     # tagmode's dead range tail (CODESPACE.md); IM2 of --infmeter --frameskip


def code(optb):
    """the helper's 7 words (v1 = flag | !AB, at = flag; leaves every other register)"""
    hi = FLAG >> 16
    assert optb >> 16 == hi and optb & 0x8000 == 0 and FLAG & 0x8000 == 0
    ab = (optb + 6) & 0xffff
    return [0x3c030000 | hi,                     # lui  v1, 0x8002
            0x80610000 | (FLAG & 0xffff),        # lb   at, %lo(flag)(v1)
            0x80630000 | ab,                     # lb   v1, %lo(OPTB+6)(v1)
            0,                                   # nop
            0x38630001,                          # xori v1, v1, 1
            0x03e00008,                          # jr   ra
            0x00611825]                          # or   v1, v1, at


def patches(word, optb):
    """[(addr, bytes)]; word(addr) = the EXE word as built so far (every site must be stock)"""
    for a, w in SITES.items():
        assert word(a) == w, "--exsc: flag read %08x not stock (%08x)" % (a, word(a))
    for a, (w, _) in BRANCH.items():
        assert word(a) == w, "--exsc: word %08x not stock (%08x)" % (a, word(a))
    for a in DELAY:
        assert word(a) == NOP, "--exsc: delay slot %08x not a nop" % a
    c = code(optb)
    assert EXSC_AT + 4 * len(c) <= EXSC_END
    j = 0x0C000000 | (EXSC_AT >> 2 & 0x3ffffff)
    p = [(EXSC_AT, struct.pack("<%dI" % len(c), *c))]
    p += [(a, struct.pack("<I", j)) for a in sorted(SITES)]
    p += [(a, struct.pack("<I", n)) for a, (o, n) in sorted(BRANCH.items())]
    return sorted(p)


def model(flag, ab):
    """(chaining / counter / damage scaling on, partner counted) for a battle at versus flag `flag` with ARCADE BALANCE `ab`"""
    on = bool(flag or not ab)
    return on, on and bool(flag)


if __name__ == "__main__":
    for f in (0, 1):
        for ab in (0, 1):
            print("flag %d AB %d -> %s" % (f, ab, model(f, ab)))
    print(["%08x" % w for w in code(0x800243c0)])
