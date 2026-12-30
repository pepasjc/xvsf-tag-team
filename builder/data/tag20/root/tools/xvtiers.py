"""The sprite files of release 1.5 as numbers (tools/xvtiers.json): which tiles each tier keeps in the disc's own RLE, and
how long the files are.  The 2.0 banks keep the same choice of tiles, and the plans are compared with 1.5; the files
themselves are not needed.

    python tools/xvtiers.py BUILD_FOLDER      write the table again from a build/ folder with the 1.5 files

hot(tier, c): tile numbers of character c that tier (nspm4, nspfat2, nsph4) keeps RLE.  size(tier, c): bytes of the file
(also nspm, sprite3/nspm4, and nspm_eff with c = None)."""
import json
import os
import struct
import sys
from functools import lru_cache

TABLE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "xvtiers.json")
HOT = ("nspm4", "nspfat2", "nsph4")


@lru_cache(None)
def table():
    with open(TABLE) as f:
        return json.load(f)


def hot(tier, c):
    v = table()["hot"][tier]["%02X" % c]                    # first, count, first, count ...
    return {t for a, n in zip(v[::2], v[1::2]) for t in range(a, a + n)}


def size(tier, c=None):
    return table()["size"][tier]["eff" if c is None else "%02X" % c]


def record(build):
    from pepa.engines.capcom_dsp.nsp import NSP
    out = {"hot": {t: {} for t in HOT}, "size": {t: {} for t in ("nspm", *HOT, "sprite3/nspm4")}}
    for t, sizes in out["size"].items():
        for c in range(19):
            f = os.path.join(build, t, "SP_PL%02X.NSP" % c)
            sizes["%02X" % c] = os.path.getsize(f)
            if t in HOT:
                x = NSP(f)
                end = struct.unpack_from("<I", x.sec[2], 4)[0]
                runs = []
                for i in sorted(t.idx for t in x.tiles if t.off >= end):
                    if runs and runs[-2] + runs[-1] == i:
                        runs[-1] += 1
                    else:
                        runs += [i, 1]
                out["hot"][t]["%02X" % c] = runs
    out["size"]["nspm_eff"] = {"eff": os.path.getsize(os.path.join(build, "nspm_eff", "SP_EFF1.NSP"))}
    with open(TABLE, "w", newline="\n") as f:
        f.write(json.dumps(out, separators=(",", ":")).replace("},", "},\n") + "\n")


if __name__ == "__main__":
    record(sys.argv[1])
