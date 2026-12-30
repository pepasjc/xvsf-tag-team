"""Addresses of the US executable left in a finished region image, in everything the build added to the disc: code and tables
that Python writes into disc items are carried over by nobody unless they went through tools/region.py code() / at().

    left(IMAGE, STOCK, skip, proven)      [(sector, offset, kind, address)]; tools/regionfinish.py refuses an image with any

Looked at: every sector that differs from the region's own disc, without `skip` (the executable and the code overlays, whose
changed words tools/regionport.py proves).  A find is
    pair    lui with a 16-bit offset that gives an address only the US executable uses
    table   four or more such addresses in a row
    jump    lui, ori / addiu, jr / jalr of one register to anywhere in the executable: code that goes back into the game.  The
            address says nothing about whose it is, so it counts unless the code is in `proven`
A lone jump is not one: compressed pictures have words that look like it.  Finds inside `proven` (code the build mapped,
as bytes) are results of the map that happen to be a US address too."""
import struct
import numpy as np
import regionmap, regionport

SS, RUN = 2352, 4


def only_us(region):
    """addresses the US executable refers to and the other one does not"""
    r = regionmap.get(region)
    return {a for a in r.pairs if a < regionmap.EXE_END} - {x for c in [*r.pairs.values(), *r.jp.values()] for x in c}


def added(image, stock, skip=(), step=4096):
    """(first sector, words) of the runs of sectors that are not the stock disc's"""
    a, b = (np.memmap(p, dtype=np.uint8, mode="r") for p in (image, stock)); n, m = len(a) // SS, len(b) // SS; run = []; at = None
    for s in range(0, n, step):
        e = min(n, s + step); x = np.asarray(a[s * SS:e * SS]).reshape(-1, SS)[:, 24:2072]; new = np.ones(e - s, bool); k = min(e, m) - s
        if k > 0: new[:k] = (x[:k] != np.asarray(b[s * SS:(s + k) * SS]).reshape(-1, SS)[:, 24:2072]).any(1)
        for i in range(e - s):
            if new[i] and s + i not in skip:
                if at is None: at = s + i
                run.append(x[i])
            elif run: yield at, np.concatenate(run).view("<u4"); run, at = [], None
    if run: yield at, np.concatenate(run).view("<u4")


def every(image, step=8192):
    """(first sector, words) of the whole image, in parts that overlap by a sector"""
    a = np.memmap(image, dtype=np.uint8, mode="r"); a = a[:len(a) // SS * SS].reshape(-1, SS)
    for s in range(0, len(a), step): yield s, np.ascontiguousarray(a[s:s + step + 1, 24:2072]).reshape(-1).view("<u4")


def jumps(w):
    """[(word of the second instruction, address)]: lui r / ori or addiu r / jr or jalr r in a row, to an address in the executable"""
    a, b, c = w[:-2], w[1:-1], w[2:]; r = a >> 16 & 31; op = b >> 26; end = c & 0x1FFFFF; out = []
    for i in np.flatnonzero((a >> 21 == 0x1E0) & (b >> 21 & 31 == r) & (b >> 16 & 31 == r) & ((op == 13) | (op == 9)) & (c >> 26 == 0) & (c >> 21 & 31 == r) & ((end == 8) | (end == 0xF809))):
        lo = int(b[i]) & 0xFFFF; t = (int(a[i]) << 16) + (lo - 0x10000 if op[i] == 9 and lo & 0x8000 else lo) & 0xFFFFFFFF
        if regionmap.BASE <= t < regionmap.EXE_END: out.append((int(i) + 1, t))
    return out


def ram_tests(w):
    """[(word, lower address, upper address)] of 8 MB tests that a 2 MB console passes: the word at the lower address is read,
    its inverse written to the upper one, which must be the same place on a console that repeats its 2 MB (n * 2 MB apart).
    A build that moves only one of the two addresses makes a 2 MB console look like an 8 MB one"""
    out = []; nor = np.flatnonzero((w & 0xFC1F07FF == 0x27) & (w >> 21 & 31 != 0) & (w >> 11 & 31 != 0))
    for i in nor:
        i = int(i); src, inv, reg, val = int(w[i]) >> 21 & 31, int(w[i]) >> 11 & 31, {}, {}; lo = None
        for k in range(max(0, i - 8), min(len(w), i + 8)):
            x = int(w[k]); op, rs, rt, im = x >> 26, x >> 21 & 31, x >> 16 & 31, x & 0xFFFF; sx = im - 0x10000 if im & 0x8000 else im
            if op == 0xF: reg[rt] = im << 16
            elif op in (9, 13) and rs in reg: reg[rt] = reg[rs] + (im if op == 13 else sx) & 0xFFFFFFFF
            elif op == 0x23 and k < i: val[rt] = reg[rs] + sx if rs in reg else None
            elif op == 0x2B and k > i and rt == inv and rs in reg:
                lo, hi = val.get(src), reg[rs] + sx
                if lo and 0x80000000 <= lo < 0x80200000 <= hi < 0x80800000 and (hi - lo) % 0x200000: out.append((k, lo, hi))
                break
    return out


def finds(w, us, reach=64):
    """[(word, kind, address)] in an array of words"""
    out = [(i, "jump", a) for i, a in jumps(w)]; known = np.array(sorted(us), dtype=np.uint32)
    lo, hi = int(known[0]) >> 16, int(known[-1]) + 0x8000 >> 16; v = w & 0xFFFF
    for i in np.where((w & 0xFFE00000 == 0x3C000000) & (v >= lo) & (v <= hi))[0]:
        for k, a in regionport.uses([int(x) for x in w[i:i + reach]], 0, 0x10000000):
            if a in us: out.append((int(i) + k, "pair", a))
    hit = np.concatenate([[False], np.isin(w, known), [False]]); edge = np.flatnonzero(hit[1:] != hit[:-1])
    for a, b in zip(edge[::2], edge[1::2]):
        if b - a >= RUN: out += [(int(k), "table", int(w[k])) for k in range(a, b)]
    return sorted(set(out))


def differ(us, other, place):
    """{instruction of the US executable whose counterpart is another word (an offset moved): [(its address, the other one's)]};
    not the words the other executable has too.  us, other: the executables without header; place: US address -> the other's"""
    base = regionmap.BASE; a, b = (np.frombuffer(x[:len(x) & ~3], "<u4") for x in (us, other)); same, out = set(b.tolist()), {}
    for i, w in enumerate(a.tolist()):
        if w >> 26 not in (2, 3, 9, 13, 0x20, 0x21, 0x23, 0x24, 0x25, 0x28, 0x29, 0x2B) or w in same: continue
        try: to = place(base + 4 * i)
        except Exception: continue
        k = to - base >> 2
        if 0 <= k < len(b) and b[k] != w and (w >> 26 in (2, 3) or b[k] >> 16 == w >> 16): out.setdefault(w, []).append((base + 4 * i, to))
    return out


def us_words(w, words, near=3):
    """[(word, US instruction, its address)] in an array of words: an instruction of the US executable next to the address it
    belongs to (of either disc), as in a table of words that the build writes into the executable at run time"""
    known = np.array(sorted(words), dtype=np.uint32); out = []; upper = np.zeros(65536, bool); upper[known >> 16] = True
    some = np.flatnonzero(upper[w >> 16])                         # (by the upper halves first: ten times faster over a whole disc)
    for i in some[np.isin(w[some], known)]:
        by = set(w[max(0, i - near):i + near + 1].tolist()); v = int(w[i])
        out += [(int(i), v, a) for a, b in words[v] if a in by or b in by][:1]
    return out


def left(image, stock, region, skip=(), proven=()):
    us, out = only_us(region), []
    for s, w in added(image, stock, skip):
        for k, kind, a in finds(w, us):
            near = w[max(0, k - 1):k + 2].tobytes()                 # (the word with its neighbours)
            if kind == "table" or not any(near in p for p in proven): out.append((s + k // 512, 4 * (k % 512), kind, a))
    return out
