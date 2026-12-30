"""Region build (tools/regiontree.py): the C and assembler sources keep the US executable's addresses; on the way to the
compiler every address literal in 0x80010000..0x80098000 is replaced by the other region's (tools/regionmap.py).

    gcc     sources are preprocessed, their literals mapped, then compiled with the same options
    as      assembler sources give two objects: with mapped literals, and the plain US one (OBJ + ".us"). A link of assembler
            objects alone into the executable uses the plain ones: it stays US code, whose addresses (also those written as
            `lui 0x8004` and an offset) are proved and carried over at the end like the Python side's
    ld      the literals of the linker script and of --defsym / -Ttext: code in the executable's free places is linked there
    nm      symbols in those places come back as US addresses: the Python side works with the US executable, whose changes
            are carried over at the end (tools/regionport.py)
Log (XV_PORT_LOG, JSON lines): every address and its evidence, refused ones, and the linked pieces inside the executable."""
import bisect, hashlib, json, os, re, struct, subprocess, sys, tempfile
import regionmap

LO, HI = 0x80010000, regionmap.EXE_END                          # the executable; up to OVL_END: a code overlay
OVL_END = regionmap.rg.OVL_END
LIT = re.compile(r"(?<![\w.])0[xX]0*(80[01][0-9a-fA-F]{5})(?![0-9a-fA-F])")
JWORD = re.compile(r"(?<![\w.])0[xX](0[8cC]0[0-2][0-9a-fA-F]{4})(?![0-9a-fA-F])")   # j / jal instructions as numbers
_run, _check_call = subprocess.run, subprocess.check_call
_map = None
_seen = {}
_asm = None                                                     # assembler source in work: its refused literals
_size = {}                                                      # (linked file, start of a section) -> its length
_elf = {}                                                       # linked file -> its places [(other, us)], [] = plain US code


_ctx = None                                                     # the assembler source in work: kept when something in it is refused


def keep():
    """a copy of the source in work -> its name"""
    if not _ctx: return ""
    import shutil
    d = os.path.join(os.path.dirname(logs()[-1]), "refused"); os.makedirs(d, exist_ok=True)
    n = "%s_%s" % (hashlib.sha1(open(_ctx, "rb").read()).hexdigest()[:8], os.path.basename(_ctx)); shutil.copyfile(_ctx, os.path.join(d, n))
    return n


def logs(): return os.environ["XV_PORT_LOG"].split("|")          # several: the logs of earlier steps, then this one's


def log(**k):
    if k["k"] == "refused" and _ctx: k["src"] = keep()
    with open(logs()[-1], "a") as f: f.write(json.dumps(k) + "\n")


def entries(kind):
    out = []
    for p in logs():
        if os.path.exists(p):
            with open(p) as f: out += [e for e in map(json.loads, f) if e["k"] == kind]
    return out


def lit(a, where):
    global _map
    if not LO <= a < HI: return a
    if a not in _seen:
        import regionport
        if _map is None: _map = regionport.ExeMap(os.environ["XV_PORT"])
        try: b, how = _map.addr(a, "d")
        except regionport.Unmapped as e:
            try: b, how = _map.place(a), "place"
            except regionport.Unmapped:
                if _asm is not None: _asm.append("%08x: %s" % (a, e)); return a          # (counts only if the mapped object is linked)
                log(k="refused", us=a, why=str(e), where=where); b = a; how = "REFUSED"
        _seen[a] = b
        log(k="addr", us=a, to=b, how=how, where=where)
    return _seen[a]


def jword(w, where):
    """a j / jal of the stock code written as a number"""
    a = 0x80000000 | (w & 0x3FFFFFF) << 2
    if not LO <= a < HI: return w
    return w & 0xFC000000 | at(a) >> 2 & 0x3FFFFFF


# addresses at 0x80098000.. are places in the overlay that is loaded there: which one, per source file
OPD, SEL = "DAT/OPDEMO.ARC", "DAT/SEL01.ARC"
OVERLAY = dict.fromkeys(("core.S", "core.c", "module.c", "port.c", "ap8menu.S", "excard.S", "exopt.S", "optrows.S", "stageanim.S", "frameskip.S", "mtmenu.h",
                         ("mtgame.h", 0x800a2bb4), ("a.S", 0x800a2df8), ("a.S", 0x800a9d24)), OPD) | {"mtgame.h": SEL, ("ld", 0x8018f228): SEL, ("ld", 0x801bd98c): SEL, ("a.S", 0x8018f2b8): SEL} if regionmap.GAME == "mvc" else dict.fromkeys(
    ("port.c", "module.c", "mtmenu.h", "menus.S", "exopt.S", "opts.S", "excard.S", "ap8menu.S"), "DAT/OPE.ARC") | dict.fromkeys(("cyber.S", "mtgame.h", "mshjg.c", "vsbg.h"), "DAT/SEL.ARC") | {
    ("a.S", a): "DAT/OPE.ARC" for a in (0x80098808, 0x80098998, 0x80099098, 0x800990f8, 0x80099e98)} | {("ld", 0x80097698): "DAT/SEL.ARC"} if regionmap.GAME == "mshvsf" else {"xvex.c": "P/P4/OPDEMO.BIN", "mtmenu.h": "P/P4/OPDEMO.BIN", "ap8mod.c": "P/P4/OPDEMO.BIN", "port.c": "P/P4/OPDEMO.BIN", "mtgame.h": "P/P4/SELECT.BIN",
           ("xvex.c", 0x80098004): "P/P4/STAGEA.BIN"}           # Mall Mayhem's ice cream stand


def grown(a):
    """the overlay whose free end (regiongame CODE) holds code linked at `a`, else None"""
    if regionmap.GAME != "mshvsf": return None
    return next((f for f, c in regionmap.rg.CODE.items() if len(c) > 3 and c[1] <= a < c[3]), None)


def raw(name, a, n):
    """n bytes at the US address `a` of an overlay file are data (tables of sizes and disc positions), no addresses"""
    log(k="raw", file=name, us=a, size=n)


def text(s, where):
    out = []
    for l in s.splitlines(True):
        m = re.match(r'# \d+ "([^"]*)"', l)
        if m: where = os.path.basename(m.group(1).replace("\\\\", "/"))
        elif where != "ovl.c" and ("0x" in l or "0X" in l):       # (tools/region.py ovl_words: done already)
            l = LIT.sub(lambda m: "0x%08x" % ovl(int(m.group(1), 16), where), l)
            l = JWORD.sub(lambda m: "0x%08x" % jword(int(m.group(1), 16), where), l)
        out.append(l)
    return "".join(out)


def based(a, where):
    """a base register's address (regiongame BASES): it is no variable, what counts is where the fields behind it are"""
    import regionport
    global _map
    if _map is None: _map = regionport.ExeMap(os.environ["XV_PORT"])
    reg, field = regionmap.rg.BASES[where, a]; b = _map.addr(field, "d")[0] - (field - a); bad = []
    src = open(_ctx, encoding="latin-1").read() if _ctx else ""
    for o in sorted({int(x, 0) for x in re.findall(r"(?<![\w.])(-?0x[0-9a-fA-F]+|-?\d+)\(%s\)" % re.escape(reg), src)}):
        try: c = _map.addr(a + o, "d")[0]
        except regionport.Unmapped as e: bad.append(str(e)); continue
        if c != b + o: bad.append("%08x is at %08x, not %08x" % (a + o, c, b + o))
    if bad: log(k="refused", us=a, why="base %s: %s" % (reg, "; ".join(bad)), where=where)
    log(k="addr", us=a, to=b, how="base of the fields at %08x" % field, where=where)
    return b


def ovl(a, where):
    if (where, a) in regionmap.rg.BASES: return based(a, where)
    if a < HI: return lit(a, where)
    if a > {"mvc": 0x801c0000, "mshvsf": OVL_END}.get(regionmap.GAME, 0x800d0000) or a == HI or a in regionmap.rg.RAM: return a
    name = OVERLAY.get((where, a)) or OVERLAY.get(where) or where.endswith("ld") and grown(a)
    if not name:                                                # (code linked into an overlay's own code: which one must be known)
        if where.endswith("ld") and any(len(c) > 3 and c[0] < a < c[1] and a & 0xFFFF != 0x4800 for c in regionmap.rg.CODE.values()): log(k="refused", us=a, why="linked into an overlay, not in OVERLAY", where=where)
        else: log(k="high", us=a, where=where)
        return a
    import regionfinish, regionport
    m = regionfinish.ovlmap(name)
    if not m.inside(a): log(k="high", us=a, where=where); return a
    try: b, how = m.addr(a, "d")
    except regionport.Unmapped as e: log(k="refused", us=a, why=str(e), where=where); return a
    log(k="addr", us=a, to=b, how=name + " " + how, where=where)
    return b


def tool(cmd):
    if not isinstance(cmd, (list, tuple)) or not cmd: return ""
    m = re.search(r"(?:^|[-/\\])(gcc|as|ld|nm)(?:\.exe)?$", str(cmd[0]))
    return m.group(1) if m and "mips" in str(cmd[0]) else ""


def defs():
    """the region's macros (regiongame.py)"""
    g = regionmap.rg
    if not g.SPARE: return g.DEFS
    import regionport
    m = regionport.ExeMap(os.environ["XV_PORT"]); n, r = divmod(m.addr(g.SPARE, "d")[0] - m.addr(g.FTABLE, "d")[0], 8)
    if r: raise RuntimeError("regioncc: the spare entry is not a whole number of entries from the file table")
    return [*g.DEFS, "-DFT_SPARE=%d" % n, "-DFT_SPARE_AT=0x%08x" % g.SPARE]


def offsets():
    """{US load / store: [other]} of the assembler sources, the base register from another piece"""
    r = {}
    for e in entries("offset"): r.setdefault(e["us"], []).append(e["to"])
    return r


def cc(cmd, kw, tmp):
    cmd = [str(c) for c in cmd]
    if tool(cmd) == "gcc": cmd[1:1] = defs()
    src = [i for i, c in enumerate(cmd) if i and c.lower().endswith((".c", ".s")) and cmd[i - 1] not in ("-o", "-include", "-I")]
    base = os.path.abspath(kw.get("cwd") or ".")
    for n, i in enumerate(src):
        pre = [c for k, c in enumerate(cmd) if k and k not in src and c not in ("-c", "-S", "-o") and cmd[k - 1] != "-o" and not c.endswith(".o")]
        d = os.path.dirname(os.path.join(base, cmd[i]))
        if cmd[i].endswith(".s") or tool(cmd) == "as": s = open(os.path.join(base, cmd[i]), encoding="latin-1").read()      # (no preprocessor)
        else: s = _run([cmd[0], *pre, "-E", cmd[i]], cwd=kw.get("cwd"), env=kw.get("env"), stdout=subprocess.PIPE, check=True).stdout.decode("latin-1")
        o = os.path.join(tmp, "%d_%s.%s" % (n, os.path.basename(cmd[i])[:-2], "i" if cmd[i].endswith(".c") else "S" if "-E" in cmd else "s"))
        global _asm
        _asm = [] if not cmd[i].endswith(".c") else None
        t = text(s, os.path.basename(cmd[i])); raw = _asm or []; _asm = None
        open(o, "w", encoding="latin-1", newline="").write(t)
        if "-c" in cmd or tool(cmd) == "as":
            r = out_of(cmd, kw) + ".raw"
            if os.path.exists(r): os.remove(r)
            if raw: open(r, "w").write("%s: %d (%s)" % (os.path.basename(cmd[i]), len(raw), raw[0]))
        cmd[i] = o; cmd.append("-I" + d)
    return cmd


def out_of(cmd, kw):
    cmd = [str(c) for c in cmd]
    return os.path.abspath(os.path.join(kw.get("cwd") or ".", cmd[cmd.index("-o") + 1] if "-o" in cmd else "a.out"))


def plain(cmd, kw):
    """the plain US object of an assembler source, next to the mapped one"""
    cmd = [str(c) for c in cmd]; o = out_of(cmd, kw); us = o + ".us"
    if os.path.exists(us): os.remove(us)
    src = [c for i, c in enumerate(cmd) if i and c.lower().endswith((".c", ".s")) and cmd[i - 1] not in ("-o", "-include", "-I")]
    if len(src) != 1 or src[0].endswith(".c") or "-o" not in cmd or tool(cmd) == "gcc" and "-c" not in cmd: return
    c = list(cmd); c[c.index("-o") + 1] = us; c[1:1] = defs() if tool(cmd) == "gcc" else []; _run(c, check=True, **{k: v for k, v in kw.items() if k in ("cwd", "env")})
    global _ctx
    _ctx = os.path.join(kw.get("cwd") or ".", src[0]); halves(us, o, os.path.basename(src[0]), steps(s := open(_ctx, encoding="latin-1").read()), done_words(s))
    derived(us, o, os.path.basename(src[0])); _ctx = None


def derived(us, o, where):
    """constants an assembler source works out from addresses (a file table entry's number: entry - table) -> log: they are
    not addresses themselves, the end of the build would not see them"""
    from regionport import uses
    for (_, a), (_, b) in zip(sections(us), sections(o)):
        A, B = (struct.unpack("<%dI" % (len(x) // 4), x[:len(x) // 4 * 4]) for x in (a, b)); known = set()
        for i, w in enumerate(A):
            if w >> 26 != 15: continue
            J = dict(uses(B, i, 0))
            for k, v in uses(A, i, 0):
                if A[k] == B[k] and w == B[i]: continue
                known |= {i, k}
                if LO <= v < OVL_END: continue
                if k in J: log(k="derived", us=v, to=J[k], where=where)
                else: log(k="refused", us=v, why="worked out from an address", where=where)
        for i, w in enumerate(A):                               # what is left: pointer words, jumps, branches (`label + (B - A)`: right in the mapped
                                                                # object, regionport.py proves them in US code), luis on their own; small constants are refused
            if w != B[i] and i not in known and w >> 26 in regionmap.IBASE and w >> 16 == B[i] >> 16 and w >> 21 & 31 and not LO <= w < OVL_END:
                log(k="offset", us=w, to=B[i], where=where); continue       # %lo(symbol)($reg), the lui in another piece: regionport.py
            if w != B[i] and i not in known and w >> 26 not in (1, 2, 3, 4, 5, 6, 7, 15) and not LO <= w < OVL_END:
                log(k="refused", us=w, why="a word worked out from an address (+%x)" % (4 * i), where=where)


def steps(s):
    """`region: steps 80080002 80080008` in a comment of an assembler source: values its bare `lui` takes on the way through a
    table (pointer + 2, the end), no addresses of their own"""
    return {int(x, 16) for m in re.finditer(r"region: steps((?: [0-9a-f]{8})+)", s) for x in m.group(1).split()}


def done_words(s):
    """`region: done 3c028007 ..` in a comment: words of a table that are instructions, mapped already (tools/region.py exe_words)"""
    return {int(x, 16) for m in re.finditer(r"region: done((?: [0-9a-f]{8})+)", s) for x in m.group(1).split()}


def halves(us, o, where, step=(), ready=()):
    """addresses written in two halves (`lui $t0, 0x8008` .. `lw $t1, -0x48a0($t0)`), which text() does not see: mapped in the
    object, along every path the register takes"""
    from regionport import uses
    d, u = bytearray(open(o, "rb").read()), open(us, "rb").read(); A, B = alloc(u), alloc(bytes(d)); bad = []
    for (off, size, rel), (off2, size2, _) in zip(A, B):
        if size != size2: raise RuntimeError("regioncc: %s: the mapped object has another size" % where)
        U, N = (list(struct.unpack("<%dI" % (size // 4), x[p:p + size // 4 * 4])) for x, p in ((u, off), (bytes(d), off2))); done = {}
        for i, w in enumerate(U):
            if w >> 26 != 15 or i in rel or w in ready or N[i] != w or not 0x8001 <= w & 0xFFFF <= HI + 0x8000 >> 16: continue
            his, us_ = set(), [(k, a) for k, a in uses(U, i, 0x80000000) if k not in rel]
            if not us_: bad.append("+%x lui %04x: no use found" % (4 * i, w & 0xFFFF)); continue
            for k, a in us_:                                    # (a step needs the same upper half as the table's address)
                b = a if a in step or a < LO else ovl(a, where)
                h = b >> 16 if U[k] >> 26 == 0x0d else b + 0x8000 >> 16
                nw = U[k] & 0xFFFF0000 | b & 0xFFFF; his.add(h)
                if done.get(k, nw) != nw or N[k] not in (U[k], nw): bad.append("+%x: two values for one offset" % (4 * k))
                done[k] = nw
            if len(his) > 1: bad.append("+%x lui %04x: its uses need different halves" % (4 * i, w & 0xFFFF)); continue
            done[i] = w & 0xFFFF0000 | his.pop()
        for k, w in done.items(): struct.pack_into("<I", d, off2 + 4 * k, w)
    open(o, "wb").write(d)
    if bad: open(o + ".raw", "w").write("%s: %s [%s]" % (where, "; ".join(bad), keep()))


def alloc(d):
    """[(file offset, size, words with a relocation)] of an object's loaded sections"""
    shoff, = struct.unpack_from("<I", d, 32); n, = struct.unpack_from("<H", d, 48); S = [struct.unpack_from("<10I", d, shoff + 40 * i) for i in range(n)]; r = []
    for i, s in enumerate(S):
        if s[1] != 1 or not s[2] & 2 or not s[5]: continue
        rel = {struct.unpack_from("<I", d, t[4] + 8 * k)[0] // 4 for t in S if t[1] == 9 and t[7] == i for k in range(t[5] // 8)}
        r.append((s[4], s[5], rel))
    return r


def link_us(cmd, kw):
    """assembler objects alone, linked into the executable: US code"""
    cmd = [str(c) for c in cmd]; base = os.path.abspath(kw.get("cwd") or "."); o = out_of(cmd, kw)
    objs = [i for i, c in enumerate(cmd) if c.endswith(".o") and cmd[i - 1] != "-o"]
    if not objs or not all(os.path.exists(os.path.join(base, cmd[i]) + ".us") for i in objs): return False
    c = [x + ".us" if i in objs else x for i, x in enumerate(cmd)]
    if _run(c, **{k: v for k, v in kw.items() if k in ("cwd", "env")}).returncode: return False
    s = sections(o)
    if not s or any(not LO <= at < HI for at, d in s): return False
    _elf[o] = []; log(k="us", elf=os.path.basename(o), at=[at for at, d in s]); return True


def link(cmd, kw, tmp):
    cmd = [str(c) for c in cmd]; base = os.path.abspath(kw.get("cwd") or "."); places = _elf[out_of(cmd, kw)] = []
    for c in cmd:
        r = os.path.join(base, c) + ".raw"
        if c.endswith(".o") and os.path.exists(r): log(k="refused", us=0, why="addresses in linked assembler code: " + open(r).read(), where=c)
    def place(s, where):
        for m in LIT.finditer(s):
            a = int(m.group(1), 16)
            if LO <= a < HI or ("ld", a) in OVERLAY or grown(a): b = ovl(a, "ld"); places.append((b, a)); log(k="place", us=a, to=b)
        return text(s, where)
    for i, c in enumerate(cmd):
        if i and cmd[i - 1] == "-T" and os.path.exists(os.path.join(base, c)):
            o = os.path.join(tmp, "s%d.ld" % i); open(o, "w").write(place(open(os.path.join(base, c)).read(), os.path.basename(c))); cmd[i] = o
        elif LIT.search(c): cmd[i] = place(c, "ld")
    if "-L" not in cmd: cmd += ["-L", base]
    return cmd


def us_of(x, elf=None):
    """an address in a placed piece of the other executable -> the US address"""
    if not LO <= x < OVL_END: return x
    if elf in _elf: p = sorted(set(_elf[elf]))
    else: p = sorted({(e["to"], e["us"]) for e in entries("place")})
    i = bisect.bisect_right(p, (x, 1 << 32)) - 1
    return p[i][1] + x - p[i][0] if i >= 0 and (x < HI) == (p[i][0] < HI) and x - p[i][0] < max(0x2000, _size.get((elf, p[i][0]), 0) + 0x100) else x


def at(a):
    """where the US address `a` is in the finished image: the hack's own code and data, or the other executable's"""
    for e in reversed(entries("piece")):
        if e["us"] <= a < e["us"] + e["size"]: return e["to"] + a - e["us"]
    return lit(a, "region.at")


def symbols(b, elf=None):
    s = b.decode() if isinstance(b, bytes) else b; out = []
    for l in s.splitlines(True):
        m = re.match(r"([0-9a-fA-F]{8,16}) ", l)
        if m: v = int(m.group(1), 16); l = ("%0*x" % (len(m.group(1)), v - (v & 0xFFFFFFFF) + us_of(v & 0xFFFFFFFF, elf))) + l[len(m.group(1)):]
        out.append(l)
    s = "".join(out)
    return s.encode() if isinstance(b, bytes) else s


def sections(elf):
    d = open(elf, "rb").read(); r = []
    if d[:5] != b"\x7fELF\x01": return r
    shoff, = struct.unpack_from("<I", d, 32); n, = struct.unpack_from("<H", d, 48)
    for i in range(n):
        _, typ, flags, at, off, size = struct.unpack_from("<6I", d, shoff + 40 * i)
        if typ == 1 and flags & 2 and size: r.append((at, d[off:off + size]))
    return r


def pieces(cmd, kw):
    """the sections a link put inside the executable -> log (their bytes are final)"""
    o = out_of(cmd, kw)
    for a, d in sections(o): _size[o, a] = len(d)
    for a, d in sections(o):
        if a >= 0x80000000: log(k="piece", us=us_of(a, o), to=a, size=len(d), data=d.hex(), elf=os.path.basename(o))


def wrap(f):
    def g(cmd, *a, **kw):
        t = tool(cmd)
        if not t or a: return f(cmd, *a, **kw)
        with tempfile.TemporaryDirectory() as tmp:
            if t in ("gcc", "as"):
                r = f(cc(cmd, kw, tmp), **kw)
                if "-E" not in cmd: plain(cmd, kw)
                if any(str(c).startswith("-Wl") or str(c) == "-T" for c in cmd): raise RuntimeError("regioncc: gcc used as the linker: %s" % cmd)
                return r
            if t == "ld":
                if link_us(cmd, kw): return _run([sys.executable, "-c", ""], stdout=subprocess.PIPE) if f is _run else 0
                r = f(link(cmd, kw, tmp), **kw)
                if not getattr(r, "returncode", r): pieces([str(c) for c in cmd], kw)       # (else the caller shows ld's message)
                return r
            r = f(cmd, **kw)
            elf = os.path.abspath(os.path.join(kw.get("cwd") or ".", str(cmd[-1])))
            if getattr(r, "stdout", None): r.stdout = symbols(r.stdout, elf)
            return r
    return g


def install():
    if getattr(subprocess, "_xv_port", None): return
    subprocess._xv_port = True
    import regionfinish                                         # noqa: F401  now, while this folder is on the path: the tree has files of the same names
    subprocess.run, subprocess.check_call = wrap(_run), wrap(_check_call)       # (check_output calls subprocess.run)
