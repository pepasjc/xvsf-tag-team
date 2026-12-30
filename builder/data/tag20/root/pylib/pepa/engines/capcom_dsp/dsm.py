"""DSM1: XVM1-class sprite codec for .DSP files (MSHvSF, MvC).  Same model as XVM1 (nsp_mid.py):
byte symbols, canonical Huffman (max 12 bits), table chosen by a clustered (high nibble of the previous byte,
byte above) context, 6-bit primary LUT + canonical fallback, copy-from-above / repeat runs, escape.
Differences from XVM1:
  * magic 'DSM1'; the model sits at the start of the PIXEL section (DSP sec0) and tile offsets stay relative to it
  * a tile stream starts with one BYTE = row width in bytes (1..255; MvC tiles have any width), then the
    MSB-first code bits starting at the next byte
  * the tile table (DSP sec2) is rewritten: offsets only (kind 6: bits 0-21, kind 8: u24)
Tiles in `rle` keep their original RLE streams, stored after the DSM1 part (size field at +4 covers only the DSM1
part, so the dispatch sends them to the game's RLE decoder) - the "mid/fat" tier mechanism of the XvSF .NSP codecs.

sec0 layout: +0 u32 'DSM1' +4 u32 size of the DSM1 part +8 u16 fallback-record offset +10 u16 K
             +12 u16 RUNS[32]  +76 u8 map[4096]  +4172 s16 lut[K][64]  fallback records  long-code lists  streams

    python -m pepa.engines.capcom_dsp.dsm encode GAME [ids hex..] [-k K]     -> <work>/dsp/dsm/<label>.DSP + stats.json
"""
import os, sys, struct, json, time
HERE = os.path.dirname(os.path.abspath(__file__))
from pepa.engines.capcom_dsp import paths as WP
os.environ.setdefault("NUMBA_CACHE_DIR", WP.nbcache())
from pepa.engines.capcom_dsp import dsp as D
from pepa.codec.sprite import dsm1
from pepa.engines.capcom_dsp import pixel_bank


def encode(x, K=64, pen=0, rle=(), passes=4):
    t0 = time.time()
    new, bank, stats = pixel_bank.encode(dsm1, x, rle, K=K, pen=pen, passes=passes)
    stats.update(tables=struct.unpack_from("<H", bank.data, 10)[0], dsm_part=len(bank.data),
                 raw=sum(t.n for t in x.tiles), secs=time.time() - t0)
    return new, stats


def verify(new, orig):
    return pixel_bank.verify(dsm1, new, orig)


def hot_tiles(game, label, x, cap):
    """tiles to keep as stock RLE: most decoded bytes per stored RLE byte first, until `cap` bytes of RLE streams
    (play volume from <work>/dsp/hot/<label>.json, hot.py).  -> set of tile indices, or None"""
    p = WP.work(game, "hot", label + ".json")
    if not cap or not os.path.exists(p): return None
    x.decode_all(); v = json.load(open(p))
    items = sorted(((vol / (x.tiles[int(k)].clen + 1), int(k)) for k, vol in v.items()), reverse=True)
    sel = set(); used = 0; seen = {}
    for r, k in items:
        t = x.tiles[k]; key = (t.off, t.clen)
        c = 0 if key in seen else t.clen + 1
        if used + c > cap: continue
        used += c; seen[key] = 1; sel.add(k)
    for t in x.tiles:                                  # every alias of a chosen stream too
        if (t.off, t.clen) in seen: sel.add(t.idx)
    return sel


def _job(a):
    game, cid, K, outdir = a[:4]; cap = a[4] if len(a) > 4 else 0
    b, base, label = D.char_dsp(game, cid)
    x = D.DSP(b, base)
    rle = hot_tiles(game, label, x, cap)
    if cap and rle is None: return dict(label=label, skipped=True)
    new, st = encode(x, K, rle=rle or ())
    assert verify(new, x) == 0
    st.update(new=len(new), id=cid, label=label)
    open(os.path.join(outdir, label + ".DSP"), "wb").write(new)
    return st


def main():
    a = WP.take_flags(sys.argv[1:])
    if len(a) < 2: sys.exit(__doc__)
    K = 64; cap = 0
    if "-k" in a: i = a.index("-k"); K = int(a[i + 1]); del a[i:i + 2]
    if "--hot" in a: i = a.index("--hot"); cap = int(a[i + 1]) * 1024; del a[i:i + 2]
    cmd, game = a[0], a[1]
    ids = [int(v, 16) for v in a[2:]] or D.char_ids(game)
    outdir = WP.work(game, "dsm" + ("_hot%d" % (cap // 1024) if cap else ""))
    os.makedirs(outdir, exist_ok=True)
    sp = os.path.join(outdir, "stats.json")
    if cmd == "encode":
        from multiprocessing import Pool
        stats = json.load(open(sp)) if os.path.exists(sp) else {}
        with Pool(min(8, len(ids))) as p:
            for st in p.imap_unordered(_job, [(game, c, K, outdir, cap) for c in ids]):
                if st.get("skipped"): continue
                stats[st["label"]] = st
                print("%s old %7d new %7d  pix %7d -> %7d (%.3f)  model %5d  rle tiles %d  %.0fs" % (st["label"], st["old"], st["new"], st["old_pix"],
                      st["new_pix"], st["new_pix"] / st["old_pix"], st["model"], st["rle_tiles"], st["secs"]), flush=True)
        json.dump(stats, open(sp, "w"), indent=1)


if __name__ == "__main__":
    main()
