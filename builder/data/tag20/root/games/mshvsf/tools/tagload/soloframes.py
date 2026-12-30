"""Build a resident DSM1 sprite set with the 8 MB animation table for a single fighter."""
from pathlib import Path
import hashlib
import struct


SOLO_RLE = (0, 48 * 1024, 112 * 1024)     # tagload.c SOLON files per character: about the bytes of RLE tiles in each (solohot.py STEPS has
                                          # the exact choice; plan sizes)


def payload(a0, patch, sprites, code=None):
    """code: the tile cache of the loader (TCACHE_AT), or b"" without one; the file is then padded to whole sectors"""
    magic, blob, old, count, changes = struct.unpack_from("<5I", patch)
    assert magic == 0x3138414d and old <= count <= 2048
    first, last = struct.unpack_from("<2I", a0, blob + 8)
    assert (last - first) // 4 == old
    table = a0[blob + first:blob + first + old * 4] + patch[20:20 + (count - old) * 4]
    records = patch[20 + (count - old) * 4:]
    assert len(records) == changes * 8 and len(table) == count * 4
    for offset, frame in struct.iter_unpack("<II", records):
        assert offset + 4 <= len(a0) and frame < count
    body = sprites + bytes(-len(sprites) % 4)
    if code is not None:
        body += bytes(-(len(body) + len(code) + len(table) + len(records) + 12) % 2048) + code
    return body + table + records + struct.pack("<3I", blob, len(body), changes)


def tiers(raw, cache):
    """DSM5 files of a sprite file with more and more RLE tiles, those of solohot.json.  A file it does not
    list is an error: another choice of tiles would be slower without a sign of it"""
    import solohot
    key = hashlib.sha1(raw).hexdigest()
    hot = solohot.load().get(key)
    if hot is None:
        raise ValueError(f"solohot.json has no tiles for sprite file {key}: run tagload/solohot.py on the folder of --solo-frames")
    import dsm
    import sprite5
    base = sprite5.solo(raw, cache)
    tiles = dsm.D.DSP(raw, 0).tiles
    streams = {t.off for t in tiles}
    files = []
    for i in range(len(SOLO_RLE)):
        rle = tuple(sorted(sum(hot[:i + 1], [])))
        files.append(raw if {tiles[t].off for t in rle} == streams else sprite5.solo(raw, cache, 0, rle) if rle else base)
    return files


def hot_file(folders, c):
    """tagload.c AFCOST: the first tier file there is (a character without hot tiles has the plain one)"""
    return next(p for d in folders for p in [Path(d) / f"SP_PL{c:02X}.DSP"] if p.exists()).read_bytes()


def tag_pixels(raw, hot, cache):
    """a tag battle's sprites in DSM5 with the RLE tiles of the tier file `hot`"""
    import sprite3
    import sprite5
    return sprite5.solo(raw, cache, rle=sprite3.rle_tiles(hot))


def build(folder, cache, c, a0, *, dsm3=False, dsm5=False, code=b""):
    """The files of one character, SOLO_RLE order.  A character small enough for the budget stays the stock RLE file."""
    import dsm
    root = Path(folder)
    name = f"SP_PL{c:02X}.DSP"
    raw = (root / name).read_bytes()
    patch = (root / f"PL{c:02X}.AP8").read_bytes()
    if dsm5:
        return [payload(a0, patch, x, code) for x in tiers(raw, cache)]
    elif dsm3:
        import sprite3
        data = sprite3.solo(raw, cache)
    else:
        x = dsm.D.DSP(raw, 0)
        cache = Path(cache) / hashlib.sha256(raw).hexdigest()
        cache.parent.mkdir(parents=True, exist_ok=True)
        if not cache.exists():
            data, _ = dsm.encode(x)
            assert not dsm.verify(data, x)
            cache.write_bytes(data)
        data = cache.read_bytes()
        assert not dsm.verify(data, x)
    return [payload(a0, patch, data, code)] * len(SOLO_RLE)


def part(folder, cache, c, a0, hot, *, dsm5=False, arrange=None):
    """A tag battle's set (tools/ap/afparts.py): DSM3 pixels except the RLE tiles of the hot tier file `hot`, G4 groups,
    a multiple of 8 bytes. b"": no file."""
    import l2
    import sprite3
    root = Path(folder)
    path = root / f"SP_PL{c:02X}.DSP"
    if not path.exists():
        return b""
    raw = path.read_bytes()
    sprites = l2.pack_tier(tag_pixels(raw, hot, cache) if dsm5 else sprite3.solo(raw, cache, sprite3.rle_tiles(hot)), raw)
    if arrange:
        sprites = arrange(sprites, raw, c)
    patch = (root / f"PL{c:02X}.AP8").read_bytes()
    sprites += bytes(-len(sprites) % 4)
    if len(payload(a0, patch, sprites)) % 8:
        sprites += bytes(4)
    return payload(a0, patch, sprites)


def check_pairs(chars, sizes, limit, room=(0, 0)):
    """All ordered pairs at the highest pool end, including the boss texture, and the files tagload.c picks for them.
    room: what each step to faster files leaves free.  -> free bytes with the smallest files, their pair, how many fighters load
    which file"""
    import collections

    def end_of(pair, step):
        """-> end of the region; the A0 file of a fighter (code + sound) is read whole before the sprites replace its rest"""
        end = 0x800bbfe4
        for c in dict.fromkeys(pair):
            h = chars[c]
            base = (end + 0x1c + 7) & ~7
            lo, hi = h["iv"]
            relative = (base - 0x800bc000) & 0xffff
            if lo <= relative < hi:
                base += (hi - relative + 7) & ~7
            assert base - 0x1c + len(h["a0"]) + 2048 <= limit or step[c] == 0, f"no room to read A0 {c:02X} in {pair}"
            end = base - 0x1c + h["codefp"][0] + sizes[c][step[c]]
            if c == 0:
                end = (end // 8 + 1) * 8 + 163840
        return end
    worst, used = (0, 0, 0), collections.Counter()
    for left in chars:
        for right in chars:
            step = {left: 0, right: 0}
            worst = max(worst, (end_of((left, right), step), left, right))
            for i in range(2 * (len(SOLO_RLE) - 1)):
                c = (left, right)[i & 1]
                if step[c] < len(SOLO_RLE) - 1:
                    step[c] += 1
                    step[c] -= end_of((left, right), step) + room[i >> 1] > limit
            used.update((step[left], step[right]))
    assert worst[0] <= limit, f"solo frames overflow {worst} by {worst[0] - limit} bytes"
    return limit - worst[0], worst[1:], sorted(used.items())
