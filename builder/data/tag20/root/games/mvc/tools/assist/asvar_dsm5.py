"""Assist pixel files in DSM5 (mktag --dsm5): dsm5 in RAM, dsm5s with its tile streams in sound RAM.

dsm5s = [header + model][streams too long for one fetch][pad to 8][every other stream, 8-aligned]: the loader keeps the first part in RAM, uploads the rest
and turns the tile entries into store proxies (tagload.c as_cut), as asvar.py does for the older codecs.
    python asvar_dsm5.py  -> work/assist/data/DAxx/dsm5[s].pix / .tab, data/asvar_dsm5.json, data/asvar_dsm5s.json"""
import json
from pathlib import Path
import struct
import sys

GAME = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(GAME.parents[1] / "common" / "dsp"))
import sprite5  # noqa: E402
from pepa.engines.capcom_dsp import dsp  # noqa: E402

DATA = GAME / "work/assist/data"
MAXSTREAM = 2040


def store(data):
    """-> file with all streams behind the model, bytes that stay in RAM, bytes in sound RAM"""
    x = dsp.DSP(data)
    sec = x.sec[0]
    end = struct.unpack_from("<I", sec, 4)[0]
    starts = sorted({t.off for t in x.tiles})
    assert sec[:4] == sprite5.MAGIC and starts[-1] < end
    spans = list(zip(starts, starts[1:] + [end]))
    new = bytearray(sec[:starts[0]])
    at = {}
    for a, b in spans:                    # too long for one fetch: these stay in RAM
        if b - a > MAXSTREAM:
            at[a] = len(new)
            new += sec[a:b]
    new += bytes(-len(new) % 8)
    keep = len(new)
    for a, b in spans:
        if a in at:
            continue
        at[a] = len(new)
        new += sec[a:b]
        new += bytes(-len(new) % 8)
    struct.pack_into("<I", new, 4, len(new))
    return dsp.assemble(x, bytes(new), {t.idx: at[t.off] for t in x.tiles}), keep, len(new) - keep


def write(folder, name, data, **more):
    _, _, o1, o2, o3 = struct.unpack_from("<5I", data)
    (folder / (name + ".pix")).write_bytes(data[:o1])
    (folder / (name + ".tab")).write_bytes(data[o1:] + bytes(-(len(data) - o1) % 4))
    return dict(pix=o1, sec1=o2 - o1, sec2=o3 - o2, sec3=len(data) - o3, **more)


def main():
    from pepa.codec.sprite.dsm5 import v5
    from pepa.engines.capcom_dsp import dsm_pixels
    rep = {"dsm5": {}, "dsm5s": {}}
    for a in range(0x16):
        folder = DATA / f"DA{a:02X}"
        stock = (folder / "rle.DSP").read_bytes()
        data = sprite5.solo(stock, GAME / "work/assist", tables=(12, 8, 16, 24, 32))
        rep["dsm5"][f"{a:02X}"] = write(folder, "dsm5", data)
        out, keep, spu = store(data)
        assert not dsm_pixels.verify(v5, out, dsp.DSP(stock)), a
        rep["dsm5s"][f"{a:02X}"] = write(folder, "dsm5s", out, ram=0x14 + keep, spu=spu)
        print(f"DA{a:02X} pixels {len(data)}, in sound RAM: keeps {0x14 + keep}, moves {spu}", flush=True)
    for name, r in rep.items():
        (DATA / f"asvar_{name}.json").write_text(json.dumps(r, indent=1))


if __name__ == "__main__":
    main()
