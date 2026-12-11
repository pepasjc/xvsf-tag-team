"""XvSF extensions of pepa.engines.capcom_dsp.dlib (the decode speed work, tools/speed/decode.py).

The generic harness comes from pepa (assemble, UC, hazards, tiles, magic; FILEBASE / DST / STACK / SECTAB):
    from pepa.engines.capcom_dsp import dlib
This module re-exports it and adds what pepa left out because it needs XvSF files:
  assemble()   pepa's, objects default to work/speed/decode/obj (as before)
  image()      2 MB RAM image; exe defaults to the 1.0.1 executable (work/speed/decode/b101_exe.bin)
  test sets    every sprite file the tile decoder 0x8001b5b0 sees (stock RLE, XVM1/XVH1 tiers, effects)
  bench()      Beetle micro-benchmark: run a decoder over a tile list with interrupts off, root-counter cycles
"""
import os, sys, struct, glob
from pepa.engines.capcom_dsp import dlib as _p
from pepa.engines.capcom_dsp.dlib import EXE_BASE, SECTAB, FILEBASE, DST, SLACK, STACK, tiles, magic, UC, hazards  # noqa: F401
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
TOOLS = os.path.join(ROOT, "tools")
WORK = os.path.join(ROOT, "work", "speed", "decode")
sys.path.insert(0, TOOLS)
GCC = _p.gcc_prefix()
EXE_B101 = os.path.join(WORK, "b101_exe.bin")


def assemble(src, org, outdir=None, defs=()):
    """-> (bytes, {symbol: address})"""
    return _p.assemble(src, org, outdir or os.path.join(WORK, "obj"), defs)


def exe_b101():
    if not os.path.exists(EXE_B101):
        from iso import Disc
        d = Disc(os.path.join(ROOT, "work", "speed", "base", "b101.bin"))
        for full, lba, sz, fl in d.walk():
            if full.startswith("SLUS"):
                open(EXE_B101, "wb").write(d.read(lba, sz))
    return open(EXE_B101, "rb").read()



def image(patches=(), exe=None):
    return _p.image(patches, exe or exe_b101())


def old_patches():
    """the shipped 1.0.1 decoder patches (tools/nsppatch.py as built)"""
    import nsppatch
    return nsppatch.patches()


# ------------------------------------------------------------------------------------------- test sets
A0 = os.path.join(ROOT, "disc", "files", "A", "A0")
A2 = os.path.join(ROOT, "disc", "files", "A", "A2")
B = os.path.join(ROOT, "build")


def test_files(which=None):
    """-> [(set name, path, section-table slot)]"""
    out = []
    for c in range(19): out.append(("stock", os.path.join(A0, "SP_PL%02X.NSP" % c), c))
    for f in sorted(glob.glob(os.path.join(A2, "*.NSP"))): out.append(("stockA2", f, 0x26))
    for d in ("nspm", "nspm4", "nspfat2", "nsp"):
        for c in range(19): out.append((d, os.path.join(B, d, "SP_PL%02X.NSP" % c), c))
    out.append(("nspm_eff", os.path.join(B, "nspm_eff", "SP_EFF1.NSP"), 0x26))
    for c in range(19):                                    # strong tier with hot tiles as RLE (work/speed/decode/strongrle.py)
        p = os.path.join(WORK, "nsph4", "SP_PL%02X.NSP" % c)
        if os.path.exists(p): out.append(("nsph4", p, c))
    return [x for x in out if which is None or x[0] in which]


# ------------------------------------------------------------------------------------------- Beetle bench
HB_CYC = 33868800 / 59.94 / 263
LIST, RES, DRV = 0x801a0000, 0x801b0000, 0x801c0000
MAXT = (RES - LIST - 4) // 8


def bench(patches, data, slot, tl, func, model=0, state="kiko_prof", sym=None):
    """Run func(FILEBASE+sec2+off, DST, n, model) for every (off, n) in tl inside Beetle.
    -> list of cycles per call (the empty-call overhead is NOT subtracted; see bench_overhead())"""
    sys.path.insert(0, os.path.join(ROOT, "work", "kiko"))
    from xvemu import XV
    code, s = assemble(os.path.join(HERE, "bench.S"), DRV)
    res = []
    for k in range(0, len(tl), MAXT):
        chunk = tl[k:k + MAXT]
        e = XV(); e.step(5); e.loadst(state)
        for a, d in patches: e.poke(a, d)
        o2 = struct.unpack_from("<I", data, 8)[0]
        e.poke(FILEBASE, data + bytes(64))
        e.poke(SECTAB, bytes(0x28 * 4)); e.poke(SECTAB + 4 * slot, struct.pack("<I", FILEBASE + o2))
        lst = struct.pack("<I", len(chunk)) + b"".join(struct.pack("<2I", FILEBASE + o2 + off, n) for off, n in chunk)
        e.poke(LIST, lst)
        e.poke(DRV, code)
        e.poke(s["CFG"], struct.pack("<6I", LIST, RES, func, model, DST, 0))
        e.poke(0x80011960, struct.pack("<2I", 0x08000000 | ((s["bench"] >> 2) & 0x3FFFFFF), 0))
        for f in range(100000):
            e.step(5)
            if e.u32(s["CFG"] + 20) == 1: break
        r = e.ram(RES, 4 * len(chunk))
        for i in range(len(chunk)):
            fine, coarse = struct.unpack_from("<2H", r, 4 * i)
            fine *= 8
            wraps = max(0, round((coarse * HB_CYC - fine) / 524288.0))
            res.append(fine + 524288 * wraps)
        del e
    return res
