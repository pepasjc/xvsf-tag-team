"""Lossless layout of XVM1 streams in the retired body animation records."""

import itertools
import struct


def compact(code, patch, packed, stock_size, names=()):
    """names: frame ids another fighter's overlay uses in this sprite file (tools/ap/aplib.py borrowed()); their records stay"""
    _, _c, blob, old, count, _ = struct.unpack_from("<6I", patch)
    _, start, end, last = struct.unpack_from("<4I", code, blob)
    assert last - end == old * 4
    table = struct.unpack_from(f"<{count}I", patch, 40)
    _, t, p, f = struct.unpack_from("<4I", packed)
    paired = packed[p:p + 4] == b"DSM3"
    s = packed[f:]
    edits = dict(struct.iter_unpack("<HH", patch[40 + count * 4 :]))
    records = {
        k: edits.get(k, struct.unpack_from("<H", code, blob + k + 2)[0] & 4095)
        for k in range(start, end - 3, 4)
    }
    used = set(records.values())
    free = sorted(set(range(old)) - used, reverse=True)
    idx = {k: free.pop() for k in sorted(used) if k >= old}
    for k, v in records.items():
        if v not in idx:
            continue
        a = blob + k + 2
        word = struct.unpack_from("<H", code, a)[0]
        struct.pack_into("<H", code, a, (word & 0xF000) | idx[v])
    # Only retire records listed in the stock body table. Leave the direct
    # animation tail, shared layouts and every referenced transition intact.
    headers = {v >> 16 for v in table[:old] if 2 <= v >> 16 <= stock_size - 6}
    outside = code[: blob + end] + code[blob + last :]
    live = {table[k] >> 16 for k in used if k < old}
    live.update(v >> 16 for v in table[:old] if struct.pack("<I", v) in outside)
    live.update(v >> 16 for v in names)
    assert {v >> 16 for v in names} <= headers
    pairs = {h: struct.unpack_from("<HH", s, h) for h in headers}
    layouts = {x for x, y in pairs.values()}
    masks = {y for x, y in pairs.values()} - {0}
    keep = {pairs[h][1] for h in live & headers}
    # The last transition can border a direct animation with no body ID.
    points = sorted(headers | layouts | masks)
    holes = []
    for x, y in itertools.pairwise(points):
        if x in headers - live:
            y = min(x + 6, y)
        elif x not in masks - keep or x in layouts:
            continue
        if holes and holes[-1][1] == x:
            holes[-1][1] = y
        else:
            holes.append([x, y])
    frames = bytearray(s[:stock_size])

    def place(data, append=True):
        length = len(data)
        r = min((r for r in holes if r[1] - r[0] >= length), key=lambda r: r[1] - r[0], default=None)
        if r is None:
            if not append:
                return None
            at = len(frames)
        else:
            at = r[0]
            r[0] += length
        frames[at : at + length] = data
        return at

    new = sorted((table[k] >> 16, k) for k in idx)
    jobs = []
    for (h, k), stop in zip(new, [x for x, _ in new[1:]] + [len(s)]):
        assert h >= stock_size
        layout = struct.unpack_from("<H", s, h)[0]
        if layout >= stock_size:
            assert layout == h + 6
            jobs.append((stop - layout, k, s[layout:stop]))
    ls = {}
    for _, k, data in sorted(jobs, reverse=True):
        pos = place(data)
        if pos < 8:
            raise ValueError("bad layout offset")
        struct.pack_into("<H", frames, pos, pos - 8)
        ls[k] = pos
    for h, k in new:
        a = ls.get(k, struct.unpack_from("<H", s, h)[0])
        loc = place(struct.pack("<H", a) + s[h + 2 : h + 6])
        struct.pack_into("<I", code, blob + end + 4 * idx[k], loc << 16 | (table[k] & 65535))
    words = struct.unpack_from(f"<{(p - t) // 4}I", packed, t)
    offsets = sorted({v & 0x3FFFFF for v in words})
    data = packed[p:f]
    out = bytearray(packed[: p + offsets[0] - (offsets[0] & paired)])
    base = len(out) - p
    pieces = {x: data[x:y] for x, y in zip(offsets, offsets[1:] + [len(data)])}
    if paired:
        # Each odd boundary shares a physical halfword with the preceding
        # stream. Keep both bytes on each side when streams move apart.
        pieces = {x: data[x & ~1:(y + 1) & ~1] for x, y in zip(offsets, offsets[1:] + [len(data)])}
        for hole in holes:
            hole[0] += hole[0] & 1
        frames += bytes(-len(frames) % 2)
    moved = {}
    for off in sorted(offsets, key=lambda i: -len(pieces[i])):
        loc = place(pieces[off], False)
        if loc is not None:
            moved[off] = base + loc
    out += frames
    for off in offsets:
        if off not in moved:
            moved[off] = len(out) - p
            out += pieces[off]
    out += bytes(-len(out) % 4)
    struct.pack_into("<I", out, 12, p + base)
    struct.pack_into("<I", out, p + 4, len(out) - p)
    for i, v in enumerate(words):
        at = moved[v & 0x3FFFFF] + (v & paired)
        struct.pack_into("<I", out, t + 4 * i, (v & 0xFFC00000) | at)
        piece = pieces[v & 0x3FFFFF]
        at -= v & paired
        assert out[p + at : p + at + len(piece)] == piece
    verify_frames(code, patch, packed, out, records, table)
    verify_names(packed, out, names)
    return out, [(p + moved[x], len(pieces[x])) for x in offsets if moved[x] >= base + len(frames)]


def verify_names(packed, result, names):
    """The frames another fighter's overlay names: same record, layout and parts, all in their old places."""
    import nsp

    original, frames = (b[struct.unpack_from("<I", b, 12)[0] :] for b in (packed, result))
    for v in names:
        h, pos, length = v >> 16, 16 + (v & 65535), 4
        while True:
            part = nsp.parse_part(packed, pos)
            assert packed[pos : pos + part.size] == result[pos : pos + part.size], hex(v)
            pos += part.size
            length += 1
            if part.flags & 128:
                break
        a = struct.unpack_from("<H", original, h)[0]
        assert original[h : h + 6] == frames[h : h + 6] and original[a : a + length] == frames[a : a + length], hex(v)


def verify_frames(code, patch, packed, result, records, table):
    """Compare every patched script reference with its uncompressed AP8 frame."""
    import nsp

    blob = struct.unpack_from("<I", patch, 8)[0]
    end = struct.unpack_from("<I", code, blob + 8)[0]
    original = packed[struct.unpack_from("<I", packed, 12)[0] :]
    frames = result[struct.unpack_from("<I", result, 12)[0] :]
    for offset, wanted in records.items():
        index = struct.unpack_from("<H", code, blob + offset + 2)[0] & 4095
        if wanted >= len(table):
            assert index == wanted
            continue
        value = struct.unpack_from("<I", code, blob + end + 4 * index)[0]
        before = table[wanted]
        assert value & 65535 == before & 65535
        h, k = before >> 16, value >> 16
        if h + 6 > len(original):
            assert before == value
            continue
        a, mask, hint = struct.unpack_from("<3H", original, h)
        b, mask2, hint2 = struct.unpack_from("<3H", frames, k)
        assert (mask, hint) == (mask2, hint2)
        if h == k:
            assert a == b
        if a == b:
            assert original[a : a + 4] == frames[b : b + 4]
            continue
        pos = 16 + (before & 65535)
        length = 4
        while True:
            part = nsp.parse_part(packed, pos)
            pos += part.size
            length += 1
            if part.flags & 128:
                break
        assert original[a + 2 : a + length] == frames[b + 2 : b + length]
        assert struct.unpack_from("<H", frames, b)[0] == b - 8


# Address bits 17..20 give the number of 64-byte DMA blocks minus one.
# Bit 21 distinguishes this stream from an address in console RAM.
STORE = 0x5ACC0
SIZE = 0x70CC0 - STORE
MARK = 1 << 21


def split(data, streams):
    _, t, p, _f = struct.unpack_from("<4I", data)
    words = struct.unpack_from(f"<{(p - t) // 4}I", data, t)
    bank = bytearray()
    paired = data[p:p + 4] == b"DSM3"
    out = data[: streams[0][0]]
    moved = {}
    # Use the tail of the appended arcade data before considering earlier tiles.
    # The alignment and speculative read at the end of the last stream must
    # stay inside the allocated SPU interval.
    for x, n in reversed(streams):
        if len(bank) + n + 80 > SIZE or n > 1000:
            continue
        blocks = ((len(bank) & 7) + n + 8 + 63) // 64
        assert 1 <= blocks <= 16
        moved[x - p] = MARK | (blocks - 1) << 17 | len(bank)
        bank += data[x : x + n]
    for x, n in streams:
        if x - p not in moved:
            moved[x - p] = len(out) - p
            out += data[x : x + n]
    out += bytes((-len(out)) % 4)
    struct.pack_into("<I", out, p + 4, len(out) - p)
    bank += bytes(SIZE - len(bank))
    for i, v in enumerate(words):
        off = v & 0x3FFFFF
        struct.pack_into("<I", out, t + 4 * i, (v & 0xFFC00000) | (moved.get(off & ~int(paired), off) | (off & paired)))
    for x, n in streams:
        dest = moved[x - p]
        if dest & MARK:
            at = dest & 0x1FFFF
            assert (at & ~7) + 64 * ((dest >> 17 & 15) + 1) <= SIZE
            assert data[x : x + n] == bank[at : at + n]
        else:
            assert data[x : x + n] == out[p + dest : p + dest + n]
    return out, bank
