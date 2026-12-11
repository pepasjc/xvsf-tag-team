#!/usr/bin/env python3
"""Build the patcher page:  python patcher/make.py     ->  patcher/index.html  (one self-contained file)

index.html carries everything except the Pyodide runtime: the page (src/page.html, style.css, app.js),
the worker (src/kernels.js + src/worker.js, started from a Blob so that it also works from file://)
and the BUNDLE - a zip of the build pipeline (builder/xvb, builder/data incl. the prebaked MIPS blobs
builder/data/blobs) and of the project's tools (tools/*.py, tools/speed/*.py, tools/ap), base64-encoded.
The bundle contains code and measurement tables only; no game data.

    --pyodide URL   where the page loads Pyodide from (default: the pinned official CDN build).
                    For a host without internet access put a copy of that directory next to index.html
                    and pass e.g. --pyodide ./pyodide/   (see README.md)
    --bundle-only   write patcher/xvsf_bundle.zip and stop (the Node test harness uses it)
"""
import argparse, base64, hashlib, io, json, os, zipfile
HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.abspath(os.path.join(HERE, ".."))
PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.25.1/full/"       # Python 3.11.3, numpy 1.26.4
SHOW = ("What the hack does", "Restored animation frames (optional, 8 MB)", "How it fits in 2 MB", "Legal")      # README.md sections shown on the page


def bundle_files():
    """(archive name, path on disk), sorted: the archive is reproducible"""
    out = []

    def add(rel, keep=lambda f: True):
        d = os.path.join(REPO, *rel.split("/"))
        if not os.path.isdir(d): return
        for f in sorted(os.listdir(d)):
            p = os.path.join(d, f)
            if os.path.isfile(p) and keep(f): out.append((rel + "/" + f, p))
    py = lambda f: f.endswith(".py")
    add("builder/xvb", py)
    add("builder/xvb/ckernels", py)              # the C kernels' adapters (the module itself, src/xvk.wasm, is in the worker)
    add("builder/data", lambda f: f.endswith(".json"))
    add("builder/data/blobs", lambda f: f.endswith((".json", ".bin")))      # ALL of our MIPS code, prebaked (the page compiles nothing)
    add("tools", lambda f: py(f) and not f.startswith("cold"))
    add("tools/speed", py)                       # speedpatch.py + frame.py are imported (their results come from the blobs)
    add("tools/speed15", lambda f: f == "s15.py")                # (1.5 beta, --dq: s15.patches comes from the blobs)
    add("tools/speed/upload", lambda f: f == "ulib.py")          # (s15 imports it)
    add("tools/ap", lambda f: py(f) and not f.startswith("gt8"))     # (gt8*.py: sprite audit harnesses with game addresses; not builder code)
    add("tools/snd", py)                         # 1.2 sound banks: VAB editing, resampler, ADPCM encoder (hot loops: src/kernels.js)
    add("tools/ach", lambda f: f in ("xvach.py", "achbuild.py", "setc.py"))   # 1.3: built-in achievements (xvach.code comes from the blobs)
    add("tools/ach/xvsf", lambda f: f == "set.py")   # (xvach reads the set at import)
    import re as _re                             # data: the 8 MB pre-decode order (tools/mkap8disc.py), the file builder/xvb/pipeline.py names
    _hot = _re.search(r'^ARCADE_HOT8 = "([^"]+)"', open(os.path.join(REPO, "builder", "xvb", "pipeline.py"), encoding="utf-8").read(), _re.M).group(1)
    add("tools/ap8", lambda f: f in ("hot8.json", _hot))
    add("tools/mtap", lambda f: f == "xvmtap.py")    # 1.4 VERSUS CPU row (its code comes from the blobs: mtpatch.code)
    add("common/mtap", lambda f: f in ("mtpatch.py", "mtbuild.py"))
    # (builder/data/prebaked is not in the bundle: the page downloads it, see prebaked_config)
    add("tools/jingle", lambda f: f == "xvjg.py")    # 1.5 VS jingle (extend_select comes from the blobs)
    add("common/jingle", lambda f: f == "xa2spu.py")  # (xvjg imports it)
    add("tools/logo", lambda f: f.endswith(".bin"))   # card2.bin: the second card's own layer (composed with the user's portraits)
    out.append(("builder/games.py", os.path.join(REPO, "builder", "games.py")))     # which game is this disc
    # MSHvSF: the builder and the tools it runs (the same file list as the command line's tool root, builder/mshb/pipeline.py)
    import sys
    sys.path.insert(0, os.path.join(REPO, "builder"))
    from mshb import pipeline as msh
    have = {n for n, p in out}
    out += [(n, p) for n, p in msh.root_files() if n not in have]
    out += [("builder/data/mshvsf/blobs/" + f, os.path.join(msh.BLOBS, f)) for f in sorted(os.listdir(msh.BLOBS)) if f.endswith(".json")]
    if os.path.isfile(msh.NORI_FILE):                    # (1.2) the English Norimaro text frames, baked (builder/mshb/pipeline.py nori_save)
        out.append(("builder/data/mshvsf/" + os.path.basename(msh.NORI_FILE), msh.NORI_FILE))
    if os.environ.get("PATCHER_MVC") != "0":              # (2026-11-25: on by default; PATCHER_MVC=0 leaves MvC out) MvC: builder/mvcb + its data
        from mvcb import pipeline as mvp
        have = {n for n, p in out}
        add("builder/mvcb", py)
        add("builder/mvcb/ckernels", py)          # (cpoc) MvC C kernels' adapters (src/mvk.wasm is in the worker: MVKC_WASM_B64)
        for rel in ("common/dsp/dsh.py", "common/dsp/dsm.py", "common/dsp/dsa.py", "common/dsp/dsp.py", "tools/nsp.py", "tools/nsp_codec.py",
                    "tools/nsp_huff.py", "tools/nsp_mid.py", "games/mvc/tools/codec2/dsr.py"):        # mvcb/kern.py's codec modules (imported from the repo)
            if rel not in have: out.append((rel, os.path.join(REPO, *rel.split("/")))); have.add(rel)
        out += [(n, p) for n, p in mvp.root_files() if n not in have]
        for sub in ("", "files", "tc"):
            d = os.path.join(mvp.DATA, sub)
            out += [("builder/data/mvc/" + (sub + "/" if sub else "") + f, os.path.join(d, f)) for f in sorted(os.listdir(d)) if os.path.isfile(os.path.join(d, f))]
    # (2026-11-27) sprite audit harnesses with game addresses in them (tools/ap/gt8*.py): no builder imports them
    return sorted({(n, p) for n, p in out if not (n.startswith("tools/ap/gt8") and n.endswith(".py"))})


def make_bundle():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name, path in bundle_files():
            zi = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)); zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, open(path, "rb").read())
    return buf.getvalue()


def readme_sections(md):
    """the sections of README.md the page shows -> {title: [paragraph or bullet text, ...]}"""
    out = {}; cur = None; new = True
    for line in md.splitlines():
        if line.startswith("## "):
            cur = line[3:].strip(); out[cur] = []; new = True
        elif cur is None or line.startswith("|"): continue
        elif not line.strip(): new = True
        elif line.startswith("- "): out[cur].append(line[2:].strip()); new = False
        elif new: out[cur].append(line.strip()); new = False
        else: out[cur][-1] += " " + line.strip()                   # continuation of a wrapped line
    return {k: out[k] for k in SHOW if k in out}


PREBAKED_URL = "https://pepasjc.github.io/xvsf-tag-team/prebaked/"     # gh-pages (tools/publish_page.sh); GitHub Pages
                                                                     # sends Access-Control-Allow-Origin: *, so a page
                                                                     # opened from disk can download it too


NO_PREBAKED = {"xvsf", "mvc", "mshvsf"}   # (2026-12-08) all: the page is not wired to pre-baked data any more (prebaked_config,
#   copy_prebaked and builder/xvb/prebaked.py stay for the record step and its test; the page config carries none)
NO_PREBAKED |= {g for g in os.environ.get("PATCHER_NO_PREBAKED", "").split(",") if g}   # (testing) e.g. PATCHER_NO_PREBAKED=mvc


def prebaked_config():
    """the pre-baked release images (builder/xvb/prebaked.py) -> {game: {image: {dir, files, bytes, variant, flags, sha1, keyed}}}:
    the worker downloads the folder next to the page (or from PREBAKED_URL) when the player asks for that image"""
    import sys
    sys.path.insert(0, os.path.join(REPO, "builder"))
    from xvb import prebaked as PB
    out = {}
    for d in (sorted(os.listdir(PB.DATA)) if os.path.isdir(PB.DATA) else []):
        g, i = d.split("_", 1); ix = PB.index(g, i)
        if g in NO_PREBAKED or d in NO_PREBAKED: continue
        if not ix or ix.get("format") != PB.FORMAT: continue
        pub, files = PB.published(g, i)
        out.setdefault(g, {})[i] = dict(image=i, dir=pub, files=files, variant=ix["variant"], flags=sorted(ix["flags"]), sha1=ix["sha1"],
                                        keyed=bool(ix.get("keyed")), bytes=sum(os.path.getsize(os.path.join(PB.folder(g, i), f)) for f in files))
    return out


def copy_prebaked(dest):
    """the pre-baked folders next to the page, as tools/publish_page.sh puts them on gh-pages (patcher/prebaked/ is
    git-ignored: the copy lets a local server, e.g. browser_test.cjs, serve the page as GitHub Pages will)"""
    import shutil
    from xvb import prebaked as PB
    cfg = prebaked_config()
    for g, p in ((g, p) for g, ims in cfg.items() for p in ims.values()):
        d = os.path.join(dest, p["dir"]); os.makedirs(d, exist_ok=True)
        for f in p["files"]:
            src, dst = os.path.join(PB.folder(g, p["image"]), f), os.path.join(d, f)
            if not (os.path.exists(dst) and os.path.getsize(dst) == os.path.getsize(src)): shutil.copyfile(src, dst)
    print("pre-baked data next to the page: %s" % ", ".join(p["dir"] for ims in cfg.values() for p in ims.values()))


def about_sections(md):
    """patcher/src/mshvsf.md -> {"intro": {title: [item, ...]}, "mshvsf": {...}}  (headings "## key: Title")"""
    out = {}; cur = None
    for line in md.splitlines():
        if line.startswith("## "):
            k, t = line[3:].split(":", 1); cur = out.setdefault(k.strip(), {}).setdefault(t.strip(), [])
        elif line.startswith("- ") and cur is not None: cur.append(line[2:].strip())
        elif line.strip() and cur is not None and cur: cur[-1] += " " + line.strip()
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pyodide", default=PYODIDE); ap.add_argument("--bundle-only", action="store_true")
    a = ap.parse_args()
    bundle = make_bundle()
    print("bundle: %d files, %d bytes, sha1 %s" % (len(bundle_files()), len(bundle), hashlib.sha1(bundle).hexdigest()))
    if a.bundle_only:
        open(os.path.join(HERE, "xvsf_bundle_nomvc.zip" if os.environ.get("PATCHER_MVC") == "0" else "xvsf_bundle.zip"), "wb").write(bundle); return
    src = lambda n: open(os.path.join(HERE, "src", n), encoding="utf-8").read()
    known = dict(xvsf=json.load(open(os.path.join(REPO, "builder", "data", "known.json"))),
                 mshvsf=json.load(open(os.path.join(REPO, "builder", "data", "mshvsf", "known.json"))))
    import sys
    sys.path.insert(0, os.path.join(REPO, "builder"))
    from xvb import pipeline as xvp
    from mshb import pipeline as msp
    release_flags = dict(xvsf={"2mb": xvp.tool_flags(False), "8mb": xvp.tool_flags(True)},          # the release images (no options)
                         mshvsf={"2mb": msp.tool_flags(), "8mb": msp.tool_flags(ap8=True)})
    if os.environ.get("PATCHER_MVC") != "0":                 # MvC: one configuration per variant (no options)
        known["mvc"] = json.load(open(os.path.join(REPO, "builder", "data", "mvc", "known.json")))
        release_flags["mvc"] = {"2mb": [], "8mb": []}
    cfg = dict(pyodide=a.pyodide if a.pyodide.endswith("/") else a.pyodide + "/", known=known, release_flags=release_flags,
               readme=readme_sections(open(os.path.join(REPO, "README.md"), encoding="utf-8").read()),
               bundle_sha1=hashlib.sha1(bundle).hexdigest(), about=about_sections(open(os.path.join(HERE, "src", "mshvsf.md"), encoding="utf-8").read()),
               about_pt=about_sections(open(os.path.join(HERE, "src", "about_pt.md"), encoding="utf-8").read()))      # PT-BR side panel (src/i18n.js: the other texts)
    adpcm = base64.b64encode(open(os.path.join(HERE, "wasm", "adpcm.wasm"), "rb").read()).decode()   # (patcher/wasm/build.sh)
    worker = (src("kernels.js") + "\n" + src("kernels_msh.js") + "\n" + src("kernels_mvc.js") + "\n" + src("zopfli.js") + "\n" +
              'const ADPCM_WASM_B64 = "%s";\n' % adpcm + src("xvk_wasm.js") + "\n" +
              'const XVKC_WASM_B64 = "%s";\n' % base64.b64encode(open(os.path.join(HERE, "src", "xvk.wasm"), "rb").read()).decode() +
              'const MVKC_WASM_B64 = "%s";\n' % base64.b64encode(open(os.path.join(HERE, "src", "mvk.wasm"), "rb").read()).decode() +   # (cpoc) MvC: builder/mvcb/ckernels
              src("worker.js"))     # (xvk.wasm: the C kernels, builder/xvb/ckernels: `python -m xvb.ckernels` in builder/)
    vz = os.path.join(HERE, "vendor", "zopfli")                # zopfli compiled to WebAssembly (Apache-2.0), for the 8 MB build
    zopfli = dict(glue=open(os.path.join(vz, "libzopfli.js"), encoding="utf-8").read(), wasm=json.load(open(os.path.join(vz, "libzopfli-wasm.json"))))
    page = src("page.html")
    rep = {"/*{{STYLE}}*/": src("style.css"), "/*{{APP}}*/": src("i18n.js") + chr(10) + src("app.js"),
           "{{WORKER}}": base64.b64encode(worker.encode()).decode(), "{{BUNDLE}}": base64.b64encode(bundle).decode(),
           "{{CONFIG}}": json.dumps(cfg).replace("</", "<\\/"), "{{ZOPFLI}}": json.dumps(zopfli).replace("</", "<\\/")}
    for k, v in rep.items():
        assert page.count(k) == 1, k
        page = page.replace(k, v)
    out = os.path.join(HERE, "index_nomvc.html" if os.environ.get("PATCHER_MVC") == "0" else "index.html")   # (PATCHER_MVC=0: a page without MvC)
    if os.environ.get("PATCHER_OUT"): out = os.path.join(HERE, os.environ["PATCHER_OUT"])                  # (developer: a test page next to it)
    open(out, "w", encoding="utf-8", newline="\n").write(page)
    print("wrote %s (%d bytes); Pyodide from %s" % (out, len(page.encode()), cfg["pyodide"]))


if __name__ == "__main__":
    main()
