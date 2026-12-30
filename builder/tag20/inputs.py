"""The files a game's 2.0 recipe starts from (tools/prep20.py, step "extract"), made of the user's disc and builder/data/src.

mvc_inputs.json lists them with their SHA-1: {"path", "kind", ...}
    disc    a file of the disc under the name the tools use
    data    our own data file, builder/data/src/inputs/<sha1>, or <sha1>.bref when words of the game in it are references to
            the disc (xvb/gameref.py)
    fx      the A0 file of a character with the listed tiles at half size (games/mvc/tools/fxhalf/fxhalf.py build())
    pair    two characters' sprites in one file, or its json (games/mvc/tools/speed5/pairs.py build())
    diff    runs of other files plus our literal bytes: ["name", offset, length] or "hex"
"""
import hashlib
import json
import os
import struct


class InputError(RuntimeError): pass


# ---------------------------------------------------------------- sprite files: header + 4 sections
class Tile: __slots__ = ("idx", "off", "flag", "wb", "h", "n")


def sections(d):
    o = struct.unpack_from("<4I", d, 4) + (len(d),); assert struct.unpack_from("<I", d)[0] == 8 and o[0] == 0x14
    return [d[o[i]:o[i + 1]] for i in range(4)]


def tiles(s2):
    out = []
    for i in range(len(s2) // 5):
        e = s2[5 * i:5 * i + 5]; t = Tile(); t.idx = i; t.off = e[0] | e[1] << 8 | e[2] << 16; t.flag = e[3] >> 7; t.wb = e[3] & 0x7F
        t.h = e[4] & 0x7F if t.flag else e[4]; t.n = t.wb * t.h; out.append(t)
    return out


def rle_read(s, off, n):
    """-> (the n bytes of a tile, length of its stream)"""
    out = bytearray(); p = off
    while len(out) < n:
        b = s[p]; p += 1
        if b & 0xF0: out += bytes([(b & 15) * 0x11]) * ((b >> 4) + 1)
        else: out += s[p:p + (b & 15) + 1]; p += (b & 15) + 1
    return bytes(out[:n]), p - off


def rle_write(raw):
    out = bytearray(); lit = bytearray(); i = 0; n = len(raw)

    def flush():
        while lit: k = min(16, len(lit)); out.append(k - 1); out.extend(lit[:k]); del lit[:k]
    while i < n:
        b = raw[i]; j = i
        if b >> 4 == b & 15:
            while j < n and raw[j] == b and j - i < 16: j += 1
        if j - i >= 2: flush(); out.append((j - i - 1) << 4 | b & 15); i = j
        else: lit.append(b); i += 1
    flush(); return bytes(out)


# ---------------------------------------------------------------- effects at half size
def half(wb, h, raw):
    """every second pixel of every second row, the last column and row twice (the GPU reads one further)
    -> (bytes per row, rows, narrow bit, pixels)"""
    W = wb * 2; px = [[raw[y * wb + (x >> 1)] >> 4 * (x & 1) & 15 for x in range(W)] for y in range(h)]
    cw = W // 2; hr = (h + 1) // 2; tw = cw + 4 & ~3; pad = tw - cw; assert pad in (2, 4)
    hb = tw // 2; th = hr + 1; out = bytearray(hb * th)
    for y in range(th):
        for x in range(tw): out[y * hb + (x >> 1)] |= px[2 * min(y, hr - 1)][2 * min(x, cw - 1)] << 4 * (x & 1)
    return hb, th, pad // 4, bytes(out)


def halved(a0, flagged):
    base = struct.unpack_from("<I", a0, 12)[0]; S = sections(a0[base:]); ts = tiles(S[2]); flagged = set(flagged)
    src = a0[base + 0x14:]; sec0 = bytearray(); done = {}; s2 = bytearray(S[2])
    for t in sorted(ts, key=lambda t: t.off):
        if t.off not in done:
            raw, clen = rle_read(src, t.off, t.n); o = len(sec0); size = None
            if t.idx in flagged:
                hb, th, narrow, small = half(t.wb, t.h, raw); sec0 += rle_write(small); size = 0x80 | hb, narrow << 7 | th
            else: sec0 += S[0][t.off:t.off + clen]
            done[t.off] = o, size
        o, size = done[t.off]; s2[5 * t.idx:5 * t.idx + 3] = o.to_bytes(3, "little")
        if size: s2[5 * t.idx + 3:5 * t.idx + 5] = bytes(size)
    sec0 += bytes(-len(sec0) % 4)
    o1 = 0x14 + len(sec0); o2 = o1 + len(S[1]); new = struct.pack("<5I", 8, 0x14, o1, o2, o2 + len(s2)) + sec0 + S[1] + s2 + S[3]
    n = struct.unpack_from("<I", a0)[0]; parts = [list(struct.unpack_from("<II", a0, 4 + 8 * i)) for i in range(n)]; assert parts[1][0] == base
    grown = len(new) - len(a0[base:]); parts[1][1] += grown; out = bytearray(a0[:base]) + new
    for p in parts[2:]: p[0] += grown
    for i, p in enumerate(parts): struct.pack_into("<II", out, 4 + 8 * i, *p)
    return bytes(out)


# ---------------------------------------------------------------- two characters in one file
def pair(a_base, a_user, base, user):
    """the sprites of `base` plus the tiles only `user` has -> (A0 file, json with user's frame lists on the common tiles)"""
    import dsp                                                    # common/dsp
    head = lambda a: [struct.unpack_from("<2I", a, 4 + 8 * i) for i in range(3)]
    part = lambda a, i: a[head(a)[i][0]:sum(head(a)[i])]
    B, U = dsp.DSP(part(a_base, 1)), dsp.DSP(part(a_user, 1)); B.decode_all(); U.decode_all()
    key = lambda t: (t.wb, t.h, t.flag, bytes(t.raw)); have = {}; at = {}; number = {}
    for t in B.tiles: have.setdefault(key(t), t.idx)
    sec0 = bytearray(B.sec[0]); sec2 = bytearray(B.sec[2][:len(B.tiles) * 5])
    for t in U.tiles:
        k = key(t)
        if k not in have:
            if (t.off, t.clen) not in at: at[t.off, t.clen] = len(sec0); sec0 += U.sec[0][t.off:t.off + t.clen + 1]
            have[k] = len(sec2) // 5; sec2 += at[t.off, t.clen].to_bytes(3, "little") + t.ent[3:5]
        number[t.idx] = have[k]
    extra = len(sec2) // 5 - len(B.tiles); assert len(sec2) // 5 <= 4096
    sec0 += bytes(-len(sec0) % 4); sec2 += bytes(-len(sec2) % 4)
    o1 = 0x14 + len(sec0); o2 = o1 + len(B.sec[1]); o3 = o2 + len(sec2)
    new = struct.pack("<5I", B.kind, 0x14, o1, o2, o3) + sec0 + B.sec[1] + sec2 + B.sec[3]; new += bytes(-len(new) % 4)
    code, rest = part(a_base, 0), part(a_base, 2); h = 28
    out = struct.pack("<7I", 3, h, len(code), h + len(code), len(new), h + len(code) + len(new), len(rest)) + code + new + rest
    lists = bytearray(U.sec[1])
    for start, _, group in U.groups():
        p = start + 6
        for g in group:
            v = lists[p + 1] | lists[p + 2] << 8; lists[p + 1:p + 3] = (v & 0xF000 | number[v & 0xFFF]).to_bytes(2, "little"); p += g.size
    return out, json.dumps(dict(base=base, user=user, base_tiles=len(B.tiles), user_tiles=len(U.tiles), extra=extra, union_sec0=len(sec0), base_sec0=len(B.sec[0]),
                                user_sec0=len(U.sec[0]), user_sec1=bytes(lists).hex(), user_sec3=U.sec[3].hex()))


# ---------------------------------------------------------------- the list
class Inputs:
    def __init__(self, root, src, disc, stock=True):
        """disc(name) -> bytes of a file of the disc; stock: the US disc, whose results the list has"""
        self.root, self.src, self.disc, self.stock = root, src, disc, stock; self.made = {}

    def get(self, name):
        if name.startswith("disc:"): return self.disc(name[5:])
        if name not in self.made:
            with open(os.path.join(self.root, *name.split("/")), "rb") as f: self.made[name] = f.read()
        return self.made[name]

    def view(self, spec):
        """NAME, or NAME#dsp: the sprite part of an A0 file"""
        b = self.get(spec[:-4] if spec.endswith("#dsp") else spec)
        return b[struct.unpack_from("<I", b, 12)[0]:] if spec.endswith("#dsp") else b

    def refs(self, segs):
        from xvb import gameref
        return gameref.resolve(segs, lambda name, off, n: self.disc(name)[off:off + n])

    def plain(self, x):
        """{"__bref__": segments} in a list entry -> the hex text it stands for"""
        if isinstance(x, dict): return self.refs(x["__bref__"]).hex() if "__bref__" in x else {k: self.plain(v) for k, v in x.items()}
        return [self.plain(v) for v in x] if isinstance(x, list) else x

    def data(self, sha):
        p = os.path.join(self.src, "inputs", sha)
        if os.path.isfile(p):
            with open(p, "rb") as f: return f.read()
        with open(p + ".bref") as f: return self.refs(json.load(f))

    def diff(self, segs, sources):
        out = bytearray()
        for s in segs: out += bytes.fromhex(s) if isinstance(s, str) else sources[s[0]][s[1]:s[1] + s[2]]
        return bytes(out)

    def make(self, e):
        kind = e["kind"]
        if kind == "disc": return self.disc(e["name"])
        if kind == "data": return self.data(e["blob"])
        if kind == "fx": return halved(self.get(e["src"]), e["flagged"])
        if kind == "diff": return self.diff(self.plain(e["segs"]), {n: self.view(s) for n, s in e["sources"].items()})
        if kind == "pair":
            a, j = pair(self.get(e["b_a0"]), self.get(e["u_a0"]), e["b"], e["u"]); return j.encode() if e.get("part") == "json" else a
        raise InputError("unknown kind of input: " + kind)

    def run(self, entries):
        for e in entries:
            b = self.make(e)
            if (self.stock or e["kind"] == "data") and hashlib.sha1(b).hexdigest() != e["sha1"]: raise InputError("%s does not come out as recorded (%s)" % (e["path"], e["kind"]))
            p = os.path.join(self.root, *e["path"].split("/")); os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as f: f.write(b)
            self.made[e["path"]] = b
