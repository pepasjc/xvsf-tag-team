/* VCDIFF (RFC 3284) decoder for the patches xdelta3 makes (`xdelta3 -e -9 -S none -B 1073741824 -s SOURCE TARGET`).
 * Written for the patcher page; no dependencies.  Supports what xdelta3 writes without secondary compression:
 *   - the default code table (no VCD_CODETABLE), the default address cache (near 4, same 3);
 *   - xdelta3's application header (Hdr_Indicator bit 2) and per-window Adler-32 (Win_Indicator bit 2), checked;
 *   - windows with a source segment (VCD_SOURCE) or none; VCD_TARGET windows (copies from earlier output) refused.
 * Secondary compression (Hdr_Indicator bit 0 / Delta_Indicator) is refused: make the patches with -S none.
 *
 *   const dec = VCDIFF.decoder(patchBytes, (pos, len) => Uint8Array of the source at pos)
 *   for (let w; (w = dec.next()); ) out.push(w);        // each window's target bytes (Uint8Array), in order
 *   dec.targetSize                                      // bytes produced so far
 */
(function (root) {
  "use strict";

  // the default code table (RFC 3284 5.6): [type1, size1, mode1, type2, size2, mode2]; types 0 NOOP 1 ADD 2 RUN 3 COPY
  function defaultTable() {
    const t = [];
    t.push([2, 0, 0, 0, 0, 0]);                                         // 0: RUN size 0
    t.push([1, 0, 0, 0, 0, 0]);                                         // 1: ADD size 0
    for (let s = 1; s <= 17; s++) t.push([1, s, 0, 0, 0, 0]);           // 2-18: ADD 1..17
    for (let m = 0; m <= 8; m++) {                                      // 19-162: COPY size 0, 4..18, modes 0..8
      t.push([3, 0, m, 0, 0, 0]);
      for (let s = 4; s <= 18; s++) t.push([3, s, m, 0, 0, 0]);
    }
    for (let m = 0; m <= 5; m++)                                        // 163-234: ADD 1..4 + COPY 4..6, modes 0..5
      for (let a = 1; a <= 4; a++) for (let c = 4; c <= 6; c++) t.push([1, a, 0, 3, c, m]);
    for (let m = 6; m <= 8; m++)                                        // 235-246: ADD 1..4 + COPY 4, modes 6..8
      for (let a = 1; a <= 4; a++) t.push([1, a, 0, 3, 4, m]);
    for (let m = 0; m <= 8; m++) t.push([3, 4, m, 1, 1, 0]);            // 247-255: COPY 4 mode 0..8 + ADD 1
    if (t.length !== 256) throw new Error("vcdiff: code table has " + t.length + " entries");
    return t;
  }
  const TABLE = defaultTable();

  function adler32(b) {
    let a = 1, s = 0;
    for (let i = 0; i < b.length; ) {
      const n = Math.min(b.length - i, 3800);
      for (let k = 0; k < n; k++) { a += b[i++]; s += a; }
      a %= 65521; s %= 65521;
    }
    return ((s << 16) | a) >>> 0;
  }

  function decoder(patch, readSource) {
    let p = 0;
    const byte = () => { if (p >= patch.length) throw new Error("vcdiff: patch ends early"); return patch[p++]; };
    const varint = (buf, st) => {              // base-128, most significant first; st = {p} or the patch cursor
      let v = 0;
      for (let k = 0; k < 9; k++) {
        const c = buf ? buf[st.p++] : byte();
        if (c === undefined) throw new Error("vcdiff: section ends early");
        v = v * 128 + (c & 127);
        if (!(c & 128)) return v;
      }
      throw new Error("vcdiff: integer too long");
    };
    if (patch[0] !== 0xd6 || patch[1] !== 0xc3 || patch[2] !== 0xc4) throw new Error("not a VCDIFF / xdelta3 patch");
    p = 4;
    const hdr = byte();
    if (hdr & 1) throw new Error("vcdiff: secondary compression (make the patch with xdelta3 -S none)");
    if (hdr & 2) throw new Error("vcdiff: own code table not supported");
    let appHeader = null;
    if (hdr & 4) { const n = varint(null); appHeader = patch.subarray(p, p + n); p += n; }

    const dec = {
      appHeader, targetSize: 0,
      next() {
        if (p >= patch.length) return null;
        const win = byte();
        if (win & 2) throw new Error("vcdiff: VCD_TARGET windows not supported");
        let srcLen = 0, srcPos = 0;
        if (win & 1) { srcLen = varint(null); srcPos = varint(null); }
        const encLen = varint(null), start = p;
        const tLen = varint(null), dInd = byte();
        if (dInd) throw new Error("vcdiff: compressed sections (make the patch with xdelta3 -S none)");
        const dataLen = varint(null), instLen = varint(null), addrLen = varint(null);
        let sum = null;
        if (win & 4) { sum = ((patch[p] << 24) | (patch[p + 1] << 16) | (patch[p + 2] << 8) | patch[p + 3]) >>> 0; p += 4; }
        const data = patch.subarray(p, p + dataLen); p += dataLen;
        const inst = patch.subarray(p, p + instLen); p += instLen;
        const addr = patch.subarray(p, p + addrLen); p += addrLen;
        if (p - start !== encLen) throw new Error("vcdiff: window length mismatch");

        const out = new Uint8Array(tLen);
        let o = 0;
        const dp = { p: 0 }, ip = { p: 0 }, ap = { p: 0 };
        const near = [0, 0, 0, 0], same = new Array(768).fill(0);
        let nextNear = 0;
        // the source segment, read in blocks as the copies need it
        let sBlk = -1, sBuf = null;
        const BLK = 1 << 20;
        const srcByteRange = (a, n, dst, at) => {     // copy source segment bytes [a, a + n) to dst[at..]
          while (n > 0) {
            const g = srcPos + a, b = Math.floor(g / BLK);
            if (b !== sBlk) { sBuf = readSource(b * BLK, BLK); sBlk = b; }
            const off = g - b * BLK, k = Math.min(n, sBuf.length - off);
            if (k <= 0) throw new Error("vcdiff: source too short");
            dst.set(sBuf.subarray(off, off + k), at); a += k; at += k; n -= k;
          }
        };
        const decodeAddr = (mode, here) => {
          let a;
          if (mode === 0) a = varint(addr, ap);
          else if (mode === 1) a = here - varint(addr, ap);
          else if (mode < 6) a = near[mode - 2] + varint(addr, ap);
          else { const c = addr[ap.p++]; a = same[(mode - 6) * 256 + c]; }
          near[nextNear] = a; nextNear = (nextNear + 1) % 4; same[a % 768] = a;
          return a;
        };
        const run = (type, size, mode) => {
          if (type === 0) return;
          if (size === 0) size = varint(inst, ip);
          if (o + size > tLen) throw new Error("vcdiff: instruction past the window");
          if (type === 1) { out.set(data.subarray(dp.p, dp.p + size), o); dp.p += size; o += size; }
          else if (type === 2) { out.fill(data[dp.p++], o, o + size); o += size; }
          else {
            const a = decodeAddr(mode, srcLen + o);
            if (a < srcLen) {
              const n = Math.min(size, srcLen - a);
              srcByteRange(a, n, out, o);
              for (let k = n; k < size; k++) out[o + k] = out[a + k - srcLen];    // (a copy running on into the target)
            } else {
              const t = a - srcLen;
              if (t + size <= o) out.copyWithin(o, t, t + size);
              else for (let k = 0; k < size; k++) out[o + k] = out[t + k];       // overlapping: byte by byte
            }
            o += size;
          }
        };
        while (ip.p < inst.length) {
          const e = TABLE[inst[ip.p++]];
          run(e[0], e[1], e[2]); run(e[3], e[4], e[5]);
        }
        if (o !== tLen) throw new Error("vcdiff: window made " + o + " of " + tLen + " bytes");
        if (sum !== null && adler32(out) !== sum) throw new Error("vcdiff: window checksum mismatch (another source file?)");
        dec.targetSize += tLen;
        return out;
      },
    };
    return dec;
  }

  const api = { decoder, adler32 };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.VCDIFF = api;
})(typeof self !== "undefined" ? self : this);
