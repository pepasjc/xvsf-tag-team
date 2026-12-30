"""Region build: does the other region's game use a place that the hack fills?

The hack puts code and data into routines that nothing calls on the US disc.  On another disc the same routine can have a caller:
MSHvSF's 0x8002425c (nobody) is 0x80021f34 there, called once.  used() looks for jumps, branches, pointer words and lui pairs of
the other region's executable and code overlays that lead into the filled places and have no counterpart on the US disc."""
import collections
import regionmap as rm
import regionport as rp
import regionus

LO, HI = rm.BASE, rm.EXE_END


def refs(W, base, exe):
    """{address in the executable: {word index}}"""
    out = collections.defaultdict(set)
    for i, w in enumerate(W):
        op, t = w >> 26, None
        if op in (2, 3): t = 0x80000000 | (w & 0x3FFFFFF) << 2
        elif LO <= w < HI and (exe or not w & 3): t = w
        elif exe and op in (1, 4, 5, 6, 7): t = base + 4 * rp.branch(w, i)
        if t is not None and LO <= t < HI: out[t & ~3].add(i)
        if op == 15 and LO >> 16 <= w & 0xFFFF <= HI + 0x8000 >> 16:
            for k, a in rp.uses(W, i, base):
                if LO <= a < HI: out[a & ~3].add(k)
    return out


def overlay_refs(region):
    """-> ({address the US overlays use}, {address the other region's use}): the second without those that are the same number in the
    US file, and without the pictures and sounds behind the code"""
    us, other = set(), set()
    for _, U, J in rm.overlays(region):
        inv = {j: i for i, j in enumerate(rm.align(rm.tokens(U), rm.tokens(J))[0]) if j >= 0}
        us |= set(refs(U, 0, False)); other |= {b for b, at in refs(J, 0, False).items() if any(j in inv and U[inv[j]] != J[j] for j in at)}
    return us, other


def used(places, region):
    """places: {US address of a word the hack writes: the other region's} -> [(US address, other address, file, offset there)]"""
    r = rm.get(region); back = {b: a for a, b in places.items()}; inv = {j: i for i, j in enumerate(r.m) if j >= 0}
    us, other = [regionus.refs(k) for k in ("uses", "other")] if regionus.recorded("refs") else overlay_refs(region)
    us = {a for a in us if a in places} | {a for a, at in refs(r.U, LO, True).items() if a in places and any(LO + 4 * i not in places for i in at)}
    found = [(back[b], b, "a code file", 0) for b in sorted(other) if b in back]
    for b, at in refs(r.J, LO, True).items():
        if b not in back: continue
        for j in sorted(at):
            if LO + 4 * j in back: continue                     # from the place itself
            i = inv.get(j)
            if i is not None and r.U[i] == r.J[j]: continue     # the same number on both discs
            found.append((back[b], b, "the executable", 4 * j))
    return [x for x in found if x[0] not in us]
