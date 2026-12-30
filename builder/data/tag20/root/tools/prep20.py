"""The files a game's 2.0 recipe starts from (tools/recipe20.py, step "extract"): what the tools read of the user's disc.

    python tools/prep20.py mshvsf|mvc

mshvsf   games/mshvsf/work/loader/files (builder/data/src/mshvsf_files.json), work/dsp/files, work/lba_map.json, the
         executable next to the disc image, and our own play tables work/dsp/hot (builder/data/src/hot)
mvc      games/mvc/work/dsp/files, work/lba_map.json, work/disc_files, the executable next to the disc image and the inputs of builder/data/src/mvc_inputs.json:
         files of the disc under the names the tools use, our own data files, the tree with the effects at half size
         (builder/tag20/inputs.py)
With XV_PORT=jp the disc is the one tools/regionprep.py made: the other region's, with the US code files in it.
"""
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SRC = os.path.join(ROOT, "builder", "data", "src")
sys.path[:0] = [os.path.join(ROOT, "builder"), os.path.join(ROOT, "common", "dsp"), os.path.join(ROOT, "tools")]
from xvb import cdrom                                             # noqa: E402


def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f: f.write(data)


def files(disc):
    """-> {name: (sector, size)}; the tools take the disc's files by name"""
    out = {}
    for full, lba, size in disc.walk():
        n = full.split("/")[-1].split(";")[0]; assert n not in out, "two files named " + n
        out[n] = lba, size
    if os.environ.get("XV_PORT"):                                # (the names and sizes of the US code files in it)
        with open(os.path.join(ROOT, "work", "port", "names.json")) as f: out.update({n: tuple(v) for n, v in json.load(f).items()})
    return out


def table(name):
    with open(os.path.join(SRC, name)) as f: return json.load(f)


def mshvsf():
    G = os.path.join(ROOT, "games", "mshvsf"); d = cdrom.Disc(os.path.join(G, "disc", "mshvsf.bin")); names = files(d); loader = set(table("mshvsf_files.json"))
    for n, (lba, size) in names.items():
        to = [os.path.join(G, "work", "loader", "files", n)] if n in loader else []
        if n.startswith("SP_PL") and n.endswith(".DSP"): to.append(os.path.join(G, "work", "dsp", "files", n))
        if n == "SLUS_007.93": to.append(os.path.join(G, "disc", n))
        for p in to: put(p, d.read(lba, size))
    put(os.path.join(G, "work", "lba_map.json"), json.dumps(names).encode())
    for f in sorted(os.listdir(os.path.join(SRC, "hot"))):
        with open(os.path.join(SRC, "hot", f), "rb") as h: put(os.path.join(G, "work", "dsp", "hot", f), h.read())
    print("%d files" % len(names))


def mvc():
    from tag20 import inputs
    W = os.path.join(ROOT, "games", "mvc", "work"); d = cdrom.Disc(os.path.join(ROOT, "games", "mvc", "disc", "mvc.bin")); names = files(d); todo = table("mvc_inputs.json")
    small = {n: d.read(*at) for n, at in names.items() if at[1] <= 8 << 20}
    for n, b in small.items(): put(os.path.join(W, "disc_files", n), b)
    put(os.path.join(ROOT, "games", "mvc", "disc", "SLUS_010.59"), small["SLUS_010.59"])
    put(os.path.join(W, "lba_map.json"), json.dumps(names).encode())
    region = os.environ.get("XV_PORT")
    if region: todo = [e for e in todo if "/assist/data/" not in e["path"]]          # (their code is the other region's: tools/regionprep.py)
    inputs.Inputs(ROOT, SRC, small.__getitem__, stock=not region).run(todo)
    if region: import regionprep; regionprep.assists(region, small)
    print("%d files, %d inputs" % (len(names), len(todo)))


if __name__ == "__main__":
    {"mshvsf": mshvsf, "mvc": mvc}[sys.argv[1]]()
