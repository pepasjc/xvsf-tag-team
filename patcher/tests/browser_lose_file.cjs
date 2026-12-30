/* Issue #26 in a real Chrome: the picked disc image disappears after it was verified (as when a cloud-synced / USB
 * folder goes away during an hour-long build), then the build runs.  Chrome then fails every read of the picked File
 * ("Failed to execute 'readAsArrayBuffer' on 'FileReaderSync': A requested file or directory could not be found ...").
 * The page must still build the image from its own copy and hand back the expected one.
 *
 *   node patcher/tests/browser_lose_file.cjs --disc DISC.bin --arcade SET.zip[,PARENT.zip] [--page PAGE.html] [--snap memory|opfs] [--headed]
 *
 * The disc is copied to a temporary folder first; that copy is what the page picks and what gets deleted.
 * Checks: disc verified; build done after the deletion; SHA-1 shown = expected; downloaded image SHA-1 = shown.
 * Also: the picked file changed BEFORE the page copied it (every read fails) -> the page asks to copy the file to a
 * local drive.  --only-a: that check only.
 * Exit 0 = PASS.
 */
const fs = require("fs"), path = require("path"), http = require("http"), os = require("os"), crypto = require("crypto");
const { spawn } = require("child_process");
const arg = (n, d) => { const i = process.argv.indexOf("--" + n); return i < 0 ? d : (process.argv[i + 1] && !process.argv[i + 1].startsWith("--") ? process.argv[i + 1] : true); };
const PAGEFILE = path.resolve(String(arg("page", path.join(__dirname, "..", "index.html"))));
const SROOT = path.dirname(PAGEFILE);
const CHROME = arg("chrome", ["C:/Program Files/Google/Chrome/Application/chrome.exe", "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", "/usr/bin/google-chrome"].find((p) => fs.existsSync(p)));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function serve() {
  const types = { ".html": "text/html; charset=utf-8", ".js": "text/javascript" };
  return new Promise((res) => {
    const srv = http.createServer((q, s) => {
      const f = path.join(SROOT, decodeURIComponent(q.url.split("?")[0]).replace(/^\/+/, "") || "index.html");
      if (!f.startsWith(SROOT) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { s.writeHead(404); return s.end(); }
      s.writeHead(200, { "content-type": types[path.extname(f)] || "application/octet-stream" }); fs.createReadStream(f).pipe(s);
    }).listen(0, "127.0.0.1", () => res(srv));
  });
}
class CDP {
  constructor(ws) { this.ws = ws; this.id = 0; this.wait = new Map(); this.handlers = [];
    ws.onmessage = (e) => { const m = JSON.parse(e.data); if (m.id) { const w = this.wait.get(m.id); this.wait.delete(m.id); m.error ? w.rej(new Error(m.error.message)) : w.res(m.result); } else this.handlers.forEach((h) => h(m)); }; }
  send(method, params = {}) { return new Promise((res, rej) => { const id = ++this.id; this.wait.set(id, { res, rej }); this.ws.send(JSON.stringify({ id, method, params })); }); }
  async eval(expr) { const r = await this.send("Runtime.evaluate", { expression: expr, returnByValue: true, awaitPromise: true }); if (r.exceptionDetails) throw new Error(r.exceptionDetails.text + " " + JSON.stringify(r.exceptionDetails.exception)); return r.result.value; }
  async until(expr, ms, what) { const t0 = Date.now(); for (;;) { if (await this.eval(expr)) return (Date.now() - t0) / 1000; if (Date.now() - t0 > ms) throw new Error("timeout waiting for " + (what || expr)); await sleep(250); } }
  async setFiles(sel, files) { const { root } = await this.send("DOM.getDocument"); const { nodeId } = await this.send("DOM.querySelector", { nodeId: root.nodeId, selector: sel }); await this.send("DOM.setFileInputFiles", { nodeId, files }); }
}

(async () => {
  const src = path.resolve(String(arg("disc")));
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "xvsf_lose_")), dl = path.join(profile, "dl"), pick = path.join(profile, "pick");
  fs.mkdirSync(dl); fs.mkdirSync(pick);
  const disc = path.join(pick, path.basename(src));
  const results = [];
  const check = (name, ok, detail) => { results.push(ok); console.log("%s  %s  %s", ok ? "PASS" : "FAIL", name, detail || ""); };
  const srv = await serve();
  const url = `http://127.0.0.1:${srv.address().port}/${path.basename(PAGEFILE)}` + (arg("snap") ? "?snap=" + arg("snap") : "");
  const port = 9300 + Math.floor(Math.random() * 500);
  const chrome = spawn(CHROME, [arg("headed") ? "--start-maximized" : "--headless=new", `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`, "--no-first-run", "--no-default-browser-check", "about:blank"], { stdio: "ignore" });
  try {
    let target = null;
    for (let i = 0; i < 60 && !target; i++) { await sleep(250); try { target = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find((t) => t.type === "page"); } catch (e) { /* not up yet */ } }
    const ws = new WebSocket(target.webSocketDebuggerUrl); await new Promise((r) => (ws.onopen = r));
    const c = new CDP(ws);
    await c.send("Page.enable"); await c.send("Runtime.enable"); await c.send("DOM.enable");
    await c.send("Browser.setDownloadBehavior", { behavior: "allow", downloadPath: dl });
    console.log("browser:", (await c.send("Browser.getVersion")).product, "| page:", url);
    await c.send("Page.navigate", { url });
    await c.until("document.readyState === 'complete' && !!document.getElementById('go')", 20000, "page load");
    await c.until("document.getElementById('runtime').textContent === '' || document.getElementById('st-build').classList.contains('bad')", 180000, "runtime");

    // A. the picked file is unreadable before the page could copy it
    const small = path.join(pick, "gone.bin"); fs.writeFileSync(small, crypto.randomBytes(2352 * 64));
    await c.eval("document.getElementById('in-disc').onchange = null");          // hold the File without handing it over yet
    await c.setFiles("#in-disc", [small]);
    await c.eval("window.__f = document.getElementById('in-disc').files[0]");
    // (Windows keeps a just-deleted file readable while Chrome still holds a handle to it; a file changed after it was
    // picked fails every read at once, the same way)
    fs.appendFileSync(small, "x"); fs.utimesSync(small, new Date(), new Date(Date.now() + 60e3));
    console.log("file changed after the pick; Chrome read -> %s", await c.eval("window.__f.slice(0, 16).arrayBuffer().then(() => 'readable', (e) => e.name + ': ' + e.message)"));
    await c.eval("takeDisc([window.__f])");
    await c.until("['bad','ok','warn'].some((k) => document.getElementById('st-disc').classList.contains(k))", 60000, "verdict on the vanished file");
    const msgA = await c.eval("document.getElementById('st-disc').innerText");
    check("A file unreadable at pick: clear message", /local drive/.test(msgA), msgA.replace(/\n/g, " | ").slice(0, 220));
    await c.send("Page.reload"); await c.until("document.readyState === 'complete' && !!document.getElementById('go')", 20000, "page load");
    await c.until("document.getElementById('runtime').textContent === ''", 180000, "runtime");

    if (arg("only-a")) return;
    // B. verified, then the file goes away, then the build
    fs.copyFileSync(src, disc);
    let t = Date.now();
    await c.setFiles("#in-disc", [disc]);
    await c.until("document.getElementById('st-disc').classList.contains('ok') || document.getElementById('st-disc').classList.contains('bad')", 300000, "disc verified");
    await c.setFiles("#in-arcade", String(arg("arcade")).split(",").map((f) => path.resolve(f)));
    await c.until("!document.getElementById('go').disabled", 300000, "arcade set checked");
    console.log("disc check %ss: %s", ((Date.now() - t) / 1000).toFixed(1), (await c.eval("document.getElementById('st-disc').innerText")).replace(/\n/g, " | "));
    fs.rmSync(disc);
    console.log("picked file deleted:", !fs.existsSync(disc));
    t = Date.now();
    await c.eval("document.getElementById('go').click()");
    for (;;) {
      await sleep(1000);
      const s = JSON.parse(await c.eval("JSON.stringify({done: !document.getElementById('card-result').hidden, bad: document.getElementById('st-build').classList.contains('bad'), text: document.getElementById('st-build').innerText})"));
      if (s.bad) { check("B build after the file is gone", false, s.text.replace(/\n/g, " | ").slice(0, 300)); break; }
      if (s.done) {
        const shown = await c.eval("state.result.sha1"), expected = await c.eval("state.result.expected"), name = await c.eval("state.result.name"), size = await c.eval("state.result.size");
        console.log("build %ss, sha1 %s, expected %s", ((Date.now() - t) / 1000).toFixed(0), shown, expected);
        await c.eval("document.getElementById('dl-bin').click()");
        const out = path.join(dl, name + ".bin"); const tD = Date.now();
        for (;;) { await sleep(500); if (fs.existsSync(out) && fs.statSync(out).size === size && !fs.readdirSync(dl).some((f) => f.endsWith(".crdownload"))) break; if (Date.now() - tD > 600e3) throw new Error("download timeout"); }
        const h = crypto.createHash("sha1"); await new Promise((r) => fs.createReadStream(out).on("data", (d) => h.update(d)).on("end", r));
        const got = h.digest("hex");
        check("B build after the file is gone", shown === expected && got === shown, "shown " + shown + (shown === expected ? " = expected" : " expected " + expected) + ", downloaded " + (got === shown ? "same" : got));
        break;
      }
      if (Date.now() - t > 3600e3) { check("B build after the file is gone", false, "timeout"); break; }
    }
  } finally {
    chrome.kill(); srv.close();
    await sleep(1500); try { fs.rmSync(profile, { recursive: true, force: true }); } catch (e) { /* browser still closing */ }
  }
  console.log("\n%d PASS, %d FAIL", results.filter(Boolean).length, results.filter((x) => !x).length);
  process.exit(results.length && results.every(Boolean) ? 0 : 1);
})().catch((e) => { console.error("TEST FAILED:", e.message); process.exit(2); });
