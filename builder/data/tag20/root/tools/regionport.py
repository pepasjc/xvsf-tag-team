"""Carry the code changes of a finished US build over to another region's file (executable or code overlay).

    port(stock_us, new_us, stock_other, base, map, fixed=()) -> (new_other, report)

Every word that differs between the US stock file and the US build is placed at its counterpart (RegionMap / OvlMap) and every
address in it is mapped; what cannot be proved is listed in Refused, nothing is guessed:
    word position      the counterpart must match on both sides, and a run of changed words must stay in one piece
    j / jal            the target's entry
    branches           the target must have moved as the branch did
    lui + offset       the uses of the register are followed through the control flow of the built code (also into words the
                       build did not change: there the other file must already hold the right half).  A function that starts with
                       the lui gives the register back to its callers: on after each call
    loose offsets      a changed instruction with a large offset whose upper half was found nowhere
    pointer words      data / entry.  Above the executable a pointer whose stock word is the same in both files, where the overlay
                       map says otherwise, points into a file that is the same on both discs (a stage): the new one stays too
fixed: [(us, size, other, filled)] ranges whose bytes are final (compiled for the other region already): copied as they are,
       except the offsets in `filled` (words the build put in afterwards).
data:  the same, for tables and pictures without addresses (only their changed words are copied).
other_words: {us: (new US word, other word)} what a change is in the other file where the files differ there (None: no change)
branches: places of branches between pieces that moved apart (their offset is worked out again); any other word that looks like
       one is refused: it may be data
derived: {US value: other} constants worked out from addresses (tools/regioncc.py), as a lui and an offset
offsets: {US word: words} loads and stores of the assembler sources whose base register is set in another piece (regioncc.derived):
       used where no lui of the file reaches them; two values for one word are refused
dead: places of changed luis whose register is not used, or only by the caller (looked up by hand)
fill: dead data the build fills is copied also where a word of ours equals the stock one (off for lists of changed words)
halves: {us place: US address} lower halves whose lui is in another file (the upper half must stay the same)"""
import os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import regionmap as rm
from regionmap import Unmapped

LO, HI = 0x80010000, rm.EXE_END
OVL = rm.rg.OVL_END   # HI..: the code overlays; from here on nothing differs per region
STORES = {0x28, 0x29, 0x2a, 0x2b, 0x2e, 0x3a}
IBASE = rm.IBASE
sx = lambda v: v - 0x10000 if v & 0x8000 else v
hx = lambda a: "%08x" % a


class Refused(Exception):
    pass


def dest(w):
    """the register an instruction writes (0: none)"""
    op = w >> 26
    if op == 0: return 0 if w & 0x3F in (8, 0x0c, 0x0d, 0x11, 0x13, 0x18, 0x19, 0x1a, 0x1b) else w >> 11 & 31
    if op == 3: return 31
    if 8 <= op <= 15 or 0x20 <= op <= 0x26: return w >> 16 & 31
    if op in (0x10, 0x12) and (w >> 21 & 31) in (0, 2): return w >> 16 & 31
    return 0


def branch(w, i):
    """word index a branch goes to, or None"""
    op = w >> 26
    return i + 1 + sx(w & 0xFFFF) if op in (1, 4, 5, 6, 7) else None


def large(w):
    """a load, store, addiu or ori whose offset is too large for a field of a structure"""
    op, rs, v = w >> 26, w >> 21 & 31, w & 0xFFFF
    return op in IBASE and rs not in (0, 28, 29) and (v >= 0x2000 if op == 0x0D else abs(sx(v)) >= 0x2000)


def callers(W, a, memo={}):
    """indices of the jal instructions to address a"""
    if memo.get("of") is not W:
        memo.clear(); memo["of"] = W
        for k, w in enumerate(W):
            if w >> 26 == 3: memo.setdefault(w, []).append(k)
    return memo.get(0x0C000000 | a >> 2 & 0x3FFFFFF, [])


def leaves(W, k, reg, limit=64):
    """the routine at word k calls nothing and never writes the register"""
    seen, todo = set(), [k]
    while todo:
        k = todo.pop()
        while k not in seen:
            if not 0 <= k < len(W) - 1 or len(seen) > limit: return False
            seen.add(k); w = W[k]; op = w >> 26
            if dest(w) == reg or op in (2, 3) or op == 0 and w & 0x3F == 9: return False
            if op == 0 and w & 0x3F == 8:
                if dest(W[k + 1]) == reg: return False
                break
            t = branch(w, k)
            if t is not None: todo.append(t)
            k += 1
    return True


def uses(W, i, base, limit=400, calls=False):
    """[(index, address)] where the value of the lui at W[i] is completed with a 16-bit offset, along every path"""
    out = {}; hi = (W[i] & 0xFFFF) << 16; seen = set(); todo = [(i + 1, frozenset([W[i] >> 16 & 31]), None)]; into = []
    p = W[i - 1] if i else 0                                    # in a delay slot: on from where the jump goes
    if p >> 26 == 2: todo = [(((0x80000000 | (p & 0x3FFFFFF) << 2) - base) // 4, todo[0][1], None)]
    elif branch(p, i - 1) is not None:
        x = (branch(p, i - 1), todo[0][1], None); todo = [x] if p >> 26 == 4 and p >> 21 & 31 == p >> 16 & 31 else todo + [x]
    while todo and len(seen) < limit:
        k, regs, then = todo.pop()                              # then: where the jump before this delay slot goes
        while 0 <= k < len(W) and (k, regs, then) not in seen and len(seen) < limit:
            seen.add((k, regs, then)); w = W[k]; op = w >> 26; rs, rt = w >> 21 & 31, w >> 16 & 31
            if op in IBASE and rs in regs:
                out[k] = (hi | w & 0xFFFF) if op == 0x0d else hi + sx(w & 0xFFFF) & 0xFFFFFFFF
            d = dest(w); keep = op == 0 and w & 0x3F in (0x20, 0x21, 0x25) and (rs in regs) != (rt in regs) or op == 0 and w & 0x3F in (0x22, 0x23) and rs in regs and rt not in regs    # address - index
            new = regs - {d} | ({d} if keep and d else set())
            if op == 3 or op == 0 and w & 0x3F == 9: own = {r for r in new if calls and op == 3 and r != 31 and leaves(W, ((0x80000000 | (w & 0x3FFFFFF) << 2) - base) // 4, r)}
            if op == 3 or op == 0 and w & 0x3F == 9: new = own | frozenset(r for r in new if 16 <= r <= 23 or r == 30) | (regs - {d} if False else frozenset())
            nxt = k + 1
            if then is not None: nxt = then
            t = None
            if op == 2: t = ((0x80000000 | (w & 0x3FFFFFF) << 2) - base) // 4
            elif op == 0 and w & 0x3F == 8: t = -1
            elif branch(w, k) is not None: t = branch(w, k)
            if op == 3 or op == 0 and w & 0x3F == 9:
                # the delay slot still sees every register
                w2 = W[k + 1] if k + 1 < len(W) else 0
                if w2 >> 26 in IBASE and (w2 >> 21 & 31) in regs:
                    out[k + 1] = (hi | w2 & 0xFFFF) if w2 >> 26 == 0x0d else hi + sx(w2 & 0xFFFF) & 0xFFFFFFFF
                if op == 3: into.append((((0x80000000 | (w & 0x3FFFFFF) << 2) - base) // 4, frozenset(r for r in regs - {dest(w2)} if r < 16), None))
                new = new - {dest(w2)}; nxt = k + 2
            if t is not None:
                always = op in (0, 2) or op == 4 and rs == rt
                if t == -1 and rs == 31 and new:                # the function starts with the lui: its callers have the register
                    todo[:0] = [(k + 1, frozenset(new), c + 2) for c in callers(W, base + 4 * i)]     # (last: the function itself first)
                todo.append((k + 1, frozenset(new), t))
                if always: break
                then = None; k += 1; regs = frozenset(new); continue
            if not new: break
            k, regs, then = nxt, frozenset(new), None
        if not todo and not out and p >> 26 == 3:               # not used after the call: a value for the function that is called
            todo, p = [(((0x80000000 | (p & 0x3FFFFFF) << 2) - base) // 4, frozenset([W[i] >> 16 & 31]), None)], 0
        if not todo and not out and calls: todo, into = [x for x in into if x[1]], []      # the same with the call further on (0x80020ba4)
    if not out and not calls: return uses(W, i, base, limit, True)      # behind a call to a routine of the build that leaves the register alone
    return sorted(out.items())


def loose_op(w):
    """an instruction without its address part"""
    op = w >> 26
    return op if op in (2, 3) else w >> 16 if op == 15 or op in IBASE else w


def span(U, N, J, i, chg, where):
    """a stretch around word i where the compiler put the same instructions in another order -> (first, end, distance) or None.
    Before it the code is equal, and behind it (two instructions), or it ends with the routine (`jr $ra` and its delay slot, nops
    do not count).  The build must replace every word that differs; at a routine's end it must leave by a jump, and what branches
    into it from outside must branch to the same place in both."""
    def plain(k):
        try: return where(k)
        except Unmapped: return None
    lo = i
    while i - lo < 32 and plain(lo) is None: lo -= 1
    a = plain(lo)
    if a is None or plain(lo - 1) != a - 1: return None
    d = a - lo; lo += 1; same = lambda x, y: sorted(loose_op(w) for w in x if w) == sorted(loose_op(w) for w in y if w)
    last = i
    while last + 1 in chg: last += 1
    hi = next((h for h in range(last + 1, last + 9) if same(U[lo:h], J[lo + d:h + d]) and all(loose_op(U[h + k]) == loose_op(J[h + d + k]) for k in (0, 1))
               and 0x03e00008 not in U[lo:h]), None)
    if hi is None:                                              # the routine's end
        hi = next((h for h in range(i + 1, i + 33) if U[h - 2] == 0x03e00008), None)
        if hi is None: return None
        end = next((k for k in range(lo, lo + 34) if J[k - 2 + d] == 0x03e00008 and k - 2 >= lo), None)
        if end is None or end < hi or not same(U[lo:hi], J[lo + d:end + d]) or N[hi - 2] >> 26 != 2 and N[hi - 2] & 0xFC1FFFFF != 8: return None
    if any(loose_op(U[k]) != loose_op(J[k + d]) and k not in chg for k in range(lo, hi)): return None
    for k in range(max(0, lo - 128), min(len(U), hi + 128)):    # branches into it
        t = branch(U[k], k)
        if t is None or lo <= k < hi or not lo <= t < hi: continue
        j = plain(k)
        if j is not None and j - k == d and branch(J[j], j) != t + d: return None
    return lo, hi, d


def port(stock, new, other, base, m, fixed=(), data=(), other_words={}, dead=(), branches=(), derived={}, offsets={}, fill=True, halves={}):
    U, N, J = (list(struct.unpack("<%dI" % (len(b) // 4), b[:len(b) // 4 * 4])) for b in (stock, new, other))
    out = list(J); report, bad = [], []; at = lambda i: base + 4 * i; ix = lambda a: (a - base) // 4
    chg = {i for i in range(len(U)) if U[i] != N[i]}
    for i in range(len(U) * 4, min(len(stock), len(new))):
        if stock[i] != new[i]: bad.append("byte %x behind the last word differs" % i)
    place = {}                                                  # US index -> index in the other file
    final = set(); grown = getattr(m, "grown", lambda a: False)
    for a, n, b, filled in fixed:
        for k in range(0, n, 4):
            i = ix(a + k); place[i] = ix(b + k)
            if k in filled: chg.add(i); continue
            out[ix(b + k)] = N[i]; chg.discard(i); final.add(i)
        report.append("final %08x +%d -> %08x" % (a, n, b))
    for a, n, b in data:
        for k in range(0, n, 4):
            i = ix(a + k); place[i] = ix(b + k)
            if i in chg or grown(a + k): out[ix(b + k)] = N[i]; chg.discard(i)
            final.add(i)
        report.append("data  %08x +%d -> %08x" % (a, n, b))

    chg0 = frozenset(i for i in range(len(U)) if U[i] != N[i]); spans = set()
    n = 0
    for i in range(len(U) if fill else 0):                      # dead data the build fills: a word of ours can be the stock word (a nop), the other file has its own data there
        if U[i] != N[i] or i in place or not (grown(at(i)) or base < HI and any(x <= at(i) < y for x, y in rm.rg.SAME)): continue
        j = ix(m.place(at(i)))
        if 0 <= j < len(J) and J[j] != N[i]: out[j] = N[i]; n += 1
    if n: report.append("dead  %d words of the filled dead data are the US ones" % n)

    def where(i):
        if i in place: return place[i]
        try: place[i] = ix(m.place(at(i)))
        except Unmapped:
            s = span(U, N, J, i, chg0, lambda k: ix(m.place(at(k))))
            if not s: raise
            place.update((k, k + s[2]) for k in range(s[0], s[1])); k = s[1]
            while k - s[1] < 16 and 0 <= k + s[2] < len(J) and k not in place and loose_op(U[k]) == loose_op(J[k + s[2]]):       # the equal code behind it
                place[k] = k + s[2]; k += 1
            spans.update(range(s[0], s[1]))
            report.append("span  %08x +%d -> %08x   (the same instructions in another order, all replaced)" % (at(s[0]), 4 * (s[1] - s[0]), at(s[0] + s[2])))
        return place[i]

    def addr(a, kind):
        for x, n, b, _ in fixed:
            if x <= a < x + n and x < HI: return b + a - x, "own code"
        if a in rm.rg.RAM: return a, "stays"
        return m.addr(a, kind)

    def same_file(i, w):
        """the pointer at word i, the same address in both stock files, is not one into an overlay that differs"""
        def moved(a):
            try: return addr(a & ~3, "d")[0] != a & ~3
            except Unmapped: return True
        if moved(U[i]): return True
        if moved(w): raise Unmapped("%08x: %08x (stock %08x in both files): into which overlay?" % (at(i), w, U[i]))
        return False

    def put(i, w):
        out[where(i)] = w

    def inside(i, a):                                           # boot code of the executable above HI (gone before an overlay loads) uses its own data there
        return m.inside(a) and not (base < HI <= at(i) and a >= HI)

    for a, (us, w) in other_words.items():
        i = ix(a)
        if i not in chg: continue
        if N[i] != us: bad.append("%08x: %08x is not the change that is known for this place" % (a, N[i])); continue
        j = ix(m.differs(a))
        if w is not None: out[j] = w
        chg.discard(i); report.append("other %08x %08x -> %08x at %08x" % (a, us, out[j], at(j)))
    for i in sorted(chg):                                       # the stock words: the same instruction in both files?
        if i in place or not base <= at(i) < min(HI, base + len(stock)) and base < HI: continue
        try: j = where(i)
        except Unmapped: continue                               # (reported below)
        w = U[i]; op = w >> 26; a = None; dead_text = lambda a: any(x <= a < y for x, y in rm.rg.SAME)
        if U[i] == J[j] or i in spans or dead_text(at(i)) or grown(at(i)): continue
        if (w, J[j]) in rm.rg.BUTTONS: continue                 # the confirm button, in code the build writes anew
        if m.inside(w): a = w
        elif op in (2, 3) and J[j] >> 26 == op or op == 15 and w >> 16 == J[j] >> 16 and w & 0xFFFF >= 0x8000: continue
        elif op in IBASE and w >> 16 == J[j] >> 16:
            for k in range(max(0, i - 120), i):
                if U[k] >> 26 == 15 and 0x8001 <= U[k] & 0xFFFF <= 0x8020:
                    a = next((a for x, a in uses(U, k, base) if x == i), a)
        try:
            if a is not None and a != w and dead_text(a) and dead_text(a + sx(J[j] - w & 0xFFFF)): continue
            if a is None or (addr(a, "d")[0] ^ J[j]) & (0xFFFF if a != w else 0xFFFFFFFF): bad.append("%08x: the files differ here: %08x / %08x at %08x" % (at(i), U[i], J[j], at(j)))
        except Unmapped as e: bad.append("%08x: the files differ here: %08x / %08x (%s)" % (at(i), U[i], J[j], e))

    todo = sorted(chg0)
    for a, b in zip(todo, todo[1:]):                            # a stock word kept between new ones must be the same instruction there
        for i in range(a + 1, b) if b - a <= 5 else ():
            if i in place or at(i) >= HI > base or grown(at(i)): continue
            try: k = where(i)
            except Unmapped: continue
            if loose_op(U[i]) != loose_op(J[k]) and U[i] >> 26 not in (1, 4, 5, 6, 7): bad.append("%08x: kept between new words, but the files differ there: %08x / %08x" % (at(i), U[i], J[k]))
    todo = sorted(chg); runs = []
    for i in todo:
        if runs and i - runs[-1][-1] == 1: runs[-1].append(i)
        else: runs.append([i])
    for r in runs:
        try:
            p = [where(i) for i in r]
            if any(b - a != 1 for a, b in zip(p, p[1:])): raise Unmapped("%08x +%d: not in one piece in the other file" % (at(r[0]), 4 * len(r)))
            report.append("site  %08x +%d -> %08x" % (at(r[0]), 4 * len(r), at(p[0])))
        except Unmapped as e:
            bad.append("place " + str(e)); chg -= set(r)
    done = {}                                                   # index -> new word (lui pairs)
    his_derived = {h for a in derived for h in (a >> 16, a + 0x8000 >> 16)}
    near = sorted({k for i in chg for k in range(max(0, i - 120), min(len(N), i + 1))})
    for i in near:
        w = N[i]
        if i in final or w >> 26 != 15 or not (0x8001 <= w & 0xFFFF <= OVL >> 16 or w & 0xFFFF in his_derived): continue
        us = [(k, a) for k, a in uses(N, i, base) if inside(i, a) or i in chg and k in chg and a in derived] if at(i) not in dead else []
        if not (i in chg or any(k in chg for k, a in us)): continue
        if not us:
            if i in chg and at(i) in dead: report.append("  %08x lui %04x, never used" % (at(i), w & 0xFFFF))
            elif i in chg and (w & 0xFFFF) << 16 < HI and not any(True for _ in uses(N, i, base)): bad.append("%08x: lui %04x is not completed" % (at(i), w & 0xFFFF))
            continue
        his = {}
        for k, a in us:
            try: b, how = addr(a, "d") if inside(i, a) else (derived[a], "worked out")
            except Unmapped as e: bad.append("%08x: address %08x: %s" % (at(k), a, e)); continue
            h = b >> 16 if N[k] >> 26 == 0x0d else b + 0x8000 >> 16
            his.setdefault(h, []).append(k); nw = N[k] & 0xFFFF0000 | b & 0xFFFF
            if k in chg:
                if done.get(k, nw) != nw: bad.append("%08x: two luis want different offsets" % at(k))
                done[k] = nw; report.append("  %08x %08x -> %08x   (%s)" % (at(k), a, b, how))
            else:
                try: jw = J[where(k)]
                except Unmapped as e: bad.append("%08x: %s" % (at(k), e)); continue
                if jw != nw: bad.append("%08x: unchanged word, needs %08x for %08x, the other file has %08x" % (at(k), nw, b, jw))
        for k, a in uses(N, i, base):
            if (k, a) not in us: his.setdefault(N[i] & 0xFFFF, []).append(k)
        if len(his) > 1: bad.append("%08x: the uses of one lui need different high halves %s" % (at(i), {hex(h): [hx(at(k)) for k in v] for h, v in his.items()})); continue
        if his:
            nw = w & 0xFFFF0000 | next(iter(his))
            if i in chg: done[i] = nw
            elif J[where(i)] != nw: bad.append("%08x: unchanged lui, needs %08x, the other file has %08x" % (at(i), nw, J[where(i)]))
    for x, a in halves.items():
        i = ix(x)
        if i not in chg or i in done: continue
        if (N[i] ^ a) & 0xFFFF: bad.append("%08x: %08x is not the lower half of %08x" % (x, N[i], a)); continue
        try: b, how = addr(a, "d")
        except Unmapped as e: bad.append("%08x: address %08x: %s" % (x, a, e)); continue
        if (b + 0x8000 ^ a + 0x8000) >> 16: bad.append("%08x: %08x -> %08x needs another upper half" % (x, a, b)); continue
        done[i] = N[i] & 0xFFFF0000 | b & 0xFFFF; report.append("  %08x %08x -> %08x   (%s, its lui is in another file)" % (x, a, b, how))
    loose = [i for i in sorted(chg) if i not in done and N[i] not in offsets and large(N[i]) and (N[i] ^ U[i]) & 0xFFFF]
    if loose:                                                   # (any upper half counts here: hardware, scratchpad, constants)
        known = {k for i in {k for i in loose for k in range(max(0, i - 120), i + 1)} | set(near) if N[i] >> 26 == 15 for k, a in uses(N, i, base)}
        bad += ["%08x: %08x has a large offset, and nothing says what it is added to" % (at(i), N[i]) for i in loose if i not in known]
    for i in sorted(chg):
        w = N[i]; op = w >> 26
        try:
            if i in done: put(i, done[i]); continue
            if w in offsets:
                if len(set(offsets[w])) > 1: raise Unmapped("%08x: %08x: no lui found, the sources have %s for it" % (at(i), w, " ".join(sorted(hx(x) for x in set(offsets[w])))))
                put(i, offsets[w][0]); report.append("  %08x offset %08x -> %08x   (base from another piece)" % (at(i), w, offsets[w][0])); continue
            if op in (2, 3):
                t = 0x80000000 | (w & 0x3FFFFFF) << 2
                if inside(i, t) or any(x <= t < x + n for x, n, b, _ in fixed):
                    b, how = addr(t, "j"); w = w & 0xFC000000 | b >> 2 & 0x3FFFFFF
                    report.append("  %08x %s %08x -> %08x   (%s)" % (at(i), "j  " if op == 2 else "jal", t, b, how))
            elif branch(w, i) is not None and 0 <= branch(w, i) < len(N) and (w >> 16 & 0xFFE0) != 0x0400:      # (bltz zero: data)
                t = branch(w, i)
                if at(i) in branches:
                    o = where(t) - where(i) - 1; assert -0x8000 <= o < 0x8000
                    report.append("  %08x branch %08x -> %08x" % (at(i), at(t), at(where(t)))); w = w & 0xFFFF0000 | o & 0xFFFF
                elif where(t) - where(i) != t - i: raise Unmapped("%08x: the branch target %08x has not moved with it" % (at(i), at(t)))
            elif w >= HI > base and U[i] >= HI and inside(i, w) and J[where(i)] == U[i] and same_file(i, w): report.append("  %08x word %08x stays (its file is the same on both discs)" % (at(i), w))
            elif inside(i, w) and w >= LO:                       # (low bits: a flag in a pointer, or a byte / halfword address)
                b, how = addr(w & ~3, "d"); b |= w & 3; report.append("  %08x word %08x -> %08x   (%s)" % (at(i), w, b, how)); w = b
            put(i, w)
        except Unmapped as e: bad.append(str(e))
    if bad:
        e = Refused("%d places refused:\n%s" % (len(bad), "\n".join(bad))); e.bad, e.report, e.new = bad, report, out
        raise e
    n = len(out) * 4
    return struct.pack("<%dI" % len(out), *out) + other[n:], report


class ExeMap:
    """places and addresses of the executable (RegionMap)"""
    def __init__(self, region):
        self.r = rm.get(region)

    def inside(self, a): return LO <= a < OVL

    def place(self, a):
        if (k := self.r._known("place", a)) is not None: return k
        if any(x <= a < y for x, y in rm.rg.SAME): return a
        if a >= HI and not self.r.U[(a - rm.BASE) >> 2] and not self.r.J[(a - rm.BASE) >> 2]: return a     # empty in both files
        try: return self.r.code(a, need=1)[0]
        except Unmapped:
            i, m = (a - rm.BASE) >> 2, self.r.m
            if rm.rg.POINTERS and 0 < i < len(m) - 1 and min(m[i - 1:i + 2]) >= 0 and m[i + 1] - m[i - 1] == 2: return rm.BASE + 4 * m[i]     # (regionmap.py align, pass 3)
            return self.r.data(a)[0]

    def grown(self, a): return False

    def differs(self, a): return self.r.differs(a)

    def addr(self, a, kind):
        if any(x <= a < y for x, y in rm.rg.SAME): return a, "same place"
        if kind != "j": return self._data(a)
        try: return self.r.entry(a)
        except Unmapped as e:                                   # own code in a free place (bss)
            b, how = self.r.data(a)
            if how.split()[0] not in ("equal", "interp"): raise e
            return b, how

    def _data(self, a):
        t = rm.rg.FTABLE
        if t <= a < t + 8 * rm.rg.FTABLE_N: return self.r.data(t)[0] + a - t, "file table"      # the same order on every disc
        try: return self.r.data(a)
        except Unmapped as e:
            try: return self.r.entry(a)
            except Unmapped: raise e


class OvlMap:
    """places and addresses of a code overlay at `base`, with the executable's for what it uses there"""
    def __init__(self, region, us, other, base, tail=None, shift=0, end=None, places={}):
        self.places = places                                    # (regiongame.py)
        self.tail, self.shift = tail or 1 << 32, shift          # from tail on (to `end`): code the build appended, `shift` further back in the other file
        self.stop, self.reach = end or 1 << 32, end or self.tail + 0x8000
        self.exe = _exe.setdefault(region, None) or _exe.__setitem__(region, ExeMap(region)) or _exe[region]
        W = lambda b: struct.unpack("<%dI" % (len(b) // 4), b[:len(b) // 4 * 4])
        self.base, self.U, self.J = base, W(us), W(other)
        self.TU, self.TJ = rm.tokens(self.U), rm.tokens(self.J); self.m = rm.align(self.TU, self.TJ)[0]
        self.end = base + len(us); pairs, jp = (rm.collections.defaultdict(rm.collections.Counter) for _ in range(2))
        rm.evidence(self.U, self.J, self.TU, self.m, pairs, jp, lambda a: base <= a < self.end + 0x1000)
        self.seen = {a: c for a, c in pairs.items()}; self.jp = jp

    def inside(self, a): return LO <= a < HI or self.base <= a < self.end or self.tail <= a < self.reach

    def grown(self, a): return self.tail <= a < self.stop       # data the game never reads, a place for the build's code

    def place(self, a, need=4):
        if self.tail <= a < self.stop: return a + self.shift
        i = (a - self.base) >> 2; j = self.m[i]
        if a in self.places:
            j = self.places[a] - self.base >> 2
            if self.TU[i] != self.TJ[j]: raise Unmapped("%08x: another instruction at %08x" % (a, self.places[a]))
            return self.places[a]
        if j < 0: raise Unmapped("%08x: no place in the other overlay" % a)
        if rm.rg.POINTERS and 0 < i < len(self.m) - 1 and self.m[i - 1] == j - 1 and self.m[i + 1] == j + 1 and self.TU[i] != self.TJ[j]:
            return max(self.place(a - 4, need), 0) + 4          # another offset in the same instruction
        d = j - i; b = f = 0
        while b < 64 and i - b >= 0 and i - b + d >= 0 and self.TU[i - b] == self.TJ[i - b + d]: b += 1
        while f < 64 and i + f < len(self.TU) and i + f + d < len(self.TJ) and self.TU[i + f] == self.TJ[i + f + d]: f += 1
        if b + f - 1 < 6: raise Unmapped("%08x: only %d words match there" % (a, b + f - 1))
        return self.base + 4 * j

    def addr(self, a, kind):
        if self.tail <= a < self.stop: return a + self.shift, "own code"
        if a == self.base: return a, "start of the file"
        if not self.base <= a < self.end: return self.exe.addr(a, kind)
        c = (self.jp if kind == "j" else self.seen).get(a)
        if c:
            if len(c) > 1: raise Unmapped("%08x: ambiguous in the overlay %s" % (a, dict(c)))
            return next(iter(c)), "seen %d" % sum(c.values())
        return self.place(a & ~3) + (a & 3), "content"


_exe = {}


class LooseMap:
    """code that is not in the executable or an overlay file: it stays where it is, what it uses of the executable moves"""
    def __init__(self, base, n): self.lo, self.hi = base, base + n

    def inside(self, a): return LO <= a < HI and not self.lo <= a < self.hi

    def grown(self, a): return False

    def place(self, a): return a

    def addr(self, a, kind):
        import regioncc
        return regioncc.at(a), "loose"


def loose(region, data, base):
    n = len(data) & ~3
    return port(bytes(n), data[:n], bytes(n), base, LooseMap(base, n))[0] + data[n:]


def overlay(region, us, new, other, base):
    """a US overlay's changes in the other region's overlay"""
    return port(us, new, other, base, OvlMap(region, us, other, base))
