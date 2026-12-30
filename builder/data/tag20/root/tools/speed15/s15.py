"""XvSF Tag Hack 1.5 speed engine, part 1: deferred pre-decode (opt-in; docs/SPEED_ENGINE.md).

Replaces the stock per-object sprite draw 0x80059e60 with tools/speed15/draw15.c (= tools/speed/upload/draw.c + the
original's return values + the deferred pre-decode, -DDQ), puts the queue code tools/speed15/dq.S behind it and in the
dead tail of the stock upload loops (0x80059bb8..), and points present's idle callback (EBV+12) at dq_idle, which then
calls the callback that was there (EX OPTIONS' ex_idle).  The arena allocator (tools/speed/upload/arena.S) is
reassembled with DQRES bytes taken from the end of the arena for the queue, and the upload loops (helpers.S) with it
(they call into the allocator).  Everything else of the image is untouched.  Works on top of an image built with the
speed modules (the 1.4 / 1.5 2 MB release recipes): the bytes it replaces are checked first (the stock 0x80059e60 +
tools/speed/upload.py's patches + an idle callback in EBV+12).

    python tools/speed15/s15.py patch IN.bin OUT.bin [--pops-force] [--noidle] [--nodq] [--diag]
        writes OUT.bin (+ .cue) = IN with the EXE patched (EDC / ECC recomputed)
        --pops-force  TEST builds: act as on PS2 POPS (never queue: the stock synchronous pre-decode)
        --noidle      TEST builds: no idle work (every queued decode runs at its use: maximum deferral)
        --nodq        draw15.c without the queue and the stock arena size (equivalence tests)
        --diag        TEST builds: idle-time counters in the queue header (tools/speed15/test/qsnap.py)
        env S15_COSTSH / S15_MARGIN / S15_GPUIDLE: the idle fit test (dq.S dq_cost; defaults 0 / 2 / 0)
    python tools/speed15/s15.py show IN.bin      list the patches for that image
Library: patches(exe_read, opts) -> [(ram addr, bytes)], symbols; apply_ram(emu, opts, stage) (emulator poke); tests
and benchmarks in tools/speed15/test/ (outputs in work/speed15/).
"""
import os, sys, struct, shutil
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [os.path.join(ROOT, "tools"), os.path.join(ROOT, "tools", "speed"), os.path.join(ROOT, "tools", "speed", "upload")]
import ulib
import upload as U

DQN = 48                                   # queue entries (the arena has 70 block structs; a full queue runs its oldest)
DQRES = 48 + 16 * DQN                      # header (magic, head, tail, 9 counters) + entries
ARENA_BASE, ARENA_CAP = 0x800620e0, 31088
DQDATA = ARENA_BASE + ARENA_CAP - DQRES
EBV12 = 0x800187d4                         # present's idle callback word (tools/speed/frame.py EBV + 12)
SRC = os.path.join(HERE, "draw15.c")


def build(exidle, opts=()):
    """-> (patches [(addr, bytes)], symbols); exidle = the callback dq_idle chains to"""
    dq = "--nodq" not in opts
    arena, sa = ulib.gas(os.path.join(U.SRC, "arena.S"), U.ARENA, {"VCRES": DQRES if dq else 0})
    assert U.ARENA + len(arena) <= U.ARENA_END and sa["alloc"] == 0x80058d04 and sa["sweep"] == 0x80058f84
    fcd = {"FCBAD": 0, "FC": 0, "FCHITA": U.FCHITA, "FC_DONE": U.HELP, "SOUND": 1}
    h0, sh0 = ulib.gas(os.path.join(U.SRC, "helpers.S"), U.HELP, dict({"ALLOC_W": sa["alloc_w"], "DECODE": 0x8001b5b0, "LOADIMG": U.HELP}, **fcd))
    helpers, sh = ulib.gas(os.path.join(U.SRC, "helpers.S"), U.HELP, dict({"ALLOC_W": sa["alloc_w"], "DECODE": 0x8001b5b0, "LOADIMG": sh0["fastload"]}, **fcd))
    assert U.HELP + len(helpers) <= U.HELP_END and not any(helpers[U.KEEP[0] - U.HELP:U.KEEP[1] - U.HELP])
    assert sh["flush"] == 0x800590c4 and sh["up_cached"] == 0x8005935c
    defs = ["-DDQ", "-DDQDATA=0x%08xu" % DQDATA, "-DDQN=%d" % DQN] if dq else []
    if "--pops-force" in opts: defs.append("-DPOPS_FORCE")
    if "--noidle" in opts: defs.append("-DDQ_NOIDLE")
    syms = dict(U.CALLEES, HINT=sa["HINT"], up_partial=sh["up_partial"], up_stream=sh["up_stream"], EXIDLE=exidle)
    qd = {"DQDATA": DQDATA, "DQN": DQN, "DECODE": 0x8001b5b0, "EXIDLE": exidle,
          "COSTSH": int(os.environ.get("S15_COSTSH", "0")), "MARGIN": int(os.environ.get("S15_MARGIN", "2")), "GPUIDLE": int(os.environ.get("S15_GPUIDLE", "0")),
          "DSM5": int("--dsm5" in opts),                        # the pre-decode cost of 'DSM5' tiles
          "DSR": int("--dsr" in opts),                          # (tools/mktagdisc.py --dsr1) the pre-decode cost of 'XVR1' tiles
          "POPS_FORCE": int("--pops-force" in opts), "NOIDLE": int("--noidle" in opts), "DIAG": int("--diag" in opts)}
    # draw15.c in 0x80059e60's range (its two I-cache-placed sections right behind the main text); the queue (dq.S) in
    # the dead tail of the stock upload loops behind helpers.S (where the 1.1 VRAM-cache build put its cold code)
    cold = U.HELP + (len(helpers) + 3 & ~3)
    q, sq = ulib.gas(os.path.join(HERE, "dq.S"), cold, dict(qd, PART=1, dq_cost=0x80070000)) if dq else (b"", {})
    assert cold + len(q) <= U.HELP_END, hex(cold + len(q))
    q2, sq2 = ulib.gas(os.path.join(HERE, "dq.S"), 0x80070000, dict(qd, PART=2, dq_walk=sq["dq_walk"])) if dq else (b"", {})
    syms1 = dict(syms, dq_push=0x80070000, dq_walk=0x80070000) if dq else syms
    d, sd, hot = ulib.cc(SRC, U.DRAW, syms1, extra=defs, hot={"hot": 0x80070000, "hot2": 0x80071000})
    h1 = U.DRAW + (len(d) + 3 & ~3); h2 = h1 + (len(hot["hot"]) + 3 & ~3); h3 = h2 + (len(hot["hot2"]) + 3 & ~3)
    if dq:
        q2, sq2 = ulib.gas(os.path.join(HERE, "dq.S"), h3, dict(qd, PART=2, dq_walk=sq["dq_walk"]))
        q, sq = ulib.gas(os.path.join(HERE, "dq.S"), cold, dict(qd, PART=1, dq_cost=sq2["dq_cost"]))      # (same length)
        syms = dict(syms, dq_push=sq2["dq_push"], dq_walk=sq["dq_walk"])
    d, sd, hot = ulib.cc(SRC, U.DRAW, syms, extra=defs, hot={"hot": h1, "hot2": h2})
    assert sd["draw"] == U.DRAW and U.DRAW + len(d) <= h1 and h2 + len(hot["hot2"]) <= h3 and h3 + len(q2) <= U.DRAW_END, hex(h3 + len(q2))
    body = bytearray(U.DRAW_END - U.DRAW)                       # the whole old function range (rest zero)
    for a, b in ((U.DRAW, d), (h1, hot["hot"]), (h2, hot["hot2"]), (h3, q2)): body[a - U.DRAW:a - U.DRAW + len(b)] = b
    sd.update(sq); sd.update(sq2)
    bad = ulib.hazards(bytes(body), U.DRAW) + ulib.hazards(arena, U.ARENA) + ulib.hazards(helpers, U.HELP) + (ulib.hazards(q, cold) if q else [])  # (q2 is inside body)
    assert not bad, "load-delay hazards: %s" % bad
    out = [(U.ARENA, arena), (U.HELP, helpers[:U.KEEP[0] - U.HELP]), (U.KEEP[1], helpers[U.KEEP[1] - U.HELP:]), (U.DRAW, bytes(body))]
    if q: out.append((cold, q))
    hi, lo = (sa["HINT"] + 0x8000) >> 16 & 0xffff, sa["HINT"] & 0xffff
    out += [(0x800584c4, struct.pack("<I", 0x3c030000 | hi)), (0x800584cc, struct.pack("<I", 0xac600000 | lo))]   # 0x80058424's free: HINT = 0
    if dq: out.append((EBV12, struct.pack("<I", sd["dq_idle"])))
    sd.update(sa); sd.update(sh); sd.update(DQDATA=DQDATA, DQRES=DQRES, used=h3 + len(q2) - U.DRAW, dq_at=cold, dq_len=len(q))
    return out, sd


def check_base(exe_read):
    """the image must hold the speed build's bytes where we write: tools/speed/upload.py's default output and the stock
    0x80059e60 (its 5 patched words included); returns the current EBV+12 callback"""
    u_out, _ = U.build()
    for a, b in u_out:
        assert exe_read(a, len(b)) == b, "image differs from tools/speed/upload.py at %08x" % a
    exe = ulib.exe_image()
    stock = bytes(exe[U.DRAW & 0x1fffff:U.DRAW_END & 0x1fffff])
    cur = bytearray(exe_read(U.DRAW, U.DRAW_END - U.DRAW))
    for a, b in u_out:                                           # the upload module's words inside 0x80059e60
        if U.DRAW <= a < U.DRAW_END: cur[a - U.DRAW:a - U.DRAW + len(b)] = stock[a - U.DRAW:a - U.DRAW + len(b)]
    assert bytes(cur) == stock, "0x80059e60 is not the stock function in this image"
    cb = struct.unpack("<I", exe_read(EBV12, 4))[0]
    assert 0x80010000 <= cb < 0x80200000, "EBV+12 = %08x: no idle callback (this needs the EX OPTIONS build)" % cb
    return cb


def patches(exe_read, opts=()):
    return build(check_base(exe_read), opts)


# ---------------------------------------------------------------- disc image
def _exe_loc(binp):
    from iso import Disc
    for full, lba, sz, fl in Disc(binp).walk():
        if full.upper().startswith("SLUS_006.27"): return lba, sz
    raise AssertionError("no SLUS_006.27 in " + binp)


def patch_bin(src, dst, opts=()):
    import mkdisc
    lba, size = _exe_loc(src)
    if os.path.abspath(src) != os.path.abspath(dst): shutil.copyfile(src, dst)
    f = open(dst, "r+b")
    def raw(l): f.seek(l * 2352); return bytearray(f.read(2352))
    exe = bytearray(b"".join(bytes(raw(lba + s)[24:24 + 2048]) for s in range((size + 2047) // 2048)))
    t0 = struct.unpack_from("<I", exe, 0x18)[0]                 # t_addr (0x80010000)
    rd = lambda a, n: bytes(exe[a - t0 + 0x800:a - t0 + 0x800 + n])
    out, sym = patches(rd, opts)
    for a, b in out:
        o = a - t0 + 0x800; assert 0x800 <= o and o + len(b) <= size
        exe[o:o + len(b)] = b
    for s in range((size + 2047) // 2048):
        sec = raw(lba + s); new = exe[2048 * s:2048 * s + 2048]
        if bytes(sec[24:24 + len(new)]) == bytes(new): continue
        sec[24:24 + len(new)] = new
        mkdisc.fix_sector(sec)
        f.seek((lba + s) * 2352); f.write(sec)
    f.close()
    cue = os.path.splitext(dst)[0] + ".cue"
    open(cue, "w").write('FILE "%s" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n' % os.path.basename(dst))
    return out, sym


_APPLIED = {}


def apply_ram(e, opts=(), stage=None):
    """poke into a running game (SwanStation: writes invalidate its code blocks).  stage 1: allocator + upload loops
    (the arena reserve starts to apply); stage 2: draw + the idle hook (call when no arena block reaches DQDATA)."""
    key = (id(e), tuple(opts))
    if stage != 2 or key not in _APPLIED: _APPLIED[key] = patches(lambda a, n: e.ram(a, n), opts)   # (checked before stage 1)
    out, sym = _APPLIED[key]
    for a, b in out:
        if stage == 1 and not (U.ARENA <= a < U.HELP_END or a in (0x800584c4, 0x800584cc)): continue
        if stage == 2 and (U.ARENA <= a < U.HELP_END or a in (0x800584c4, 0x800584cc)): continue
        e.poke(a, b)
    return sym


def arena_top(e):
    """highest end offset of the allocated arena blocks (sorted list 0x8006a34c, +4 next, +0xa start, +0xc size)"""
    b, top, k = e.u32(0x8006a34c), 0, 0
    while b and k < 80:
        st, sz = struct.unpack("<hH", e.ram(b + 0xa, 4)); top = max(top, st + sz); b = e.u32(b + 4); k += 1
    return top


if __name__ == "__main__":
    av = [a for a in sys.argv[1:] if not a.startswith("--")]; opts = [a for a in sys.argv[1:] if a.startswith("--")]
    if av[0] == "patch":
        out, sym = patch_bin(av[1], av[2], opts)
        print("s15: %d patches, draw range used %d of %d bytes, dq_idle %s, DQDATA %08x (%d bytes), opts %s -> %s" % (
            len(out), sym["used"], U.DRAW_END - U.DRAW, "%08x" % sym["dq_idle"] if "dq_idle" in sym else "-", DQDATA, DQRES, " ".join(opts) or "-", av[2]))
    elif av[0] == "show":
        import iso
        lba, size = _exe_loc(av[1]); exe = iso.Disc(av[1]).read(lba, size)
        out, sym = patches(lambda a, n: exe[a - 0x80010000 + 0x800:a - 0x80010000 + 0x800 + n], opts)
        for a, b in out: print("%08x %5d" % (a, len(b)))
        print({k: hex(v) for k, v in sym.items() if k.startswith("dq") or k in ("HINT", "draw", "used")})
