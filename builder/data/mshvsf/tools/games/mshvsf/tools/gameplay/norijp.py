"""(1.2) Norimaro's hyper "Ultra Variety Private Memories" and taunt balloon as in the Japanese game (mktag --norijp;
games/mshvsf/docs/RESTORE12.md).

The US disc still holds the Japanese content: the US port only reads the region word 0x800787a8 (2 on the US disc) at
four places of Norimaro's code and takes the cut-down path when it is not 0.  The global word stays 2 (it also drives
EXE behaviour and other characters): only those four loads become `addu reg,zero,zero` (same destination register), in
both links PL11_10.A0 / PL11_20.A0 (identical words there; not relocated):

    file 0x29b8  lh v1,-0x7858(v0)   QCF+KK montage: 0 -> animation (23,2) with the two bath-tub pictures (21 hits)
    file 0x52cc  lh v0,-0x7858(v1)   end of the hyper: 0 -> text effect +0x74 (frame 0x43f2) instead of +0x80 (blank)
    file 0x46f4  lh a2,-0x7858(v0)   taunt balloon, frame a: 0 -> effect +0x14 / +0x2c instead of the blank copies
    file 0x4754  lh a2,-0x7858(v0)   taunt balloon, frame b: 0 -> effect +0x20 / +0x38
    (file 0x2f9c, the QCF+PP hyper's end voice 0x411 / 0x412, stays US: user decision 2026-12-01)

The disc's balloon text is Japanese.  With the user's arcade set (any MSHvSF set: program ROM .09 and the graphics ROMs
are shared by every region) the build converts the arcade's ENGLISH definitions into new frames of SP_PL11.DSP and
re-points the five effect records (frame ids in the effect table at file 0x919c) to them:

    PS1 group (Japanese)   effect record   arcade JP def   arcade US def   text
    0x433e                 +0x14           0x324aba        0x324b4a        balloon "AUTOGRAPH PLEASE!", frame a, left side
    0x436e                 +0x20           0x324ae0        0x324b6c        frame b, left side
    0x4398                 +0x2c           0x324b02        0x324b8a        frame a, right side
    0x43c8                 +0x38           0x324b28        0x324bac        frame b, right side
    0x43f2                 +0x74           0x321aa0        0x321ac2        hyper text "I WARNED YOU!"

The PS1 groups are the arcade JP definitions part for part (positions, palette 0xd / 0xe, flips): the tool checks that on
the user's set (part count, positions, attributes and the block pixels against the disc's own tiles) before it uses the
US ones, and picks the graphics bank the same way (build8.py).  Without a set, or when a check fails, the build keeps
the Japanese balloon / text from the disc.  Nothing from the arcade set or the disc is stored here: offsets only.

New frames (ext): one RLE tile per arcade block (deduplicated against the stock tiles by pixels) appended to sec0, one
group per definition appended to sec1 (stock sec1 = 18,960 B, no tail: the new groups start at 0x4a10 in EVERY sprite
file of the character, tiers included: their sec1 is the stock one), tile entries appended to sec2.  The same ext is
applied to every tier file (DSH1 / DSM1 / hot: RLE tiles behind the coded part take the RLE path of the decoder), to the
stock file (the loader's last tier and the 8 MB path read it through the game's file table: mktag writes the extended
copy after the image and re-points FTAB[0x15]) and, in 8 MB builds, build8.py starts Norimaro's restored file from it.

    a0_patch(a0, ext=None)        -> patched PL11_10/_20.A0 bytes (region loads; effect frame ids when ext)
    a0_patches(read, ext=None)    [(file, offset, bytes)] for the disc files PL11_10.A0 / PL11_20.A0
    english(arcade_paths, stock)  -> Ext or None (reason printed)
    Ext.apply(dsp) -> dsp with the new tiles / groups;  Ext.check(dsp) -> True when dsp already holds them
"""
import os, sys, struct
HERE = os.path.dirname(os.path.abspath(__file__))
GAME = os.path.abspath(os.path.join(HERE, "..", ".."))
ROOT = os.path.abspath(os.path.join(GAME, "..", ".."))

NORI = 0x11
A0_FILES = ("PL11_10.A0", "PL11_20.A0")
FTAB, FTAB_IDX = 0x800247dc, NORI + 4             # game file table (BCD MSF, size); SP_PLxx.DSP = entry xx + 4
LH_REGION = 0x87a8                                # lh reg,-0x7858(base): the region word 0x800787a8
SITES = [(0x29b8, 0x844387a8, "montage (bath tub)"), (0x52cc, 0x846287a8, "hyper text"),
         (0x46f4, 0x844687a8, "taunt balloon a"), (0x4754, 0x844687a8, "taunt balloon b")]
FX = 0x919c                                       # effect animation table (file offset): records u16 0, u16 dur|end, u32 frame id, u32 loop
MAP = [(0x433e, 0x14, 0x324aba, 0x324b4a), (0x436e, 0x20, 0x324ae0, 0x324b6c),
       (0x4398, 0x2c, 0x324b02, 0x324b8a), (0x43c8, 0x38, 0x324b28, 0x324bac), (0x43f2, 0x74, 0x321aa0, 0x321ac2)]
SEC1_STOCK = 18960                                # SP_PL11.DSP sec1 (no tail): the new groups start here
NTILES_STOCK = 1882


def addu0(word):
    """lh rt,off(base) -> addu rt,zero,zero"""
    assert word >> 26 == 0x21 and word & 0xffff == LH_REGION, hex(word)
    rt = (word >> 16) & 31
    return rt << 11 | 0x21


def a0_patch(a0, ext=None):
    a0 = bytearray(a0)
    for off, want, what in SITES:
        w, = struct.unpack_from("<I", a0, off)
        assert w == want, "norijp: PL11 +%x (%s) = %08x, not the stock region load" % (off, what, w)
        struct.pack_into("<I", a0, off, addu0(w))
    for g, rec, jp, us in MAP:
        z, dur, fid, loop = struct.unpack_from("<2HII", a0, FX + rec)
        assert (z, dur >> 15, fid, loop) == (0, 1, 0xffff0000 | g, rec), "norijp: effect record +%x not stock" % rec
        if ext:
            struct.pack_into("<I", a0, FX + rec + 4, 0xffff0000 | ext.newoff[g])
    return bytes(a0)


def a0_patches(read, ext=None):
    out = []
    for f in A0_FILES:
        a = read(f); b = a0_patch(a, ext)
        out += [(f, i, b[i:i + 4]) for i in range(0, len(a), 4) if a[i:i + 4] != b[i:i + 4]]
    return out


# ---------------------------------------------------------------------------------------------- English frames
class Ext:
    """new tiles (raw RLE streams, entry high bits) + new groups for SP_PL11.DSP"""
    def __init__(self, tiles, groups, newoff, desc):
        self.tiles = tiles          # [(rle bytes, entry high bits)]
        self.groups = groups        # sec1 bytes appended at SEC1_STOCK
        self.newoff = newoff        # {Japanese group: new group offset}
        self.desc = desc

    def apply(self, d):
        kind, o0, o1, o2, o3 = struct.unpack_from("<5I", d, 0)
        assert o0 == 0x14 and o2 - o1 == SEC1_STOCK and (o3 - o2) == 4 * NTILES_STOCK, "norijp: SP_PL11 layout not stock (%x %x %x)" % (o1, o2, o3)
        s0 = bytearray(d[o0:o1]); s1 = d[o1:o2]; s2 = bytearray(d[o2:o3]); s3 = d[o3:]
        s0 += bytes(-len(s0) % 2)
        for rle, hi in self.tiles:
            s2 += struct.pack("<I", len(s0) | hi)
            s0 += rle + bytes(-len(rle) % 2)
        s0 += bytes(-len(s0) % 4)
        s1 = s1 + self.groups
        offs = [0x14, 0x14 + len(s0), 0x14 + len(s0) + len(s1), 0x14 + len(s0) + len(s1) + len(s2)]
        return struct.pack("<5I", kind, *offs) + bytes(s0) + s1 + bytes(s2) + s3

    def check(self, d):
        """d (a built / restored SP_PL11.DSP) holds the new groups at their offsets, and the tiles they use decode to
        the same pixels as in apply(stock)"""
        kind, o0, o1, o2, o3 = struct.unpack_from("<5I", d, 0)
        return d[o1 + SEC1_STOCK:o1 + SEC1_STOCK + len(self.groups)] == self.groups and \
            (o3 - o2) // 4 >= NTILES_STOCK + len(self.tiles)


def _ctx(arcade):
    sys.path[:0] = [os.path.join(GAME, "tools", "ap"), os.path.join(ROOT, "tools", "ap"), os.path.join(ROOT, "tools"),
                    os.path.join(ROOT, "common", "dsp")]
    import numpy as np
    import build8, aplib
    prg, roms, desc = build8.read_arcade(list(arcade))
    gcache = os.path.join(GAME, "work", "ap", "gfx_%s.npy" % desc["13m"][:12])       # the same cache as build8.py
    if os.path.exists(gcache): G = np.load(gcache)
    else:
        G = aplib.gfx_decode(lambda r: roms[r]); os.makedirs(os.path.dirname(gcache), exist_ok=True); np.save(gcache, G)
    return aplib.Ctx(prg, G, None, chtab=0), desc


def english(arcade, stock, log=print, ctx=None):
    """arcade = [SET.zip, PARENT.zip ...] (or ctx = an aplib.Ctx of the set); stock = SP_PL11.DSP of the disc.
    -> Ext, or None when the set does not give the frames (the build keeps the Japanese balloon / text)"""
    sys.path[:0] = [os.path.join(GAME, "tools", "ap"), os.path.join(ROOT, "common", "dsp")]
    import numpy as np
    import build8, dsp as D
    try:
        if ctx is None: ctx, desc = _ctx(arcade)
        else: desc = {}
    except build8.Fail as e:
        log("norijp: arcade set not usable (%s): Japanese balloon / text kept" % e); return None
    n = D.DSP(stock); n.decode_all()
    if len(n.sec[1]) != SEC1_STOCK or len(n.tiles) != NTILES_STOCK:
        log("norijp: SP_PL11.DSP not the stock file: Japanese balloon / text kept"); return None
    gr = {off: (hdr, g) for off, hdr, g in n.groups()}
    # 1. the set's JP definitions = the disc's groups, part for part; the graphics bank from the block pixels
    votes = {}
    for g, rec, jp, us in MAP:
        if not (ctx.valid_def(jp) and ctx.valid_def(us)):
            log("norijp: arcade definitions %x / %x not found: Japanese balloon / text kept" % (jp, us)); return None
        ap = ctx.arc_parts(jp); hdr, parts = gr[g]
        if len(ap) != len(parts) or any((p.x, p.y, p.flags) != (x, y, lo & 0x7f) for p, (c, nx, ny, lo, x, y) in zip(parts, ap)):
            log("norijp: arcade definition %x does not match the disc's group %x: Japanese balloon / text kept" % (jp, g)); return None
        for p, (c, nx, ny, lo, x, y) in zip(parts, ap):
            t = n.tiles[p.tile]
            if (t.w, t.h) != (16 * (nx + 1), 16 * (ny + 1)): continue
            for bk in (0, 0x10000, 0x20000, 0x30000):
                if (D.tile_pixels(t) == ctx.block(c, nx, ny, bk)).all(): votes[bk] = votes.get(bk, 0) + 1
    nparts = sum(len(gr[g][1]) for g, r, j, u in MAP)
    bank = max(votes, key=votes.get) if votes else None
    if bank is None or votes[bank] < nparts - 2:
        log("norijp: arcade graphics do not match the disc's tiles (%s of %d parts): Japanese balloon / text kept" % (votes, nparts)); return None
    # 2. the US definitions -> tiles + groups
    tmap = {}
    for t in n.tiles: tmap.setdefault((t.wb, t.h, t.raw), t.idx)
    tiles = []; s1 = b""; newoff = {}
    for g, rec, jp, us in MAP:
        ap = ctx.arc_parts(us)
        blocks = [(nx + 1, ny + 1) for c, nx, ny, lo, x, y in ap]
        pk = build8.pack(blocks)
        assert pk, "norijp: no VRAM rectangle for %x" % us
        W, H, pos = pk
        parts = []
        for i, (c, nx, ny, lo, x, y) in enumerate(ap):
            px = ctx.block(c, nx, ny, bank); raw = build8.tile_bytes(px); key = (px.shape[1] // 2, px.shape[0], raw)
            if key not in tmap:
                tmap[key] = NTILES_STOCK + len(tiles)
                tiles.append((build8.rle_encode(raw), (key[0] // 8 - 1) << 24 | (key[1] // 16 - 1) << 28))
            parts.append(build8.enc_part(lo & 0x7f, tmap[key], pos[i][1] << 4 | pos[i][0], x, y))
        newoff[g] = SEC1_STOCK + len(s1)
        r = struct.pack("<H", len(ap)) + bytes([W, H, 0, 0]) + b"".join(parts)
        s1 += r                     # back to back, as the stock groups (any alignment)
    s1 += bytes(-len(s1) % 4)       # sec2 stays 4-aligned (a tail of < 6 bytes)
    assert NTILES_STOCK + len(tiles) < 4096 and SEC1_STOCK + len(s1) < 0x10000
    ext = Ext(tiles, s1, newoff, desc)
    log("norijp: English balloon / hyper text from the arcade set: %d new tiles (%d B RLE), %d groups (%d B), bank %x" % (
        len(tiles), sum(len(r) for r, h in tiles), len(MAP), len(s1), bank))
    return ext


def render(dsp_bytes, groups):
    """[(group offset, PIL image)] of SP_PL11 groups (tests / sheets)"""
    sys.path.insert(0, os.path.join(ROOT, "common", "dsp"))
    import dsp as D
    n = D.DSP(dsp_bytes); n.decode_all()
    gr = {off: g for off, hdr, g in n.groups()}
    return [(o, D.render_group(n, gr[o])) for o in groups]


if __name__ == "__main__":
    # python norijp.py SET.zip [PARENT.zip] [--sheet OUT.png]: build the frames from the user's set, render old / new
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    sheet = sys.argv[sys.argv.index("--sheet") + 1] if "--sheet" in sys.argv else None
    if sheet: args.remove(sheet)
    stock = open(os.path.join(GAME, "work", "dsp", "files", "SP_PL11.DSP"), "rb").read()
    ext = english(args, stock)
    if ext and sheet:
        sys.path.insert(0, os.path.join(ROOT, "common", "dsp")); import dsp as D
        d = ext.apply(stock)
        ims = [im for o, im in render(stock, [g for g, r, j, u in MAP])] + [im for o, im in render(d, [ext.newoff[g] for g, r, j, u in MAP])]
        D.sheet(ims, sheet, cols=5)
        print("sheet", sheet)
