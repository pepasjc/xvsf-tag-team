"""Prepare and verify the DSM5 sprite files of a DSP game (mvc, mshvsf).

    python common/dsp/sprite5tiers.py mvc [--fx] [--weights 0,1] [--workers N]
    python common/dsp/sprite5tiers.py mshvsf --hot     # dsm5 and dsm5_hot16/32/64: the most decoded KB stay RLE

Files go to <work>/dsp[/fx]/dsm5 (weight 0) and dsm5wN. A higher weight is larger and decodes faster."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import struct

from pepa.core import config
from pepa.codec.sprite.dsm5 import v5
from pepa.engines.capcom_dsp import dsp, dsm, dsm_pixels, paths


def convert(job):
    game, cid, fx, weight, hot = job
    b, start, label = dsp.char_dsp(game, cid)
    root = Path(paths.work(game))
    if fx:
        src = Path(config.get("MVC_FXTREE")) / "games/mvc/work/dsp/files" / (label + ".A0")
        root = root / "fx"
        if not src.exists():
            return label, "stock"
        b = src.read_bytes()
        start = struct.unpack_from("<I", b, 12)[0]
    x = dsp.DSP(b, start)
    rle = dsm.hot_tiles(game, label, x, hot * 1024) if hot else ()
    if rle is None:
        return label, hot, "no play data"
    if game == "mshvsf" and any(t.wb % 8 for t in x.tiles):
        raise ValueError(f"{label}: the decoder in the executable needs rows of a multiple of 8 bytes")
    result, stats = dsm_pixels.encode(v5, x, rle=rle, weight=weight)
    if dsm_pixels.verify(v5, result, x):
        raise ValueError(f"{label} pixels")
    folder = root / ("dsm5" + (f"w{weight}" if weight else "") + (f"_hot{hot}" if hot else ""))
    folder.mkdir(parents=True, exist_ok=True)
    (folder / (label + ".DSP")).write_bytes(result)
    return label, weight, hot, stats["new_pix"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", choices=["mvc", "mshvsf"])
    parser.add_argument("--fx", action="store_true")
    parser.add_argument("--weights", default="0,1")
    parser.add_argument("--hot", action="store_true")
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    kinds = [(0, h) for h in (0, 16, 32, 64)] if args.hot else [(int(w), 0) for w in args.weights.split(",")]
    todo = [(args.game, c, args.fx, w, h) for c in dsp.char_ids(args.game) for w, h in kinds]
    with ProcessPoolExecutor(args.workers) as pool:
        for job in pool.map(convert, todo):
            print(*job, flush=True)
