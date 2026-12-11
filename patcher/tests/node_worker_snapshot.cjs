/* Issue #26: the picked File stops being readable during a long build.  This harness runs the PAGE's own worker
 * (taken out of index.html, like the release gate does) under Node, with the browser pieces it needs played here:
 *   File / Blob / FileReaderSync   sync-readable stand-ins; the user's File can be made to fail like Chrome's does
 *                                  ("Failed to execute 'readAsArrayBuffer' on 'FileReaderSync': A requested file or
 *                                  directory could not be found ...", NotFoundError) after N reads, or from a given moment on;
 *   sub-workers                    real worker_threads running the same worker source (the page's "spawn"); Blobs
 *                                  cross to them by reference (shared memory), as in a browser;
 *   OPFS (navigator.storage)       a folder on disk;  navigator.deviceMemory from DEVMEM (default 8).
 * Real Pyodide, real WORKERFS, the real bundle.
 *
 *   PYODIDE_DIR=work/pyodide-0.25.1 node patcher/tests/node_worker_snapshot.cjs DISC.bin [--page PAGE.html] [--quick] [--only 1,2,3]
 *
 * Checks:
 *   1. pick: the file fails after 3 reads -> the disc check says so, with "local drive" in the message (not an internal error)
 *   2. pick with DEVMEM=2 (the OPFS route) then the file dies -> the disc is verified, the copy is in OPFS
 *   3. (not with --quick) pick, the file dies right after the disc check, build the release image (2 MB): the build ends,
 *      SHA-1 = the expected one, and the image handed back reads in full (it is made of slices of the copy)
 * env: PYW / JSW sub-worker pool sizes (default 3 / 2);  SNAP=opfs: check 3 through the OPFS route;  VERBOSE=1: the build log.
 * Exit 0 = all PASS.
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
const args = process.argv.slice(2), opt = (n) => { const i = args.indexOf("--" + n); return i < 0 ? null : args[i + 1]; };
const PAGE = path.resolve(opt("page") || path.join(__dirname, "..", "index.html"));
const DISC = path.resolve(args.find((a, i) => !a.startsWith("--") && !["--page", "--only"].includes(args[i - 1])));
const QUICK = args.includes("--quick");
const ONLY = opt("only") ? opt("only").split(",").map(Number) : null;       // --only 3: run these checks (a failed read is fatal to Pyodide, as in a browser)
const want = (n) => (ONLY ? ONLY.includes(n) : n < 3 || !QUICK);
const html = fs.readFileSync(PAGE, "utf8");
const tag = (id) => { const m = html.match(new RegExp('<script[^>]*id="' + id + '"[^>]*>([\\s\\S]*?)</script>')); if (!m) throw new Error("no #" + id + " in " + PAGE); return m[1]; };
const SRC = Buffer.from(tag("worker-src"), "base64").toString("utf8");
const BUNDLE = Buffer.from(tag("bundle"), "base64");
const CFG = JSON.parse(tag("cfg"));
const PYO = path.resolve(process.env.PYODIDE_DIR || path.join(__dirname, "..", "..", "work", "pyodide-0.25.1")) + path.sep;
const OPFS = fs.mkdtempSync(path.join(os.tmpdir(), "xvsf_opfs_"));
const DEVMEM = +(process.env.DEVMEM || 8);
const verbose = !!process.env.VERBOSE;

workerScope({ src: SRC, devmem: DEVMEM, opfs: OPFS });
const env = { src: SRC, devmem: DEVMEM, opfs: OPFS };
const subs = {};
let waiter = null;
const inbox = [];
self.postMessage = (m) => {                   // worker -> page
  if (m.type === "spawn") {
    const t = new wt.Worker(__filename, { workerData: env }), ch = new wt.MessageChannel();
    subs[m.id] = t;
    t.on("error", (e) => setImmediate(() => self.onmessage({ data: { type: "suberror", id: m.id, message: String(e && e.message || e) } })));
    t.postMessage({ type: "port", port: ch.port2 }, [ch.port2]);
    setImmediate(() => self.onmessage({ data: { type: "spawned", id: m.id, port: wrapPort(ch.port1) } }));
    return;
  }
  if (m.type === "kill") { if (subs[m.id]) subs[m.id].terminate(); delete subs[m.id]; return; }
  if (m.type === "log") { if (verbose) console.log("   log:", m.line); return; }
  if (m.type === "progress" || m.type === "status") return;
  inbox.push(m); if (waiter) { const w = waiter; waiter = null; w(); }
};
const send = (m) => setImmediate(() => self.onmessage({ data: m }));
async function next(types) {
  for (;;) {
    const i = inbox.findIndex((m) => types.includes(m.type) || m.type === "error" || m.type === "failed");
    if (i >= 0) return inbox.splice(i, 1)[0];
    await new Promise((r) => { waiter = r; });
  }
}
const setDevmem = (g) => { navigator.deviceMemory = g; env.devmem = g; };
const opfsFiles = () => { const d = path.join(OPFS, "xvsf-snapshots"); return fs.existsSync(d) ? fs.readdirSync(d) : []; };

const results = [];
const check = (name, ok, detail) => { results.push([name, ok ? "PASS" : "FAIL", detail]); console.log("%s  %s  %s", ok ? "PASS" : "FAIL", name, detail || ""); };

(async () => {
  const t0 = Date.now();
  console.log("page %s (%s)", PAGE, crypto.createHash("sha1").update(html).digest("hex").slice(0, 12));
  send({ type: "init", pyodide: PYO, bundle: new Uint8Array(BUNDLE).buffer, zopfli: {}, pool: { py: +(process.env.PYW || 3), js: +(process.env.JSW || 2) } });
  const ready = await next(["ready"]);
  if (ready.type !== "ready") throw new Error("init: " + ready.message);
  console.log("worker ready in %ss", ((Date.now() - t0) / 1000).toFixed(1));

  // 1. the file is lost while it is being picked
  if (want(1)) {
    const f = userFile(DISC, 3);
    send({ type: "disc", file: f });
    const r = await next(["disc"]);
    const msg = r.type === "disc" ? r.result.message || "" : r.message || "";
    check("1 file lost at pick: clear message", r.type === "disc" && r.result.status === "unreadable" && /local drive/.test(msg), r.type + "/" + (r.result ? r.result.status : r.during) + ": " + msg.slice(0, 160));
  }
  // 2. OPFS route (a 2 GB device), then the file is lost
  if (want(2)) {
    setDevmem(2);
    const f = userFile(DISC);
    send({ type: "disc", file: f });
    const r = await next(["disc"]);
    f.kill();
    const files = opfsFiles();
    check("2 low memory: copy in OPFS, disc verified", r.type === "disc" && r.result.status === "ok" && files.length === 1 && fs.statSync(path.join(OPFS, "xvsf-snapshots", files[0])).size === f.size,
      r.type + "/" + (r.result ? r.result.status : r.message) + ", OPFS files " + JSON.stringify(files));
    setDevmem(DEVMEM);
  }
  if (want(3)) {
    // 3. a full build after the file is lost
    if (process.env.SNAP === "opfs") setDevmem(2);
    const f = userFile(DISC);
    send({ type: "disc", file: f });
    const r = await next(["disc"]);
    if (r.type !== "disc" || r.result.status !== "ok") { check("3 build after the file is lost", false, "disc: " + JSON.stringify(r).slice(0, 300)); }
    else {
      const readsAtVerify = f.reads();
      f.kill();
      const g = r.result.game, fl = CFG.release_flags[g]["2mb"];
      console.log("disc %s ok (%d reads of the picked file); file now lost; building %s %s", g, readsAtVerify, g, JSON.stringify(fl));
      const tB = Date.now();
      send({ type: "build", flags: fl, ram8: false });
      const d = await next(["done"]);
      if (d.type !== "done") check("3 build after the file is lost", false, d.type + ": " + (d.message || "").slice(0, 300));
      else {
        let sha = null, err = null;
        try {                                   // the image as the page hands it back
          const h = crypto.createHash("sha1"); for (let a = 0; a < d.blob.size; a += 64 << 20) h.update(new Uint8Array(await d.blob.slice(a, a + (64 << 20)).arrayBuffer()));
          sha = h.digest("hex");
        } catch (e) { err = String(e.message || e); }
        check("3 build after the file is lost", d.sha1 === d.expected && sha === d.sha1,
          "sha1 " + d.sha1 + (d.sha1 === d.expected ? " = expected" : " expected " + d.expected) + ", image read back " + (err ? "FAILED " + err : sha === d.sha1 ? "ok" : sha) +
          ", " + ((Date.now() - tB) / 1000).toFixed(0) + " s, reads of the lost file after verify " + (f.reads() - readsAtVerify));
      }
    }
  }
  console.log("\n%d PASS, %d FAIL  (%ss)", results.filter((x) => x[1] === "PASS").length, results.filter((x) => x[1] === "FAIL").length, ((Date.now() - t0) / 1000).toFixed(0));
  fs.rmSync(OPFS, { recursive: true, force: true });
  process.exit(results.every((x) => x[1] === "PASS") ? 0 : 1);
})().catch((e) => { console.error(e); try { fs.rmSync(OPFS, { recursive: true, force: true }); } catch (e2) { /* */ } process.exit(2); });
