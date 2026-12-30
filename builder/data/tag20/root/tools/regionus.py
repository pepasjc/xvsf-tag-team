"""The US code files of a region build, made of the other region's disc.

A region build changes US code on a disc with the other region's layout and carries the changes over at the end
(tools/regiontree.py, regionfinish.py).  A user with the other disc has no US disc.  This makes the US executable and code
overlays from that disc and a table of numbers, builder/data/src/us_GAME_REGION.json:

    copy    runs of words: (word in the US file, file of the disc, word there, count)
    add     address distances: {distance: words of the US file}.  The word copied there differs from the US one in an address
            only, or is a length in the header of an archive
    near    {distance: words}: an instruction that this disc's version of the routine has too, up to NEAR words away (the compiler put
            the start or the end of a routine into another order)
    at      {address: words that hold it}: an entry of a table of pointers that has no counterpart
    evidence   {US address of the executable: {distance: how often}} in the code of the other overlays, stages and characters
            (tools/regionmap.py), so that their US files are not needed
    places  {code file: runs of words that are at another place of this disc's file: word, count, distance}, for tools that patch
            a character's code (tools/region.py file_at)
    refs    MSHvSF: addresses of the executable (/ 4) that the code of the other files names, for the checks that nothing uses a place
            the hack fills: `jumps` of the US files (tools/speed/ahead.py refcheck), `uses` of the US overlays and `other` of this
            disc's (tools/regionused.py)
    known   {query of tools/regionmap.py: {US address: the other}} where the files of this table give another answer than both discs
            do, 0 = none: every other address of the executable has been compared
    none    words this disc does not have.  They are zeros in the file.  The finished image never has them, since the other
            region's file has its own words there; a build tool that checks one of them stops with an error.  STOCK below has
            the words that a tool compares before it changes them: they are in that tool's source

    python tools/regionus.py record GAME REGION      with both discs (developers): writes the table and says what is missing
    python tools/regionus.py make GAME REGION OUT    the files, from the other region's disc files alone

GAME = xvsf, mshvsf, mvc.  The table holds places and distances, no words of a disc."""
import json
import os
import struct
import subprocess
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, ".."))
KEPT = "evidence", "places", "missing", "refs", "known"                                     # what a build looks up: tools/regionprep.py puts it into work/port
PLACES = {"mvc": ["DAT/PL%02X_10.A0" % c for c in range(0x18)] + ["DAT/ILLUST.BIN"]}
MORE = {"xvsf": ["P/P%d/PL%02X_%d0.BIN" % (p, c, p // 2 + 1) for p in (0, 2) for c in (1, 8, 0x0E)] + ["A/A2/SP_SEL0.NSP"]}      # characters whose US code a tool changes, the pictures of the boot card
STOCK = {"xvsf": {"SLUS_006.27": {0x8002cf18: 0x28820042, 0x8002d094: 0x28a20042}},           # tools/x15patch.py
         "mshvsf": {"SLUS_007.93": {0x800295d4: 0x30420040, 0x800295f0: 0x30420040}}}                                      # regiongame.py buttons
BASE = {"SLUS_006.27": 0x8000f800, "SLUS_007.93": 0x8000f800}                           # STOCK has addresses for the executable, else offsets
RUN = 4                                                         # a run outside the matched code has at least this many words
NEAR = 32
CODE = 0x18000 >> 2                                             # words at the start of a character's file that are code
HEADER = 8                                                      # words of an archive's header
rd = lambda *p: open(os.path.join(*p), "rb").read()


def table(game, region): return os.path.join(ROOT, "builder", "data", "src", "us_%s_%s.json" % (game, region))


def kept(what): return os.path.join(os.environ.get("XV_PORT_ROOT") or ROOT, "work", "port", what + ".json")


def recorded(what):
    """evidence, places, refs, missing (`none` of the files): from the table when this build has no US disc, else None"""
    if not os.path.isfile(kept(what)): return None
    with open(kept(what)) as f: return json.load(f)


def refs(which):
    """{address} from the table's `refs`, or None in a build with both discs' files"""
    r = recorded("refs"); return {4 * a for a in unpack(r[which])} if r else None


class Places:
    """OvlMap.place() of tools/regionport.py from the table"""
    def __init__(self, name): self.name, self.runs = name, recorded("places")[name]

    def place(self, offset, need=4):
        r = self.runs
        for a, n, d in zip(r[::3], r[1::3], r[2::3]):
            if a <= offset >> 2 < a + n: return offset + 4 * d
        import regionport
        raise regionport.Unmapped("%s +%x: no place in the other file" % (self.name, offset))


def words(b): return np.frombuffer(bytes(b[:len(b) & ~3]), "<u4")


def pack(lst):
    """rising numbers -> [first, count, step, count, ..]: runs of neighbours"""
    out, at, i = [], 0, 0
    while i < len(lst):
        j = i
        while j + 1 < len(lst) and lst[j + 1] == lst[j] + 1: j += 1
        out += [lst[i] - at, j + 1 - i]; at = lst[j]; i = j + 1
    return out


def unpack(p):
    out, at = [], 0
    for step, n in zip(p[::2], p[1::2]): out += range(at + step, at + step + n); at += step + n - 1
    return out


def make(tab, other, stock={}):
    """other(name) -> bytes of a file of the region's disc -> {name: US file}; stock: STOCK of the game"""
    W = {n: words(other(n)) for n in tab["sources"]}; out = {}
    for name, f in tab["files"].items():
        a = np.zeros(f["words"], "<u4"); at = 0; c = f["copy"]
        for skip, src, j, n in zip(c[::4], c[1::4], c[2::4], c[3::4]):
            at += skip; a[at:at + n] = W[tab["sources"][src]][j:j + n]; at += n
        a[unpack(f["none"])] = 0
        for d, lst in f.get("near", {}).items(): i = np.array(unpack(lst)); a[i] = W[tab["sources"][f["own"]]][i + int(d)]
        for d, lst in f["add"].items(): i = unpack(lst); a[i] = (a[i].astype(np.int64) + int(d)) & 0xFFFFFFFF
        for d, lst in f.get("at", {}).items(): a[unpack(lst)] = int(d)
        for o, w in stock.get(name, {}).items():
            k = (o - BASE.get(name, 0)) // 4; assert a[k] == 0, "%s %x" % (name, o); a[k] = w
        out[name] = a.tobytes() + bytes.fromhex(f.get("end", ""))
    return out


# ---------------------------------------------------------------- the table
def pointer(w): return 0x80010000 <= w < 0x80200000


def address_only(a, b, rm):
    """two words that differ in an address: the target of a jump, a pointer, the 16-bit half of an instruction"""
    if a >> 26 == b >> 26 and a >> 26 in (2, 3): return True
    if pointer(a) and pointer(b): return True
    return a >> 16 == b >> 16 and a >> 26 in rm.IBASE | {15}


def one(name, us, own, pool, rm, header):
    """a US file: `own` = its counterpart (number in the sources, words), pool = {4 words: [(source, place)]}"""
    a = words(us); src, b = own; al, bl = a.tolist(), b.tolist(); n = len(al); M = rm.align(rm.tokens(al), rm.tokens(bl)); M = M[0] if isinstance(M, tuple) else M
    copy, add, at, none, end = [], {}, {}, [], 0; stats = dict(same=0, elsewhere=0, address=0, none=0); i = 0
    place = [M[k] if M[k] is not None and M[k] >= 0 else None for k in range(n)]
    for k in range(min(header, n)): place[k] = k                  # (lengths: the same field of the other file)
    base = rm.rg.CODE[name][0] if name in rm.rg.CODE else 0
    for x, y in rm.rg.PLACES.get(name, {}).items(): place[x - base >> 2] = y - base >> 2
    near = [None] * n                                             # tables of pointers: at the distance of the words before or behind them
    for order in (range(n), range(n - 1, -1, -1)):
        d = 0
        for k in order:
            if place[k] is not None: d = place[k] - k
            elif near[k] is None and pointer(al[k]) and 0 <= k + d < len(bl) and pointer(bl[k + d]): near[k] = k + d
    place = [p if p is not None else q for p, q in zip(place, near)]

    def out(i, src, j, m):
        nonlocal end
        copy.extend([i - end, src, j, m]); end = i + m
    while i < n:
        j = place[i]
        if j is not None and (al[i] == bl[j] or i < header or address_only(al[i], bl[j], rm)):
            k = i                                                 # one run as long as the distance stays, unlike words in it are marked
            while k < n and place[k] == j + k - i:
                w, o = al[k], bl[place[k]]
                if w == o: stats["same"] += 1
                elif k < header or address_only(w, o, rm): add.setdefault((w - o + (1 << 31)) % (1 << 32) - (1 << 31), []).append(k); stats["address"] += 1
                elif pointer(w): at.setdefault(w, []).append(k); stats["address"] += 1
                else: none.append(k); stats["none"] += 1
                k += 1
            out(i, src, j, k - i); i = k; continue
        if al[i] == 0: stats["same"] += 1; i += 1; continue        # (a file starts as zeros)
        best = None
        for s, q in pool.get(tuple(al[i:i + RUN]), ())[:64]:
            z = POOL[s]; m = RUN
            while i + m < n and q + m < len(z) and place[i + m] is None and z[q + m] == al[i + m]: m += 1
            if best is None or m > best[2]: best = s, q, m
        if best and all(place[k] is None for k in range(i, i + RUN)): out(i, *best); stats["elsewhere"] += best[2]; i += best[2]; continue
        if pointer(al[i]): at.setdefault(al[i], []).append(i); stats["address"] += 1; i += 1; continue
        none.append(i); stats["none"] += 1; i += 1
    near = {}; left = []; d = 0
    dist = [d := place[k] - k if M[k] is not None and M[k] >= 0 else d for k in range(n)]
    for k in none:                                                # nearest first; the executable's code only: tables have no order to change
        c = k + dist[k]
        near_by = [q for m in range(NEAR + 1) for q in (c - m, c + m) if 0 <= q < len(bl)] if name == rm.rg.EXE_US else []
        q = next((q for q in near_by if bl[q] == al[k]), None)
        if q is None: q = next((q for q in near_by if address_only(al[k], bl[q], rm) and abs(al[k] - bl[q]) < 1 << 20), None)
        if q is None: left.append(k); continue
        near.setdefault(q - k, []).append(k)
        if al[k] != bl[q]: add.setdefault((al[k] - bl[q] + (1 << 31)) % (1 << 32) - (1 << 31), []).append(k)
    stats["near"] = len(none) - len(left); stats["none"] = len(left); none = left
    if near: more = dict(own=src, near={str(d): pack(l) for d, l in sorted(near.items())})
    else: more = {}
    tail = us[4 * n:]
    return dict(**more, words=n, copy=copy, add={str(d): pack(sorted(l)) for d, l in sorted(add.items())}, at={str(d): pack(l) for d, l in sorted(at.items())}, none=pack(none), **({"end": tail.hex()} if tail else {})), stats, none


POOL = []


def references(rg, region):
    import regionused
    with open(os.path.join(ROOT, "builder", "data", "src", "mshvsf_files.json")) as f: lst = json.load(f)
    us, other = regionused.overlay_refs(region); jumps = set()
    for n in lst:
        if n.endswith((".DSP", ".SE", ".TEX")) or n in (rg.EXE_US,): continue
        w = words(rd(rg.US, "DAT", n)); w = w[(w >> 26 == 2) | (w >> 26 == 3)]; jumps |= set((0x80000000 | (w & 0x3FFFFFF) << 2).tolist())
    keep = lambda s: pack(sorted(a >> 2 for a in s if 0x80010000 <= a < rg.EXE_END))
    return dict(jumps=keep(jumps), uses=keep(us), other=keep(other))


def record(game, region):
    os.environ.update(XV_PORT_GAME=game); sys.path.insert(0, HERE)
    import regiongame as rg, regionmap as rm
    exe = rg.exe(region); base = rg.files(region)
    names = {rg.EXE_US: exe}
    if game == "xvsf":
        for w, _, fs in os.walk(os.path.join(rg.US, "P", "P4")):
            for f in sorted(fs): p = os.path.relpath(os.path.join(w, f), rg.US).replace("\\", "/"); names[p] = p
        names.update({f: f for f in MORE[game]})
    else: names.update({f: f for f in rg.CODE})
    src = list(names.values()); W = [words(rd(base, *s.split("/"))) for s in src]; POOL[:] = [w.tolist() for w in W]; pool = {}
    for s, z in enumerate(POOL):
        for q in range(len(z) - RUN + 1):
            k = tuple(z[q:q + RUN])
            if any(k): pool.setdefault(k, []).append((s, q))
    files = {}
    for i, (u, o) in enumerate(names.items()):
        us = rd(rg.US, *u.split("/")); f, stats, none = one(u, us, (i, W[i]), pool, rm, HEADER if u.endswith(".ARC") else 0); files[u] = f
        print("%-20s %7d words: %s" % (u, f["words"], ", ".join("%s %d" % x for x in stats.items())))
    places = {}
    for n in PLACES.get(game, ()):
        if not os.path.exists(os.path.join(rg.US, *n.split("/"))): continue
        import regionport; r = []; m = regionport.OvlMap(region, rd(rg.US, *n.split("/")), rd(base, *n.split("/")), 0)
        for k in range(min(len(m.U), CODE)):
            try: d = (m.place(4 * k) >> 2) - k
            except regionport.Unmapped: continue
            if r and r[-3] + r[-2] == k and r[-1] == d: r[-2] += 1
            else: r += [k, 1, d]
        places[n] = r
    seen = [{str(a): {str(b - a): n for b, n in c.items()} for a, c in t.items()} for t in rm.overlay_evidence(region)]
    tab = dict(sources=src, files=files, evidence=seen, places=places, **({"refs": references(rg, region)} if game == "mshvsf" else {})); got = make(tab, lambda n: rd(base, *n.split("/")))
    for u in names:                                               # the table gives the US file, but for the words it says it lacks
        a, b = words(rd(rg.US, *u.split("/"))), words(got[u]); miss = np.zeros(len(a), bool); miss[unpack(files[u]["none"])] = True
        assert len(a) == len(b) and (a[~miss] == b[~miss]).all() and not b[miss].any(), u
    p = table(game, region); os.makedirs(os.path.dirname(p), exist_ok=True)

    def write():
        with open(p, "w", newline="\n") as f: f.write(json.dumps(tab, separators=(",", ":")).replace('"},"', '"},\n"') + "\n")
    write(); both = rm.answers(region)
    with tempfile.TemporaryDirectory() as t:                      # the same questions to a build that has the table and no US disc
        import regionprep
        regionprep.files(game, region, tab, lambda n: rd(base, *n.split("/")), t); ask = os.path.join(t, "ask.json")
        code = "import json,sys; sys.path.insert(0,%r); import regionmap; json.dump(regionmap.answers(%r),open(%r,'w'))" % (HERE, region, ask)
        subprocess.run([sys.executable, "-c", code], env=dict(os.environ, XV_PORT_ROOT=t), check=True)
        with open(ask) as f: alone = json.load(f)
    tab["known"] = {q: {str(rm.BASE + 4 * i): x for i, (x, y) in enumerate(zip(both[q], alone[q])) if x != y} for q in rm.QUERIES}; write()
    print("addresses only both discs place: %s" % ", ".join("%s %d" % (q, len(t)) for q, t in tab["known"].items()))
    print("%s: %d bytes" % (p, os.path.getsize(p)))


def main(cmd, game, region, out=None):
    if cmd == "record": return record(game, region)
    sys.path.insert(0, HERE); os.environ.update(XV_PORT_GAME=game); import regiongame as rg
    with open(table(game, region)) as f: tab = json.load(f)
    for n, d in make(tab, lambda n: rd(rg.files(region), *n.split("/"))).items():
        p = os.path.join(out, *n.split("/")); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "wb").write(d)


if __name__ == "__main__": main(*sys.argv[1:])
