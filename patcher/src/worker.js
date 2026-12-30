/* The page's workers.  (make.py puts xvk_wasm.js in front of this file and the page starts the result from a Blob, so it
 * also runs when the page is opened from file://.)
 *
 * Every worker loads Pyodide (CPython compiled to WebAssembly) and unpacks the bundle: builder/tag20 and the build tools it
 * runs (builder/data/tag20).  The hot loops are the C kernels of builder/xvb/ckernels and of pepa, as WebAssembly.
 *
 * The first worker is the front desk.  It copies the user's files once when they are picked (a snapshot in memory or in
 * the browser's private storage: the picked File itself can stop being readable during a build, issue #26), checks them,
 * hands out the tasks of a build and puts the finished image together.  The other workers run the tasks, one at a time.
 * They all see the same files: the snapshots are mounted read-only through WORKERFS (read in slices on demand), and what a
 * task wrote goes round as a Blob, mounted the same way.
 *
 * Messages in:   {type:"init", pyodide, bundle:ArrayBuffer, pool:{workers, snap}}
 *                {type:"disc", file}            identify and check a disc image
 *                {type:"arcade", files:[...]}   check an arcade ROM set (for the game of the disc)
 *                {type:"build"}                 build with the files given before
 * Messages out:  {type:"ready"} {type:"status", text} {type:"disc", result} {type:"arcade", result}
 *                {type:"plan", steps} {type:"progress", stage, frac} {type:"log", line} {type:"done", ...} {type:"error", message}
 * Task worker:   {type:"start", pyodide, bundle, disc:Blob, arcade:Blob, game, region} -> {type:"started"}
 *                {type:"main", key, maps, sync} -> {type:"result", r, blobs, jobs}       a step (r.fork: it asked for jobs)
 *                {type:"job", key, fn, args, sync} -> {type:"result", r, blobs, value}   one job
 *                sync = {files: [[path, Blob], ...], gone: [path, ...]}: what the others wrote since this worker's last task
 * Cancelling = the page terminates every worker and starts a new front desk.
 */
"use strict";
let py = null, web = null, cfg = null;
let mountSeq = 0;
let disc = null, discPath = null, discInfo = null, arcadeFiles = [], arcadeSet = null, arcadeZip = null;
let replyPort = null;                         // a task worker answers through the port the page gave it
const post = (m, t) => (replyPort || self).postMessage(m, t || []);

/* Task workers are started by the PAGE (app.js "spawn"), which hands this worker one end of a MessageChannel and the new
 * worker the other: a worker cannot start another one from a blob: URL when the page is opened from file:// (opaque
 * origin).  spawnSub() returns a stand-in with the Worker interface. */
let subSeq = 0;
const subPending = {}, subErr = {};
function spawnSub() {
  const id = ++subSeq, q = [];
  const sp = { port: null, onmessage: null, onerror: null,
    postMessage(m, t) { if (sp.port) sp.port.postMessage(m, t || []); else q.push([m, t || []]); },
    terminate() { post({ type: "kill", id }); if (sp.port) sp.port.close(); delete subPending[id]; delete subErr[id]; } };
  subPending[id] = (port) => { sp.port = port; port.onmessage = (ev) => sp.onmessage && sp.onmessage(ev); for (const [m, t] of q) port.postMessage(m, t); q.length = 0; };
  subErr[id] = (message) => sp.onerror && sp.onerror({ message });
  post({ type: "spawn", id });
  return sp;
}

const arcName = (f, i) => "set" + i + "_" + String(f.name || "set.zip").replace(/[^A-Za-z0-9._-]/g, "_").replace(/(\.zip)?$/i, ".zip");
function mount(items) {
  // items: [{name, data: Blob}] -> their folder; WORKERFS reads them with FileReaderSync, slice by slice
  const dir = "/m" + (++mountSeq);
  py.FS.mkdir(dir); py.FS.mount(py.FS.filesystems.WORKERFS, { blobs: items }, dir);
  return dir;
}
function unmount(dir) { if (dir) try { py.FS.unmount(dir); py.FS.rmdir(dir); } catch (e) { /* not mounted */ } }

/* ---------------------------------------------------------------- snapshots of the user's files */
// (issue #26) The File the user picked is only a handle: the browser reads it from its folder on every
// access, and a build of an hour lost it ("readAsArrayBuffer on FileReaderSync: A requested file or directory could not
// be found": a cloud-synced / USB / network folder, the file touched, sleep, a dropped permission).  So every file is
// copied once, right when it is picked, and everything after that (verification, the build, the sub-workers, the
// image handed back) reads only the copy:
//   memory: a Blob put together from chunks (the browser keeps big Blobs in its blob store, paged to disk when large;
//           it is posted to the sub-workers by reference, never duplicated);
//   OPFS:   the browser's private storage (navigator.storage.getDirectory), on disk; first choice on a device that
//           reports 4 GB or less (navigator.deviceMemory) for a big file, the fallback when the memory copy fails.
// A copy keeps the File interface (name, size, slice), so the rest of the worker does not change.
const SNAP_CHUNK = 16 << 20, SNAP_FOLD = 128 << 20, SNAP_DIR = "xvsf-snapshots", SNAP_STALE_MS = 24 * 3600e3;
const snapHeld = {};                          // slot ("disc" / "arcade") -> [{name, release}] of this worker's OPFS copies

class SourceError extends Error {}            // reading the user's file failed (as opposed to storing the copy)

async function readChunk(file, a, b) {
  try { return await file.slice(a, b).arrayBuffer(); }
  catch (e) { throw new SourceError(String((e && e.message) || e)); }
}

async function snapMemory(file, onFrac) {
  // chunks folded into a Blob every SNAP_FOLD bytes: the worker holds at most SNAP_FOLD of loose chunks
  let acc = new Blob([]), parts = [], loose = 0;
  for (let a = 0; a < file.size; a += SNAP_CHUNK) {
    const buf = await readChunk(file, a, Math.min(file.size, a + SNAP_CHUNK));
    parts.push(buf); loose += buf.byteLength;
    if (loose >= SNAP_FOLD) { acc = new Blob([acc, ...parts]); parts = []; loose = 0; }
    onFrac(Math.min(1, (a + SNAP_CHUNK) / file.size));
  }
  acc = new Blob([acc, ...parts]);
  if (acc.size !== file.size) throw new Error("the copy in memory has " + acc.size + " bytes, the file " + file.size);
  // a Blob the browser could not store (its blob store full, e.g. in a private window) fails on every read: try one
  // here, so that it falls back to OPFS instead of failing inside Python later
  if (file.size) { await acc.slice(0, 1).arrayBuffer(); await acc.slice(file.size - 1).arrayBuffer(); }
  return new File([acc], file.name, { lastModified: file.lastModified || 0 });
}

const lockName = (name) => SNAP_DIR + "/" + name;
async function snapCleanup(dir) {
  // copies left by closed tabs: removed unless a live worker holds their lock (no Web Locks: older than a day)
  const names = [];
  try { for await (const [name] of dir.entries()) names.push(name); } catch (e) { return; }
  for (const name of names) {
    try {
      if (self.navigator && navigator.locks) {
        await navigator.locks.request(lockName(name), { ifAvailable: true }, async (lock) => { if (lock) await dir.removeEntry(name); });
      } else if (Date.now() - (parseInt(name, 10) || 0) > SNAP_STALE_MS) await dir.removeEntry(name);
    } catch (e) { /* in use, or gone */ }
  }
}

async function snapOpfs(file, onFrac, slot) {
  if (!(self.navigator && navigator.storage && navigator.storage.getDirectory)) throw new Error("no browser storage (OPFS) here");
  if (navigator.storage.estimate) {
    const q = await navigator.storage.estimate();
    if (q && q.quota && q.quota - (q.usage || 0) < file.size + (64 << 20)) throw new Error("not enough browser storage for " + file.size + " bytes");
  }
  const dir = await (await navigator.storage.getDirectory()).getDirectoryHandle(SNAP_DIR, { create: true });
  await snapCleanup(dir);
  const name = Date.now() + "-" + Math.random().toString(36).slice(2, 10) + "-" + slot;
  let release = () => {};
  if (navigator.locks) {                        // held while this worker lives (or until the copy is dropped)
    await new Promise((got) => navigator.locks.request(lockName(name), () => { got(); return new Promise((r) => { release = r; }); }));
  }
  (snapHeld[slot] = snapHeld[slot] || []).push({ name, release });
  const fh = await dir.getFileHandle(name, { create: true });
  if (fh.createWritable) {
    const w = await fh.createWritable();
    try {
      for (let a = 0; a < file.size; a += SNAP_CHUNK) {
        await w.write(await readChunk(file, a, Math.min(file.size, a + SNAP_CHUNK)));
        onFrac(Math.min(1, (a + SNAP_CHUNK) / file.size));
      }
      await w.close();
    } catch (e) { try { await w.abort(); } catch (e2) { /* closed */ } throw e; }
  } else {                                      // (Safari before 18: only the synchronous handle, in a worker)
    const h = await fh.createSyncAccessHandle();
    try {
      h.truncate(0);
      for (let a = 0; a < file.size; a += SNAP_CHUNK) {
        const u8 = new Uint8Array(await readChunk(file, a, Math.min(file.size, a + SNAP_CHUNK)));
        if (h.write(u8, { at: a }) !== u8.length) throw new Error("short write to browser storage");
        onFrac(Math.min(1, (a + SNAP_CHUNK) / file.size));
      }
      h.flush();
    } finally { h.close(); }
  }
  const f = await fh.getFile();
  if (f.size !== file.size) throw new Error("the copy in browser storage has " + f.size + " bytes, the file " + file.size);
  return new File([f], file.name, { lastModified: file.lastModified || 0 });
}

async function snapDrop(slot) {
  // this worker's OPFS copies of a slot are no longer needed (a new file was picked)
  const held = snapHeld[slot] || []; delete snapHeld[slot];
  if (!held.length) return;
  let dir = null;
  try { dir = await (await navigator.storage.getDirectory()).getDirectoryHandle(SNAP_DIR, { create: true }); } catch (e) { /* none */ }
  for (const { name, release } of held) { release(); try { if (dir) await dir.removeEntry(name); } catch (e) { /* gone */ } }
}

function snapOrder(size) {
  const forced = ((cfg && cfg.pool) || {}).snap;       // (tests: ?snap=opfs / ?snap=memory)
  if (forced === "opfs" || forced === "memory") return forced === "opfs" ? ["opfs", "memory"] : ["memory", "opfs"];
  const mem = (self.navigator && navigator.deviceMemory) || 8;
  return mem <= 4 && size > (64 << 20) ? ["opfs", "memory"] : ["memory", "opfs"];
}

async function snapshot(file, slot, onFrac) {
  // -> a File that stays readable for the whole build, or throws an Error with a message for the user
  const why = [];
  for (const how of snapOrder(file.size)) {
    try {
      onFrac(0);
      return how === "memory" ? await snapMemory(file, onFrac) : await snapOpfs(file, onFrac, slot);
    } catch (e) {
      if (e instanceof SourceError) {
        throw new Error("The browser could not read " + file.name + " (" + e.message + "). This happens with files in a cloud-synced, " +
          "network or USB folder, or when the file changed after it was picked. Copy the file to a local drive, then pick it again.");
      }
      why.push(how + ": " + String((e && e.message) || e));
      if (how === "opfs") await snapDrop(slot);          // a partial copy
    }
  }
  throw new Error("The page could not make its working copy of " + file.name + " (" + why.join("; ") + "). Close other tabs to free " +
    "memory, or copy the file to a local drive and pick it again.");
}

/* ---------------------------------------------------------------- the runtime */
async function loadRuntime(pyodideUrl, bundle, quiet) {
  if (typeof WebAssembly !== "object") throw new Error("This browser cannot run WebAssembly; the page needs it.");
  if (!quiet) post({ type: "status", text: "Loading the Python runtime" });
  importScripts(pyodideUrl + "pyodide.js");
  const p = await loadPyodide({ indexURL: pyodideUrl });
  if (!quiet) post({ type: "status", text: "Loading numpy" });
  await p.loadPackage("numpy", { messageCallback: () => {} });
  if (!quiet) post({ type: "status", text: "Unpacking the builder" });
  p.unpackArchive(bundle, "zip", { extractDir: "/xvsf" });
  p.runPython("import sys; sys.path.insert(0, '/xvsf/builder')");
  // a Blob the browser cannot read any more (out of memory, mostly) ends the build with a sentence, not with a dead interpreter
  const ops = p.FS.filesystems.WORKERFS.stream_ops, read = ops.read;
  ops.read = function (...a) {
    try { return read.apply(this, a); }
    catch (e) {
      if (e instanceof p.FS.ErrnoError) throw e;
      post({ type: "log", line: "reading " + p.FS.getPath(a[0].node) + " at " + a[4] + ": " + (e.name || "") + " " + (e.message || e) });
      throw new p.FS.ErrnoError(29);
    }
  };
  return p;
}

async function init(c) {
  cfg = c;
  py = await loadRuntime(cfg.pyodide, cfg.bundle.slice(0), false);
  web = py.pyimport("tag20.web");
  post({ type: "ready" });
}

/* ---------------------------------------------------------------- the user's files */
let discMount = null, arcMount = null;
function messageOf(e) {
  // an exception of the Python code comes with its traceback: that goes to the log, the last line is the message
  const s = String((e && e.message) || e);
  if (!/^Traceback/m.test(s)) return s;
  const lines = s.trimEnd().split("\n"); for (const l of lines) post({ type: "log", line: l });
  return lines[lines.length - 1].replace(/^([\w]+\.)*(BuildError|KernelError): /, "");
}

async function verifyDisc(file) {
  disc = null; discInfo = null; unmount(discMount); discMount = null; discPath = null;
  await snapDrop("disc");
  // the copy first (the first half of the progress bar), then the identification reads only the copy
  let last = 0;
  const frac = (f) => { const t = Date.now(); if (t - last > 100 || f >= 1) { last = t; post({ type: "progress", stage: "hash", frac: f }); } };
  let snap;
  try { snap = await snapshot(file, "disc", (f) => frac(0.5 * f)); }
  catch (e) { post({ type: "disc", result: { status: "unreadable", message: messageOf(e) } }); return; }
  disc = snap; discMount = mount([{ name: "disc.bin", data: snap }]); discPath = discMount + "/disc.bin";
  const r = JSON.parse(web.identify(discPath, (f) => frac(0.5 + 0.5 * f)));
  if (r.status === "ok") discInfo = r;
  post({ type: "disc", result: r });
}

async function verifyArcade(files) {
  arcadeFiles = []; arcadeSet = null; arcadeZip = null; unmount(arcMount); arcMount = null;
  await snapDrop("arcade");
  if (!files.length) { post({ type: "arcade", result: { status: "none" } }); return; }
  if (!discInfo) { post({ type: "arcade", result: { status: "later" } }); return; }         // (checked for the game of the disc)
  const snaps = [];
  try { for (const f of files) snaps.push(await snapshot(f, "arcade", () => {})); }
  catch (e) { await snapDrop("arcade"); post({ type: "arcade", result: { status: "unreadable", message: messageOf(e) } }); return; }
  arcMount = mount(snaps.map((f, i) => ({ name: arcName(f, i), data: f })));
  const paths = snaps.map((f, i) => arcMount + "/" + arcName(f, i));
  const r = JSON.parse(web.arcade(discInfo.game, discInfo.region, JSON.stringify(paths), "/arcade.zip"));
  files.forEach((f, i) => { r.message = r.message.split(arcName(f, i)).join(f.name); });     // messages name the user's file
  if (r.status === "ok") { arcadeFiles = snaps; arcadeSet = r.set; arcadeZip = takeFile(py, "/arcade.zip"); }
  post({ type: "arcade", result: Object.assign(r, { game: discInfo.game }) });
}

function takeFile(p, path) {
  // a file of the worker's memory -> Blob; the memory is free afterwards
  const st = p.FS.stat(path), node = p.FS.lookupPath(path, { follow: true }).node;
  const b = new Blob(st.size ? [node.contents.subarray(0, st.size)] : []);
  p.FS.unlink(path);
  return b;
}

/* ---------------------------------------------------------------- a build: which task next, on which worker */
// how many workers: with 12 a build needs up to 7 GB, about half a GB each.  navigator.deviceMemory: GB, rounded to 2, 4, 8, 16
// or 32 in Chrome, absent in others.  The image does not depend on the number.  (?workers=N forces it)
function poolSize() {
  const cores = (self.navigator && navigator.hardwareConcurrency) || 2, mem = (self.navigator && navigator.deviceMemory) || 16;
  const f = (cfg && cfg.pool) || {};
  return f.workers > 0 ? f.workers | 0 : Math.max(1, Math.min(mem >= 16 ? 12 : mem >= 8 ? 6 : mem >= 4 ? 3 : 2, cores - 1));
}

class Plan {
  // builder/tag20/build.py Plan: a whole step goes before jobs, then the task with the most work behind it: its own time plus
  // the longest way from its step to the end (the times of the recording, known.json).  2 s for a task of the step this
  // worker did last, whose modules are loaded.
  constructor(steps, workers) {
    this.steps = steps; this.done = new Set(); this.started = new Set(); this.ready = []; this.maps = {}; this.jobs = {}; this.time = {}; this.each = {}; this.known = {}; this.tail = {};
    for (const s of steps.slice().reverse()) {
      const own = s.jobs.length ? Math.max(s.work / workers, s.jobs.reduce((a, f) => a + Math.max(0, ...f), 0)) : s.work;
      this.known[s.key] = s.jobs; this.tail[s.key] = this.tail[s.key] || 0;
      for (const n of s.needs) this.tail[n] = Math.max(this.tail[n] || 0, own + this.tail[s.key]);
    }
  }

  rank(t, last) {
    if (t.type === "main") return 1e9 + this.tail[t.key];
    const own = (this.known[t.key][this.maps[t.key].length] || [])[t.i];
    return (own === undefined ? 1 : own) + this.tail[t.key] + (t.key === last ? 2 : 0);
  }

  next(last) {
    for (const s of this.steps)
      if (!this.started.has(s.key) && s.needs.every((n) => this.done.has(n))) { this.started.add(s.key); this.maps[s.key] = []; this.ready.push({ type: "main", key: s.key, maps: [] }); }
    if (!this.ready.length) return null;
    let best = 0, most = -1;
    this.ready.forEach((t, i) => { const r = this.rank(t, last); if (r > most) { most = r; best = i; } });
    return this.ready.splice(best, 1)[0];
  }

  // at most this many tasks can still run at the same time (by the jobs of the recording)
  most() {
    if (!this.steps.some((s) => s.jobs.length)) return Infinity;
    let n = 0;
    for (const s of this.steps) if (!this.done.has(s.key)) n += Math.max(1, ...s.jobs.slice((this.maps[s.key] || []).length).map((f) => f.length));
    return n;
  }

  finished(t, m) {
    const key = t.key; this.time[key] = (this.time[key] || 0) + m.r.time;
    if (t.type === "job") {
      t.group.got[t.i] = m.value; this.each[key][this.maps[key].length][t.i] = Math.round(10 * m.r.time) / 10; this.jobs[key][0]++;
      if (--t.group.left === 0) { this.maps[key].push(t.group.got); this.ready.unshift({ type: "main", key, maps: this.maps[key].slice() }); }
    } else if (m.r.fork !== null) {
      const group = { got: new Array(m.jobs.length), left: m.jobs.length }; (this.each[key] = this.each[key] || []).push(new Array(m.jobs.length).fill(0));
      if (!group.left) { this.maps[key].push([]); this.ready.unshift({ type: "main", key, maps: this.maps[key].slice() }); return; }
      this.jobs[key] = [(this.jobs[key] || [0, 0])[0], (this.jobs[key] || [0, 0])[1] + group.left];
      this.ready = m.jobs.map(([fn, args], i) => ({ type: "job", key, fn, args, group, i })).concat(this.ready);
    } else { this.done.add(key); delete this.maps[key]; }
  }

  frac(key) { const j = this.jobs[key]; return this.done.has(key) ? 1 : !this.started.has(key) ? 0 : j ? 0.05 + 0.85 * j[0] / j[1] : 0.02; }
}

function runSteps(plan, common, n) {
  // -> Promise of {path: Blob} of everything the steps wrote
  return new Promise((resolve, reject) => {
    const began = Date.now(), files = new Map(), journal = [], subs = [];          // journal: [path, Blob or null, worker], in order
    const stop = (e) => { for (const s of subs) s.w.terminate(); if (e) reject(e); else resolve(files); };
    const sync = (s) => {
      const f = new Map(), gone = new Set();
      for (; s.seen < journal.length; s.seen++) {
        const [path, blob, who] = journal[s.seen];
        if (who === s) { f.delete(path); gone.delete(path); } else if (blob) { f.set(path, blob); gone.delete(path); } else { f.delete(path); gone.add(path); }
      }
      return { files: [...f], gone: [...gone] };
    };
    const retire = () => {                                  // workers nothing is left for give their memory back
      let spare = subs.length - plan.most();
      for (let i = subs.length - 1; i >= 0 && spare > 0; i--) if (subs[i].free) { subs[i].w.terminate(); subs.splice(i, 1); spare--; }
    };
    const give = () => {
      for (const s of subs) {
        if (!s.free) continue;
        const t = plan.next(s.last); if (!t) { retire(); return; }
        s.free = false; s.task = t; s.last = t.key; s.t0 = Date.now();
        post({ type: "progress", stage: t.key, frac: plan.frac(t.key) });
        s.w.postMessage(t.type === "main" ? { type: "main", key: t.key, maps: t.maps, sync: sync(s) } : { type: "job", key: t.key, fn: t.fn, args: t.args, sync: sync(s) });
      }
    };
    for (let k = 0; k < n; k++) {
      const s = { w: spawnSub(), free: false, task: null, last: null, seen: 0 }; subs.push(s);
      s.w.onerror = (ev) => stop(new Error("a worker stopped: " + (ev.message || "out of memory?")));
      s.w.onmessage = (ev) => {
        const m = ev.data;
        if (m.type === "log") { post(m); return; }
        if (m.type === "error") { const e = new Error(m.message); e.code = m.code; stop(e); return; }
        if (m.type === "started") { s.free = true; give(); return; }
        const t = s.task; s.free = true; s.task = null;
        m.r.files.forEach((p, i) => { files.set(p, m.blobs[i]); journal.push([p, m.blobs[i], s]); });
        for (const p of m.r.gone) { files.delete(p); journal.push([p, null, s]); }
        plan.finished(t, m); if (m.heap > (s.heap || 0)) { post({ type: "log", line: "worker " + (k + 1) + ": " + m.heap + " MB after a task of " + t.key }); s.heap = m.heap; }
        post({ type: "progress", stage: t.key, frac: plan.frac(t.key) });
        if (plan.done.has(t.key)) post({ type: "log", line: "step " + t.key + ": " + plan.time[t.key].toFixed(1) + " s of work, ready after " + ((Date.now() - began) / 1000).toFixed(0) + " s" });
        if (plan.done.size === plan.steps.length) stop(); else give();
      };
      s.w.postMessage(Object.assign({ type: "start" }, common));
    }
  });
}

async function build() {
  if (!discInfo || !arcadeZip) throw new Error("no verified disc image and arcade set");
  const t0 = Date.now(), p = JSON.parse(web.plan(discInfo.game, discInfo.region, arcadeSet)), n = poolSize();
  post({ type: "plan", steps: p.steps }); post({ type: "log", line: n + " workers" });
  const plan = new Plan(p.steps, n);
  const files = await runSteps(plan, { pyodide: cfg.pyodide, bundle: cfg.bundle, disc, arcade: arcadeZip, arcadeName: arcadeSet + ".zip", game: discInfo.game, region: discInfo.region }, n);
  const steps = (Date.now() - t0) / 1000, ovl = files.get(p.ovl);
  if (!ovl) throw new Error("internal error: the steps made no image");
  // the image: slices of the snapshot of the user's file and of the sectors this build made.  A Blob of Blobs: nothing is copied.
  const dir = mount([{ name: "image.ovl", data: ovl }]); let last = 0;
  const g = JSON.parse(web.finish(discPath, dir + "/image.ovl", (f) => { const t = Date.now(); if (t - last > 100) { last = t; post({ type: "progress", stage: "digest", frac: f }); } }));
  unmount(dir);
  const parts = g.runs.map(([kind, first, k]) => kind === "src" ? disc.slice(first * g.sector, (first + k) * g.sector) : ovl.slice(g.base + first * g.sector, g.base + (first + k) * g.sector));
  const blob = new Blob(parts, { type: "application/octet-stream" });
  if (blob.size !== g.size) throw new Error("internal error: assembled image has the wrong size");
  post({ type: "progress", stage: "digest", frac: 1 });
  post({ type: "done", blob, name: p.name, cue: p.cue, sha1: g.sha1, crc32: g.crc32, size: g.size, newBytes: ovl.size - g.base, game: discInfo.game, region: discInfo.region,
         expected: p.sha1, arcadeSet, work: plan.time, jobs: plan.each, workers: n, stepSeconds: steps, seconds: (Date.now() - t0) / 1000 });
}

/* ---------------------------------------------------------------- a task worker */
async function start(m) {
  py = await loadRuntime(m.pyodide, m.bundle, true); web = py.pyimport("tag20.web");
  const dir = mount([{ name: "disc.bin", data: m.disc }, { name: m.arcadeName, data: m.arcade }]), calls = {};
  const kernel = (path) => { const k = XVKC.create(py.FS.readFile(path)); libs.push(k); return k.call; }, ck = "/xvsf/builder/data/tag20/root/pylib/pepa/ck/";
  for (const f of py.FS.readdir(ck)) if (f.endsWith(".wasm")) calls[f.slice(0, -5)] = kernel(ck + f);       // pepa's own kernels
  web.start(dir + "/disc.bin", dir + "/" + m.arcadeName, m.game, m.region, kernel("/xvsf/patcher/src/xvk.wasm"), py.toPy(calls, { depth: 1 }),
            (line) => post({ type: "log", line }));
  post({ type: "started" });
}

function linkIn(sync) {
  if (!sync.files.length && !sync.gone.length) return;
  const dir = sync.files.length ? mount(sync.files.map(([, blob], i) => ({ name: String(i), data: blob }))) : "";
  web.link(JSON.stringify(sync.files.map(([path], i) => [path, dir + "/" + i])), JSON.stringify(sync.gone));
}

function handOut(r) {
  // the files a task wrote -> Blobs; this worker, too, reads them from there from now on
  const blobs = r.files.map((p) => takeFile(py, p));
  linkIn({ files: r.files.map((p, i) => [p, blobs[i]]), gone: [] });
  return blobs;
}

const bytesOf = (proxy) => { const b = proxy.getBuffer("u8"), u = b.data.slice(); b.release(); proxy.destroy(); return u; };

const libs = [], heapMB = () => Math.round((py._module.HEAPU8.length + libs.reduce((a, k) => a + k.memory, 0)) / 1048576);        // (they grow and never shrink)

function runMain(m) {
  linkIn(m.sync);
  const r = JSON.parse(web.main(m.key, m.maps)), jobs = [];
  for (let i = 0; i < (r.fork || 0); i++) { const j = web.jobs(i); jobs.push([bytesOf(j.get(0)), bytesOf(j.get(1))]); j.destroy(); }
  const blobs = handOut(r);
  post({ type: "result", r, blobs, jobs, heap: heapMB() });
}

function runJob(m) {
  linkIn(m.sync);
  const p = web.job(m.key, m.fn, m.args), r = JSON.parse(p.get(0)), value = bytesOf(p.get(1)); p.destroy();
  post({ type: "result", r, blobs: handOut(r), value, heap: heapMB() });
}

/* ---------------------------------------------------------------- messages */
async function handle(m) {
  try {
    if (m.type === "init") await init(m);
    else if (m.type === "disc") await verifyDisc(m.file);
    else if (m.type === "arcade") await verifyArcade(m.files);
    else if (m.type === "build") await build();
    else if (m.type === "start") await start(m);
    else if (m.type === "main") runMain(m);
    else if (m.type === "job") runJob(m);
  } catch (e) { post({ type: "error", message: messageOf(e), during: m.type }); }
}

let queue = Promise.resolve();
const inTurn = (m) => { queue = queue.then(() => handle(m)); };       // one at a time, in order
self.onmessage = (ev) => {
  const m = ev.data;
  if (m.type === "port") { replyPort = m.port; replyPort.onmessage = (e) => inTurn(e.data); return; }      // a task worker
  if (m.type === "spawned") { const f = subPending[m.id]; if (f) f(m.port); else m.port.close(); return; }
  if (m.type === "suberror") { const f = subErr[m.id]; if (f) f(m.message); return; }
  inTurn(m);
};
