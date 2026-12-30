"""Complete arcade frame set for two-fighter battles (TAG OFF): build8.py's files with every animation that can be paired.

    python games/mvc/tools/ap/full8.py --arcade mvsc.zip --out DIR [--chars 3,6] [--workers N]

Writes PLxx.R8 files (format: build8.py) and manifest.json from the user's own arcade ROM set and disc.  Everything in
DIR is derived from both and stays local.  The files go to tools/build.py mvc --solo-frames DIR.

build8.py leaves an animation as on the disc in cases this builder solves:

  - a record shows a slice frame (frame id high half not 0xffff: strips of a group, a cheap variant).  Such a record gets
    its arcade sprite like any other.  build8.py kept the whole animation.
  - fewer than two records show their arcade sprite exactly.  Here one exact record is enough, and without any the poses
    decide: the mean overlap of the disc's frames with the paired sprites, drawn at their own positions.
  - the sprites of an animation are in another graphics bank than the character's.
  - the group section (64 KB) was full of frames that no record used in the end.  Here only used frames are added, and a
    fighter that still runs out gets neighbouring blocks joined into larger tiles (fewer parts per frame).

Pairings with too little proof are listed in the report ("poses differ").  full8_review.json holds the verdict of a look
at each of them: "same" = the same move, restore it.

An animation is restored whole or not at all.  The report names every animation that stays as on the disc and why.
"""
import argparse, collections, hashlib, json, os, struct, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build8 as B
import dsp

REVIEW = os.path.join(HERE, "full8_review.json")
BANKS = (0, 0x10000, 0x20000, 0x30000)
OVERLAP = 0.55                   # mean pose overlap that proves a pairing without an exact frame
OVERLAP1 = 0.35                  # with one exact frame
# largest frame: columns, rows and area in VRAM cells, parts, decoded bytes.  Two or more fighters of the disc have frames
# of each of these sizes (Chun-Li, Shadow Lady; area and rows: Jin, Mega Man), so any fighter's slot takes them.
LIMITS = 15, 14, 196, 121, 25008


def overlap(a, b):
    """shared / covered pixels of two canvases at their own positions"""
    x0, y0 = min(a[0], b[0]), min(a[1], b[1])
    x1 = max(a[0] + a[2].shape[1], b[0] + b[2].shape[1]); y1 = max(a[1] + a[2].shape[0], b[1] + b[2].shape[0])
    m = np.zeros((2, y1 - y0, x1 - x0), bool)
    for i, c in enumerate((a, b)):
        m[i, c[1] - y0:c[1] - y0 + c[2].shape[0], c[0] - x0:c[0] - x0 + c[2].shape[1]] = c[2] != 15
    return (m[0] & m[1]).sum() / max(1, (m[0] | m[1]).sum())


def scaled(pairs):
    """the disc draws these pictures at another size (some effects): same shape, other width and height"""
    r = [(b[2].shape[i] / a[2].shape[i]) for a, b in pairs for i in (0, 1) if min(a[2].shape + b[2].shape)]
    return bool(r) and (min(r) > 1.1 or max(r) < 0.9) and max(r) / min(r) < 1.35


def joined(parts):
    """neighbouring parts with the same palette as one tile, flips applied: [(pixels, flags, x, y)]"""
    parts = [(B.flip(p, f), f & 0x1f, x, y) for p, f, x, y in parts]
    again = True
    while again:
        again = False
        for i in range(len(parts)):
            for j in range(len(parts)):
                (p, f, x, y), (q, g, u, v) = parts[i], parts[j]
                if i == j or f != g: continue
                if y == v and p.shape[0] == q.shape[0] and u == x + p.shape[1] and p.shape[1] + q.shape[1] <= 240: m = np.hstack((p, q))
                elif x == u and p.shape[1] == q.shape[1] and v == y + p.shape[0] and p.shape[0] + q.shape[0] <= 224: m = np.vstack((p, q))
                else: continue
                parts[min(i, j)] = (m, f, x, y); del parts[max(i, j)]; again = True
                break
            if again: break
    return parts


class Char:
    def __init__(self, ctx, ps1, ch, chtab):
        self.ctx, self.ch = ctx, ch
        A0 = ps1.get("PL%02X_10.A0" % ch); T = ctx.be32(chtab + 4 * ch)
        try: self.pb = B.Blob(A0, ctx.D[T + 1:T + 2] + ctx.D[T:T + 1])
        except B.Fail: self.pb = B.Blob(A0, bytes([0x3e, 0]))
        self.n = n = dsp.DSP(ps1.get("SP_PL%02X.DSP" % ch)); n.decode_all()
        self.gr = {off: (hdr, g) for off, hdr, g in n.groups()}
        self.A, self.G = ctx.arc_groups(T), self.pb.groups()
        self._p, self._a = {}, {}
        self.whole = {}
        for i in range(self.pb.nframes()):
            fid = self.pb.frameid(i)
            if fid >> 16 == 0xffff: self.whole.setdefault(fid & 0xffff, i)

    def disc_frame(self, fi):
        """picture of a whole frame of the disc; None: slice, shared VRAM slot or no group"""
        if fi not in self._p:
            fid = self.pb.frameid(fi); q = self.gr.get(fid & 0xffff) if fid >> 16 == 0xffff else None
            if q and (q[0][2] or q[0][3] or any(p.tile >= len(self.n.tiles) for p in q[1])): q = None
            self._p[fi] = q and B.canvas([(p.x, p.y, B.flip(dsp.tile_pixels(self.n.tiles[p.tile]), p.flags)) for p in q[1]])
        return self._p[fi]

    def pose(self, fi):
        """the frame, or for a slice the frame it is cut from"""
        p = self.disc_frame(fi)
        if p is None and (self.pb.frameid(fi) & 0xffff) in self.whole: p = self.disc_frame(self.whole[self.pb.frameid(fi) & 0xffff])
        return p

    def shared_slot(self, fi):
        fid = self.pb.frameid(fi); q = self.gr.get(fid & 0xffff)
        return q is None or bool(q[0][2] or q[0][3])

    def sprite(self, s, bank):
        if (s, bank) not in self._a:
            self._a[s, bank] = B.canvas([(x, y, B.flip(self.ctx.block(c, nx, ny, bank), lo))
                                         for c, nx, ny, lo, x, y in self.ctx.arc_parts(s)])
        return self._a[s, bank]

    def shows(self, fi, s, bank):
        p = self.disc_frame(fi)
        if p is None: return False
        d, area = B.img_diff(p, self.sprite(s, bank))
        return d <= max(B.SAME_PX, B.SAME_FRAC * area)

    def animations(self):
        """-> [(group, index, [(arcade record, disc record)])] with the same record count and ends, number not matching"""
        out, other = [], 0
        for k in range(min(len(self.A), len(self.G))):
            for j, a in enumerate(self.A[k]):
                if a is None or j >= len(self.G[k]): continue
                if self.G[k][j] % 4: other += 1; continue
                ar, pr = self.ctx.arc_walk(a), self.pb.walk(self.G[k][j])
                if len(ar) != len(pr) or any(x.end != y[3] for x, y in zip(ar, pr)) or not pr[-1][3]: other += 1; continue
                out.append((k, j, list(zip(ar, pr))))
        return out, other

    def judge(self, recs):
        """-> (bank, exact records, mean overlap, compared records)"""
        best = None
        for bank in BANKS:
            ex, ov = 0, []
            for x, y in recs:
                p = self.pose(y[1])
                if p is None: continue
                ex += self.shows(y[1], x.spr, bank)
                # the pixels must agree too: every bank has the same shape of blocks
                a = self.sprite(x.spr, bank); d, area = B.img_diff(p, a)
                ov.append((overlap(p, a), 1 - d / max(1, area)))
            m = float(np.mean([o for o, _ in ov])) if ov else 0.0; px = float(np.mean([v for _, v in ov])) if ov else 0.0
            if best is None or (ex, px) > (best[1], best[4]): best = (bank, ex, m, len(ov), px)
        return best[:4]


def build(ctx, ps1, ch, chtab):
    """-> sprite file, animation patch, report.  Joins blocks when the group section runs out"""
    a = _build(ctx, ps1, ch, chtab, False)
    if not any(k.startswith(("file limit", "limit: parts")) for k in a[2]["left"]): return a
    b = _build(ctx, ps1, ch, chtab, True)
    return max(a, b, key=lambda r: r[2]["restored_records"])


def _build(ctx, ps1, ch, chtab, join):
    with open(REVIEW) as f: same = {tuple(v) for v in json.load(f).get("%02X" % ch, {}).get("same", ())}
    c = Char(ctx, ps1, ch, chtab); n, pb = c.n, c.pb
    lw, lh, la, lp, lr = LIMITS
    anims, unmatched = c.animations()
    report, plan = [], []
    judged = [(k, j, recs, *c.judge(recs)) for k, j, recs in anims if all(ctx.valid_def(x.spr) for x, y in recs)]
    votes = collections.Counter()
    for k, j, recs, bank, ex, ov, cmp_ in judged: votes[bank] += ex
    home = votes.most_common(1)[0][0]
    for k, j, recs, bank, ex, ov, cmp_ in judged:
        if not ex and not cmp_: bank = home                            # only slices: nothing to compare
        ok = [c.shows(y[1], x.spr, bank) for x, y in recs]
        if all(ok): continue
        need = len(ok) - sum(ok); why = None
        if any(c.shared_slot(y[1]) for (x, y), o in zip(recs, ok) if not o): why = "shared VRAM slot"
        elif not cmp_: why = "no picture"
        elif ex < 2 and (k, j) not in same:
            if scaled([(p, c.sprite(x.spr, bank)) for x, y in recs for p in [c.pose(y[1])] if p is not None]): why = "drawn at another size"
            elif ov < (OVERLAP1 if ex else OVERLAP): why = "poses differ"
        (report if why else plan).append((k, j, recs, ok, bank, ex, ov, need, why))

    # a sprite that a whole frame of the disc shows exactly needs no new frame
    pal = {}
    def key(items): return hashlib.sha1(b"".join(struct.pack("<hhBHH", x, y, f & 0x7f, p.shape[1], p.shape[0]) + p.tobytes()
                                                 for x, y, f, p in items)).digest()
    for i in range(pb.nframes()):
        fid = pb.frameid(i); q = c.gr.get(fid & 0xffff)
        if fid >> 16 == 0xffff and q and not (q[0][2] or q[0][3]) and all(p.tile < len(n.tiles) for p in q[1]):
            pal.setdefault(key([(p.x, p.y, p.flags, dsp.tile_pixels(n.tiles[p.tile])) for p in q[1]]), i)

    # limits of a new frame, before anything is added
    fit = {}
    def frame(s, bank):
        """-> stock frame index, (parts, W, H, positions) or the limit it breaks"""
        if (s, bank) in fit: return fit[s, bank]
        ap = [(ctx.block(cd, nx, ny, bank), lo, x, y) for cd, nx, ny, lo, x, y in ctx.arc_parts(s)]
        i = pal.get(key([(x, y, lo, p) for p, lo, x, y in ap]))
        if join: ap = joined(ap)
        blocks = [(p.shape[1] // 16, p.shape[0] // 16) for p, *_ in ap]
        if i is not None: r = i
        elif len(ap) > lp: r = "parts"
        elif sum(w * h * 128 for w, h in blocks) > lr: r = "decoded size"
        elif max(w for w, h in blocks) > lw or max(h for w, h in blocks) > lh: r = "block"
        else:
            pk = B.pack(blocks, lw, lh)
            r = (ap, *pk) if pk and pk[0] * pk[1] <= la else "vram rectangle"
        fit[s, bank] = r
        return r

    # one record can belong to several animations: they must agree on its sprite.  Whole animations only.
    while True:
        want, clash = {}, set()
        for k, j, recs, ok, bank, *_ in plan:
            for (x, y), o in zip(recs, ok):
                v = None if o else (x.spr, bank)
                if want.setdefault(y[0], v) != v: clash.add(y[0])
        keep = []
        for a in plan:
            k, j, recs, ok, bank, ex, ov, need, _ = a
            lim = [f for (x, y), o in zip(recs, ok) if not o for f in [frame(x.spr, bank)] if isinstance(f, str)]
            why = "limit: " + lim[0] if lim else "record shared by two animations" if any(y[0] in clash for x, y in recs) else None
            if why: report.append((*a[:-1], why))
            else: keep.append(a)
        if len(keep) == len(plan): break
        plan = keep

    s0, s1, s2 = bytearray(n.sec[0]), bytearray(n.sec[1]), bytearray(n.sec[2][:5 * len(n.tiles)])
    s1 += bytes(-len(s1) % 4)
    tmap = {}
    for t in n.tiles: tmap.setdefault((t.wb, t.h, t.raw), t.idx)
    nf0 = pb.nframes(); newids, made, patch = [], {}, {}
    def tile(px):
        data = B.tile_bytes(px); k = (px.shape[1] // 2, px.shape[0], data)
        if k not in tmap:
            tmap[k] = len(s2) // 5; off = len(s0)
            s0.extend(B.rle_encode(data)); s0.extend(bytes(-len(s0) % 2))
            s2.extend(bytes([off & 255, off >> 8 & 255, off >> 16, k[0], k[1]]))
        return tmap[k]
    def add(s, bank):
        if (s, bank) not in made:
            f = frame(s, bank)
            if isinstance(f, int): made[s, bank] = f
            else:
                ap, W, H, pos = f
                rec = struct.pack("<H4B", len(ap), W, H, 0, 0) + b"".join(
                    B.enc_part(lo & 0x7f, tile(p), py << 4 | px, x, y) for (p, lo, x, y), (px, py) in zip(ap, pos))
                made[s, bank] = nf0 + len(newids); newids.append(0xffff0000 | len(s1))
                s1.extend(rec + bytes(-len(rec) % 2))
        return made[s, bank]
    # the hard limits of the file: the animations with the most to gain first
    done = []
    for a in sorted(plan, key=lambda a: (-a[7], a[0], a[1])):
        k, j, recs, ok, bank, *_ = a
        todo = [(y[0], x.spr) for (x, y), o in zip(recs, ok) if not o]
        state = len(s0), len(s1), len(s2), len(newids)
        for ra, s in todo: patch[ra] = add(s, bank)
        if len(s1) > 0x10000 or len(s2) // 5 > 4096 or nf0 + len(newids) > B.NFRAMES:
            why = "file limit: " + ("groups" if len(s1) > 0x10000 else "tiles" if len(s2) // 5 > 4096 else "frames")
            del s0[state[0]:], s1[state[1]:], s2[state[2]:], newids[state[3]:]
            tmap = {q: v for q, v in tmap.items() if v < state[2] // 5}
            made = {q: v for q, v in made.items() if v < nf0 + state[3]}
            for ra, s in todo:                           # records it shares with a restored animation keep their patch
                if not any(ra == y[0] for b in done for x, y in b[2]): patch.pop(ra, None)
            report.append((*a[:-1], why))
        else: done.append(a)
    s0 += bytes(-len(s0) % 4); s1 += bytes(-len(s1) % 4); tiles = len(s2) // 5; s2 += bytes(-len(s2) % 4)
    offs = [0x14]
    for s in (s0, s1, s2): offs.append(offs[-1] + len(s))
    data = struct.pack("<5I", 8, *offs) + bytes(s0 + s1 + s2) + n.sec[3]
    ap8 = (b"MA81" + struct.pack("<4I", pb.B, nf0, nf0 + len(newids), len(patch)) + struct.pack("<%dI" % len(newids), *newids)
           + b"".join(struct.pack("<2I", *p) for p in sorted(patch.items())))
    left = collections.Counter()
    for a in report: left[a[8]] += a[7]
    info = dict(ch=ch, restored_records=sum(a[7] for a in done), restored_anims=len(done), left_records=sum(left.values()),
                left=dict(left), unmatched=unmatched, new_frames=len(newids), tiles=tiles, groups=len(s1), stock_dsp=len(n.d),
                dsp=len(data), joined=join, proof={"2+": sum(a[5] > 1 for a in done), "1": sum(a[5] == 1 for a in done), "pose": sum(a[5] == 0 for a in done)},
                pose=[(a[0], a[1], a[4], round(a[6], 2)) for a in done if not a[5]],
                stays=[(a[0], a[1], a[7], a[5], round(a[6], 2), a[8]) for a in sorted(report, key=lambda a: a[:2])])
    return data, ap8, info


def job(a):
    arcade, disc, out, ch = a
    ctx, ps1, chtab, desc = B.setup(arcade, disc)
    data, ap8, info = build(ctx, ps1, ch, chtab)
    B.check(data, ap8, ps1, ch)
    if not info["restored_records"]:
        w = struct.unpack_from("<4s4I", ap8)
        data, ap8 = ps1.get("SP_PL%02X.DSP" % ch), b"MA81" + struct.pack("<4I", w[1], w[2], w[2], 0)
    r8 = B.r8_file(ps1, ch, data, ap8, info["restored_records"])
    c2, d2, a2, _ = B.r8_parse(r8)
    if (c2, d2, a2) != (ch, data, ap8): raise ValueError("R8 round trip")
    with open(os.path.join(out, "PL%02X.R8" % ch), "wb") as f: f.write(r8)
    return dict(info, sha1=hashlib.sha1(r8).hexdigest(), r8=len(r8)), desc


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--arcade", nargs="+", required=True)
    ap.add_argument("--disc", default=os.path.join(B.GAME, "disc", "mvc.bin"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--chars", default="")
    ap.add_argument("--workers", type=int, default=1)
    a = ap.parse_args()
    chars = [int(c, 16) for c in a.chars.split(",")] if a.chars else list(range(1, 0x17))
    os.makedirs(a.out, exist_ok=True); man = dict(chars={}); tot = collections.Counter()
    B.open_arcade(a.arcade)                          # decodes the graphics once: the jobs find the file
    with ProcessPoolExecutor(a.workers) as ex:
        for info, desc in ex.map(job, [(a.arcade, a.disc, a.out, c) for c in chars]):
            man["arcade"] = desc; man["chars"]["%02X" % info["ch"]] = info
            tot.update({k: info[k] for k in ("restored_records", "left_records", "dsp", "stock_dsp")}); tot.update(info["left"])
            print("%02X restored %d of %d records, %d animations %s; stays %s; file %d -> %d" % (
                info["ch"], info["restored_records"], info["restored_records"] + info["left_records"], info["restored_anims"],
                info["proof"], info["left"], info["stock_dsp"], info["dsp"]), flush=True)
    print(dict(tot))
    with open(os.path.join(a.out, "manifest.json"), "w") as f: json.dump(man, f, indent=1)


if __name__ == "__main__":
    main()
