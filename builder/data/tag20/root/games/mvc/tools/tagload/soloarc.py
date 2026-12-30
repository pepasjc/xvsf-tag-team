"""Build a second MvC character directory for single-fighter animation data.

A sprite file holds what the fight intro can show first (early tiles: every tile of the disc's own frames, and of the arcade
frames in solo_intro.json), then the tiles only other arcade frames use, then those frames' animation records:

    header | pixel section: shared tables, early streams, 0, words of records to put back, late streams | 0, record words (bits 0-17
    place in the code file, bits 18-25 low byte of the frame, bits 26-28 what changes in bits 8-10)

The loader reads the first part (--defer: tagload.c SOLO_LATE), the rest comes in during the intro and the records are changed
when it is in (common/tagload/defer.c).  Until then those records show the disc's own frames.  The code file is the same for every
file of a fighter and has the intro's arcade frames already: a file without some of them (solo_lite.json) puts those records back
as soon as its first part is in."""
import functools
import hashlib
import json
import os
import struct
from pathlib import Path


def r8(folder, c):
    return (Path(folder) / f"PL{c:02X}.R8").read_bytes()


def files(folder, cache, c, code, *, dsm3=False, g4=False, dsm5=False, late=False, place=lambda o: o):
    """place: where the animation block at an offset of the US file is in this disc's.  late: split files (see above)"""
    import dsm
    raw = r8(folder, c)
    now = intro_frames(c)
    magic, cid, size, start, table, frames, old, blob, changes, patch = struct.unpack_from("<10I", raw)
    assert magic == 0x31463852 and cid == c and old <= frames <= 2048
    moved = place(blob) - blob; blob += moved
    a = bytearray(code)
    assert struct.unpack_from("<I", a, blob)[0] == 16
    first, last = struct.unpack_from("<2I", a, blob + 8)
    assert (last - first) // 4 == old
    words, back = [], []
    for i in range(changes):
        addr, value, before = struct.unpack_from("<IHH", raw, patch + 8 * i)
        addr = (addr & 0xffffff) + moved
        assert (a[addr] | ((a[addr + 3] >> 4) & 7) << 8) == before and value < frames
        if late and value >= old and value not in now:
            assert 0 < addr < 1 << 18
            words.append((i, addr | (value ^ before & 0x700) << 18))
            continue
        if late:                                        # (value < old: a step that shows another of the disc's frames)
            assert 0 < addr < 1 << 18
            back.append((i, addr | (before ^ value & 0x700) << 18))
        a[addr] = value & 255
        a[addr + 3] = (a[addr + 3] & 0x8f) | ((value >> 4) & 0x70)
    struct.pack_into("<I", a, blob + 8, len(a) - blob)
    a += raw[table:table + 4 * frames]
    a += bytes((len(code) - len(a)) % 8)
    struct.pack_into("<I", a, 20, len(a))
    data = raw[start:start + size]
    if dsm5:
        for x in lite(c) if late else (): complete(data, raw, x)
        return bytes(a), *solo_tiers(data, raw, cache, (early_tiles(data, raw, now), words, back) if late else None, lite(c) if late else ())
    elif dsm3:
        import sprite3
        result = sprite3.solo(data, cache)
    else:
        x = dsm.D.DSP(data, 0)
        target = Path(cache) / hashlib.sha256(data).hexdigest()
        target.parent.mkdir(exist_ok=True, parents=True)
        if not target.exists():
            result, _ = dsm.encode(x)
            assert not dsm.verify(result, x)
            target.write_bytes(result)
        result = target.read_bytes()
        assert not dsm.verify(result, x)
    _, _, end, s2, s3 = struct.unpack_from("<5I", result)
    tabs = result[end:] + bytes(-len(result[end:]) % 4)
    groups = pack_groups(result[end:s2], raw, g4=g4)
    packed = groups + tabs[s2 - end:]
    layout = (len(packed), 0, len(groups), len(groups) + s3 - s2)
    return bytes(a), result[:end], packed, tabs, (layout, (len(tabs), 0, s2 - end, s3 - end))


W1 = os.environ.get("SOLO_W1", "0") == "1"
# Bytes of RLE per tier; None: DSM5 with fewer literals.  RAM does more for the cache of decoded tiles than for faster files.
# The tiers after the last file are that file again.
SOLO_RLE = (0, None) if W1 else (0,)
# KB of fast records (common/dsp/fxrec.py) for the largest sprites: tiers 2 and up, for tagload.c fx_fill (0: none)
SOLO_FXREC = int(os.environ.get("SOLO_FXREC", "40"))
SOLO_COST = (360, 345)


@functools.lru_cache(None)
def _lite():
    path = Path(__file__).with_name("solo_lite.json")
    return json.loads(path.read_text()) if path.is_file() else {}


def lite(c):
    """Tiers 1 and 3, for battles with second fighters (tagload.c PARTNERS): some animations keep the disc's frames, and the tiles
    that make a pass late are fast records (common/dsp/fxrec.py), which decode in two thirds of the time of the game's RLE
    (../ap/lite8.py) -> per tier the numbers of the changed records ("disc") and of the tiles ("out") that are left out, the
    records' tiles ("rec") and those of them that the fight intro shows ("shown").  "of": how many of both the fighter has"""
    return [{k: set(unpack_list(v)) for k, v in x.items()} for x in _lite().get("%02X" % c, ())]


def unpack_list(text):
    """"5 7-9" -> [5, 7, 8, 9]"""
    out = []
    for x in text.split():
        a, _, b = x.partition("-")
        out += range(int(a), int(b or a) + 1)
    return out


@functools.lru_cache(None)
def _intro():
    return {int(c): frozenset(v) for c, v in json.loads(Path(__file__).with_name("solo_intro.json").read_text()).items()}


def intro_frames(c):
    """arcade frames the fight intro shows: read with the loading screen"""
    return _intro().get(c, frozenset())


def complete(data, raw, lite):
    """a file of lite() must have every tile that its records can show"""
    n, patch = struct.unpack_from("<2I", raw, 32)
    shown = frozenset(struct.unpack_from("<H", raw, patch + 8 * i + 4)[0] for i in range(n) if i not in lite["disc"])
    if early_tiles(data, raw, shown) & lite["out"]: raise ValueError("solo_lite.json leaves out tiles that are shown")


def early_tiles(data, raw, now):
    """every tile but those that only arcade frames use (the game draws some tiles no frame has)"""
    from pepa.engines.capcom_dsp import dsp
    _, _, _, _, table, count, old = struct.unpack_from("<7I", raw)
    frames = struct.unpack_from(f"<{count}I", raw, table)
    groups, end, tiles, last = struct.unpack_from("<4I", data, 8)
    section, used = data[groups:end], (set(), set())
    for k, v in enumerate(frames):
        f = v & 65535
        if f == 65535: continue                             # an empty entry
        n, at = struct.unpack_from("<H", section, f)[0], f + 6
        for _ in range(n):
            part = dsp.parse_part(section, at)
            used[k < old or k in now].add(part.tile); at += part.size
    return set(range((tiles - end) // 5)) - (used[False] - used[True])


def split(result, early, words, out_tiles=(), back=()):
    """The DSP `result` with the streams of the tiles `early` first -> (file header + pixel section + words, tables,
    bytes to read at once, (place of the copy of the record routine, its bytes, its place)).  The words `back` end at that copy.

    Streams are swapped byte pairs: whole pairs move.  A record's routine (fxrec.py) ends the pixel section, so a copy of it
    is in the early part for the loader to put there."""
    import fxrec
    from pepa.engines.capcom_dsp import dsp
    d = dsp.DSP(result)
    section = d.sec[0]
    end, = struct.unpack_from("<I", section, 4)
    assert section[:4] == b"DSM5" and end == len(section) and all(t.off < end for t in d.tiles)
    routine = fxrec.routine()
    fast = section.endswith(routine)
    stop = end - len(routine) if fast else end
    edges = sorted({t.off for t in d.tiles}) + [stop]
    first = {t.off for t in d.tiles if t.idx in early}
    out, moved = bytearray(section[:edges[0] & ~1]), {}

    def put(want):
        last = None
        for a, b in zip(edges, edges[1:]):
            if (a in first) != want: continue
            start = a & ~1
            if last != start and last != start + 2:         # not behind the one before: a pair two streams share counts for both
                out.extend(bytes(-len(out) % 2)); base = len(out) - start
                out.extend(section[start:b + b % 2])
            else:
                out.extend(section[last:b + b % 2])
            last = max(b + b % 2, start)
            moved[a] = a + base

    put(True)
    out += bytes(-len(out) % 4) + struct.pack("<%dI" % (len(back) + 1), 0, *back)
    copy = len(out)
    out += routine if fast else b""
    n_early = 20 + len(out)
    put(False)
    out += bytes(-len(out) % 4) + (routine if fast else bytes(8))      # (the decoder reads ahead of the last stream)
    struct.pack_into("<I", out, 4, len(out))
    body, tables, grown = out, bytearray(d.sec[2]), len(out) - len(section)
    for t in d.tiles: tables[5 * t.idx:5 * t.idx + 3] = moved[t.off].to_bytes(3, "little")
    head = struct.pack("<5I", d.kind, 20, *(o + grown for o in d.offs[1:]))
    rest = d.sec[1] + bytes(tables) + d.sec[3]
    check(dsp.DSP(head + bytes(body) + rest), d, out_tiles)
    tail = struct.pack("<%dI" % (len(words) + 1), 0, *words) if words else bytes(4)
    r = len(routine) if fast else 0
    read = (n_early + 2047) & ~2047
    pixels = head + bytes(body) + tail
    if read >= len(pixels): read = len(pixels)
    return pixels, rest, read, (20 + copy, r, 20 + len(body) - r)


def check(new, old, out=()):
    """every tile but `out` decodes to the same pixels"""
    import fxrec
    from pepa.codec.sprite.dsm5 import v5

    def pixels(d):
        section = bytes(d.sec[0])
        tiles = [t for t in d.tiles if t.idx not in out]
        records = [t for t in tiles if section[t.off] == 0] if section.endswith(fxrec.routine()) else []
        got = {t.idx: fxrec.decode(section[t.off:], t.n)[0] for t in records}
        plain = [t for t in tiles if t.idx not in got]
        rest = v5.decode_section(section, [t.off for t in plain], [(t.wb, t.n) for t in plain])
        return got | {t.idx: x.data for t, x in zip(plain, rest, strict=True)}
    if pixels(new) != pixels(old):
        raise ValueError("a tile changed")


def solo_tiers(data, raw, cache, late=None, lites=()):
    """-> pixel files, packed tables and plain tables per tier (tagload.c takes the fastest that fits), their layout, and with
    late = (early tiles, [(number, record word)], [the same for the records the code file has changed]) per tier what split() says
    about its file; lites: lite()"""
    import sprite5
    base = sprite5.solo(data, cache)
    pixels, packed, plain, layouts, parts = [], [], [], set(), []
    tiers = SOLO_RLE + (("fxrec",) if SOLO_FXREC else ())
    if lites: tiers = tiers[0], lites[0], tiers[1], lites[1]
    first = late and (late[0], [w for _, w in late[1]])
    for extra in tiers:
        result, part = base, first
        if isinstance(extra, dict):
            import fxrec
            from pepa.engines.capcom_dsp import dsp
            x = dsp.DSP(data); x.decode_all()
            if extra["of"] != {struct.unpack_from("<I", raw, 32)[0], len(x.tiles)}: raise ValueError("solo_lite.json is of other files: ap/lite8.py")
            result = fxrec.build(x, extra["rec"], base, extra["out"])
            part = late[0] - (extra["rec"] - extra["shown"]) - extra["out"], [w for i, w in late[1] if i not in extra["disc"]], extra["out"], [w for i, w in late[2] if i in extra["disc"]]
            extra = 0
        if extra == "fxrec":
            import fxrec
            result = fxrec.solo(data, base, 1024 * SOLO_FXREC, cache)
        elif extra is None:
            result = sprite5.solo(data, cache, 1)
        elif extra:
            rle = sprite5.heavy(data, base, extra)
            tiles = (struct.unpack_from("<I", data, 16)[0] - struct.unpack_from("<I", data, 12)[0]) // 5
            result = data if len(rle) == tiles else sprite5.solo(data, cache, 0, rle)     # small fighters: the stock file
        _, _, end, s2, s3 = struct.unpack_from("<5I", result)
        file, tabs = result[:end], result[end:]
        if late:
            file, tabs, read, routine = split(result, *part)
            parts.append((read, *routine))
        tabs += bytes(-len(tabs) % 4)
        groups = pack_groups(result[end:s2], raw, g4=True)
        pixels.append(file)
        packed.append(groups + tabs[s2 - end:])
        plain.append(tabs)
        layouts.add(((len(packed[-1]), 0, len(groups), len(groups) + s3 - s2), (len(tabs), 0, s2 - end, s3 - end)))
    assert len(layouts) == 1
    return pixels, packed, plain, layouts.pop() + ((parts,) if late else ())


SOUND_END, SOUND_PAD = 0x75800, 0x7f + 0x40 + 2 * 128        # tagload.c SPU1; plan_spu's roundings and SPS_PAD


def sound_levels(chars, sets, helpers, sizes, share):
    """The sound levels each fighter's bank can have with TAG OFF (snd.c snd_plan with --sndroom --sndshare), a set per fighter.

    sets[c]: SPU bytes of his kind-6 set; helpers: sizes of the special partners' samples; sizes[c or 0][L]: bytes of a bank (0:
    COMMON); share[c]: the fighter with the same samples."""
    r64 = lambda n: (n + 63) & ~63
    out = {c: set() for c in chars}
    sums = sorted({a + b for a in helpers for b in helpers} | set(helpers))
    n = len(sizes[0])
    for i, a in enumerate(chars):
        for b in chars[i:]:
            own = [a] if a == b or share.get(a) == b else [a, b]
            for extra in sums:
                end = SOUND_END - 0x1010 - sum(sets[c] for c in {a, b}) - extra - SOUND_PAD
                used = lambda lv: r64(sizes[0][lv[-1]]) + sum(r64(sizes[c][L]) for c, L in zip(own, lv))
                L = next((L for L in range(n) if used([L] * (len(own) + 1)) <= end), n - 1)
                lv, left, more = [L] * (len(own) + 1), end - used([L] * (len(own) + 1)), left_over(used, L, own, end)
                while more:                                         # what is left raises single banks, the fighters first
                    more = False
                    for k, c in enumerate(own + [0]):
                        if not lv[k]: continue
                        d = r64(sizes[c][lv[k] - 1]) - r64(sizes[c][lv[k]])
                        if d <= left: left -= d; lv[k] -= 1; more = True
                out[a].add(lv[0]); out[b].add(lv[0 if len(own) == 1 else 1])
    return out


def left_over(used, L, own, end):
    return used([L] * (len(own) + 1)) <= end


def directory(original, items, pos, offsets, msf, count, stride, alt, tiers, nf, blocks=None, store=0):
    """Keep the assist and sound sections at their usual offsets.  blocks: a table's one-read block (blkz.py: sectors of its head
    | 128 for the second half); store: place of the sprite store's fields in an entry.  The store is off with these files, its
    fields hold what tagload.c SOLO_LATE needs: bytes to read at once, the record routine's copy, its bytes, its place"""
    d = bytearray(original)
    for c, (layout, plain, *parts) in offsets.items():
        def entry(k):
            return msf(pos[k, c]) + struct.pack("<I", len(items[k, c]))

        def spread(own):
            twice = SOLO_FXREC > 0 and len(own) < 4         # (four files: each has its tier)
            return b"".join(own[:1] * twice + own + own[-1:] * (tiers - len(own) - twice))

        def each(k):
            if (k, c, 0) in items:
                own = [msf(pos[k, c, t])[:3] + bytes([(blocks or {}).get((k, c, t), 0)]) + struct.pack("<I", len(items[k, c, t]))
                       for t in range(tiers) if (k, c, t) in items]
                return spread(own)
            return entry(k) * tiers
        start = c * stride
        d[start:start + 8] = entry("solo_a")
        struct.pack_into("<I", d, start + 28, len(items["solo_a", c]))
        i = start + 44 + 4 * nf
        t = each("solo_p")
        b = each("solo_b") + struct.pack("<4I", *layout)
        d[i:i + len(t) + len(b)] = t + b
        struct.pack_into("<%dH" % tiers, d, i + len(t) + len(b), *([SOLO_COST[not SOLO_FXREC and ("solo_p", c, 1) in items and t > 0] for t in range(tiers)]))
        if parts:
            own = parts[0]
            t = spread([struct.pack("<2I", copy | n << 20, read) for read, copy, n, _ in own])
            t += spread([struct.pack("<I", at) for _, _, _, at in own])
            d[start + store:start + store + len(t)] = t
        k = stride * count + alt * c
        d[k:k + len(b)] = each("solo_u") + struct.pack("<4I", *plain)
        if parts and alt >= len(b) + 4 * tiers:             # (l2sw() changes these places with the tables)
            t = spread([struct.pack("<I", at) for _, _, _, at in parts[0]])
            d[k + len(b):k + len(b) + len(t)] = t
    assert len(d) == len(original)
    return bytes(d)

def pack_groups(data, raw, *, g4=False):
    """Use the R8 table for the appended groups, which may have padding."""
    import g2pack
    _, _, _, _, table, count, old = struct.unpack_from("<7I", raw)
    added = sorted({v & 65535 for v in struct.unpack_from(f"<{count}I", raw, table)[old:] if v >> 16 == 65535})
    groups, _ = g2pack.split(data[:added[0]] if added else data)
    starts = [g[0] for g in groups] + added
    if g4:
        import sprite3
        packed = sprite3.pack_groups(data, starts)
        return packed + bytes((len(data) - len(packed)) % 4)
    packed = g2pack.pack(data, starts)
    unpack = g2pack.Unpacker(packed)
    for offset in starts:
        group = unpack.group(offset)
        assert group == data[offset:offset + len(group)]
    return packed + bytes((len(data) - len(packed)) % 4)
