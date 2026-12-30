"""Six-bit lookup tables for literal escapes (G3) and value ranges (G4)."""
from collections import Counter
from functools import lru_cache
import struct


@lru_cache(maxsize=2048)
def literal_table(hist, width):
    # Pick a complete tree for the frequent symbols and one literal escape.
    # Each prefix takes 1,2,4,... slots of the 64-entry lookup table.
    freq = Counter(dict(hist))
    # Empty groups still need a complete table with a literal escape.
    top = freq.most_common(63) or [(0, 0)]
    total = freq.total()
    best = float('inf')
    states = {0: (0, ())}
    for n in range(len(top)+1):
        for depth in range(1, 7):
            used = 64 - (64 >> depth)
            if used not in states:
                continue
            cost, lengths = states[used]
            cost += total * (depth + width)
            if cost < best:
                best, chosen = cost, list(zip(lengths, (v for v, _ in top))) + [(depth, -1)]
        if n == len(top):
            break
        count = top[n][1]
        total -= count
        nxt = {}
        for used, (cost, lengths) in states.items():
            for depth in range(1, 7):
                end = used + (64 >> depth)
                value = cost + count * depth
                if end < 64 and (end not in nxt or value < nxt[end][0]):
                    nxt[end] = value, lengths + (depth,)
        states = nxt
    lut = [0]*64
    enc = {}
    pos = 0
    for depth, val in sorted(chosen):
        prefix = int(f"{pos:06b}"[::-1], 2)
        enc[val] = prefix, depth
        for k in range(prefix, 64, 1 << depth):
            lut[k] = depth << 12 | val if val >= 0 else (8+depth) << 12
        pos += 64 >> depth
    assert pos == 64 and all(lut)
    return struct.pack("<64H", *lut), enc


def _lengths(freq):
    """Binary package-merge with a six-bit length limit."""
    if len(freq) == 1:
        return {next(iter(freq)): 0}
    leaves = sorted((n, (v,)) for v, n in freq.items())
    items = leaves
    for _ in range(5):
        pairs = [(a+b, x+y) for (a,x),(b,y) in zip(items[::2], items[1::2])]
        items = sorted(leaves + pairs)
    return Counter(v for _, vs in items[:2*len(freq)-2] for v in vs)


@lru_cache(maxsize=256)
def range_table(hist, width):
    if not hist:
        return bytes(128), {}
    # Reserve direct codes for the most frequent values. Group the rest
    # by their high bits and charge the suffix bits to the same objective.
    counts = Counter(dict(hist))
    fresh = counts.pop(4096, 0)
    ranked = counts.most_common()
    best = float("inf")
    for extra in range(4, width+1):
        mask = (1 << extra)-1
        freq = Counter()
        for v, count in ranked:
            freq[0x8000 | (v & ~mask) | extra] += count
        suffix = sum(freq.values()) * extra
        if fresh:
            freq[0x8000] = fresh
        for n in range(min(64, len(ranked))+1):
            if len(freq) > 64:
                break
            lengths = _lengths(freq)
            cost = suffix + sum(freq[v]*d for v,d in lengths.items())
            if cost < best:
                best = cost
                chosen = lengths
            if n == len(ranked):
                break
            v, count = ranked[n]
            key = 0x8000 | (v & ~mask) | extra
            freq[key] -= count
            if not freq[key]:
                del freq[key]
            freq[v] = count
            suffix -= count * extra

    enc = {}
    lut = [0]*64
    pos = 0
    for depth, key in sorted((d,v) for v,d in chosen.items()):
        prefix = int(f"{pos:06b}"[::-1], 2)
        for i in range(prefix, 64, 1 << depth):
            lut[i] = depth << 12 | key
        if key == 0x8000:
            enc[4096] = prefix, depth
        elif key & 0x8000:
            base, extra = key & 0xff0, key & 15
            for low in range(1 << extra):
                enc.setdefault(base+low, (prefix | low << depth, depth+extra))
        else:
            enc[key] = prefix, depth
        pos += 64 >> depth
    assert pos == 64
    return struct.pack("<64H", *lut), enc
