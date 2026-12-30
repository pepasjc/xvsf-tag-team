"""(1.2) The endings of Mech-Zangief (0x14), Dark Sakura (0x15) and Shadow (0x16) as in the Japanese game, with English
text (mktag --endjp; games/mshvsf/docs/RESTORE12.md item 3, option B).

The US disc still holds the Japanese scenes and pictures (ENDING overlay code, SP_END1 sprites).  The US port reads the
region word 0x800787a8 (2 on the US disc) in the ending code and takes the generic one-picture path when it is not 0.
The global word stays 2: only the ending's own loads become `addu reg,zero,zero`.  Everything lives in END.ARC, the
file the game loads for the ending (whole, at ARC_RAM; ENDING.BIN is its entry 0 at +0x24 and is not loaded by itself:
the separate ENDING.BIN disc file stays stock):

    0x800971a0 / 0x80097218 / 0x800972b8  lh v0  scene init of 0x14 / 0x15 / 0x16 (table 0x800b23f0)
    0x80098418 / 0x80098568 / 0x80098690  lh v0  scene step of 0x14 / 0x15 / 0x16 (table 0x800b2458; step tables
                                                 0x800b2558 / 0x2568 / 0x2578, a step advances when the script scene ends)
    0x80096930                            lh v1  region 0 and char 0x15: no CAPCOM / MARVEL background (Dark Sakura's
                                                 black screen; the char test keeps every other ending on the background)
    (0x8009b974, the text window's palette, is global: left stock)

The three characters' text slots hold the US generic text (100 cells each) and their script list is the generic one-scene
list.  The Japanese endings have 12 text boxes (Mech-Zangief 5, Shadow 6, Dark Sakura 1 = 1,200 B) and the scene code
steps through 4 / 4 / 1 scenes.  Room: SP_END1 (END.ARC entry at +0x4b130, RAM 0x800df90c, slot 0 of the ending's
sprite table) is re-encoded in place: its NSTREAM largest tile streams become DSM1 (common/dsp/dsm.py, K tables; the
game's tile decoder is our dispatcher, which takes DSM1 sections in any slot), the other tiles keep their stock RLE
streams behind the DSM1 part.  The file shrinks; its tail up to the next END.ARC entry (fixed RAM 0x8013b698) is free and
holds the new text, scenes and scene lists.  The END.ARC directory and every other offset are unchanged.  The re-encode
is deterministic and verified tile by tile (output = the stock decoder's); it runs on the user's disc at build time.

    arc_patches(read) -> [("END.ARC", offset, bytes)]       (read(name) -> stock disc file)
    encode_end1(sp)   -> new SP_END1 bytes (len <= stock)
    TEXT, SCENES, SPEAKER tags: below
"""
import os, sys, struct, hashlib
HERE = os.path.dirname(os.path.abspath(__file__))
GAME = os.path.abspath(os.path.join(HERE, "..", ".."))
ROOT = os.path.abspath(os.path.join(GAME, "..", ".."))

ARC_RAM = 0x800947dc                       # END.ARC is loaded whole here
END_IN_ARC = 0x24                          # ENDING (overlay 0x80094800)
SP_IN_ARC, SP_LEN = 0x4b130, 376204        # SP_END1 (RAM 0x800df90c)
NEXT_IN_ARC = 0xa6ebc                      # END.ARC entry 4 (RAM 0x8013b698): the free tail ends here
SP_RAM = ARC_RAM + SP_IN_ARC
SP_SHA1 = "712c083ecb37266cc07381e8eb357a62fb060903"     # stock SP_END1 inside END.ARC (US SLUS-00793)
NEW_SHA1 = "57e44033c2e60c92ed666d345f1c6b4ff438eeff"     # the re-encoded file (deterministic; both encoders)
DSM3 = False
DSM5 = False
DSM2 = False                                             # (1.3 test, mktag --dsm2 sets it) the streams are coded DSM2, common/dsp/dsm2tier.py
K, NSTREAM = 8, 15                                       # DSM1 tables, largest tile streams coded DSM1 (4,080 B freed)
MZ, DS, SH = 0x14, 0x15, 0x16

LH_V0, LH_V1 = 0x844287a8, 0x844387a8      # lh v0 / v1,-0x7858(v0)
ADDU_V0, ADDU_V1 = 0x00001021, 0x00001821  # addu v0 / v1,zero,zero
SITES = [(0x800971a0, LH_V0, ADDU_V0, "init 0x14"), (0x80097218, LH_V0, ADDU_V0, "init 0x15"), (0x800972b8, LH_V0, ADDU_V0, "init 0x16"),
         (0x80098418, LH_V0, ADDU_V0, "step 0x14"), (0x80098568, LH_V0, ADDU_V0, "step 0x15"), (0x80098690, LH_V0, ADDU_V0, "step 0x16"),
         (0x80096930, LH_V1, ADDU_V1, "background (0x15)")]
TEXT_TAB, SCRIPT_TAB = 0x800b4da4, 0x800b2adc
STOCK_TEXT = {MZ: 0x800b4a84, DS: 0x800b4b4c, SH: 0x800b4c14}
STOCK_LIST = 0x800b2ad8                    # the generic list (one scene 0x800b2acc)

# speaker = name tag id (0 = narration, no tag): 13 "Zangief", 22 "Shadow", 35 "Kei", 38 "Bison" (the US tag; 14 says "Vega")
ZANGIEF, SHADOW, KEI, BISON, NARR = 13, 22, 35, 38, 0
# English text, translated from the Japanese arcade ending (RESTORE12.md drafts; lines <= 25 cells, centred)
TEXT = {
    MZ: [(ZANGIEF, "This is not the steel", "body I was looking for..."),
         (ZANGIEF, "All because I listened", "to that man..."),
         (ZANGIEF, "I can't go home", "like this..."),
         (ZANGIEF, "I will set out", "on a journey."),
         (ZANGIEF, "A journey to find a way", "back to my own body...")],
    SH: [(SHADOW, "Blast! My battery's dead!", "I... can't move...!"),
         (BISON, "Ha ha! Found you, Shadow!", "No one escapes Shadaloo!"),
         (BISON, "I'll rebuild what's left", "of you as my loyal slave!"),
         (SHADOW, "Stop!!", "Noooo!!"),
         (NARR, "Caught by Shadaloo again,", "Shadow is remodelled."),
         (NARR, "Does he have a tomorrow?", "")],
    DS: [(KEI, "Waaait!", "Sakuraaa!")],
}
# scenes (one per picture step of the scene code): [(frames, page)]; the last list entry repeats (unused slots)
SCENES = {
    MZ: [[(240, 0)], [(240, 1)], [(240, 2), (240, 3)], [(360, 4)]],             # crouching / Bison + MZ / crouching / black
    SH: [[(300, 0)], [(300, 1), (300, 2)], [(240, 3)], [(300, 4), (480, 5)]],   # Shadow / Bison / Stop / remodelled + fire
    DS: [[(300, 0)], [(300, 0)]],          # Kei runs after them; scene 1 only if the flag +0x10 is set (never seen): same box
}
NLIST = 4
GLYPH = {"!": 0x120, "?": 0x121, "-": 0x12a, ".": 0x184, ",": 0x185, "'": 0x187}


def _cells(s):
    out = []
    for ch in s:
        if ch == " ": out.append(0x20)
        elif "A" <= ch <= "Z": out.append(0x100 | (ord(ch) - 1))
        elif "a" <= ch <= "z": out.append(0x100 | ord(ch))
        else: out.append(GLYPH[ch])
    return out


def page(a, b):
    cells = []
    for line in (a, b):
        assert len(line) <= 25, "ending line longer than 25 cells: %r" % line
        cells += _cells(line.center(25))
    return struct.pack("<50H", *cells)


def tail(base):
    """the data in the freed tail at RAM `base` -> (bytes, {char: (text ptr, list ptr)})"""
    out = bytearray(); ptr = {}
    for c in (MZ, SH, DS):
        ptr[c] = [base + len(out)]
        for spk, a, b in TEXT[c]: out += page(a, b)
    for c in (MZ, SH, DS):
        sc = []
        for s in SCENES[c]:
            sc.append(base + len(out))
            for frames, pg in s:
                assert pg < len(TEXT[c])
                out += struct.pack("<HBB", frames, TEXT[c][pg][0], pg)
            out += struct.pack("<HH", 0xffff, 0)
        sc += [sc[-1]] * (NLIST - len(sc))
        ptr[c].append(base + len(out)); out += struct.pack("<%dI" % NLIST, *sc)
    return bytes(out), {c: tuple(v) for c, v in ptr.items()}


# ----------------------------------------------------------------------------------------------- SP_END1 re-encode
def _backend():
    """(DSP class, encode, verify): pepa's DSM5 codec with --dsm5, else common/dsp"""
    if DSM5:
        from pepa.codec.sprite.dsm5 import v5
        from pepa.engines.capcom_dsp import dsp as D, dsm_pixels
        def enc(x, rle):
            data, _ = dsm_pixels.encode(v5, x, rle=rle, weight=0)
            assert not dsm_pixels.verify(v5, data, x) and not any(t.wb % 8 for t in x.tiles)
            return data
        def streams(x):
            x.decode_all()
            return [(t.idx, t.off, t.clen) for t in x.tiles]
        return D.DSP, enc, streams
    if DSM3:
        from pepa.codec.sprite.dsm import v3
        from pepa.engines.capcom_dsp import dsp as D, dsm_pixels
        def enc(x, rle):
            data, _ = dsm_pixels.encode(v3, x, (4, 6, 8, 12, 16), (0, 4, 8), rle=rle)
            assert not dsm_pixels.verify(v3, data, x)
            return data
        def streams(x):
            x.decode_all()
            return [(t.idx, t.off, t.clen) for t in x.tiles]
        return D.DSP, enc, streams
    if DSM2:
        p = os.path.join(ROOT, "common", "dsp")
        if p not in sys.path: sys.path.insert(0, p)
        import dsp as D, dsm2tier as dsm2
        def enc(x, rle):
            new, st = dsm2.encode(x, (4, 6, 8, 12, 16), (0, 4, 8), rle=rle)
            assert dsm2.verify(new, D.DSP(x.d)) == 0, "SP_END1 DSM2 re-encode: tile mismatch"
            return new
        def streams(x):
            x.decode_all(); return [(t.idx, t.off, t.clen) for t in x.tiles]
        return D.DSP, enc, streams
    p = os.path.join(ROOT, "common", "dsp")
    if p not in sys.path: sys.path.insert(0, p)
    import dsp as D, dsm
    def enc(x, rle):
        new, st = dsm.encode(x, K, rle=rle)
        assert dsm.verify(new, D.DSP(x.d)) == 0, "SP_END1 DSM1 re-encode: tile mismatch"
        return new
    def streams(x):
        x.decode_all(); return [(t.idx, t.off, t.clen) for t in x.tiles]
    return D.DSP, enc, streams


def encode_end1(sp):
    assert len(sp) == SP_LEN and hashlib.sha1(sp).hexdigest() == SP_SHA1, "SP_END1 in END.ARC is not the stock file"
    DSP, enc, streams = _backend()
    st = streams(DSP(sp))
    keys = []
    for i, off, clen in sorted(st, key=lambda t: (-t[2], t[0])):
        if (off, clen) not in keys: keys.append((off, clen))
        if len(keys) == NSTREAM: break
    keys = set(keys)
    rle = [i for i, off, clen in st if (off, clen) not in keys]
    new = enc(DSP(sp), rle)
    assert len(new) <= SP_LEN and len(new) % 4 == 0
    if NEW_SHA1 and not (DSM2 or DSM3 or DSM5): assert hashlib.sha1(new).hexdigest() == NEW_SHA1, "SP_END1 re-encode not reproducible: %s" % hashlib.sha1(new).hexdigest()
    return new


# ----------------------------------------------------------------------------------------------- patches
def arc_patches(read):
    """[("END.ARC", offset, bytes)]: the code words, the text / script tables, SP_END1 re-encoded + the freed tail"""
    arc = read("END.ARC")
    o = lambda a: a - ARC_RAM
    u32 = lambda a: struct.unpack_from("<I", arc, o(a))[0]
    assert o(0x80094800) == END_IN_ARC and SP_IN_ARC + SP_LEN == NEXT_IN_ARC
    for a, old, new, what in SITES:
        assert u32(a) == old, "endjp: %s word at %08x = %08x" % (what, a, u32(a))
    for c in (MZ, DS, SH):
        assert u32(SCRIPT_TAB + 4 * c) == STOCK_LIST and u32(TEXT_TAB + 4 * c) == STOCK_TEXT[c], "endjp: tables of %02x not stock" % c
    if os.environ.get("ENDJP_REF"):        # timing reference only (never a release): same code / scenes, SP_END1 stock RLE
        return ref_patches(arc, o)
    sp = encode_end1(arc[SP_IN_ARC:SP_IN_ARC + SP_LEN])
    base = SP_RAM + len(sp)
    data, ptr = tail(base)
    assert len(sp) + len(data) <= SP_LEN, "endjp: text + scenes %d B > freed %d B" % (len(data), SP_LEN - len(sp))
    out = [("END.ARC", SP_IN_ARC, sp + data + bytes(SP_LEN - len(sp) - len(data)))]
    out += [("END.ARC", o(a), struct.pack("<I", new)) for a, old, new, what in SITES]
    for c in (MZ, DS, SH):
        out += [("END.ARC", o(TEXT_TAB + 4 * c), struct.pack("<I", ptr[c][0])), ("END.ARC", o(SCRIPT_TAB + 4 * c), struct.pack("<I", ptr[c][1]))]
    info = dict(sp_new=len(sp), freed=SP_LEN - len(sp), tail=(base, base + len(data)), free_end=SP_RAM + SP_LEN, ptr=ptr)
    return out, info


REF_TEXT = 0x800b2b44                      # (ENDJP_REF) the first text slot: 600 B of valid cells for every page used


def ref_patches(arc, o):
    """ENDJP_REF=1 (decode-timing reference, tools/gameplay/test/endtime.py): the same code words and scenes, SP_END1 left
    stock; the scenes go into the three unused stock text slots and the text pointers to REF_TEXT (other characters' lines:
    the boxes show the wrong words, the cell count is the same)"""
    base = STOCK_TEXT[MZ]
    n = sum(len(TEXT[c]) for c in (MZ, SH, DS)) * 100
    data, ptr = tail(base - n)             # (laid out as if the text were before: the scenes land at base)
    scenes = data[n:]
    assert len(scenes) <= 600
    out = [("END.ARC", o(base), scenes)]
    out += [("END.ARC", o(a), struct.pack("<I", new)) for a, old, new, what in SITES]
    for c in (MZ, DS, SH):
        out += [("END.ARC", o(TEXT_TAB + 4 * c), struct.pack("<I", REF_TEXT)), ("END.ARC", o(SCRIPT_TAB + 4 * c), struct.pack("<I", ptr[c][1]))]
    return out, dict(sp_new=SP_LEN, freed=0, tail=(base, base + len(scenes)), free_end=base + 600, ptr=ptr, ref=True)


if __name__ == "__main__":                 # python endjp.py [END.ARC]: encode + print (no disc written)
    p = sys.argv[1] if len(sys.argv) > 1 else os.path.join(GAME, "work", "restore", "END.ARC")
    a = open(p, "rb").read()
    print("SP_END1 sha1", hashlib.sha1(a[SP_IN_ARC:SP_IN_ARC + SP_LEN]).hexdigest())
    pt, info = arc_patches(lambda n: a)
    print(info, "new sha1", hashlib.sha1(pt[0][2][:info["sp_new"]]).hexdigest())
