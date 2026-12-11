"""EXE patch: DSM2 + RLE tile decoder (dsm2dec.S) in the place of the DSM1 one (1.3 TEST images, mktag --dsm2).

The pinned pepa package's capcom_dsp/dsmpatch.py does the work (unit placement in the game's free code ranges, link,
load-delay check); only the source differs.  The units that change against DSM1: .u_loop +4 B, .u_fill +12 B,
.u_long -60 B, so the patch fits the ranges the DSM1 decoder uses.

    uv run python common/dsp/dsm2patch.py mshvsf|mvc        assemble, print the patch ranges next to the DSM1 ones
patches(game) -> [(ram address, bytes)];  symbols(game);  RANGES(game)
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
from pepa.engines.capcom_dsp import dsmpatch as P1, dlib
SRC = os.path.join(HERE, "dsm2dec.S")
# MSHvSF: only the bytes the DSM1 units occupy (the 1.2 image has other code in the rest of the first range:
# mktag's overlap check, 0x80011bd4-0x80011c24)
FREE = {"mshvsf": [(0x8001190c, 0x80011bd4), (0x80013508, 0x80013574)]}
_cache = {}


def _build(game):
    if game not in _cache:
        old = P1.SRC, P1.GAMES[game]["free"]
        P1.SRC = SRC; P1.GAMES[game]["free"] = FREE.get(game, old[1])
        try: out, sym = P1.build(game)
        finally: P1.SRC, P1.GAMES[game]["free"] = old
        for a, b in out:
            bad = dlib.hazards(b, a)
            assert not bad, "load-delay hazards:\n" + "\n".join(bad)
        lo = [(a, a + len(b)) for a, b in out]
        cfg = P1.GAMES[game]
        for a, e in lo:                                # inside the decoder's own range or a free range
            assert any(f0 <= a and e <= f1 for f0, f1 in [cfg["dec"]] + FREE.get(game, cfg["free"])), "unit %08x-%08x outside the free ranges" % (a, e)
        _cache[game] = (out, sym)
    return _cache[game]


def patches(game):
    return _build(game)[0]


def symbols(game):
    return _build(game)[1]


def RANGES(game):
    return [(a, a + len(b)) for a, b in patches(game)]


if __name__ == "__main__":
    if len(sys.argv) < 2: sys.exit(__doc__)
    g = sys.argv[1]
    for name, pp in (("DSM1", P1.patches(g)), ("DSM2", patches(g))):
        print(name, " ".join("%08x-%08x (%d)" % (a, a + len(b), len(b)) for a, b in pp), "total", sum(len(b) for a, b in pp))
