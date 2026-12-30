"""DSX: DSH1 files with a 4-bit lookup table per Huffman table.  Same magic 'DSH1' and dispatch route; the classes field
(+8) gets bit 15 set.  Decoder dsxdec.S decodes BOTH formats (plain DSH1 bit-serially from level 1 with a
16-bit refill, DSX via the LUT), so one build can mix DSH1 and DSX tiers (mktag.py tier names dsx*).

Model layout:  +0 'DSH1' +4 size +8 classes +10 tables T  +12 tofs[T]  LUT array 16 * T  map1[4096]  map2[16 * classes]
records.  LUT of table t at map1 - 16 * (t + 1) (entry for the next 4 code bits: symbol | (length - 1) << 6 for codes
of <= 4 bits, 0xff = longer); record = K4 S4 cnt[12] .. cnt[1] symbols[nsym] (tofs[t] -> symbols), K4 = sum cnt[k]
<< (4 - k), S4 = sum cnt[k] (k <= 4).  map1 / map2 / the tile streams are unchanged; everything after the model moves
by delta (a multiple of 4): the +4 size field and every tile offset (sec2) are rewritten.
Decoder output is byte-identical (dsmtest.py mvc dsh with DSH_SRC=dsxdec.S DSMDIR=<converted dir>).

    python -m pepa.engines.capcom_dsp.dsx conv GAME SRCDIR DSTDIR [ids..]     e.g. conv mvc work/dsp/dsh work/dsp/dsx
                                                       (directories relative to paths.root(), or absolute)
    python -m pepa.engines.capcom_dsp.dsx verify GAME SRCDIR DSTDIR [ids..]   LUT decoder on DSTDIR vs DSH1 decoder on SRCDIR (unicorn, dsmtest)
    python -m pepa.engines.capcom_dsp.dsx plain GAME SRCDIR [ids..]           dsxdec.S vs dshdec.S on plain DSH1 files
    python -m pepa.engines.capcom_dsp.dsx build [GAME]                        <work>/dsp/dsx/dsxdec.bin
"""
import os, sys, glob, json
HERE = os.path.dirname(os.path.abspath(__file__))
from pepa.engines.capcom_dsp import paths as WP
from pepa.engines.capcom_dsp import dsp as D

from pepa.codec.sprite import dsx


def convert(data):
    """DSH1 DSP bytes (kind 8 or 6) -> DSX bytes"""
    x = D.DSP(data)
    sec0, delta = dsx.expand(x.sec[0], offsets=(t.off for t in x.tiles))
    offs = {t.idx: t.off + delta for t in x.tiles}
    out = D.assemble(x, sec0, offs)
    y = D.DSP(out)
    assert y.sec[1] == x.sec[1] and y.sec[3] == x.sec[3]
    return out, delta


def conv_dir(game, src, dst, ids=None):
    src = src if os.path.isabs(src) else os.path.join(WP.root(), src)
    dst = dst if os.path.isabs(dst) else os.path.join(WP.root(), dst)
    os.makedirs(dst, exist_ok=True)
    st = {}
    for f in sorted(glob.glob(os.path.join(src, "PL*_10.DSP"))):
        l = os.path.basename(f)[:-4]
        if ids and int(l[2:4], 16) not in ids: continue
        out, delta = convert(open(f, "rb").read())
        open(os.path.join(dst, l + ".DSP"), "wb").write(out)
        st[l] = dict(delta=delta, size=len(out))
        print("%s %s +%d B" % (os.path.basename(dst), l, delta), flush=True)
    json.dump(st, open(os.path.join(dst, "dsx.json"), "w"), indent=1)
    return st


def verify_dir(game, src, dst, ids=None):
    """every tile: the LUT decoder (dsxdec.S) on the converted file vs the DSH1 decoder (dshdec.S) on the source file,
    output + 64 bytes (dsmtest Run harness, unicorn) -> mismatches"""
    os.environ.setdefault("DSA_AT", "0x801fd900")
    from pepa.engines.capcom_dsp import dsmtest as T
    src = src if os.path.isabs(src) else os.path.join(WP.root(), src)
    dst = dst if os.path.isabs(dst) else os.path.join(WP.root(), dst)
    os.environ["DSH_SRC"] = "dshdec.S"; old = T.Run(game, True)
    os.environ["DSH_SRC"] = "dsxdec.S"; new = T.Run(game, True)
    tot = bad = 0
    for f in sorted(glob.glob(os.path.join(src, "PL*_10.DSP"))):
        l = os.path.basename(f)[:-4]
        if ids and int(l[2:4], 16) not in ids: continue
        a, b = open(f, "rb").read(), open(os.path.join(dst, l + ".DSP"), "rb").read()
        x, y = D.DSP(a), D.DSP(b)
        b0 = old.load(a); b1 = new.load(b); nb = 0
        for t, u in zip(x.tiles, y.tiles):
            assert (t.wb, t.h, t.flag) == (u.wb, u.h, u.flag)
            nb += 1; bad += old.call(b0 + t.off, t.n) != new.call(b1 + u.off, t.n)
        tot += nb
        print("%s %s tiles %5d mismatching so far %d" % (os.path.basename(dst), l, nb, bad), flush=True)
    print("TOTAL %s tiles %d mismatching %d" % (dst, tot, bad))
    return bad


def verify_plain(game, src, ids=None):
    """plain DSH1 files: dsxdec.S vs dshdec.S on the same file, every tile, output + 64 bytes -> mismatches"""
    os.environ.setdefault("DSA_AT", "0x801fd900")
    from pepa.engines.capcom_dsp import dsmtest as T
    src = src if os.path.isabs(src) else os.path.join(WP.root(), src)
    os.environ["DSH_SRC"] = "dshdec.S"; old = T.Run(game, True)
    os.environ["DSH_SRC"] = "dsxdec.S"; new = T.Run(game, True)
    tot = bad = 0
    for f in sorted(glob.glob(os.path.join(src, "PL*_10.DSP"))):
        l = os.path.basename(f)[:-4]
        if ids and int(l[2:4], 16) not in ids: continue
        a = open(f, "rb").read(); x = D.DSP(a)
        b0 = old.load(a); b1 = new.load(a); nb = 0
        for t in x.tiles:
            nb += 1; bad += old.call(b0 + t.off, t.n) != new.call(b1 + t.off, t.n)
        tot += nb
    print("TOTAL plain %s tiles %d mismatching %d" % (src, tot, bad))
    return bad


def build(game="mvc", addr=0x801fd400):
    """<work>/dsp/dsx/dsxdec.bin (position-independent; checked at two link addresses)"""
    os.environ["DSH_SRC"] = "dsxdec.S"
    from pepa.engines.capcom_dsp import dsh as H
    a, _ = H.decoder(game, addr); b, _ = H.decoder(game, addr + 0x1000)
    assert a == b, "dsxdec.S is not position-independent"
    p = WP.work(game, "dsx"); os.makedirs(p, exist_ok=True)
    open(os.path.join(p, "dsxdec.bin"), "wb").write(a)
    print("dsxdec.bin %d bytes" % len(a))
    return a


def main():
    sys.argv[1:] = WP.take_flags(sys.argv[1:])
    if len(sys.argv) < 2: sys.exit(__doc__)
    if sys.argv[1] == "conv":
        conv_dir(sys.argv[2], sys.argv[3], sys.argv[4], [int(v, 16) for v in sys.argv[5:]] or None)
    if sys.argv[1] == "verify":
        sys.exit(1 if verify_dir(sys.argv[2], sys.argv[3], sys.argv[4], [int(v, 16) for v in sys.argv[5:]] or None) else 0)
    if sys.argv[1] == "plain":
        sys.exit(1 if verify_plain(sys.argv[2], sys.argv[3], [int(v, 16) for v in sys.argv[4:]] or None) else 0)
    if sys.argv[1] == "build":
        build(*(sys.argv[2:3] or ["mvc"]))


if __name__ == "__main__":
    main()
