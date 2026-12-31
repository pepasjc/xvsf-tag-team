"""The point fighters' restored frames with TAG OFF on a 2 MB console (tools/tagoff.py).

    python offparts.py --dsm5 SET WHOLE OUT [--jobs N] [--chars 0,1] [--save]

SET is the build8.py folder tools/ap/afparts.py uses too, WHOLE the one with every restored animation in the room of retired stock frames, OUT the folder for --solo-frames of tools/build.py.

Both partners are in RAM too, as on the original disc, so the largest fighters cannot always keep every restored animation.
For those fighters this makes smaller sets: whole animations only, the most seen ones first (common/dsp/afcore.py), in the
compact layout of tools/solopack.py.  OUT gets PLxx.n.BIN (the overlay with the set's changes) and SP_PLxx.n.NSP, n = 0 the complete set.
LESS is the RAM each set must save against the complete one.  How many animations that is
stands in offcounts.json; --save measures it again (slow).  The files are kept in build/sprite5/off, by the hash of their input."""
import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT / "common/dsp"), str(ROOT / "tools")]
import afcore  # noqa: E402
import afparts  # noqa: E402
import aplib  # noqa: E402

FIGHTERS = 0, 1, 2, 3, 4, 5, 6, 7, 12, 13, 17
LESS = {0: (23,), 1: (23,), 2: (23,), 6: (28, 56, 85, 115, 132, 152, 174)}     # KB, tools/tagoff.py check()
LONG = 3,                                                       # solopack does not find room for these frames
FORMAT = "OFF 1"
COUNTS = HERE / "offcounts.json"
CACHE = ROOT / "build/sprite5/off"


def names(c, k):
    return f"PL{c:02X}.{k}.BIN", f"SP_PL{c:02X}.{k}.NSP"


def read(folder):
    """a folder written by this program -> {fighter: [(restored frames, overlay, sprite file)]}"""
    folder = Path(folder)
    m = json.loads((folder / "manifest.json").read_text())
    if m["format"] != FORMAT or sorted(m["chars"]) != ["%02X" % c for c in FIGHTERS]:
        raise ValueError(f"{folder} is no output of tools/ap/offparts.py")
    out = {}
    for c in FIGHTERS:
        rows = m["chars"]["%02X" % c]
        if len(rows) != 1 + len(LESS.get(c, ())):
            raise ValueError(f"{folder}: other sets of fighter {c:02X}")
        out[c] = []
        for k, (n, _, *sha) in enumerate(rows):
            files = [(folder / x).read_bytes() for x in names(c, k)]
            if [hashlib.sha1(b).hexdigest() for b in files] != sha:
                raise ValueError(f"{folder}: set {k} of fighter {c:02X} differs from the manifest")
            out[c].append((n, *files))
    return out


def pack(c, raw, ap8, packed=None):
    """-> (stock overlay with the set's changes, sprite file) in the compact layout; the pixels are DSM5"""
    import pepa.codec.sprite.dsm5 as codec
    import region
    import solopack
    import xvsprite3
    from pepa.engines.capcom_dsp.nsp import NSP
    assert xvsprite3.BANKS == "sprite5", "offparts needs --dsm5"
    files = Path(region.FILES)
    code = bytearray((files / f"P/P0/PL{c:02X}_10.BIN").read_bytes())
    if packed is None:
        key = hashlib.sha1(raw + Path(codec.__file__).read_bytes()).hexdigest()
        kept = CACHE / key
        if not kept.exists():
            CACHE.mkdir(parents=True, exist_ok=True)
            tmp = CACHE / f"{key}.{c:02X}.tmp"
            tmp.write_bytes(raw)
            packed = xvsprite3.encode(tmp)
            xvsprite3.verify(packed, tmp)
            tmp.write_bytes(packed)
            tmp.replace(kept)
        packed = kept.read_bytes()
    if c in LONG:                                           # the frame table behind the file, as in tools/tagframes.py
        blob, count = struct.unpack_from("<I", ap8, 8)[0], struct.unpack_from("<I", ap8, 16)[0]
        struct.pack_into("<I", code, blob + 8, (len(code) // 8 + 1) * 8 + len(packed) - blob)
        for rec, frame in struct.iter_unpack("<HH", ap8[40 + 4 * count:]):
            word, = struct.unpack_from("<H", code, blob + rec + 2)
            struct.pack_into("<H", code, blob + rec + 2, word & 0xF000 | frame)
        return bytes(code), packed + ap8[40:40 + 4 * count]
    data, _ = solopack.compact(code, ap8, packed, len(NSP(str(files / f"A/A0/SP_PL{c:02X}.NSP")).sec[3]), aplib.borrowed(files, c))
    return bytes(code), bytes(data)


def frames(ap8):
    """number of restored body frames"""
    old, count = struct.unpack_from("<2I", ap8, 12)
    return count - old


def whole(c, folder):
    ap8, raw = ((Path(folder) / n).read_bytes() for n in (f"PL{c:02X}.AP8", f"SP_PL{c:02X}.NSP"))
    return raw, ap8


def one(job):
    """-> report, row of offcounts.json; writes the files of character c"""
    c, folder, full, out, counts = job
    sets = [(*whole(c, full), pack(c, *whole(c, full)))]
    row = None
    if c in LESS:
        s = afparts.load(c, Path(folder))
        ranked, top = afcore.order(s.units, s.cost), len(sets[0][2][1])
        if counts:
            got = afcore.Counts(str(COUNTS)).sets(c, ranked, s.build, LESS[c])
        else:
            base = len(pack(c, *s.build([]))[1])
            got = afcore.nested(ranked, s.build, lambda raw, ap8: len(pack(c, raw, ap8)[1]) - base, [(top - base) / 1024 - k for k in reversed(LESS[c])])[::-1]
        assert all(got), c
        row = afcore.Counts.key(ranked), len(ranked), [r[1] for r in got]
        for r, less in zip(got, LESS[c]):
            sets.append((*r[0], pack(c, *r[0])))
            assert top - len(sets[-1][2][1]) >= less * 1024, (c, less, "run offparts.py --save")
    info = []
    for k, (_, ap8, (code, data)) in enumerate(sets):
        for name, b in zip(names(c, k), (code, data)):
            (out / name).write_bytes(b)
        info.append((frames(ap8), len(data)))
    return c, info, row


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("set", type=Path)
    ap.add_argument("whole", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--chars", default=",".join(map(str, FIGHTERS)))
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--save", action="store_true")
    ap.add_argument("--dsm5", action="store_true")
    a = ap.parse_args()
    from concurrent.futures import ProcessPoolExecutor
    a.out.mkdir(parents=True, exist_ok=True)
    jobs = [(int(c), a.set.resolve(), a.whole.resolve(), a.out.resolve(), not a.save) for c in a.chars.split(",")]
    rows, manifest = {}, {}
    with ProcessPoolExecutor(a.jobs) as pool:
        for c, info, row in pool.map(one, jobs):
            print("%02X: (frames, bytes) %s, animations %s" % (c, info, row and row[1:]), flush=True)
            manifest["%02X" % c] = [[*i, *(hashlib.sha1((a.out / n).read_bytes()).hexdigest() for n in names(c, k))] for k, i in enumerate(info)]
            if row:
                rows[c] = row
    if a.save:
        afcore.Counts(str(COUNTS)).write(rows)
    (a.out / "manifest.json").write_text(json.dumps({"format": FORMAT, "chars": manifest}, indent=1) + "\n")


if __name__ == "__main__":
    main()
