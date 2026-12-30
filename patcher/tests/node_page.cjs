/* The page's build under Node: the worker taken out of index.html, real Pyodide, real WORKERFS, the bundle of the page, with
 * the browser pieces it needs played here:
 *   File / Blob / FileReaderSync   sync-readable stand-ins; the user's File can be made to fail like Chrome's does
 *                                  ("Failed to execute 'readAsArrayBuffer' on 'FileReaderSync': A requested file or
 *                                  directory could not be found ...", NotFoundError) after N reads, or from a given moment on;
 *   task workers                   real worker_threads running the same worker source (the page's "spawn"); Blobs
 *                                  cross to them by reference (shared memory), as in a browser;
 *   OPFS (navigator.storage)       a folder on disk;  navigator.deviceMemory from DEVMEM (default 8).
 *
 *   PYODIDE_DIR=DIR node patcher/tests/node_page.cjs DISC.bin [ARCADE.zip ...] [--page PAGE.html] [--only 1,2,3] [--workers N] [--out FILE] [--verbose]
 *
 * Checks:
 *   1. pick: the file fails after 3 reads -> the disc check says so, with "local drive" in the message
 *   2. pick with 2 GB of memory (the OPFS route), then the file dies -> the disc is verified, the copy is in OPFS
 *   3. (with an arcade set) pick, the disc file dies right after its check, build: the image has the recorded SHA-1, and what the
 *      page hands back reads in full (it is made of slices of the copy).  --out writes it.  Prints the time per step.
 * env: SNAP=opfs: check 3 through the OPFS route.  Exit 0 = all PASS.
 */
const fs = require("fs"), path = require("path"), os = require("os"), crypto = require("crypto"), vm = require("vm");
const wt = require("worker_threads");

const NOTFOUND_SYNC = "Failed to execute 'readAsArrayBuffer' on 'FileReaderSync': A requested file or directory could not be found at the time an operation was processed.";
const NOTFOUND = "A requested file or directory could not be found at the time an operation was processed.";

/* ------------------------------------------------------------------ Blob / File stand-ins (shared across threads) */
// a segment: {path, off, len, life?: SharedArrayBuffer Int32[dead, reads, dieAfter]} or {sab: SharedArrayBuffer, off, len}
class FakeBlob {
  constructor(parts, opts) {
    this.segs = []; this.type = (opts && opts.type) || "";
    for (const p of parts || []) {
      if (p instanceof FakeBlob) this.segs.push(...p.segs);
      else if (p && p.__fb) this.segs.push(...p.segs);
      else {
        const u = p instanceof ArrayBuffer || p instanceof SharedArrayBuffer ? new Uint8Array(p) : ArrayBuffer.isView(p) ? new Uint8Array(p.buffer, p.byteOffset, p.byteLength) : new TextEncoder().encode(String(p));
        if (!u.length) continue;
        const sab = new SharedArrayBuffer(u.length); new Uint8Array(sab).set(u);
        this.segs.push({ sab, off: 0, len: u.length });
      }
    }
    this.size = this.segs.reduce((a, s) => a + s.len, 0);
  }
  slice(a, b) {
    const n = this.size; a = a === undefined ? 0 : a < 0 ? Math.max(0, n + a) : Math.min(a, n); b = b === undefined ? n : b < 0 ? Math.max(0, n + b) : Math.min(b, n);
    const out = Object.create(Object.getPrototypeOf(this) === FakeFile.prototype ? FakeBlob.prototype : Object.getPrototypeOf(this));
    out.type = ""; out.segs = []; out.size = Math.max(0, b - a);
    let pos = 0;
    for (const s of this.segs) {
      const s0 = pos, s1 = pos + s.len; pos = s1;
      const x0 = Math.max(a, s0), x1 = Math.min(b, s1);
      if (x1 > x0) out.segs.push({ ...s, off: s.off + (x0 - s0), len: x1 - x0 });
    }
    return out;
  }
  _readSync() {
    const out = new Uint8Array(this.size); let o = 0;
    for (const s of this.segs) {
      if (s.path) {
        if (s.life) {
          const L = new Int32Array(s.life), r = Atomics.add(L, 1, 1) + 1;
          if (L[2] > 0 && r > L[2]) Atomics.store(L, 0, 1);
          if (Atomics.load(L, 0)) { const e = new DOMException(NOTFOUND_SYNC, "NotFoundError"); throw e; }
        }
        const fd = fs.openSync(s.path, "r");
        try { let k = 0; while (k < s.len) { const n = fs.readSync(fd, out, o + k, s.len - k, s.off + k); if (!n) throw new Error("short read " + s.path); k += n; } }
        finally { fs.closeSync(fd); }
      } else out.set(new Uint8Array(s.sab, s.off, s.len), o);
      o += s.len;
    }
    return out.buffer;
  }
  async arrayBuffer() {
    try { return this._readSync(); }
    catch (e) { if (e instanceof DOMException) throw new DOMException(NOTFOUND, "NotFoundError"); throw e; }
  }
}
class FakeFile extends FakeBlob {
  constructor(parts, name, opts) { super(parts, opts); this.name = String(name); this.lastModified = (opts && opts.lastModified) || 0; }
}
const userFile = (p, dieAfter) => {           // the File the user picked; .kill() = the browser lost it
  const f = Object.create(FakeFile.prototype), life = new SharedArrayBuffer(12);
  new Int32Array(life)[2] = dieAfter || 0;
  f.name = path.basename(p); f.type = ""; f.lastModified = 0; f.size = fs.statSync(p).size;
  f.segs = [{ path: p, off: 0, len: f.size, life }];
  f.kill = () => Atomics.store(new Int32Array(life), 0, 1);
  f.reads = () => new Int32Array(life)[1];
  return f;
};
class FakeFileReaderSync { readAsArrayBuffer(b) { return b._readSync(); } }

// structured clone across threads: Blobs become descriptors and come back as Blobs (the data is shared, not copied)
function ser(x) {
  if (x instanceof FakeBlob) return { __fb: true, file: x instanceof FakeFile, name: x.name, lastModified: x.lastModified, type: x.type, size: x.size, segs: x.segs };
  if (Array.isArray(x)) return x.map(ser);
  if (x && typeof x === "object" && Object.getPrototypeOf(x) === Object.prototype) { const o = {}; for (const k of Object.keys(x)) o[k] = ser(x[k]); return o; }
  return x;
}
function revive(x) {
  if (x && x.__fb) { const b = Object.create((x.file ? FakeFile : FakeBlob).prototype); Object.assign(b, x); delete b.__fb; delete b.file; return b; }
  if (Array.isArray(x)) return x.map(revive);
  if (x && typeof x === "object" && Object.getPrototypeOf(x) === Object.prototype) { for (const k of Object.keys(x)) x[k] = revive(x[k]); return x; }
  return x;
}
function wrapPort(real) {
  const w = { postMessage(m, t) { real.postMessage(ser(m), (t || []).filter((b) => b instanceof ArrayBuffer)); },
    close() { real.close(); } };
  Object.defineProperty(w, "onmessage", { set(fn) { real.removeAllListeners("message"); real.on("message", (d) => fn({ data: revive(d) })); } });
  return w;
}

/* ------------------------------------------------------------------ OPFS stand-in: a folder */
function fakeOpfs(root) {
  fs.mkdirSync(root, { recursive: true });
  const dirH = (d) => ({
    kind: "directory",
    async getDirectoryHandle(n, o) { const p = path.join(d, n); if (!fs.existsSync(p)) { if (!(o && o.create)) throw new DOMException("no " + n, "NotFoundError"); fs.mkdirSync(p); } return dirH(p); },
    async getFileHandle(n, o) {
      const p = path.join(d, n);
      if (!fs.existsSync(p)) { if (!(o && o.create)) throw new DOMException("no " + n, "NotFoundError"); fs.writeFileSync(p, ""); }
      return { kind: "file", name: n,
        async createWritable() { const fd = fs.openSync(p, "w"); return {
          async write(b) { const u = b instanceof ArrayBuffer ? new Uint8Array(b) : new Uint8Array(b.buffer, b.byteOffset, b.byteLength); fs.writeSync(fd, u); },
          async close() { fs.closeSync(fd); }, async abort() { fs.closeSync(fd); } }; },
        async getFile() { const f = Object.create(FakeFile.prototype); f.name = n; f.type = ""; f.lastModified = 0; f.size = fs.statSync(p).size; f.segs = f.size ? [{ path: p, off: 0, len: f.size }] : []; return f; } };
    },
    async *entries() { for (const n of fs.readdirSync(d)) yield [n, null]; },
    async removeEntry(n) { fs.rmSync(path.join(d, n), { force: true }); },
  });
  return { async getDirectory() { return dirH(root); }, async estimate() { return { quota: 64 * 2 ** 30, usage: 0 }; } };
}

/* ------------------------------------------------------------------ a worker scope (this thread or a sub-worker thread) */
function workerScope(env) {
  globalThis.self = globalThis;
  globalThis.Blob = FakeBlob; globalThis.File = FakeFile; globalThis.FileReaderSync = FakeFileReaderSync;
  globalThis.importScripts = (url) => { globalThis.loadPyodide = require(url).loadPyodide; };
  Object.defineProperty(globalThis, "navigator", { configurable: true, writable: true,
    value: { userAgent: "Node.js/" + process.versions.node, hardwareConcurrency: os.cpus().length, deviceMemory: env.devmem, storage: env.opfs ? fakeOpfs(env.opfs) : undefined } });
  vm.runInThisContext(env.src, { filename: "worker.js" });
}

if (!wt.isMainThread) {                       // a sub-worker
  workerScope(wt.workerData);
  wt.parentPort.on("message", (m) => { if (m.type === "port") self.onmessage({ data: { type: "port", port: wrapPort(m.port) } }); });
  return;
}

/* ------------------------------------------------------------------ the page */
const args = process.argv.slice(2), VALUE = ["--page", "--only", "--workers", "--out"], opt = (n) => { const i = args.indexOf("--" + n); return i < 0 ? null : args[i + 1]; };
const given = args.filter((a, i) => !a.startsWith("--") && !VALUE.includes(args[i - 1])).map((f) => path.resolve(f));
const PAGE = path.resolve(opt("page") || path.join(__dirname, "..", "index.html")), DISC = given[0], ARCADE = given.slice(1);
const ONLY = opt("only") ? opt("only").split(",").map(Number) : null, want = (n) => (ONLY ? ONLY.includes(n) : n < 3 || ARCADE.length > 0);
const html = fs.readFileSync(PAGE, "utf8");
const tag = (id) => { const m = html.match(new RegExp('<script[^>]*id="' + id + '"[^>]*>([\\s\\S]*?)</script>')); if (!m) throw new Error("no #" + id + " in " + PAGE); return m[1]; };
const SRC = Buffer.from(tag("worker-src"), "base64").toString("utf8"), BUNDLE = Buffer.from(tag("bundle"), "base64");
const PYO = path.resolve(process.env.PYODIDE_DIR || path.join(__dirname, "..", "..", "work", "pyodide-0.25.1")) + path.sep;
const OPFS = fs.mkdtempSync(path.join(os.tmpdir(), "xvsf_opfs_"));
const DEVMEM = +(process.env.DEVMEM || 8), verbose = args.includes("--verbose");

const env = { src: SRC, devmem: DEVMEM, opfs: OPFS };
workerScope(env);
const subs = {}, inbox = [], stages = {};
let waiter = null, peak = 0;
self.postMessage = (m) => {                   // front desk -> page
  if (m.type === "spawn") {
    const t = new wt.Worker(__filename, { workerData: env, resourceLimits: { maxOldGenerationSizeMb: 4096 } }), ch = new wt.MessageChannel();
    subs[m.id] = t;
    t.on("error", (e) => setImmediate(() => self.onmessage({ data: { type: "suberror", id: m.id, message: String(e && e.message || e) } })));
    t.postMessage({ type: "port", port: ch.port2 }, [ch.port2]);
    setImmediate(() => self.onmessage({ data: { type: "spawned", id: m.id, port: wrapPort(ch.port1) } }));
    return;
  }
  if (m.type === "kill") { if (subs[m.id]) subs[m.id].terminate(); delete subs[m.id]; return; }
  if (m.type === "log") { if (verbose || /^step |workers$|^Traceback|Error|^  File/.test(m.line)) console.log("   [%ss] %s", ((Date.now() - T0) / 1000).toFixed(0), m.line); return; }
  if (m.type === "progress") { const s = stages[m.stage] = stages[m.stage] || { t0: Date.now() }; if (m.frac >= 1) s.t1 = Date.now(); peak = Math.max(peak, process.memoryUsage().rss); return; }
  if (m.type === "status" || m.type === "plan") return;
  inbox.push(m); if (waiter) { const w = waiter; waiter = null; w(); }
};
const T0 = Date.now();
const send = (m) => setImmediate(() => self.onmessage({ data: m }));
async function next(type) {
  for (;;) {
    const i = inbox.findIndex((m) => m.type === type || m.type === "error");
    if (i >= 0) return inbox.splice(i, 1)[0];
    await new Promise((r) => { waiter = r; });
  }
}
const setDevmem = (g) => { navigator.deviceMemory = g; env.devmem = g; };
const opfsFiles = () => { const d = path.join(OPFS, "xvsf-snapshots"); return fs.existsSync(d) ? fs.readdirSync(d) : []; };
const results = [];
const check = (name, ok, detail) => { results.push(ok); console.log("%s  %s  %s", ok ? "PASS" : "FAIL", name, detail || ""); };

(async () => {
  console.log("page %s (%s)", PAGE, crypto.createHash("sha1").update(html).digest("hex").slice(0, 12));
  send({ type: "init", pyodide: PYO, bundle: new Uint8Array(BUNDLE).buffer, pool: { workers: +(opt("workers") || 4) } });
  const ready = await next("ready");
  if (ready.type !== "ready") throw new Error("init: " + ready.message);
  console.log("ready in %ss", ((Date.now() - T0) / 1000).toFixed(1));

  if (want(1)) {                              // 1. the file is lost while it is being picked
    send({ type: "disc", file: userFile(DISC, 3) });
    const r = await next("disc"), msg = (r.result && r.result.message) || r.message || "";
    check("1 file lost at pick: clear message", r.type === "disc" && r.result.status === "unreadable" && /local drive/.test(msg), msg.slice(0, 160));
  }
  if (want(2)) {                              // 2. OPFS route (a 2 GB device), then the file is lost
    setDevmem(2);
    const f = userFile(DISC); send({ type: "disc", file: f });
    const r = await next("disc"); f.kill();
    const files = opfsFiles();
    check("2 low memory: copy in OPFS, disc verified", r.type === "disc" && r.result.status === "ok" && files.length === 1 && fs.statSync(path.join(OPFS, "xvsf-snapshots", files[0])).size === f.size,
      (r.result ? r.result.status : r.message) + ", OPFS files " + JSON.stringify(files));
    setDevmem(DEVMEM);
  }
  if (want(3)) {                              // 3. the build, after the disc file is lost
    if (process.env.SNAP === "opfs") setDevmem(2);
    const f = userFile(DISC); send({ type: "disc", file: f });
    const r = await next("disc");
    if (r.type !== "disc" || r.result.status !== "ok") throw new Error("disc: " + JSON.stringify(r).slice(0, 300));
    f.kill(); const reads = f.reads();
    send({ type: "arcade", files: ARCADE.map((p) => userFile(p)) });
    const a = await next("arcade");
    if (a.type !== "arcade" || a.result.status !== "ok") throw new Error("arcade: " + JSON.stringify(a).slice(0, 300));
    console.log("%s, arcade set %s", r.result.title, a.result.set);
    const tB = Date.now(); send({ type: "build" });
    const d = await next("done");
    if (d.type !== "done") check("3 build", false, (d.message || "").slice(0, 400));
    else {
      const h = crypto.createHash("sha1"), out = opt("out") ? fs.openSync(opt("out"), "w") : null;       // the image as the page hands it back
      for (let p = 0; p < d.blob.size; p += 64 << 20) { const b = new Uint8Array(await d.blob.slice(p, p + (64 << 20)).arrayBuffer()); h.update(b); if (out) fs.writeSync(out, b); }
      const sha = h.digest("hex");
      for (const [k, s] of Object.entries(stages)) if (d.work[k] !== undefined) console.log("  %s %ss of work, from %ss to %ss", k.padEnd(12), d.work[k].toFixed(1).padStart(7), ((s.t0 - tB) / 1000).toFixed(0), ((s.t1 - tB) / 1000).toFixed(0));
      console.log("  %d workers, %ss (steps %ss), peak memory %d MB", d.workers, d.seconds.toFixed(0), d.stepSeconds.toFixed(0), Math.round(peak / 1048576));
      check("3 build after the disc file is lost", d.sha1 === d.expected && sha === d.sha1 && f.reads() === reads,
        d.name + ": SHA-1 " + d.sha1 + (d.sha1 === d.expected ? " = expected" : ", expected " + d.expected) + (sha === d.sha1 ? "" : ", read back " + sha));
    }
  }
  console.log("\n%d PASS, %d FAIL  (%ss)", results.filter((x) => x).length, results.filter((x) => !x).length, ((Date.now() - T0) / 1000).toFixed(0));
  fs.rmSync(OPFS, { recursive: true, force: true });
  process.exit(results.every((x) => x) ? 0 : 1);
})().catch((e) => { console.error(e); try { fs.rmSync(OPFS, { recursive: true, force: true }); } catch (e2) { /* */ } process.exit(2); });
