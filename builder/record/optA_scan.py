#!/usr/bin/env python3
"""Option A scan: does any prebaked blob, or the web page's bundle, carry words of the original game?

    python builder/record/optA_scan.py --game xvsf|mshvsf|mvc        (builder/record/record.py step "scan")
    python builder/record/optA_scan.py [--disc disc/xvsf.bin] [--blobs builder/data/blobs] [--bundle patcher/xvsf_bundle.zip]
                                       [--page patcher/index.html] [--tree DIR]
--game: that game's disc against its builder data (xvsf: builder/data/blobs + the top-level data files; mshvsf:
builder/data/mshvsf; mvc: builder/data/mvc), without bundle / page (tools/release_gate.py scans the page).

Corpus: EVERY file of the original disc image (ISO9660 walk, 2048-byte user data; SLUS_006.27, overlays, DMY.DAT and
the XA files included).  Rule (builder/xvb/gameref.py): a hit is 8 bytes of stored data (at ANY byte offset) equal to
two consecutive words at a 4-byte-aligned offset of a corpus file, unless both words are trivial
(0x00000000, 0xffffffff, 0x03e00008 = jr ra).

Scanned:
  blobs   every blob file: raw .bin files; .json blobs: every stored literal (__bytes__ hex, and the literal segments of
          __bref__ values), also the manifest's recorded arguments
  bundle  every file of the bundle zip as raw bytes; inside them every hex string of >= 16 digits (decoded), and in
          the Python / JavaScript sources every run of >= 2 consecutive 32-bit literals (0x + 8 digits, packed LE)
  page    index.html: the bundle it embeds must be the scanned zip; the zopfli WebAssembly (third-party, Apache-2.0,
          not our data) is scanned too but only reported ("3rd-party"), not counted; every other base64 string in it, decoded (the
          worker script, the zopfli WebAssembly module)
Text files (sources, JSON) are not compared as raw bytes: their ASCII would match the game's own text (names,
padding spaces); only the binary data written in them (hex strings, word literals, decoded blobs) is.
Exit status 1 when anything is found.
Rule addendum (2026-12-08, lenient rule for the pre-baked page images): builder/data/prebaked/ (the release images'
changed sectors, builder/xvb/prebaked.py) is allowed to carry stock-derived bytes.  It is scanned (each literal piece on
its own; the 8 MB images' keyed parts are XORed with a key made from the arcade ROM and are reported as keyed, not
decoded) and reported with its size per game, group "prebaked", not counted.
Rule addendum (2026-11-26, decided for the MvC 1.0 release): an 8-byte window whose bytes repeat with period 1, 2 or 4
(e.g. 3403340334033403, 2020202020202020) is trivial, like 0 / 0xffffffff: such patterns carry no game content and
coincide with silence / padding / fill runs of large streams (XA/BGM.XA); C / assembler sources and any UTF-8 file without NUL
(e.g. builder/data/mvc/tc/* JSON records) are text: only the hex literals written in them are checked.  Windows with at
most 3 distinct byte values are trivial too (fill / silence).  Allowlist: 0x27bdffe8 0xafbf0010 = the standard compiler
MIPS prologue (addiu sp,sp,-24 / sw ra,16(sp)), in practically every PS1 program (builder/mvcb/textref.py docstring).
"""
import argparse, base64, io, json, os, re, sys, zipfile
REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "builder"))
from xvb import cdrom, gameref                                # noqa: E402
import numpy as np                                             # noqa: E402

HEX = re.compile(rb"[0-9a-fA-F]{16,}")
TEXT = (".py", ".js", ".json", ".html", ".css", ".md", ".txt", ".c", ".h", ".S", ".s", ".inc", ".ld", ".sym")   # (2026-11-26) source text: only the binary data written in it
LIT = re.compile(rb"0x([0-9a-fA-F]{8})\b")
SRC = (".py", ".js", ".cjs", ".c", ".h", ".S")                 # sources: runs of 32-bit literals are checked


def is_text(b):
    """--tree: a file is text when it is UTF-8 without NUL bytes (sources, .ld, .sym, licenses)"""
    try: b.decode("utf-8")
    except UnicodeDecodeError: return False
    return b"\0" not in b


def corpus_of(disc):
    d = cdrom.Disc(disc); files = {}
    for name, l, s in d.walk():
        files[name.lstrip("/")] = d.read(l, s)
    return gameref.Corpus(files, first=("SLUS_006.27",))


def literals_of_json(x, where, out):
    if isinstance(x, list):
        for i, v in enumerate(x): literals_of_json(v, where, out)
    elif isinstance(x, dict):
        if "__bytes__" in x: out.append((where, bytes.fromhex(x["__bytes__"])))
        elif "__bref__" in x:
            for s in x["__bref__"]:
                if isinstance(s, str): out.append((where + " (literal segment)", bytes.fromhex(s)))
        else:
            for v in x.values(): literals_of_json(v, where, out)


def literal_runs(text):
    """runs of >= 2 consecutive 0xXXXXXXXX literals in source text (separated only by , space ( ) [ ] newline) -> bytes"""
    out = []; cur = []; last = None
    for m in LIT.finditer(text):
        gap = text[last:m.start()] if last is not None else b"x"
        if last is not None and re.fullmatch(rb"[\s,()\[\]]*", gap): cur.append(int(m.group(1), 16))
        else:
            if len(cur) >= 2: out.append(cur)
            cur = [int(m.group(1), 16)]
        last = m.end()
    if len(cur) >= 2: out.append(cur)
    return [b"".join(v.to_bytes(4, "little") for v in r) for r in out]


def bundle_items(bundle, g0):
    items = []
    z = zipfile.ZipFile(io.BytesIO(bundle))
    for n in sorted(z.namelist()):
        b = z.read(n)
        g = "accepted" if accepted_key(n) else g0        # named exceptions (ACCEPTED): reported, not counted
        if not (n.endswith(TEXT) or is_text(b)): items.append((g, n, b))     # text (by name, or UTF-8 without NUL: e.g. the
                                                                         # extension-less tc/ JSON records): only the binary data written inside it (below)
        if n.endswith(".json") and "/blobs/" in n:
            lits = []; literals_of_json(json.loads(b), n, lits); items += [(g, w + " [decoded]", d) for w, d in lits]
        else:
            for m in HEX.finditer(b):
                h = m.group(0)[:len(m.group(0)) // 2 * 2]
                items.append((g, n + " [hex string at %d]" % m.start(), bytes.fromhex(h.decode())))
        if n.endswith((".py", ".js")):
            for r in literal_runs(b): items.append((g, n + " [32-bit literals %s]" % r.hex(), r))
    return items


ACCEPTED = {}


def accepted_key(n):
    """the ACCEPTED entry naming file n (its path, or a path ending in /<entry>), else None"""
    for k in ACCEPTED:
        if n == k or n.endswith("/" + k): return k
    return None


PREBAKED_SIZES = {}


def prebaked_pieces(tree, pre):
    """builder/data/prebaked/<game>_<image>: the literal pieces of the payload (builder/xvb/prebaked.py).  lits.NN.bin is
    their concatenation; a window across two pieces is in no payload (two pieces are never next to each other in the
    image: a reference to the user's disc or a sector boundary lies between them), so each piece is its own item"""
    ix = json.load(open(os.path.join(tree, "index.json")))
    size = sum(os.path.getsize(os.path.join(tree, f)) for f in os.listdir(tree))
    PREBAKED_SIZES[pre.rstrip("/")] = (size, sum(p[1] for p in ix["lits"]), bool(ix.get("keyed")))
    if ix.get("keyed"): return []                        # (XORed with the ROM's key stream: noise without the ROM)
    data = b"".join(open(os.path.join(tree, p[0]), "rb").read() for p in ix["lits"])
    sg = ix["segs"]; out = []
    for i in range(0, len(sg), 3):
        a, b, c = sg[i:i + 3]
        if a < 0 and c >= 8: out.append(("prebaked", pre + "lits [piece at %d, %d bytes]" % (b, c), data[b:b + c]))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--disc", default=os.path.join(REPO, "disc", "xvsf.bin"))
    ap.add_argument("--blobs", default=os.path.join(REPO, "builder", "data", "blobs"))
    ap.add_argument("--bundle", default=os.path.join(REPO, "patcher", "xvsf_bundle.zip"))
    ap.add_argument("--page", default=os.path.join(REPO, "patcher", "index.html"))
    ap.add_argument("--tree", help="also scan every file of this directory tree (read only; e.g. the public repository): "
                    "binary files as they are, text files (UTF-8 without control bytes) by the binary data written in "
                    "them, blob JSON decoded; .git, __pycache__, node_modules and the top-level work/ are skipped")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--game", choices=("xvsf", "mshvsf", "mvc"))
    ap.add_argument("--prebaked", action="store_true", help="with --game: also the local pre-baked folders (builder/data/prebaked; the page does not use them)")
    a = ap.parse_args()
    if a.game:
        import paths
        a.disc = str(paths.GAMES[a.game]["image_bin"]); a.bundle = a.page = ""
        D = os.path.join(REPO, "builder", "data")
        a.blobs, a.tree = {"xvsf": (os.path.join(D, "blobs"), None), "mshvsf": (os.path.join(D, "mshvsf", "blobs"), os.path.join(D, "mshvsf")),
                           "mvc": ("", os.path.join(D, "mvc"))}[a.game]
        pb = os.path.join(D, "prebaked")                        # the pre-baked images (builder/xvb/prebaked.py): only with
        a.trees = [os.path.join(pb, d) for d in (sorted(os.listdir(pb)) if os.path.isdir(pb) else [])   # --prebaked (2026-12-08:
                   if d.startswith(a.game + "_")] if a.prebaked else []                                  #  not shipped any more)
    C = corpus_of(a.disc)
    print("corpus: %d files, %d bytes (the whole original disc)" % (len(C.files), sum(len(v) for v in C.files.values())))
    items = []                                                  # (group, where, bytes)
    refs = dict(n=0, bytes=0, files={})
    if a.blobs and os.path.isdir(a.blobs):
        man = json.load(open(os.path.join(a.blobs, "manifest.json")))
        names = {v["blob"]: v["function"] for v in man["calls"].values()}
        names.update({v: k for k, v in man["files"].items()})
        for f in sorted(os.listdir(a.blobs)):
            p = os.path.join(a.blobs, f); b = open(p, "rb").read(); where = "%s (%s)" % (f[:12], names.get(f, f))
            if f == "manifest.json":
                for k, v in man["calls"].items():
                    lits = []; literals_of_json([v["args"], v["kwargs"]], "manifest args " + v["function"], lits)
                    items += [("blobs", w, d) for w, d in lits]
                continue
            if f.endswith(".json"):
                lits = []; x = json.loads(b); literals_of_json(x, where, lits)
                items += [("blobs", w, d) for w, d in lits]
                def count(x):
                    if isinstance(x, list): [count(v) for v in x]
                    elif isinstance(x, dict):
                        if "__bref__" in x:
                            for s in x["__bref__"]:
                                if not isinstance(s, str):
                                    refs["n"] += 1; refs["bytes"] += s[2]; refs["files"][s[0]] = refs["files"].get(s[0], 0) + s[2]
                        else: [count(v) for v in x.values()]
                count(x)
            else: items.append(("blobs", where, b))
    bundle = open(a.bundle, "rb").read() if a.bundle and os.path.exists(a.bundle) else None
    if bundle: items += bundle_items(bundle, "bundle")
    for tree in ([a.tree] if a.tree else []) + list(getattr(a, "trees", [])):
        pre = "" if tree == a.tree else "prebaked/" + os.path.basename(tree) + "/"
        for d, sub, fs in os.walk(tree):
            sub[:] = sorted(x for x in sub if x not in (".git", "__pycache__", "node_modules") and not (d == tree and x == "work"))
            for f in sorted(fs):
                pth = os.path.join(d, f); n = pre + os.path.relpath(pth, tree).replace(os.sep, "/"); b = open(pth, "rb").read()
                if any(x and os.path.exists(x) and os.path.samefile(pth, x) for x in (a.page, a.bundle)): continue   # scanned above / below
                g = "3rd-party" if n.startswith("patcher/vendor/") else "accepted" if accepted_key(n) else "tree"   # zopfli (Apache-2.0),
                if g != "tree":                                                     # ACCEPTED: reported, not counted
                    items.append((g, n, b))
                    for m in HEX.finditer(b):
                        h = m.group(0)[:len(m.group(0)) // 2 * 2]
                        items.append((g, n + " [hex string at %d]" % m.start(), bytes.fromhex(h.decode())))
                    continue
                if n.endswith(".zip"): items += bundle_items(b, "tree " + n); continue
                if pre:                                                          # pre-baked images (lenient rule): reported
                    if f == "index.json": items += prebaked_pieces(tree, pre)    #  with their size; literals scanned piece by
                    continue                                                     #  piece (index.json segs), not counted
                if not (n.endswith(TEXT) or is_text(b)): items.append(("tree", n, b))
                if n.endswith(".json") and "/blobs/" in n:
                    lits = []; literals_of_json(json.loads(b), n, lits); items += [("tree", w + " [decoded]", x) for w, x in lits]; continue
                for m in HEX.finditer(b):
                    h = m.group(0)[:len(m.group(0)) // 2 * 2]
                    items.append(("tree", n + " [hex string at %d]" % m.start(), bytes.fromhex(h.decode())))
                if n.endswith(SRC):
                    for r in literal_runs(b): items.append(("tree", n + " [32-bit literals %s]" % r.hex(), r))
    if a.page and os.path.exists(a.page):
        page = open(a.page, "rb").read()
        m = re.search(rb"[A-Za-z0-9+/=]{100000,}", page)
        emb = None
        for m in re.finditer(rb"[A-Za-z0-9+/]{1000,}={0,2}", page):
            try: d = base64.b64decode(m.group(0))
            except Exception: continue
            if d[:2] == b"PK": emb = d
            elif d[:4] == b"\0asm": items.append(("3rd-party", "index.html [base64 at %d: zopfli WebAssembly]" % m.start(), d))
            else:                                               # the worker script (text): the binary data written in it
                for h in HEX.finditer(d): items.append(("page", "worker [hex string at %d]" % h.start(), bytes.fromhex(h.group(0)[:len(h.group(0)) // 2 * 2].decode())))
                for r in literal_runs(d): items.append(("page", "worker [32-bit literals %s]" % r.hex(), r))
        print("page: embedded bundle %s" % ("== scanned bundle" if emb == bundle else "*** DIFFERS from the scanned bundle (scanned too) ***" if emb else "not found"))
        if emb is not None and emb != bundle: items += bundle_items(emb, "page bundle")
    # one corpus pass over all windows
    allw = [gameref._windows(d) for g, w, d in items]
    seed = [np.array([not gameref._trivial(v) for v in x.tolist()], bool) if len(x) else np.zeros(0, bool) for x in allw]
    def periodic(v):
        b = int(v).to_bytes(8, "little")
        return any(all(b[i] == b[i % p] for i in range(8)) for p in (1, 2, 4)) or len(set(b)) <= 3
    ALLOW = {0xafbf001027bdffe8}   # named allowlist: 0x27bdffe8, 0xafbf0010 = addiu sp,sp,-24 / sw ra,16(sp), the standard
                                   # compiler-generated MIPS function prologue (every PS1 program; not Capcom data)
    rule = [np.array([gameref._counted(v) and not periodic(v) and int(v) not in ALLOW for v in x.tolist()], bool) if len(x) else np.zeros(0, bool) for x in allw]
    q = np.concatenate([x[k] for x, k in zip(allw, seed)] or [np.zeros(0, np.uint64)])
    hits = C.find(q)
    tot = {}; bad = 0
    for (g, where, d), w, k, r in zip(items, allw, seed, rule):
        t = tot.setdefault(g, [0, 0, 0, 0, 0]); t[0] += 1; t[1] += len(d)
        found = [p for p in range(len(w)) if r[p] and int(w[p]) in hits]
        weak = [p for p in range(len(w)) if k[p] and not r[p] and int(w[p]) in hits]
        t[3] += len(weak); t[4] += bool(weak)
        if weak and a.verbose:
            p = weak[0]; f, o = hits[int(w[p])][0]
            print("  (pair with a trivial word) %-8s %s: %d, first at +%d = %s+0x%x (%s)" % (g, where, len(weak), p, f, o, d[p:p + 8].hex()))
        if found and g == "prebaked":                 # pre-baked images (lenient rule): reported, not counted
            t[2] += len(found)
        elif found and g == "accepted":               # named exceptions (ACCEPTED): reported, not counted
            t[2] += len(found)
            print("  (accepted: %s) %s: %d window(s) equal to disc words" % (ACCEPTED[accepted_key(where.split(" [")[0])], where, len(found)))
        elif found and g == "3rd-party":                # not our data: reported, not counted (matches by chance)
            t[2] += len(found); exe = sum(1 for p in found if hits[int(w[p])][0][0] == "SLUS_006.27")
            print("  (third-party, informational) %s: %d window(s) equal to aligned disc words, %d of them in SLUS_006.27; e.g. %s"
                  % (where, len(found), exe, ", ".join(sorted(set(d[p:p + 8].hex() for p in found))[:4])))
        elif found:
            bad += 1; t[2] += len(found)
            p = found[0]; f, o = hits[int(w[p])][0]
            print("  HIT %-8s %s: %d window(s), first at +%d = %s+0x%x (%s)" % (g, where, len(found), p, f, o, d[p:p + 8].hex()))
    for g, (n, sz, h, wk, wki) in tot.items():
        print("%-12s %5d items %9d bytes scanned: %s;  pairs with one trivial word (allowed): %d in %d items"
              % (g, n, sz, "no game words (rule)" if not h else "%d HIT WINDOWS" % h, wk, wki))
    if refs["n"]:
        print("blobs: %d references, %d bytes filled from the user's disc: %s" % (refs["n"], refs["bytes"], ", ".join("%s %d" % kv for kv in sorted(refs["files"].items()))))
    for n, (size, lits, keyed) in sorted(PREBAKED_SIZES.items()):
        print("prebaked     %s: %d bytes in git (%d literal bytes%s); stock-derived data allowed (lenient rule), not counted"
              % (n, size, lits, ", keyed to the arcade ROM" if keyed else ""))
    if PREBAKED_SIZES: print("prebaked     total: %d bytes" % sum(v[0] for v in PREBAKED_SIZES.values()))
    print("RESULT", "OK" if not bad else "FOUND in %d items" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
