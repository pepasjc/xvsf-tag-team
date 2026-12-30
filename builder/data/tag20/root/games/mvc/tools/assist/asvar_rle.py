"""Assist RLE tier with its tile streams in SPU RAM (asdip lead, rc4.6 --asrle): the stock RLE kind-8 DSP re-ordered
like asvar.py's DSH / DSX variants: sec0 = [streams too long for one fetch (> MAXSTREAM), kept in RAM][pad to 8]
[every other stream, 8-aligned, each followed by >= 4 spare bytes (the RLE decoder reads a control byte / an unaligned
word past the end of a stream: the fetched 64-byte blocks must cover those bytes)].  The loader keeps the header +
the long streams in RAM (keep bytes), uploads the rest to SPU and turns every tile entry of the SPU part into a store
proxy (tagload.c as_cut, front-end owner with section bit 0 set = RLE: the front end jumps to the game's RLE decoder
instead of the DSH / DSX one).  Proof: every tile decodes (Python RLE model) to the stock pixels from the new file, and
from its stream bytes alone (stream + 4 spare zero bytes = what a fetch delivers at worst); every SPU stream <= 2040 B.
    python asvar_rle.py  -> games/mvc/work/assist/data/DAxx/rles.pix / rles.tab + data/asvar_rle.json"""
import os, sys, struct, json
HERE = os.path.dirname(os.path.abspath(__file__)); GAME = os.path.abspath(os.path.join(HERE, "..", ".."))
ROOT = os.path.abspath(os.path.join(GAME, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "common", "dsp"))
import dsp as D, dsm as DM
DATA = os.path.join(GAME, "work", "assist", "data")
MAXSTREAM = 2040
SPARE = 4


def variant(dsp):
    y = D.DSP(dsp); y.decode_all()
    assert y.kind == 8, y.kind
    s0 = y.sec[0]
    st = {}
    for t in y.tiles:
        if t.n: st[t.off] = max(st.get(t.off, 0), t.clen)
    lng = sorted(o for o, L in st.items() if L + SPARE > MAXSTREAM)
    new = bytearray(); noff = {}
    for o in lng: noff[o] = len(new); new += s0[o:o + st[o]]; new += bytes(-len(new) % 8)
    new += bytes(-len(new) % 8); cs = len(new)
    for o in sorted(st):
        if o in noff: continue
        noff[o] = len(new); new += s0[o:o + st[o]]; new += bytes(SPARE); new += bytes(-len(new) % 8)
    offs = {}
    for t in y.tiles: offs[t.idx] = noff[t.off] if t.n else 0
    out = DM.assemble(y, bytes(new), offs)
    yn = D.DSP(out); n0 = yn.sec[0]
    for u, t in zip(yn.tiles, y.tiles):
        if not t.n: continue
        assert (u.wb, u.h) == (t.wb, t.h)
        assert D.rle_decode(n0, u.off, t.n)[0] == t.raw, ("tile", t.idx)
        L = st[t.off]
        alone = bytes(n0[u.off:u.off + L]) + bytes(SPARE)
        assert D.rle_decode(alone, 0, t.n)[0] == t.raw, ("stream alone", t.idx)
        if u.off >= cs:
            nxt = min([v for v in noff.values() if v > u.off] + [len(new)])
            assert nxt - u.off >= L + SPARE and nxt - u.off <= MAXSTREAM + 8, (t.idx, nxt - u.off, L)
    mx = max((L for o, L in st.items() if o not in lng), default=0)
    return out, cs, len(new) - cs, mx, len(y.tiles), len(lng)


def main():
    rep = {}
    for a in range(0x16):
        d = os.path.join(DATA, "DA%02X" % a)
        src = open(os.path.join(d, "rle.DSP"), "rb").read()
        out, cs, m, mx, nt, nl = variant(src)
        k, o0, o1, o2, o3 = struct.unpack_from("<5I", out)
        pix, tab = out[:o1], out[o1:] + bytes(-(len(out) - o1) % 4)
        ref = open(os.path.join(d, "rle.tab"), "rb").read()
        assert len(tab) == len(ref), (a, len(tab), len(ref))
        r0 = D.DSP(src)
        assert out[o1:o2] == src[struct.unpack_from("<I", src, 8)[0]:struct.unpack_from("<I", src, 12)[0]], "sec1 changed"
        open(os.path.join(d, "rles.pix"), "wb").write(pix); open(os.path.join(d, "rles.tab"), "wb").write(tab)
        rep["%02X" % a] = dict(pix=len(pix), ram=0x14 + cs, spu=m, maxstream=mx, tiles=nt, long=nl, sec1=o2 - o1, sec2=o3 - o2, sec3=len(out) - o3)
        print("DA%02X pix %6d -> RAM %5d (header + %d long streams) + SPU %6d, max stream %4d, tiles %d" % (a, len(pix), 0x14 + cs, nl, m, mx, nt))
    json.dump(rep, open(os.path.join(DATA, "asvar_rle.json"), "w"), indent=1)
    print("ASVAR_RLE OK", "RAM sum %d, SPU sum %d" % (sum(r["ram"] for r in rep.values()), sum(r["spu"] for r in rep.values())))


if __name__ == "__main__":
    main()
