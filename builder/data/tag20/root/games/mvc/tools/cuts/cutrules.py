"""Hard rules for every frame-cut tier (user, 2026-11-18, after Ryu's st.HK lost its leg-high frame #53 in dsh_cut48):
never cut
  (a) a frame group that carries an active attack box: groups shown while the object's attack id obj+0x88 was non-zero
      in the every-move runs (actscan.py -> work/cuts/act/<CC>.json),
  (b) the peak / extension pose of every attack animation: per animation the group whose parts reach farthest beyond
      the animation's first frame (forward x, upward y or backward x; ties within 2 px all count) - every animation
      outside the movement (0-7, 15) and damage (14, 17) categories,
  (c) the first frame of every animation (the first group it shows),
  plus: movement animations keep >= 2 distinct frames (walk / run / stand / jump / block / tag never single-frame),
  damage / hit poses (14, 17) keep >= half of their distinct frames.
    from cutrules import protected; P = protected(c)        # set of group indices (dsp.groups() order)
    python cutrules.py audit [tree]   -> every cut tier's cuts.json checked, violations listed (work/cuts/audit.json)"""
import os, sys, json, collections
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
GAME = os.path.abspath(os.path.join(HERE, "..", ".."))
from animtab import Anim

MOVE_CATS = set(range(0, 8)) | {15}
HIT_CATS = {14, 17}
NAMES = {1: "War Machine", 2: "Captain America", 3: "Hulk", 4: "Wolverine", 5: "Gambit", 6: "Venom", 7: "Spider-Man", 8: "Roll",
         9: "Ryu", 0xa: "Captain Commando", 0xb: "Chun-Li", 0xc: "Jin", 0xd: "Zangief", 0xe: "Strider", 0xf: "Morrigan",
         0x10: "Mega Man", 0x11: "Onslaught", 0x12: "Red Venom", 0x13: "Orange Hulk", 0x14: "Gold War Machine", 0x15: "Shadow Lady", 0x16: "Lilith"}
_cache = {}


def extent(gs, i, tiles):
    s, h, g = gs[i]
    g = [p for p in g if p.tile < len(tiles)]
    if not g: return None
    fw = max(p.x + tiles[p.tile].w for p in g); bk = min(p.x for p in g); up = -min(p.y for p in g)
    return fw, bk, up


def seq(recs):
    out = []
    for f, d, g, i in recs:
        if g is not None and (not out or out[-1] != g): out.append(g)
    return out


def protected(c, why=False):
    if c in _cache: return _cache[c] if not why else _cache[("w", c)]
    a = Anim(c); gs = a.dsp.groups(); offs = [s for s, h, g in gs]
    P = {}
    ap = os.path.join(GAME, "work", "cuts", "act", "%02X.json" % c)
    if os.path.exists(ap):
        for o in json.load(open(ap))["active"]:
            if o in offs: P.setdefault(offs.index(o), set()).add("a:active hitbox")
    for key, recs in a.anims.items():
        s = seq(recs)
        if not s: continue
        P.setdefault(s[0], set()).add("c:first frame")
        if key[0] in MOVE_CATS or key[0] in HIT_CATS or len(set(s)) < 2: continue
        e0 = extent(gs, s[0], a.dsp.tiles)
        if not e0: continue
        sc = {}
        for g in set(s):
            e = extent(gs, g, a.dsp.tiles)
            if e: sc[g] = max(e[0] - e0[0], e0[1] - e[1], e[2] - e0[2])
        if not sc: continue
        m = max(sc.values())
        if m <= 0: continue
        for g, v in sc.items():
            if v >= m - 2: P.setdefault(g, set()).add("b:peak pose")
    _cache[c] = set(P); _cache[("w", c)] = P
    return P if why else set(P)


def anim_floor_ok(c, cuts):
    """cuts {group: replacement}: movement animations keep >= 2 distinct frames, damage >= half"""
    a = Anim(c)
    for key, recs in a.anims.items():
        s = seq(recs); b = len(set(s))
        if b < 2: continue
        aft = len({cuts.get(g, g) for g in s})
        if key[0] in MOVE_CATS and aft < 2: return False, key
        if key[0] in HIT_CATS and aft < (b + 1) // 2: return False, key
        if aft < 2: return False, key
    return True, None


def anim_users(c):
    """{group: set of (cat, idx) animations that show it}"""
    k = ("u", c)
    if k not in _cache:
        u = collections.defaultdict(set)
        for key, recs in Anim(c).anims.items():
            for f, d, g, i in recs:
                if g is not None: u[g].add(key)
        _cache[k] = u
    return _cache[k]


def same_anim(c, i, j):
    """hard rule (user, 2026-11-19): a cut group i may only show a frame of the SAME animation - every animation that
    shows i must also show j.  -> True / False, or None when no animation table shows i (warning, not checkable)"""
    u = anim_users(c); ui = u.get(i, set())
    if not ui: return None
    return ui <= u.get(j, set())


def same_anim_parts(c, i, parts, G0):
    """same_anim for a cut group whose new content is `parts` (any uncut group with exactly these parts counts)"""
    js = [j for j, g in enumerate(G0) if j != i and g == parts]
    if not js: return False
    r = [same_anim(c, i, j) for j in js]
    return True if True in r else None if None in r else False


def floor_report(c, cuts):
    """cuts {group: shown group} -> (hard, warn): animations left with ONE frame (had >= 2); hard = walk / run / movement
    categories (0-7, 15), warn = the rest (+ damage / hit poses below half of their frames)"""
    hard, warn = [], []
    for key, recs in Anim(c).anims.items():
        s = seq(recs); b = len(set(s))
        if b < 2: continue
        aft = len({cuts.get(g, g) for g in s})
        if aft < 2: (hard if key[0] in MOVE_CATS else warn).append((key, b, aft))
        elif key[0] in HIT_CATS and aft < (b + 1) // 2: warn.append((key, b, aft))
    return hard, warn


# ---- visual rules (orchestrator / user "nothing may look stupid", 2026-11-20) -------------------------------------
# (1) a replacement that is not the frame right before / after the cut frame in EVERY animation showing it needs the
#     opaque masks (character origin) to overlap >= 50 % (IoU); (2) the last frame of an animation is never replaced by
#     an earlier frame of it; (3) the largest-area frame of every animation (>= 2 frames) is never cut, and a replacement
#     must have >= half the cut frame's visible area.
VIS_IOU = 0.5


def _vis(c):
    k = ("v", c)
    if k not in _cache:
        import numpy as np
        sys.path.insert(0, HERE); import render as RR
        from fxgroups import tile_img
        Dd = RR.load(c); tm = {}
        def tmask(t, f):
            if (t, f) not in tm:
                im, m = tile_img(Dd, t); a = np.array(im) > 0
                if f & 0x20: a = a[:, ::-1]
                if f & 0x40: a = a[::-1, :]
                tm[(t, f)] = a
            return tm[(t, f)]
        G = {}
        def gm(g):
            if g not in G:
                ps = [p for p in Dd["groups"][g] if p["t"] < len(Dd["tiles"])] if 0 <= g < len(Dd["groups"]) else []
                if not ps: G[g] = None
                else:
                    ms = [(p["x"], p["y"], tmask(p["t"], p["f"])) for p in ps]
                    x0 = min(x for x, y, m in ms); y0 = min(y for x, y, m in ms)
                    x1 = max(x + m.shape[1] for x, y, m in ms); y1 = max(y + m.shape[0] for x, y, m in ms)
                    a = np.zeros((y1 - y0, x1 - x0), bool)
                    for x, y, m in ms: a[y - y0:y - y0 + m.shape[0], x - x0:x - x0 + m.shape[1]] |= m
                    G[g] = (x0, y0, a)
            return G[g]
        _cache[k] = gm
    return _cache[k]


def area(c, g):
    m = _vis(c)(g)
    return 0 if m is None else int(m[2].sum())


def iou(c, i, j):
    import numpy as np
    a, b = _vis(c)(i), _vis(c)(j)
    if a is None or b is None: return 1.0 if a is None and b is None else 0.0
    x0 = min(a[0], b[0]); y0 = min(a[1], b[1])
    x1 = max(a[0] + a[2].shape[1], b[0] + b[2].shape[1]); y1 = max(a[1] + a[2].shape[0], b[1] + b[2].shape[0])
    A = np.zeros((y1 - y0, x1 - x0), bool); B = A.copy()
    A[a[1] - y0:a[1] - y0 + a[2].shape[0], a[0] - x0:a[0] - x0 + a[2].shape[1]] = a[2]
    B[b[1] - y0:b[1] - y0 + b[2].shape[0], b[0] - x0:b[0] - x0 + b[2].shape[1]] = b[2]
    u = (A | B).sum()
    return 1.0 if u == 0 else float((A & B).sum()) / u


def effect_tiles(c):
    """tiles classed effect (E / e) by sfa3 mvcfx classify (secret characters: the pixel-identical base tile's class)"""
    k = ("et", c)
    if k not in _cache:
        sys.path.insert(0, os.path.join(GAME, "tools", "fxhalf")); import fxhalf as FH
        def base_set(cc):
            cls, _ = FH.CL.classes(cc); return {i for i, v in cls.items() if v in ("E", "e")}
        if c in FH.BASE:
            cb = FH.BASE[c]; eb = base_set(cb); _, _, xb = FH.stock(cb); xb.decode_all(); _, _, x = FH.stock(c); x.decode_all()
            hk = {}
            for t in xb.tiles: hk.setdefault(FH.thash(xb, t), set()).add(t.idx in eb)
            _cache[k] = {i for i, t in enumerate(x.tiles) if hk.get(FH.thash(x, t)) == {True}}
        else:
            _cache[k] = base_set(c)
    return _cache[k]


def effect_share(c, g):
    """share of frame g's visible pixels drawn by effect tiles"""
    k = ("es", c, g)
    if k not in _cache:
        sys.path.insert(0, HERE); import render as RR
        from fxgroups import tile_img
        import numpy as np
        Dd = _cache.setdefault(("rr", c), RR.load(c)); et = effect_tiles(c); tot = ef = 0
        for p in (Dd["groups"][g] if 0 <= g < len(Dd["groups"]) else []):
            if p["t"] >= len(Dd["tiles"]): continue
            n = int((np.array(tile_img(Dd, p["t"])[0]) > 0).sum()); tot += n; ef += n if p["t"] in et else 0
        _cache[k] = ef / tot if tot else 0.0
    return _cache[k]


def is_effect_anim(c, s):
    """an animation is an effect animation when >= half of its frames' visible pixels come from effect tiles"""
    tot = ef = 0
    for g in set(s):
        a = area(c, g); tot += a; ef += a * effect_share(c, g)
    return tot > 0 and ef * 2 >= tot


def reach(c, g):
    """farthest visible pixel from the character origin (Chebyshev), for tendril / beam extensions"""
    m = _vis(c)(g)
    if m is None: return 0
    x0, y0, a = m
    return max(abs(x0), abs(x0 + a.shape[1]), abs(y0), abs(y0 + a.shape[0]))


def peak_area(c):
    """rule (3): the largest-area frame of every EFFECT animation (is_effect_anim) with >= 2 distinct frames"""
    k = ("pa", c, os.environ.get("CR_RULE3"))
    if k not in _cache:
        P = set()
        for key, recs in Anim(c).anims.items():
            s = seq(recs)
            if len(set(s)) < 2: continue
            if os.environ.get("CR_RULE3", "v2") == "v2":    # 2026-11-20 v2 (default since fxtree11; CR_RULE3=v1 = fxtree10): mixed body + effect animations count (any frame
                if not any(effect_share(c, g) >= 0.5 for g in set(s)): continue      # >= half effect pixels), and the
                P.add(max(set(s), key=lambda g: (reach(c, g), area(c, g), -s.index(g))))   # farthest-reach frame is kept too
            elif not is_effect_anim(c, s): continue
            P.add(max(set(s), key=lambda g: (area(c, g), -s.index(g))))
        _cache[k] = P
    return _cache[k]


def vis_ok(c, i, j):
    """visual rules (1)-(3) for cut group i drawn as group j -> (ok, reason)"""
    skip = os.environ.get("CR_VIS_SKIP", "").split(",")          # measurement only: rules left out (1 / 2 / 3a / 3b)
    if "3a" not in skip and i in peak_area(c): return False, "largest-area frame of an animation"
    ai = area(c, i)
    if "3b" not in skip and ai and area(c, j) * 2 < ai: return False, "replacement under half the visible area"
    adj = True
    for key, recs in Anim(c).anims.items():
        s = seq(recs)
        if i not in s: continue
        if "2" not in skip and s[-1] == i and j in s[:-1] and not (       # CR_LAST_HOLD=1 (orchestrator 2026-11-20):
                os.environ.get("CR_LAST_HOLD") == "1" and len(s) > 1 and s[-2] == j and iou(c, i, j) >= VIS_IOU):   # held last frame ok
            return False, "last frame replaced by an earlier frame (%d.%d)" % key
        if not any(s[q] == i and ((q > 0 and s[q - 1] == j) or (q + 1 < len(s) and s[q + 1] == j)) for q in range(len(s))): adj = False
    if "1" not in skip and not adj and iou(c, i, j) < VIS_IOU: return False, "non-neighbouring replacement, mask IoU %.2f < %.2f" % (iou(c, i, j), VIS_IOU)
    return True, None


def audit(tree):
    out = {}; rows = []
    for d in sorted(os.listdir(tree)):
        if "_cut" not in d: continue
        p = os.path.join(tree, d, "cuts.json")
        if not os.path.exists(p): continue
        cj = json.load(open(p))
        for label, recs in sorted(cj.items()):
            c = int(label[2:4], 16)
            if c == 0x11: continue
            W = protected(c, True)
            bad = [(r["group"], r["neighbour"], sorted(W[r["group"]])) for r in recs if r["group"] in W]
            ok, key = anim_floor_ok(c, {r["group"]: r["neighbour"] for r in recs})
            out.setdefault(d, {})[label] = dict(cut=len(recs), bad=bad, floor=None if ok else list(key))
            if bad or not ok: rows.append((d, label, len(recs), len(bad), key))
    json.dump(out, open(os.path.join(GAME, "work", "cuts", "audit.json"), "w"), indent=1)
    return out, rows


if __name__ == "__main__":
    if sys.argv[1] == "audit":
        tree = sys.argv[2] if len(sys.argv) > 2 else os.path.join(GAME, "work", "fxhalf", "root_v2", "games", "mvc", "work", "dsp")
        out, rows = audit(tree)
        tiers = sorted(out)
        print("%-18s " % "char" + " ".join("%11s" % t for t in tiers))
        labels = sorted({l for t in out.values() for l in t})
        for l in labels:
            c = int(l[2:4], 16)
            print("%-18s " % NAMES.get(c, l) + " ".join("%11s" % ("%d/%d%s" % (len(out[t][l]["bad"]), out[t][l]["cut"], "F" if out[t][l]["floor"] else "") if l in out[t] else "-") for t in tiers))
        print("violating cut groups / cut groups per tier (F = an animation falls below its frame floor)")
