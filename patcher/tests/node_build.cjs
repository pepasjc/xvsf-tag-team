/* Developer harness: run the browser build under Node (same Pyodide, same bundle, same JavaScript kernels).
 * Quicker to iterate on than a browser, and it prints stage times.  Not a substitute for the browser test.
 *
 *   python patcher/make.py --bundle-only
 *   npm i pyodide@0.25.1            (anywhere; pass that folder's node_modules/pyodide as PYODIDE_DIR)
 *   PYODIDE_DIR=.../node_modules/pyodide node patcher/tests/node_build.cjs DISC.bin [ARCADE.zip ...] [--flag ...]
 *   (no --flag: the release image's flags, as the page sends them);  FULL=1: the full build also where the page takes
 *   the pre-baked data (builder/data/prebaked)
 *   POPS=1: the PS2/PS3 twin (POPS_FORCE=1)
 */
const fs = require("fs"), path = require("path"), crypto = require("crypto");
const XVK = require("../src/kernels.js");
const { loadPyodide } = require(path.join(process.env.PYODIDE_DIR, "pyodide.js"));

(async () => {
  const args = process.argv.slice(2);
  let flags = args.filter((a) => a.startsWith("--")); const files = args.filter((a) => !a.startsWith("--")).map((f) => path.resolve(f));
  const t0 = Date.now();
  const py = await loadPyodide({ indexURL: process.env.PYODIDE_DIR });
  await py.loadPackage("numpy");
  const GATE = require("./gate_hooks.cjs");          // release gate: XVSF_BUNDLE (the page's own bundle), PROBE_MISSING
  py.unpackArchive(new Uint8Array(fs.readFileSync(GATE.bundlePath(__dirname))), "zip", { extractDir: "/xvsf" });
  GATE.install(py);
  const mounts = {};
  files.forEach((f, i) => {
    const m = "/in" + i; py.FS.mkdir(m); py.FS.mount(py.FS.filesystems.NODEFS, { root: path.dirname(f) }, m);
    mounts[f] = m + "/" + path.basename(f);
  });
  py.runPython("import sys; sys.path.insert(0, '/xvsf/builder')\nfrom xvb import web");
  const web = py.pyimport("xvb.web");
  if (!flags.length)                                  // no flags given: the release image, as the page asks for it (app.js flags():
    flags = JSON.parse(py.runPython(                  //  CFG.release_flags = pipeline.tool_flags(), 2 MB / with an arcade set)
      "import json\nfrom xvb import pipeline\njson.dumps(pipeline.tool_flags(" + (files.length > 1 ? "True" : "False") + "))"));
  web.use_js_kernels(XVK.forPyodide());
  let CK = null;                                      // the C kernels as WebAssembly (default; CK=0: the slow reference) (patcher/src/xvk.wasm), as the page runs them
  if (process.env.CK !== "0") {
    CK = require("../src/xvk_wasm.js").create(fs.readFileSync(path.join(__dirname, "..", "src", "xvk.wasm")));
    web.use_c_kernels(CK.call);
    console.log("kernels: C (WebAssembly)");
  }
  // (no zopfli shim: the 8 MB release packs with zlib level 9, as the page does: worker.js buildXvsf)
  console.log("runtime ready in %ss", ((Date.now() - t0) / 1000).toFixed(1));
  const idn = JSON.parse(web.identify(mounts[files[0]]));
  console.log("identify:", idn.status, idn.message);
  let last = "";
  const progress = (stage, f, text) => { if (stage !== last) { last = stage; console.log("* " + stage); } };
  const log = (line) => { if (process.env.VERBOSE) console.log("   " + line); };
  const t1 = Date.now();
  // the page's worker: the release image without an arcade set comes from the pre-baked data (FULL=1: the full build)
  const pimg = files.length > 1 ? "8mb" : "2mb", arcJson = JSON.stringify(files.slice(1).map((f) => mounts[f]));
  if (!process.env.POPS) console.log("pre-baked data into the file system: %ss", require("./prebaked_fs.cjs")(py, "xvsf", pimg));
  const pb = !process.env.FULL && !process.env.POPS ? web.prebaked_for("xvsf", pimg, JSON.stringify(flags)) : "";
  if (process.env.SND_PLAN && !pb) {
    // the page's path: plan the sound encoder jobs, run them (here one after the other), memo, sprites, build
    web.prepare(mounts[files[0]]);
    const plan = web.sound_plan(mounts[files[0]], JSON.stringify(files.slice(1).map((f) => mounts[f])), JSON.stringify(flags));
    const meta = JSON.parse(plan.get(0)), arr = plan.get(1), buf = arr.getBuffer("i32"), inputs = buf.data.slice();
    buf.release(); arr.destroy(); plan.destroy();
    let total = 0; meta.forEach((m) => { total += 16 * m[3]; });
    const out = new Uint8Array(total); let o = 0; const ts = Date.now();
    for (const m of meta) { const [nblk, s1, s2, K, M, B, R] = m.slice(3), r = new Uint8Array(16 * nblk); if (CK) r.set(CK.sndEncode(inputs.subarray(m[1], m[1] + m[2]), [nblk, s1, s2, K, M, B, R])); else XVK.snd_encode(inputs.subarray(m[1], m[1] + m[2]), nblk, s1, s2, K, M, B, R, r); out.set(r, o); o += r.length; }
    console.log("sound plan: %d jobs, %d samples, encoded in %ss (sequential)", meta.length, inputs.length, ((Date.now() - ts) / 1000).toFixed(1));
    web.sound_results(JSON.stringify(meta), out);
  }
  if (pb) console.log("* pre-baked " + pb);
  if (process.env.PROFILE) py.runPython(["import cProfile", "_xv_prof = cProfile.Profile()", "_xv_prof.enable()"].join("\n"));   // PROFILE=1: per-function times
  const info = JSON.parse(pb ? web.prebaked_build("xvsf", pb, mounts[files[0]], progress, log, arcJson)
    : web.build(mounts[files[0]], JSON.stringify(files.slice(1).map((f) => mounts[f])), JSON.stringify(flags), "", idn.sha1, idn.size, progress, log, !!process.env.POPS));
  console.log(info.ok ? "build ok" : "build FAILED: " + info.message, "in", ((Date.now() - t1) / 1000).toFixed(1), "s");
  if (process.env.PROFILE) {
    console.log(py.runPython(["_xv_prof.disable()", "import pstats, io", "_s = io.StringIO()", "_p = pstats.Stats(_xv_prof, stream=_s)",
      "_p.sort_stats('tottime').print_stats(40)", "_p.sort_stats('cumtime').print_stats(60)", "_s.getvalue()"].join("\n")));
    console.log("kernel times (" + (CK ? "C / WebAssembly" : "JavaScript") + ", calls / s):", web.kernel_times());
  }
  if (!info.ok) process.exit(2);
  console.log("times:", JSON.stringify(info.times), "sprites:", JSON.stringify(info.sprites));
  const dg = JSON.parse(web.result_digest());
  console.log("sha1", dg.sha1, "size", dg.size, "expected", web.expected(info.variant, info.arcade_set || "", JSON.stringify(info.flags)));
  // the image as the page assembles it: source slices + new sectors (hash again, from the parts)
  const h = crypto.createHash("sha1"); const fd = fs.openSync(files[0], "r"); let newBytes = 0;
  for (let i = 0; i < web.result_run_count(); i++) {
    const r = web.result_run(i); const kind = r.get(0), first = r.get(1), x = r.get(2);
    if (kind === "src") {
      const buf = Buffer.alloc(1 << 22);
      for (let off = 0; off < x;) { const n = fs.readSync(fd, buf, 0, Math.min(buf.length, x - off), first + off); h.update(buf.subarray(0, n)); off += n; }
    } else { const u8 = x.toJs(); h.update(u8); newBytes += u8.length; }
    r.destroy();
  }
  console.log("sha1 from parts", h.digest("hex"), "new bytes", newBytes, "total", ((Date.now() - t0) / 1000).toFixed(1), "s", "rss MB", (process.memoryUsage().rss / 1048576).toFixed(0));
})().catch((e) => { console.error(e); process.exit(1); });
