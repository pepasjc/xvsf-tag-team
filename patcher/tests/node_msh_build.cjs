/* Developer harness: the browser's MSHvSF build under Node (same Pyodide, same bundle, same JavaScript kernels), with
 * the sub-worker jobs run one after the other in this process.  Prints stage times and the SHA-1 of the result.
 *
 *   python patcher/make.py --bundle-only
 *   PYODIDE_DIR=.../node_modules/pyodide node patcher/tests/node_msh_build.cjs DISC.bin [ARCADE.zip ...] [--flag ...]
 *     (no --flag: the release flags, as the page builds them by default)
 *   env RAM8=1: the 8 MB loader without an arcade set;  SPRITES_FROM=DIR: take the sprite tiers from DIR/<tier>/ instead of encoding them (to test the rest quickly)
 *   POPS=1: the PS2/PS3 twin (POPS_FORCE=1);  FULL=1: the full build also where the page takes the pre-baked data
 */
const fs = require("fs"), path = require("path"), crypto = require("crypto");
const XVK = require("../src/kernels.js");
const MSK = require("../src/kernels_msh.js");
const { loadPyodide } = require(path.join(process.env.PYODIDE_DIR, "pyodide.js"));

(async () => {
  const args = process.argv.slice(2);
  let flags = args.filter((a) => a.startsWith("--")); const files = args.filter((a) => !a.startsWith("--")).map((f) => path.resolve(f));
  const t0 = Date.now(), T = {};
  let py0 = null;                                     // PROFILE=1: cProfile per phase (the 25 most expensive functions by own time)
  const lap = (k, t) => {
    T[k] = ((Date.now() - t) / 1000); console.log("  %s %ss", k, T[k].toFixed(1));
    if (process.env.PROFILE && py0) {
      console.log(py0.runPython(["_xp.disable()", "import pstats, io", "_s = io.StringIO()", "pstats.Stats(_xp, stream=_s).sort_stats('tottime').print_stats(25)", "_s.getvalue()"].join(String.fromCharCode(10))));
      py0.runPython(["import cProfile", "_xp = cProfile.Profile()", "_xp.enable()"].join(String.fromCharCode(10)));
    }
  };
  const py = await loadPyodide({ indexURL: process.env.PYODIDE_DIR });
  await py.loadPackage("numpy");
  const GATE = require("./gate_hooks.cjs");          // release gate: XVSF_BUNDLE (the page's own bundle), PROBE_MISSING
  py.unpackArchive(new Uint8Array(fs.readFileSync(GATE.bundlePath(__dirname))), "zip", { extractDir: "/xvsf" });
  GATE.install(py);
  const mounts = {};
  files.forEach((f, i) => { const m = "/in" + i; py.FS.mkdir(m); py.FS.mount(py.FS.filesystems.NODEFS, { root: path.dirname(f) }, m); mounts[f] = m + "/" + path.basename(f); });
  py.runPython("import sys; sys.path.insert(0, '/xvsf/builder')");
  const web = py.pyimport("xvb.web"); web.use_js_kernels(XVK.forPyodide());
  const mweb = py.pyimport("mshb.web"); mweb.use_js_kernels(MSK.forPyodide(), XVK.forPyodide());
  const games = py.pyimport("games");
  let CK = null;                                      // the C kernels as WebAssembly (default; CK=0: the Python reference, slow) (patcher/src/xvk.wasm (+ msk.wasm)), as the page runs them
  if (process.env.CK !== "0") {
    CK = require("../src/xvk_wasm.js").create(fs.readFileSync(path.join(__dirname, "..", "src", "xvk.wasm")));
    mweb.use_c_kernels(CK.call);
    console.log("kernels: C (WebAssembly)");
  }
  if (process.env.PROFILE) { py0 = py; py.runPython(["import cProfile", "_xp = cProfile.Profile()", "_xp.enable()"].join(String.fromCharCode(10))); }
  console.log("runtime ready in %ss", ((Date.now() - t0) / 1000).toFixed(1));
  const disc = mounts[files[0]], arcade = files.slice(1).map((f) => mounts[f]);
  let t = Date.now();
  const idn = JSON.parse(games.identify_web(disc)); lap("identify", t);
  console.log("identify:", idn.status, idn.game, idn.message);
  if (idn.status !== "ok") process.exit(1);
  if (!flags.length) flags = JSON.parse(mweb.tool_flags(true, "off", arcade.length > 0 || !!process.env.RAM8));   // (the page: release_flags 2 MB / 8 MB)
  if (arcade.length) { const r = JSON.parse(mweb.check_arcade(JSON.stringify(arcade))); console.log("arcade:", r.status, r.message); }
  if (arcade.length) await py.loadPackage("scipy");      // as the page's worker (buildMsh): the arcade voices' limiter uses scipy.ndimage
  const log = (line) => { if (process.env.VERBOSE) console.log("   " + line); };
  // the page's worker: the release image without an arcade set comes from the pre-baked data (FULL=1: the full build)
  const pimg = arcade.length ? "8mb" : "2mb";
  if (!process.env.RAM8 && !process.env.POPS) console.log("pre-baked data into the file system: %ss", require("./prebaked_fs.cjs")(py, "mshvsf", pimg));
  const pb = !process.env.FULL && !process.env.RAM8 && !process.env.POPS ? web.prebaked_for("mshvsf", pimg, JSON.stringify(flags)) : "";
  let info;
  if (pb) { t = Date.now(); info = JSON.parse(web.prebaked_build("mshvsf", pb, disc, () => {}, log, JSON.stringify(arcade))); lap("pre-baked " + pb, t); }
  else {
  t = Date.now(); mweb.prepare(disc); lap("prepare", t);
  t = Date.now();
  if (CK) {                                  // the page's C path: plan here, the encoder jobs on worker threads
    const plan = mweb.sound_plan("[]");
    const meta = JSON.parse(plan.get(0)), arr = plan.get(1), buf = arr.getBuffer("i32"), inputs = buf.data.slice();
    buf.release(); arr.destroy(); plan.destroy();
    lap("sound plan, " + meta.length + " encoder jobs", t); t = Date.now();
    const out = await encodeThreads(meta, inputs, +(process.env.NENC || 12));
    lap("sound encode (" + (process.env.NENC || 12) + " threads)", t); t = Date.now();
    mweb.sound_results(JSON.stringify(meta), out);
  } else
  // the page's path: one job per character (here in this process, one after the other)
  for (let c = 0; c <= 0x17; c++) {          // 0x17: COMMON.SE
    const tc = Date.now(), a0 = mweb.a0_of(c), u = a0.toJs(); a0.destroy();
    const names = JSON.parse(mweb.sound_char(c, u));
    for (const n of names) { const b = mweb.sound_file(n), d = b.toJs(); b.destroy(); mweb.sound_put(n, d); }
    if (process.env.VERBOSE) console.log("   sound %d: %d files %ss", c, names.length, ((Date.now() - tc) / 1000).toFixed(1));
  }
  lap("sound, 24 bank jobs (one thread)", t);
  t = Date.now();
  const v8 = !!process.env.RAM8 || arcade.length > 0;   // (1.2) 2 MB: DSM2 tiers, 8 MB: DSM1 tiers
  const jobs = JSON.parse(mweb.sprite_jobs(v8));
  if (process.env.SPRITES_FROM) {
    for (const [tier, ch] of jobs) mweb.sprite_put(tier, ch, new Uint8Array(fs.readFileSync(path.join(process.env.SPRITES_FROM, tier, "SP_PL" + ch.toString(16).toUpperCase().padStart(2, "0") + ".DSP"))));
  } else {
    let k = 0;
    for (const [tier, ch] of jobs) {
      const tj = Date.now(), b = mweb.stock_dsp(ch), d = b.toJs(); b.destroy();
      const r = mweb.sprite_job(tier, ch, d), u8 = r.toJs(); r.destroy && r.destroy();
      mweb.sprite_put(tier, ch, u8);
      if (process.env.VERBOSE || ++k % 20 === 0) console.log("   sprite %d/%d %s %s %ss", k, jobs.length, tier, ch, ((Date.now() - tj) / 1000).toFixed(1));
    }
  }
  mweb.sprites_done(v8); lap("sprite jobs (one thread)", t);
  if (arcade.length) {
    t = Date.now();
    const r = JSON.parse(mweb.arcade_sub(JSON.stringify(arcade), disc, log, JSON.stringify(flags)));
    if (!r.ok) { console.log("arcade failed:", r.message); process.exit(1); }
    for (const n of r.files) { const b = mweb.arcade_file(n), u8 = b.toJs(); b.destroy(); mweb.arcade_put(n, u8); }
    lap("arcade frames", t);
  }
  t = Date.now();
  info = JSON.parse(mweb.build(disc, JSON.stringify(arcade), JSON.stringify(flags), "", idn.sha1, idn.size, () => {}, log, !!process.env.RAM8, !!process.env.POPS));
  lap("build", t);
  }
  if (!info.ok) { console.log("build failed:", info.code, info.message); process.exit(1); }
  console.log("times:", JSON.stringify(info.times));
  t = Date.now();
  const dg = JSON.parse(mweb.result_digest()); lap("digest", t);
  const exp = mweb.expected(info.variant, info.arcade_set || "", JSON.stringify(info.flags));
  console.log("%s  %s  %s", info.name, dg.sha1, exp ? (exp === dg.sha1 ? "= expected" : "*** expected " + exp) : "(no reference)");
  console.log("total %ss, WebAssembly memory %d MB", ((Date.now() - t0) / 1000).toFixed(1), Math.round(py._module.HEAPU8.length / 1048576));
  if (process.env.OUT) {      // write the image (slices of the input + new sectors), to compare with the CLI build
    const fd = fs.openSync(process.env.OUT, "w"), src = fs.openSync(files[0], "r");
    const n = mweb.result_run_count();
    for (let i = 0; i < n; i++) {
      const r = mweb.result_run(i), kind = r.get(0), first = r.get(1), x = r.get(2);
      if (kind === "src") { const b = Buffer.alloc(1 << 22); for (let o = 0; o < x; o += b.length) { const k = Math.min(b.length, x - o); fs.readSync(src, b, 0, k, first + o); fs.writeSync(fd, b, 0, k); } }
      else { const u8 = x.toJs(); fs.writeSync(fd, u8); x.destroy && x.destroy(); }
      r.destroy();
    }
    fs.closeSync(fd);
  }
  process.exit(exp && exp !== dg.sha1 ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });

function encodeThreads(meta, inputs, n) {
  const { Worker } = require("worker_threads");
  const src = "const {parentPort}=require('worker_threads');const fs=require('fs');" +
    "const K=require(" + JSON.stringify(path.join(__dirname, "..", "src", "xvk_wasm.js")) + ").create(fs.readFileSync(" + JSON.stringify(path.join(__dirname, "..", "src", "xvk.wasm")) + "));" +
    "parentPort.on('message',(m)=>{const o=K.sndEncode(m.x,m.prm);parentPort.postMessage({i:m.i,out:o},[o.buffer]);});";
  const offs = []; let total = 0;
  for (const m of meta) { offs.push(total); total += 16 * m[3]; }
  const out = new Uint8Array(total), order = meta.map((m, i) => i).sort((a, b) => meta[b][2] - meta[a][2] || a - b);
  return new Promise((resolve, reject) => {
    let next = 0, done = 0; const ws = [];
    const give = (w) => { if (next >= order.length) return; const i = order[next++], m = meta[i], x = inputs.slice(m[1], m[1] + m[2]); w.postMessage({ i, x, prm: m.slice(3) }, [x.buffer]); };
    if (!order.length) return resolve(out);
    for (let k = 0; k < Math.min(n, order.length); k++) {
      const w = new Worker(src, { eval: true });
      w.on("message", (r) => { out.set(r.out, offs[r.i]); if (++done === order.length) { ws.forEach((x) => x.terminate()); resolve(out); } else give(w); });
      w.on("error", reject); ws.push(w); give(w);
    }
  });
}
