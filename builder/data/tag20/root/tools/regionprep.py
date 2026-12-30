"""The first step of a region recipe (tools/recipe20.py): the disc the US recipe can work on.

    python tools/regionprep.py GAME REGION IMAGE        IMAGE: the user's disc of that region

Reads that disc and builder/data/src/us_GAME_REGION.json (tools/regionus.py), needs no US disc, and writes
    the game's disc image (recipe20.DISC)   the user's, with the US executable and the US code overlays at their places; the
                                            executable has this disc's file table (as tools/regiontree.py makes it)
    XV_PORT_ROOT                            the files of both sides, where tools/regiongame.py looks for them
    work/port/names.json                    MvC, MSHvSF: name -> place, size of the US code files on the image (tools/prep20.py)
assists() is the part of MvC's step "extract" that is not the same for both discs."""
import json
import os
import shutil
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, ".."))
SRC = os.path.join(ROOT, "builder", "data", "src")
sys.path[:0] = [p for p in (HERE, os.path.join(ROOT, "builder")) if p not in sys.path]
SMALL = 8 << 20                                                 # bigger files are films and music


def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f: f.write(data)


def write(f, lba, data, fix):
    """a file's data into the sectors of an open image"""
    for k in range((len(data) + 2047) // 2048):
        f.seek((lba + k) * 2352); s = bytearray(f.read(2352)); new = data[2048 * k:2048 * k + 2048].ljust(2048, b"\0")
        if s[24:2072] == new: continue
        s[24:2072] = new; fix(s); f.seek((lba + k) * 2352); f.write(s)


def files(game, region, tab, other, root):
    """the US code files made of the region's files (other(name) -> bytes) and what a build looks up, below `root` -> {name: US file}"""
    import regiongame as rg, regionus
    us = regionus.make(tab, other, regionus.STOCK.get(game, {})); tab = dict(tab, missing={n: f["none"] for n, f in tab["files"].items()})
    for k in regionus.KEPT: put(os.path.join(root, "work", "port", k + ".json"), json.dumps(tab.get(k)).encode())
    for n, b in us.items(): put(os.path.join(root, os.path.relpath(rg.US, rg.ROOT), *n.split("/")), b)
    put(os.path.join(root, os.path.relpath(rg.files(region), rg.ROOT), rg.exe(region)), other(rg.exe(region)))
    return us


def main(game, region, image):
    import mkdisc, recipe20, regiongame as rg, regionmap, regionus
    from xvb import cdrom
    disc = os.path.join(ROOT, *recipe20.DISC[game].split("/")); image = os.path.join(ROOT, *image.split("/")); os.makedirs(os.path.dirname(disc), exist_ok=True)
    d = cdrom.Disc(image); at = {n: (l, s) for n, l, s in d.walk()}; exname = rg.exe(region); other = {n: d.read(l, s) for n, (l, s) in at.items() if s <= SMALL}
    for n, b in other.items(): put(os.path.join(rg.files(region), *n.split("/")), b)
    with open(regionus.table(game, region)) as f: tab = json.load(f)
    us = files(game, region, tab, other.__getitem__, rg.ROOT)
    off = lambda a: a - regionmap.BASE + regionmap.HDR; exe = bytearray(us[rg.EXE_US]); n = 8 * rg.FTABLE_N
    o = off(regionmap.get(region).data(rg.FTABLE)[0]); exe[off(rg.FTABLE):off(rg.FTABLE) + n] = other[exname][o:o + n]
    new = {exname: bytes(exe)}; names = {rg.EXE_US: list(at[exname])}
    for f in us:
        if f in rg.CODE:                                        # (whole sectors: the build's code goes behind the US file's end)
            size = at[f][1] + 2047 & ~2047; assert len(us[f]) <= size, f
            new[f] = us[f].ljust(size, b"\0"); names[f.split("/")[-1]] = [at[f][0], len(us[f])]
        elif f.startswith("P/P4/"): new[f] = us[f][:at[f][1]].ljust(at[f][1], b"\0")
    shutil.copyfile(image, disc)
    with open(disc, "r+b") as f:
        for n, b in new.items(): write(f, at[n][0], b, mkdisc.fix_sector)
    if rg.FOLDER:
        put(os.path.join(ROOT, "work", "port", "names.json"), json.dumps(names).encode())
        put(os.path.join(ROOT, rg.FOLDER, "work", "lba_map_disc.json"), json.dumps(at).encode())
    voices = os.path.join(ROOT, rg.FOLDER, "tools", "snd", "arcvox_%s.json" % region)
    if os.path.isfile(voices): shutil.copyfile(voices, os.path.join(os.path.dirname(voices), "arcvox.json"))          # the voice matches of this disc's banks
    print("%s: %d files, %d with US code" % (region, len(at), len(new)))


def assists(region, disc):
    """games/mvc/tools/assist/daprep.py: the code of the assists, its relocation table, their sprites"""
    import regiongame as rg, regionmap
    sys.path.insert(0, os.path.join(ROOT, "games", "mvc", "tools", "assist")); import dareloc as D
    with open(os.path.join(SRC, "mvc_inputs.json")) as f: blob = next(e["blob"] for e in json.load(f) if e["path"].endswith("/assist/data/daprep.json"))
    with open(os.path.join(SRC, "inputs", blob)) as f: info = json.load(f)
    data = os.path.join(ROOT, "games", "mvc", "work", "assist", "data"); exe = disc_file(rg, region); table = regionmap.get(region).data(0x8006a7cc)[0]
    for a in range(0x16):
        f, g = disc["DA%02X_11.A0" % a], disc["DA%02X_21.A0" % a]; n, o, z, p, q = struct.unpack_from("<5I", f); assert n == 2 and f[p:] == g[p:], a
        r = D.Reloc(f[o:o + z], g[o:o + z]); tab = r.table(); assert not r.noise and not r.unpaired and D.apply_table(f[o:o + z], tab, D.A21 - D.A11) == g[o:o + z], a
        init, = struct.unpack_from("<I", exe, table + 4 * a - regionmap.BASE + regionmap.HDR); to = os.path.join(data, "DA%02X" % a); s, k = f[p:p + q], struct.unpack_from("<I", f, p + 8)[0]
        for name, b in (("code.bin", f[o:o + z]), ("reloc.bin", tab), ("rle.DSP", s), ("rle.pix", s[:k]), ("rle.tab", s[k:])): put(os.path.join(to, name), b)
        info["%02X" % a].update(code=z, words=r.n, reloc_bytes=len(tab), counts=r.counts(), forbidden=r.forbidden(), init_off=init - D.A11, id_word=struct.unpack_from("<I", f, o)[0],
                                dsp_off=p, dsp_size=q, ext_targets=len([1 for k, i, t in r.targets() if not D.A11 <= t < D.A11 + z]))
    put(os.path.join(data, "daprep.json"), json.dumps(info, indent=1).encode())
    print("%d assists" % len(info))


def disc_file(rg, region):
    with open(os.path.join(rg.files(region), rg.exe(region)), "rb") as f: return f.read()


if __name__ == "__main__": main(*sys.argv[1:4])
