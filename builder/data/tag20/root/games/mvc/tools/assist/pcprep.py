"""Second fighters as the original disc has them (TAG OFF), prepared for the tag loader.

The disc loads the partner of a two-fighter team from a cut-down file: DAT/PLxx_11.A0 (side 1) / PLxx_21.A0 (side 2) with
code, a kind-6 set and a sound bank, and DAT/SP_xxX_0.DSP with his sprites.  tagload.c places him like a special partner,
next to the arcade frames of the fighters on point.  Peter Parker's two other costumes have files of their own (17, 18).

Stock loader 0x8002b1ec (character, slot 2 / 3):
    PLxx_s1.A0 to SLOT[slot] - 0x1c (u32 3, (offset, size) x 3 in front of the code -> code base = SLOT[slot])
    section 3 = sound bank of slot + 1;  init: jalr INIT[c] + d, a0 = d = code base - 0x8014e500
    section 2 = kind-6 set of slot + 4;  SP_xxX = sprites of the slot

    python pcprep.py [--workers N] -> work/assist/data/PCxx/{code.bin, set.bin, bank.bin, <tier>.pix, <tier>.tab} + pcprep.json
Tier rec: every tile a fast record (common/dsp/fxrec.py), as large as the disc's file and decoded in three quarters of its
time.
Checks: side 2's code is side 1's moved by the slots' distance, both sides have the same set, bank and sprites, and every
tile of the DSM5 and record files decodes to the disc's pixels."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent
GAME = HERE.parents[1]
sys.path[:0] = [str(HERE), str(GAME.parents[1] / "common" / "dsp"), str(GAME.parents[1] / "tools")]
import dareloc  # noqa: E402
import asvar_dsm5  # noqa: E402

DATA = GAME / "work/assist/data"
IDS = [c for c in range(1, 0x19) if c != 0x11]              # (Onslaught has no partner)
P1, P2 = 0x~~~~~~~~, 0x~~~~~~~~                             # the partners' slots
INIT = 0x8006a768


def prepare(job):
    import fxrec
    import sprite5
    from pepa.codec.sprite.dsm5 import v5
    from pepa.engines.capcom_dsp import dsp, dsm_pixels
    c, one, two, stock, init = job
    head = struct.unpack_from("<7I", one)
    assert head[0] == 3 and head[1] == 28 and len(one) == len(two) and one[:28] == two[:28]
    (_, n), (o6, n6), (ob, nb) = zip(head[1::2], head[2::2])
    assert one[o6:] == two[o6:], "the set or the bank differs between the sides"
    code = one[28:28 + n]
    r = dareloc.Reloc(code, two[28:28 + n], P1, P2)
    table = r.table()
    assert not r.noise and not r.unpaired and dareloc.apply_table(code, table, P2 - P1) == two[28:28 + n]
    folder = DATA / f"PC{c:02X}"
    folder.mkdir(parents=True, exist_ok=True)
    six = one[o6:o6 + n6]
    six += bytes(-len(six) % 4)
    (folder / "code.bin").write_bytes(code + table)
    (folder / "set.bin").write_bytes(six)
    (folder / "bank.bin").write_bytes(one[ob:ob + nb])
    out = dict(code=n, table=len(table), set=n6, bank=nb, init=init - P1, forbidden=r.forbidden(), tiers={})
    out["tiers"]["rle"] = asvar_dsm5.write(folder, "rle", stock)
    data = sprite5.solo(stock, GAME / "work/assist", tables=(12, 8, 16, 24, 32))
    out["tiers"]["dsm5"] = asvar_dsm5.write(folder, "dsm5", data)
    x = dsp.DSP(stock)
    x.decode_all()
    out["tiers"]["rec"] = asvar_dsm5.write(folder, "rec", fxrec.only(x))
    data, keep, spu = asvar_dsm5.store(data)
    assert not dsm_pixels.verify(v5, data, dsp.DSP(stock)), c
    out["tiers"]["dsm5s"] = asvar_dsm5.write(folder, "dsm5s", data, ram=0x14 + keep, spu=spu)
    return c, out


def main():
    from iso import Disc
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--workers", type=int, default=2)
    a = ap.parse_args()
    disc = Disc(str(GAME / "disc/mvc.bin"))
    files = {f: (lba, size) for f, lba, size, _ in disc.walk()}
    exe = (GAME / "disc/SLUS_010.59").read_bytes()
    word = lambda at: struct.unpack_from("<I", exe, 0x800 + at - struct.unpack_from("<I", exe, 0x18)[0])[0]
    jobs = []
    for c in IDS:
        s = [disc.read(*files["DAT/SP_%02XX_%d.DSP" % (c, k)]) for k in (0, 1)]
        assert s[0] == s[1], "sprites differ between the sides"
        jobs.append((c, disc.read(*files["DAT/PL%02X_11.A0" % c]), disc.read(*files["DAT/PL%02X_21.A0" % c]), s[0], word(INIT + 4 * c)))
    rep = {}
    with ProcessPoolExecutor(a.workers) as pool:
        for c, out in pool.map(prepare, jobs):
            rep[f"{c:02X}"] = out
            t = out["tiers"]
            print(f"PC{c:02X} code {out['code']} set {out['set']} bank {out['bank']} rle {t['rle']['pix']} rec {t['rec']['pix']} dsm5 {t['dsm5']['pix']} "
                  f"dsm5s {t['dsm5s']['ram']} + {t['dsm5s']['spu']} sound RAM", flush=True)
    (DATA / "pcprep.json").write_text(json.dumps(rep, indent=1))


if __name__ == "__main__":
    main()
