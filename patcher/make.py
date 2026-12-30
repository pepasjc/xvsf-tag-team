#!/usr/bin/env python3
"""Build the patcher page:  python patcher/make.py     ->  patcher/index.html  (one self-contained file)

index.html carries everything except the Pyodide runtime: the page (src/page.html, style.css, i18n.js, app.js, the feature
texts of src/features.md), the worker (src/xvk_wasm.js + src/worker.js, started from a Blob so that it also works from
file://) and the bundle, a zip of builder/tag20, the modules it uses, the recorded data of the games (builder/data/tag20)
and the C kernels as WebAssembly.  No game data: words of the game in our files are references to the user's disc.

    --pyodide URL   where the page loads Pyodide from (default: the pinned official CDN build).
                    For a host without internet access put a copy of that directory next to index.html
                    and pass e.g. --pyodide ./pyodide/   (see README.md)
    --out FILE      another output file (tests)
    --list          print the names of the files in the bundle and stop
"""
import argparse
import base64
import hashlib
import io
import json
import os
import re
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(REPO, "builder"))
PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.25.1/full/"       # Python 3.11.3, numpy 1.26.4
MODULES = ("builder/tag20/__init__.py", "builder/tag20/build.py", "builder/tag20/engine.py", "builder/tag20/inputs.py", "builder/tag20/kernels.py", "builder/tag20/scipy_lite.py",
           "builder/tag20/web.py", "builder/xvb/__init__.py", "builder/xvb/cdrom.py", "builder/xvb/gameref.py", "builder/xvb/ckernels/__init__.py",
           "builder/tag20/textref.py", "builder/tag20/toolbake.py", "patcher/src/xvk.wasm")
DATA = "builder/data/tag20"
LANGUAGES, KEYS = ("en", "pt"), ("intro", "xvsf", "mshvsf", "mvc", "legal")


def bundle_files():
    """(archive name, path on disk), sorted: the archive is reproducible"""
    out = [(f, os.path.join(REPO, *f.split("/"))) for f in MODULES]
    for dp, _, fs in os.walk(os.path.join(REPO, *DATA.split("/"))):
        for f in fs:
            p = os.path.join(dp, f); rel = os.path.relpath(p, REPO).replace(os.sep, "/")
            if not rel.endswith((".pyc", ".md")): out.append((rel, p))
    return sorted(out)


def make_bundle():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name, path in bundle_files():
            zi = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)); zi.compress_type = zipfile.ZIP_DEFLATED
            with open(path, "rb") as f: b = f.read()
            if b"\0" not in b and not name.startswith("builder/data/"): b = b.replace(b"\r\n", b"\n")     # the same bundle whatever line endings git gave this checkout
            z.writestr(zi, b)
    return buf.getvalue()


def features(text):
    """src/features.md -> {language: {key: {title: [entry, ...]}}}"""
    out = {l: {} for l in LANGUAGES}; cur = None
    for line in text.splitlines():
        m = re.match(r"## (\w+) (\w+): (.+)$", line)
        if m:
            lang, key, title = m.groups()
            if lang not in LANGUAGES or key not in KEYS: raise SystemExit("features.md: unknown heading: " + line)
            cur = out[lang].setdefault(key, {}).setdefault(title.strip(), [])
        elif cur is None or not line.strip() or re.fullmatch(r"<!-- BLOCK [A-Z0-9-]+ (begin|end) -->", line): continue
        elif line.startswith("- "): cur.append(line[2:].strip())
        else: cur[-1] += " " + line.strip()
    for k in KEYS:
        n = [[len(v) for v in out[l].get(k, {}).values()] for l in LANGUAGES]
        if not n[0] or n[0] != n[1]: raise SystemExit("features.md: %s is not the same in both languages: %s" % (k, n))
    return out


def config(pyodide):
    """what the page knows before the runtime is loaded: the discs it can build, their images, the arcade sets"""
    from tag20 import build as B, engine
    R = engine.recipe(); images = B.known()["images"]; sets = B.data("arcade.json", {}); discs = []
    for e in images:
        d = R.REGIONS[e["game"]][e["region"]]; row = dict(game=e["game"], region=e["region"], title=d["title"], serial=d["serial"], size=d["size"])
        if row not in discs: discs.append(row)
    with open(os.path.join(HERE, "src", "features.md"), encoding="utf-8") as f: texts = features(f.read())
    return dict(pyodide=pyodide if pyodide.endswith("/") else pyodide + "/", discs=discs, features=texts,
                images=[dict(game=e["game"], region=e["region"], arcade=e["arcade"], sha1=e["sha1"]) for e in images],
                arcade={g: list(sets[g]["sets"]) for g in {e["game"] for e in images}})


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pyodide", default=PYODIDE); ap.add_argument("--out", default=os.path.join(HERE, "index.html")); ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    if a.list: print("\n".join(n for n, p in bundle_files())); return

    def src(n):
        with open(os.path.join(HERE, "src", n), encoding="utf-8") as f: return f.read()
    from xvb import ckernels
    if not ckernels.wasm_fresh(): raise SystemExit("patcher/src/xvk.wasm is older than its C sources: cd builder; python -m xvb.ckernels")
    bundle = make_bundle(); cfg = config(a.pyodide); cfg["bundle_sha1"] = hashlib.sha1(bundle).hexdigest()
    print("bundle: %d files, %d bytes, sha1 %s" % (len(bundle_files()), len(bundle), cfg["bundle_sha1"]))
    page = src("page.html")
    rep = {"/*{{STYLE}}*/": src("style.css"), "/*{{APP}}*/": src("i18n.js") + "\n" + src("app.js"),
           "{{WORKER}}": base64.b64encode((src("xvk_wasm.js") + "\n" + src("worker.js")).encode()).decode(),
           "{{BUNDLE}}": base64.b64encode(bundle).decode(), "{{CONFIG}}": json.dumps(cfg).replace("</", "<\\/")}
    for k, v in rep.items():
        assert page.count(k) == 1, k
        page = page.replace(k, v)
    with open(a.out, "w", encoding="utf-8", newline="\n") as f: f.write(page)
    print("wrote %s (%d bytes); Pyodide from %s" % (a.out, len(page.encode()), cfg["pyodide"]))


if __name__ == "__main__": main()
