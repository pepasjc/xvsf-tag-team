"""TAG OFF, 2 MB: which tiles of a point fighter's restored set stay RLE (soloframes.py tiers) -> solohot.json.

DSM5 takes about 22 cycles a byte, RLE 12.  It matters where a sprite is decoded in the frame that shows it: the first frame
of a move, which the decode-ahead cannot know, and any frame when the arena has no room for the next sprite, which happens
next to large ones.  Such a sprite costs its DSM5 bytes + half of its RLE bytes; a pass of the game has room for about ENOUGH.
Every step takes the tile that saves most of the square of what is above that for its bytes, over all frames, each counted by
the root of how often the recorded fights (work/dsp/hot) show it, until the step's budget is used.

    python games/mshvsf/tools/tagload/solohot.py FOLDER      FOLDER: the sprite files and PLxx.AP8 of --solo-frames
    python games/mshvsf/tools/tagload/solohot.py FOLDER A0   only the files solohot.json does not have yet, added to it; A0: the
                                                             folder of that disc's PLxx_10.A0 (the Japanese disc has one of its own)

The result has tile numbers only, by the SHA-1 of the sprite file, so a build needs neither the recorded fights nor this."""
import hashlib
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
GAME = HERE.parents[1]
OUT = HERE / "solohot.json"
STEPS = (0, 16 << 10, 48 << 10)                     # bytes that the RLE tiles of a step add to the file
ENOUGH, LATER_ENOUGH = 6000, 7500
LATER, UNSEEN = 0.3, 0.5                            # weight of a frame that is not the first of its animation; of one never seen
STANCE = (400, 200, 100)                            # the first list has the stances, which every move ends in: count of their
                                                    # records at least (the recorded fights hardly ever stand still)


def animation_frames(a0, ap8):
    """{(sprite group of a frame, group the original shows there, first frame of its animation, least count: STANCE)}"""
    magic, blob, old, count, n = struct.unpack_from("<5I", ap8)
    assert magic == 0x3138414D
    new = struct.unpack_from("<%dI" % (count - old), ap8, 20)
    patch = dict(struct.iter_unpack("<2I", ap8[20 + 4 * (count - old):]))
    u16 = lambda a: struct.unpack_from("<H", a0, a)[0]
    group = lambda f: (new[f - old] if f >= old else struct.unpack_from("<I", a0, blob + h[2] + 4 * f)[0]) & 0xFFFF
    h = struct.unpack_from("<4I", a0, blob)
    top = blob + h[0]
    lists = [u16(top + 2 * i) for i in range(u16(top) // 2)]
    out = set()
    for g in filter(None, lists):
        stance = STANCE if g == lists[0] else ()
        end = min([z for z in lists if z > g] + [h[1] - h[0]])
        for j in range((end - g) // 2):
            a, first = blob + h[1] + u16(top + g + 2 * j), True
            for k in range(400):
                w = u16(a + 2)
                f = a0[a] | (w >> 12 & 7) << 8
                if f < old and patch.get(a, f) < count:
                    out.add((group(patch.get(a, f)), group(f), first, stance[min(k, 2)] if stance else 0))
                if a0[a + 1]:                       # (no duration: the next record follows in the same pass)
                    first = False
                if w >> 15:
                    break
                a += 4
    return out


def choose(size, stream, extra, frames, budgets):
    """size, stream, extra: of each tile, its bytes, its data's place and what the data adds as RLE; frames: {tiles: (weight,
    enough)} -> [tiles of each budget], [bytes added]"""
    frames = [(ts, w, enough) for ts, (w, enough) in sorted(frames.items())]
    left = [sum(size[t] for t in ts) for ts, _, _ in frames]
    of, same = {}, {}
    for i, (ts, _, _) in enumerate(frames):
        for t in ts:
            of.setdefault(t, []).append(i)
            same.setdefault(stream[t], set()).add(t)
    over = lambda i, less: max(0, left[i] - less - frames[i][2]) ** 2

    def gain(s):
        less = {}
        for t in same[s]:
            for i in of[t]:
                less[i] = less.get(i, 0) + size[t] / 2
        return sum(frames[i][1] * (over(i, 0) - over(i, n)) for i, n in less.items())

    value = {s: gain(s) for s in same}
    chosen, cost, out, costs = set(), 0, [], []
    cost_of = {s: extra[min(ts)] for s, ts in same.items()}
    for budget in budgets:
        while True:
            fit = [s for s in value if value[s] > 0 and cost + cost_of[s] <= budget]
            if not fit:
                break
            s = max(fit, key=lambda s: (value[s] / max(32, cost_of[s]), -s))
            cost += cost_of[s]
            chosen |= same[s]
            touched = set()
            for t in same[s]:
                for i in of[t]:
                    left[i] -= size[t] / 2
                    touched.update(stream[q] for q in frames[i][0])
            del value[s]
            for q in touched & value.keys():
                value[q] = gain(q)
        out.append(sorted(chosen))
        costs.append(cost)
    return out, costs


def steps(raw, base, a0, ap8, volume):
    """volume: {tile: decoded bytes in the recorded fights} -> choose()"""
    sys.path.insert(0, str(GAME / "tools/ap"))
    from afparts import groups_at
    from pepa.engines.capcom_dsp import dsp
    x, y = dsp.DSP(raw), dsp.DSP(base)
    x.decode_all()
    end = int.from_bytes(y.sec[0][4:8], "little")
    starts = sorted({t.off for t in y.tiles} | {end - 8})
    before = {a: b - a for a, b in zip(starts, starts[1:])}
    extra = [max(0, q.clen + 1 - before.get(y.tiles[t].off, 0)) for t, q in enumerate(x.tiles)]
    records = animation_frames(a0, ap8)
    parts = groups_at(x, {g for r in records for g in r[:2] if g < 0xFFFF})[0]          # (0xffff: nothing to draw)
    used = {g: tuple(sorted({p.tile for p in q if not p.flags & 128 and p.tile < len(x.tiles)})) for g, q in parts.items()}
    seen = {g: min(volume.get(t, 0) / x.tiles[t].n for t in ts) for g, ts in used.items() if ts}
    frames = {}
    for g, stock, first, least in sorted(records):                 # a restored frame is seen as often as the one it replaces
        if used.get(g):
            w = max(UNSEEN, least, seen.get(stock, 0)) ** 0.5 * (1 if first or least else LATER)
            if w > frames.get(used[g], (0,))[0]:
                frames[used[g]] = w, ENOUGH if first or least else LATER_ENOUGH
    return choose([t.n for t in x.tiles], [t.off for t in x.tiles], extra, frames, STEPS)


def load():
    return json.loads(OUT.read_text()) if OUT.exists() else {}


def main():
    sys.path[:0] = [str(GAME.parents[1] / "common/dsp"), str(HERE)]
    import sprite5
    folder, result = Path(sys.argv[1]), load() if len(sys.argv) > 2 else {}
    overlays = Path(sys.argv[2]) if len(sys.argv) > 2 else GAME / "work/loader/files"
    for path in sorted(folder.glob("SP_PL*.DSP")):
        c = int(path.stem[-2:], 16)
        raw = path.read_bytes()
        if hashlib.sha1(raw).hexdigest() in result:
            continue
        hot = GAME / "work/dsp/hot" / f"{path.stem}.json"
        volume = {int(k): v for k, v in json.loads(hot.read_text()).items()} if hot.exists() else {}
        tiles, log = steps(raw, sprite5.solo(raw, GAME / "work/solo-dsm"), (overlays / f"PL{c:02X}_10.A0").read_bytes(),
                           (folder / f"PL{c:02X}.AP8").read_bytes(), volume)
        new = [sorted(set(t) - set(b)) for b, t in zip([[], *tiles], tiles)]
        result[hashlib.sha1(raw).hexdigest()] = new
        print(f"{c:02X}", "bytes added", log, "tiles", [len(t) for t in tiles], flush=True)
    OUT.write_text("{\n" + ",\n".join(f'"{k}": {json.dumps(v, separators=(",", ":"))}' for k, v in sorted(result.items())) + "\n}\n", newline="\n")


if __name__ == "__main__":
    main()
