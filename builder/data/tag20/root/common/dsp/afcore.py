"""Part of a character's restored arcade animations inside a RAM budget (shared by the XvSF and MSHvSF set builders).

A game's Set lists `units`: groups of animation records that are restored together or not at all, each with the frames
and tiles it needs and how often fights show it (`seen`).  The order is seen records per byte, given what the units
before it already brought, so a bigger set always contains the smaller ones."""
import collections
import hashlib
import json
import os


def seen(parts, tiles, volume, stock_tiles):
    """how often fights decode a stock frame, from the play volume (decoded bytes) of its rarest tile"""
    own = [volume.get(p.tile, 0) / (tiles[p.tile].wb * tiles[p.tile].h) for p in parts if p.tile < stock_tiles]
    return min(own, default=0.0)


def join(walks, patch):
    """[(name, [record])] -> {record: [records restored with it]}, {record: names}: animations that share a restored
    record go together"""
    parent, names, known = {}, collections.defaultdict(list), set()

    def find(a):
        while parent.setdefault(a, a) != a:
            a = parent[a]
        return a
    for name, recs in walks:
        known.update(recs)
        hit = [a for a in recs if a in patch]
        for a in hit:
            parent[find(a)] = find(hit[0])
        if hit:
            names[hit[0]].append(name)
    left = set(patch) - known
    if left:
        raise ValueError("%d restored records outside every animation" % len(left))
    units = collections.defaultdict(list)
    for a in sorted(patch):
        units[find(a)].append(a)
    return units, names


def order(units, cost):
    """[(unit, estimated bytes)], best first; cost(unit, tiles, frames) = bytes on top of the tiles / frames already in"""
    todo, tiles, frames, out = list(units), set(), set(), []
    while todo:
        u = max(todo, key=lambda u: (u["seen"] + 1e-6 * len(u["records"])) / cost(u, tiles, frames))
        todo.remove(u)
        out.append((u, cost(u, tiles, frames)))
        tiles |= u["tiles"]
        frames |= u["frames"]
    return out


def nested(ranked, build, ram, budgets, tries=5):
    """[(build result, units, bytes) or None] per budget (KB): the longest prefix found whose measured RAM is inside it.
    The estimate picks the prefix and every measured file corrects the estimate."""
    size = [0]
    for _, k in ranked:
        size.append(size[-1] + k)
    out, scale = [], 1.0
    for kb in budgets:
        lim, best, bad = kb * 1024, None, len(ranked) + 1
        for _ in range(tries):
            m = max(i for i, k in enumerate(size) if k * scale <= lim and i < bad)
            if not m or best and m <= best[1]:
                break
            files = build([u for u, _ in ranked[:m]])
            got = ram(*files)
            scale = got / size[m]
            if got <= lim:
                best = files, m, got
                if m == len(ranked) or got > lim - 1024:
                    break
            else:
                bad = m
        out.append(best)
    return out


class Counts:
    """afcounts.json: how many animations of the ranked list each budget holds, per character.

    nested() finds the numbers by encoding a handful of candidates per budget with the DSM3 codec, minutes of work with a
    codec the finished image does not use.  They only change with the frames, so they are kept: {character: {key: [number
    of animations, number per budget ...]}}, key = hash of the ranked list (arcade sets can differ in some frames)."""

    def __init__(self, path):
        self.path, self.d = path, {}
        if os.path.isfile(path):
            with open(path) as f:
                self.d = json.load(f)

    @staticmethod
    def key(ranked):
        return hashlib.sha1(repr([list(u["records"]) for u, _ in ranked]).encode()).hexdigest()[:12]

    def sets(self, char, ranked, build, budgets):
        """what nested() returns, without the bytes"""
        if not ranked:
            return [None] * len(budgets)
        e = self.d.get("%02X" % char, {}).get(self.key(ranked))
        if not e or len(e) != 1 + len(budgets):
            raise SystemExit("afcounts: no numbers for the restored frames of %02X; run afparts.py SET OUT --save (%s)" % (char, os.path.basename(self.path)))
        return [(build([u for u, _ in ranked[:m]]), m, None) if m else None for m in e[1:]]

    def write(self, rows):
        """rows: {character: (key, number of animations, [numbers])}"""
        for c, (k, n, s) in rows.items():
            if n:
                self.d.setdefault("%02X" % c, {})[k] = [n, *s]
        with open(self.path, "w", newline="\n") as f:
            f.write("{\n" + ",\n".join('"%s": %s' % (c, json.dumps(e, sort_keys=True)) for c, e in sorted(self.d.items())) + "\n}\n")


def coverage(ranked, marks=(8, 16, 24, 32, 48, 64, 96, 128)):
    """share of the seen restored records per KB of estimate, as text"""
    tot, t, got, line, marks = sum(u["seen"] for u, _ in ranked), 0, 0.0, [], list(marks)
    for u, k in ranked:
        t += k
        while marks and t > marks[0] * 1024:
            line.append("%dK %.0f%%" % (marks.pop(0), 100 * got / max(tot, 1e-9)))
        got += u["seen"]
    return "%3d animations %4.0f KB  %s" % (len(ranked), t / 1024, "  ".join(line))
