"""Pre-baked release images for the page: the release image as the sectors it changes, made once at record time
(builder/record/prebake.py) from the image the builder's command line makes, so the player's machine only assembles.

builder/data/prebaked/<game>_<image>/
    index.json   sha1 / size of the release image, the flags the page asks for, the input disc's SHA-1, the runs, the
                 references of the payload, and the SHA-1 of the payload (the check after the references are filled)
    lits.NN.bin  the payload's own bytes, in parts of at most 32 MB (GitHub: no file over 100 MB); no words of the
                 game in them (Option A, optA_scan.py --game)

The page does not carry this data (its single HTML file would be hundreds of MB): patcher/make.py lists it in the
page's config, tools/publish_page.sh puts the folders next to the page (prebaked/<game>_<image>_<sha1[:12]>/), and the
worker downloads the one it needs into /xvsf/builder/data/prebaked/<game>_<image>/ before the build.

Runs (sectors of the patched image that differ from the user's disc; every other sector is the user's own):
    ["c", first, count, src]   copies of the user's sectors src.. (moved files): bytes 16.. equal, the header is made
    ["f", first, count]        mode 2 form 1 sectors: subheader + 2048 data bytes from the payload; header, EDC and ECC
                               made here (cdrom.seal)
    ["r", first, count]        other sectors: bytes 16..2352 from the payload; the header made here
    ["R", first, count]        sectors with another header: all 2352 bytes from the payload
Payload: the concatenation of the "f" / "r" / "R" bytes, stored as segments [file index, offset, count] (bytes of the
user's own disc file, gameref) or [-1, offset into lits.bin, count].

Images with an arcade set (8 MB): the payload carries content made from the arcade ROMs (restored frames, arcade
voices), so its literal bytes are stored XORed with a key stream made from the ROM itself: index.json "arcade" names
the ROM members (by CRC-32, the largest of the set the release was made from) whose bytes give the key (SHA-256), and
the page finds them in the player's own zip(s).  Without that ROM the data is noise; with another dump the decoded
payload fails its SHA-1 and the page runs the full build.
"""
import hashlib, json, os
import numpy as np
from xvb import cdrom

FORMAT = 1
LITS_PART = 32 << 20
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(os.path.dirname(HERE), "data", "prebaked")
SECTOR = cdrom.SECTOR
SYNC = b"\x00" + b"\xff" * 10 + b"\x00"


KEY_MEMBERS = 4                                          # ROM members the arcade key is made from (the largest)


def arcade_members(zips):
    """the arcade set's zip(s) -> {crc32: (zip path, member name, size)} (a merged set or set + parent: same members)"""
    import zipfile
    out = {}
    for z in zips:
        with zipfile.ZipFile(z) as f:
            for i in f.infolist():
                if not i.is_dir() and i.file_size: out.setdefault("%08x" % i.CRC, (z, i.filename, i.file_size))
    return out


def key_spec(zips):
    """record time: the members the key is made from -> index.json "arcade" """
    m = arcade_members(zips)
    top = sorted(m.items(), key=lambda kv: (-kv[1][2], kv[0]))[:KEY_MEMBERS]
    return dict(crcs=sorted(c for c, v in top), members=KEY_MEMBERS, what="SHA-256 of these ROM members (by CRC-32, in this order)")


def arcade_key(spec, zips):
    """the player's zip(s) -> the key, or None when a member is missing"""
    import zipfile
    m = arcade_members(zips); h = hashlib.sha256()
    for c in spec["crcs"]:
        if c not in m: return None
        z, n, size = m[c]
        with zipfile.ZipFile(z) as f: h.update(f.read(n))
    return h.digest()


def keystream(key, part, n):
    return np.frombuffer(hashlib.shake_256(key + b"xvsf-prebaked-lits-%d" % part).digest(n), np.uint8)


def xor_part(b, key, part):
    return (np.frombuffer(b, np.uint8) ^ keystream(key, part, len(b))).tobytes() if key else b


def folder(game, image): return os.path.join(DATA, "%s_%s" % (game, image))


def header(lba):
    m = lba + 150
    bcd = lambda v: (v // 10) << 4 | v % 10
    return SYNC + bytes((bcd(m // 4500), bcd(m // 75 % 60), bcd(m % 75), 2))


def index(game, image):
    p = os.path.join(folder(game, image), "index.json")
    return json.load(open(p)) if os.path.exists(p) else None


def published(game, image):
    """-> the folder name of the published copy (the page's download), its files"""
    ix = index(game, image)
    return "%s_%s_%s" % (game, image, ix["sha1"][:12]), ["index.json"] + [p[0] for p in ix["lits"]]


def find(game, variant, flags):
    """-> the image name ("2mb" ...) whose pre-baked data the page can use for (variant, flags), or None"""
    if not os.path.isdir(DATA): return None
    for d in sorted(os.listdir(DATA)):
        if not d.startswith(game + "_"): continue
        ix = index(game, d[len(game) + 1:])
        if ix and ix.get("format") == FORMAT and ix["variant"] == variant and sorted(ix["flags"]) == sorted(flags):
            return d[len(game) + 1:]
    return None


# ---------------------------------------------------------------- record time
def encode(out_path, src_path, corpus, log=print):
    """the patched image out_path against the original src_path -> (runs, payload bytes, sectors); corpus: gameref.Corpus
    of the original disc's files (save() turns the payload's game words into references)"""
    nsrc = os.path.getsize(src_path) // SECTOR; nout = os.path.getsize(out_path) // SECTOR
    by16 = {}
    with open(src_path, "rb") as f:                       # every original sector by its bytes 16.. (moved files)
        for s in range(nsrc):
            b = f.read(SECTOR); by16.setdefault(hashlib.sha1(b[16:]).digest(), s)
    changed = []                                          # (sector, bytes, copy source or None)
    with open(out_path, "rb") as fo, open(src_path, "rb") as fs:
        for s in range(nout):
            o = fo.read(SECTOR); i = fs.read(SECTOR) if s < nsrc else b""
            if o == i: continue
            changed.append((s, o, by16.get(hashlib.sha1(o[16:]).digest()) if o[:16] == header(s) else None))
    kind = {}
    cand = [(s, o) for s, o, t in changed if t is None and o[:16] == header(s) and not (o[18] & 0x20)]
    for k in range(0, len(cand), 4096):                   # form 1: the codes must be the ones seal() makes (one pass)
        part = cand[k:k + 4096]
        arr = np.frombuffer(b"".join(o for s, o in part), np.uint8).reshape(-1, SECTOR).copy(); cdrom.seal(arr)
        for j, (s, o) in enumerate(part):
            if arr[j].tobytes() == o: kind[s] = "f"
    runs, payload = [], bytearray()
    for s, o, t in changed:
        if t is not None: k = "c"
        else:
            k = kind.get(s) or ("r" if o[:16] == header(s) else "R")
            payload += o[16:2072] if k == "f" else o[16:] if k == "r" else o
        last = runs[-1] if runs else None
        if last and last[0] == k and last[1] + last[2] == s and (k != "c" or last[3] + last[2] == t): last[2] += 1
        else: runs.append([k, s, 1] + ([t] if k == "c" else []))
    log("prebake: %d runs, %d sectors changed (%d copies of the original's), payload %d bytes"
        % (len(runs), len(changed), sum(r[2] for r in runs if r[0] == "c"), len(payload)))
    return runs, bytes(payload), nout


def _lookup(corpus, values):
    """corpus.find(values) with the corpus sorted once (corpus.find runs over the whole corpus per call: 90 % of the
    reference search): -> {value: [(file, byte offset), ...]}, the same candidates in the same order (file order, then
    offset; at most gameref.MAX_CAND)"""
    from xvb import gameref
    ix = getattr(corpus, "_pb_index", None)
    if ix is None:
        V, F, O = [], [], []
        for i, name in enumerate(corpus.order):
            w = corpus.aligned(name)
            V.append(w); F.append(np.full(len(w), i, np.int32)); O.append(np.arange(len(w), dtype=np.int64) * 4)
        V = np.concatenate(V); s = np.argsort(V, kind="stable")
        ix = corpus._pb_index = (V[s], np.concatenate(F)[s], np.concatenate(O)[s])
    V, F, O = ix
    q = np.unique(np.asarray(values, np.uint64))
    lo = np.searchsorted(V, q, "left"); hi = np.searchsorted(V, q, "right")
    out = {}
    for k in np.nonzero(hi > lo)[0].tolist():
        a = int(lo[k]); b = min(int(hi[k]), a + gameref.MAX_CAND)
        out[int(q[k])] = [(corpus.order[int(f)], int(o)) for f, o in zip(F[a:b].tolist(), O[a:b].tolist())]
    return out


def _refs(data, corpus):
    """gameref.encode with the literal stretches skipped in one step: -> segments (bytes | [file, offset, count]).
    A reference starts at every 8-byte window that is not two trivial words and occurs at an aligned offset of a disc
    file, and runs as far as the bytes agree (the same rule as gameref.encode)."""
    from xvb import gameref
    w = gameref._windows(data)
    if not len(w): return [data] if data else []
    lo, hi = w & np.uint64(0xFFFFFFFF), w >> np.uint64(32)
    triv = lambda x: (x < gameref.SMALL) | (x == 0xFFFFFFFF) | (x == 0x03E00008)
    keep = ~(triv(lo) & triv(hi))
    hits = _lookup(corpus, w[keep])
    if not hits: return [data]
    keys = np.array(sorted(hits), np.uint64)
    cand = np.nonzero(keep & np.isin(w, keys))[0]
    segs, p, n, lit0 = [], 0, len(data), 0
    ci = 0
    while ci < len(cand):
        c = int(cand[ci])
        if c < p: ci = int(np.searchsorted(cand, p)); continue
        best = None
        for name, o in hits.get(int(w[c]), ()):
            f = corpus.files[name]; k = 8
            while c + k < n and o + k < len(f) and data[c + k] == f[o + k]: k += 1
            if best is None or k > best[2]: best = (name, o, k)
        if c > lit0: segs.append(data[lit0:c])
        segs.append(list(best)); p = lit0 = c + best[2]; ci += 1
    if lit0 < n: segs.append(data[lit0:])
    assert b"".join(sg if isinstance(sg, bytes) else corpus.files[sg[0]][sg[1]:sg[1] + sg[2]] for sg in segs) == data
    return segs


def save(game, image, meta, runs, payload, corpus, log=print, key=None):
    """the payload as references + literals -> builder/data/prebaked/<game>_<image>/; key: the arcade key (8 MB: the
    literal parts are stored XORed with its key stream; meta["arcade"] = key_spec)"""
    from xvb import gameref
    names = list(corpus.order); nidx = {n: i for i, n in enumerate(names)}
    segs, lits = [], bytearray()
    step = 4 << 20
    for p in range(0, len(payload), step):
        for sg in _refs(payload[p:p + step], corpus):
            if isinstance(sg, bytes):
                b = sg
                if segs and segs[-1][0] == -1 and segs[-1][1] + segs[-1][2] == len(lits): segs[-1][2] += len(b)
                else: segs.append([-1, len(lits), len(b)])
                lits += b
            else: segs.append([nidx[sg[0]], sg[1], sg[2]])
    used = sorted({s[0] for s in segs if s[0] >= 0})
    remap = {o: i for i, o in enumerate(used)}
    files = [names[i] for i in used]
    flat = []
    for s in segs: flat += [remap[s[0]] if s[0] >= 0 else -1, s[1], s[2]]
    d = folder(game, image); os.makedirs(d, exist_ok=True)
    for f in os.listdir(d):
        if f.startswith("lits."): os.remove(os.path.join(d, f))
    parts = []
    for k, o in enumerate(range(0, len(lits), LITS_PART)):
        b = xor_part(bytes(lits[o:o + LITS_PART]), key, k); n = "lits.%02d.bin" % k
        with open(os.path.join(d, n), "wb") as f: f.write(b)
        parts.append([n, len(b), hashlib.sha1(b).hexdigest()])
    ix = dict(meta, format=FORMAT, runs=runs, files=files, segs=flat, payload_size=len(payload), lits=parts,
              payload_sha1=hashlib.sha1(payload).hexdigest(), lits_sha1=hashlib.sha1(lits).hexdigest(), keyed=bool(key))
    with open(os.path.join(d, "index.json"), "w") as f: json.dump(ix, f, separators=(",", ":"))
    log("prebake %s/%s: %d references, %d literal bytes, index %d bytes"
        % (game, image, sum(1 for s in segs if s[0] >= 0), len(lits), os.path.getsize(os.path.join(d, "index.json"))))
    return ix


# ---------------------------------------------------------------- the page
class _Lits:
    """the literal bytes, read part by part (the segments use them in order: one part in memory at a time)"""
    def __init__(self, d, parts, key=None):
        self.d, self.parts, self.cur, self.key = d, parts, (None, b""), key
        self.start = [0]
        for p in parts: self.start.append(self.start[-1] + p[1])

    def part(self, k):
        if self.cur[0] != k:
            b = open(os.path.join(self.d, self.parts[k][0]), "rb").read()
            if len(b) != self.parts[k][1] or hashlib.sha1(b).hexdigest() != self.parts[k][2]:
                raise ValueError("pre-baked data %s is damaged" % self.parts[k][0])
            self.cur = (k, xor_part(b, self.key, k))
        return self.cur[1]

    def read(self, off, n):
        out = []
        while n > 0:
            k = int(np.searchsorted(self.start, off, "right")) - 1
            b = self.part(k)[off - self.start[k]:off - self.start[k] + n]
            out.append(b); off += len(b); n -= len(b)
        return b"".join(out)


def build(game, image, disc, progress=None, log=print, arcade=()):
    """-> (Overlay of disc with the pre-baked sectors, index); disc = the user's verified original.
    The payload is made segment by segment while the sectors are filled (never held whole: the MvC payload is 262 MB)."""
    import time
    t0 = time.time()
    d = folder(game, image); ix = index(game, image)
    if not ix: raise ValueError("no pre-baked data for %s/%s" % (game, image))
    key = None
    if ix.get("keyed"):
        key = arcade_key(ix["arcade"], list(arcade))
        if key is None: raise ValueError("the arcade set does not have the ROM files this pre-baked image was made from")
    L = _Lits(d, ix["lits"], key)
    D = cdrom.Disc(disc); where = {}
    for full, lba, size in D.walk(): where[full.split(";")[0].lstrip("/")] = (lba, size)
    cache = {}

    def read(fi, off, n):
        name = ix["files"][fi]
        lba, size = where[name]
        if size <= 8 << 20:
            if name not in cache: cache[name] = D.read(lba, size)
            return cache[name][off:off + n]
        return D.read(lba + off // 2048, off % 2048 + n)[off % 2048:]
    sg = ix["segs"]; h = hashlib.sha1()
    st = dict(i=0, buf=bytearray(), pos=0, total=0)

    def take(n):
        while len(st["buf"]) - st["pos"] < n:
            if st["i"] >= len(sg): raise ValueError("the pre-baked data ends early")
            a, b, c = sg[st["i"]:st["i"] + 3]; st["i"] += 3
            x = L.read(b, c) if a < 0 else read(a, b, c)
            if len(x) != c: raise ValueError("the pre-baked data did not resolve against this disc")
            h.update(x); st["total"] += c
            if st["pos"] > (8 << 20): del st["buf"][:st["pos"]]; st["pos"] = 0
            st["buf"] += x
        r = bytes(st["buf"][st["pos"]:st["pos"] + n]); st["pos"] += n
        return r
    ov = cdrom.Overlay(disc); seal = []
    nrun = sum(r[2] for r in ix["runs"]); done = 0
    for r in ix["runs"]:
        k, first, count = r[0], r[1], r[2]
        for j in range(count):
            s = first + j
            if k == "c":
                ov.src.seek((r[3] + j) * SECTOR); b = ov.src.read(SECTOR)
                sec = bytearray(header(s) + b[16:])
            elif k == "f":
                sec = bytearray(header(s) + take(2056) + bytes(280)); seal.append(s)
            elif k == "r":
                sec = bytearray(header(s) + take(2336))
            else:
                sec = bytearray(take(SECTOR))
            ov.dirty[s] = sec
            if s >= ov.nsec: ov.nsec = s + 1
        done += count
        if progress: progress(0.9 * done / nrun)
    if st["i"] != len(sg) or st["pos"] != len(st["buf"]) or st["total"] != ix["payload_size"] or h.hexdigest() != ix["payload_sha1"]:
        raise ValueError("the pre-baked data did not resolve against this disc" + (" and arcade set" if key else ""))
    for i in range(0, len(seal), 4096):
        part = seal[i:i + 4096]
        a = np.frombuffer(b"".join(ov.dirty[s] for s in part), np.uint8).reshape(-1, SECTOR).copy()
        cdrom.seal(a)
        for j, s in enumerate(part): ov.dirty[s] = bytearray(a[j].tobytes())
    if ov.nsec != ix["sectors"]: raise ValueError("pre-baked image: %d sectors, expected %d" % (ov.nsec, ix["sectors"]))
    log("prebaked %s/%s: %d sectors from the data (%d copies), %.1f s" % (game, image, len(ov.dirty), sum(r[2] for r in ix["runs"] if r[0] == "c"), time.time() - t0))
    if progress: progress(1.0)
    return ov, ix
