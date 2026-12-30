/* The C kernels (builder/xvb/ckernels/*.c, compiled with clang --target=wasm32 to patcher/src/xvk.wasm) for the
 * page and the Node harness.  make.py puts this file and the module (XVKC_WASM_B64) in front of worker.js.
 *
 *   const C = XVKC.create(wasmBytes)                    // one instance per worker, made by the first call: a browser sets
 *                                                       // about 10 GB of addresses aside for every module memory, and all
 *                                                       // workers of a page share one limit (1 TB in Chrome)
 *   C.call(name, outMask, ...args)                      // args: numbers, typed arrays, or Pyodide proxies of numpy arrays
 *
 * Python side: builder/xvb/ckernels (wasm_raw).  Every array argument is copied into the module's memory (8-byte
 * aligned, after __heap_base; the memory grows when a call needs more), the function runs, and the arrays whose bit is
 * set in outMask are copied back.  An argument "scratch:N" is a work area of N KiB that is not copied.  The module has no allocator and no imports: nothing outlives a call.
 */
const XVKC = (() => {
  "use strict";

  function create(bytes) {
    const PAGE = 65536;
    let E = null, mem = null, base = 0;

    function open() {
      if (E) return E;
      E = new WebAssembly.Instance(new WebAssembly.Module(bytes), {}).exports;
      mem = E.memory; base = (E.__heap_base.value + 7) & ~7;
      return E;
    }

    function call(name, outMask, ...args) {
      const f = open()[name];
      if (typeof f !== "function") throw new Error("xvk.wasm: no function " + name);
      const bufs = [], views = [];
      try {
        let need = base;
        for (let i = 0; i < args.length; i++) {          // typed-array views of the arguments
          let x = args[i];
          if (typeof x === "string") { need += +x.slice(8) * 1024; continue; }     // "scratch:KIB": a work area, no copies
          if (x && typeof x.getBuffer === "function") { const b = x.getBuffer(); bufs.push(b); x = b.data; }
          if (x && ArrayBuffer.isView(x)) {
            if (x instanceof BigInt64Array || x instanceof BigUint64Array) throw new Error(name + ": 64-bit array passed to a C kernel");
            views[i] = x; need = need + ((x.byteLength + 7) & ~7);
          }
        }
        if (need > mem.buffer.byteLength) mem.grow(Math.ceil((need - mem.buffer.byteLength) / PAGE));
        const heap = new Uint8Array(mem.buffer), a = [], at = [];
        let p = base;
        for (let i = 0; i < args.length; i++) {
          const x = views[i];
          if (typeof args[i] === "string") { a.push(p); p += +args[i].slice(8) * 1024; }
          else if (x) {
            heap.set(new Uint8Array(x.buffer, x.byteOffset, x.byteLength), p);
            at[i] = p; a.push(p); p += (x.byteLength + 7) & ~7;
          } else a.push(Number(args[i]) | 0);
        }
        const r = f(...a);
        for (let i = 0; i < args.length; i++)
          if (views[i] && (outMask >> i) & 1) {
            const x = views[i];
            new Uint8Array(x.buffer, x.byteOffset, x.byteLength).set(new Uint8Array(mem.buffer, at[i], x.byteLength));
          }
        return r;
      } finally { for (const b of bufs) b.release(); }
    }

    return { call, get exports() { return open(); }, get memory() { return E ? mem.buffer.byteLength : 0; } };
  }

  function fromBase64(b64) {
    if (typeof Buffer !== "undefined" && typeof atob === "undefined") return new Uint8Array(Buffer.from(b64, "base64"));
    return Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
  }
  return { create, fromBase64 };
})();
if (typeof module !== "undefined") module.exports = XVKC;
