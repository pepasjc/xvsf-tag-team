"""Speed version of the sprite tile decoders (XvSF tag hack 1.1 speed project, "decode" part).

Replaces the whole tile-decode path of the 2 MB build: the game's RLE decoder 0x8001b5b0 and the hack's
XVM1 / XVH1 decoders (tools/nsppatch.py + tools/nspdec/nspdec.S).  Same file formats, byte-identical output.
Source: tools/speed/decode/nspdec.S (one blob linked at 0x80010440, holes = untouched game code/data).

    0x80010440-0x800104c8   S  XVM1 set-up, escape                  } the code areas of tools/nsppatch.py
    0x800158f4-0x80015a68   Z  XVM1 main loop, copy-from-above runs  } (uncalled libgpu helper / debug-dump; S stops at roundpatch.py 0x800104c8
    0x80015bac-0x80015d9c   X  XVH1 main loop, XVM1 long codes       }  functions; holes between them are
    0x80015dd4-0x80015f94   Y  XVH1 runs, XVM1 repeat runs, RLE lit. }  live and untouched)
    0x8001b5b0-0x8001b710   R  dispatch (now AT the decoder entry: no hook jump) + RLE decoder
Scratchpad 0x1f800300-0x1f80037f: XVM1 row buffer (the game uses 0x1f800000-0x1f800207 only).

    python tools/speed/decode.py build      reassemble (MIPS toolchain, tools/toolenv.py)
    python tools/speed/decode.py            list the patch ranges
patches() -> [(ram address, bytes)]; RANGES = the ranges they write; apply_ram(emu).
"""
import os, sys, struct
HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(HERE, "decode")
sys.path.insert(0, D)
ORG = 0x80010440
CHUNKS = [("S", 0x80010440, 0x800104c8, None, "cS_end"), ("Z", 0x800158f4, 0x80015a68, "cZ", "cZ_end"),
          ("X", 0x80015bac, 0x80015d9c, "cX", "cX_end"), ("Y", 0x80015dd4, 0x80015f94, "cY", "cY_end"),
          ("R", 0x8001b5b0, 0x8001b710, "cR", "cR_end")]
BIN, SYM = os.path.join(D, "nspdec.bin"), os.path.join(D, "nspdec.sym")
SCRATCH = (0x1f800300, 0x1f800380)


def build():
    import dlib
    code, s = dlib.assemble(os.path.join(D, "nspdec.S"), ORG)
    open(BIN, "wb").write(code)
    open(SYM, "w").write("".join("%08x %s\n" % (v, k) for k, v in sorted(s.items(), key=lambda x: x[1])))
    bad = dlib.hazards(code, ORG, [(lo, hi) for n, lo, hi, a, b in CHUNKS])
    assert not bad, "load-delay hazards:\n" + "\n".join(bad)


def symbols():
    s = {}
    for l in open(SYM):
        a, n = l.split(); s[n] = int(a, 16)
    return s


DSR = None                                 # (tools/mktagdisc.py --dsr1) address of the DSR1 decoder: nspdec.S -DDSR, assembled
_dsr = {}                                  # per address in work/c13codec/obj (the committed nspdec.bin stays the release's)


def dsr_build():
    """-> (bytes, symbols) of nspdec.S with the 'XVR1' route to DSR"""
    if DSR not in _dsr:
        import dlib
        code, s = dlib.assemble(os.path.join(D, "nspdec.S"), ORG, os.path.join(dlib.ROOT, "work", "c13codec", "obj", "nspdec_%08x_%d" % (DSR, os.getpid())),
                                ["DSR=0x%08x" % DSR])
        bad = dlib.hazards(code, ORG, [(lo, hi) for n, lo, hi, a, b in CHUNKS])
        assert not bad, "load-delay hazards:\n" + "\n".join(bad)
        ref = open(BIN, "rb").read()               # only chunk R (the dispatch) may differ from the release's decoders,
        lo = CHUNKS[-1][1] - ORG                   # and the branches into it (the RLE literal -> rnext, fills -> dret)
        diff = [i for i in range(0, lo, 4) if code[i:i + 4] != ref[i:i + 4]]
        assert len(diff) <= 4 and all(code[i + 2:i + 4] == ref[i + 2:i + 4] for i in diff), \
            "nspdec.S -DDSR changes code outside chunk R: %s" % [hex(ORG + i) for i in diff[:8]]
        _dsr[DSR] = (code, s)
    return _dsr[DSR]


DSM3 = False


def dsm3_build():
    """Fit DSM3 into XVM1's five executable ranges alongside XVH1 and RLE."""
    from pathlib import Path
    from tempfile import TemporaryDirectory
    import dlib
    from pepa.systems.ps1.codec import runtime

    s = Path(D, "nspdec.S").read_text()
    body = Path(runtime.__file__).with_name("dsm.S").read_text().split(".text\n", 1)[1]
    body = body.replace("dsm2_dec:", "xvm_dec:").replace("dret", "mreturn")
    setup, rest = body.split("mesc:")
    escape, rest = rest.split("msym:")
    loop, rest = rest.split("mfill:")
    fill, rest = rest.split("6:      andi    $t3")
    context, long = rest.split("mlong:")
    setup, tail = setup.split("        addu    $t6, $t2, $t3")
    setup = setup.replace("        ori     $t2, $t2, RB", "        b       minit\n        ori     $t2, $t2, RB")
    s = s[:s.index("xvm_dec:")] + "#define DSM3\n#define O_LUT 4364\n#define CTX0 0x1000\n" + setup + s[s.index("cS_end:"):]
    s = s[:s.index("msym:")] + "msym:" + loop + s[s.index("even:"):]
    s = (s[:s.index("mlong:")] + "minit:  addu    $t6, $t2, $t3" + tail +
         "mcontext: andi    $t3" + context + "mlong:" + long + s[s.index("cX_end:"):])
    s = s[:s.index("mfill:")] + "mfill:" + fill.replace("$t6, 6f", "$t6, mcontext") + s[s.index("rlit:"):]
    s = s.replace("lui     $t6, 0x0005", "lui     $t6, 0x0205\n        ori     $t6, $t6, 0x051c")
    # The 2 MB recipe uses --noahead. Keep the idle callback as a return.
    s = s[:s.index("/* idle-hook callback")] + ".set ahcb, dret\nmesc:" + escape + s[s.index("cR_end:"):]
    with TemporaryDirectory() as folder:
        path = Path(folder, "xv3.S")
        path.write_text(s)
        code, syms = dlib.assemble(str(path), ORG, folder)
    bad = dlib.hazards(code, ORG, [(lo, hi) for _, lo, hi, _, _ in CHUNKS])
    if bad:
        raise ValueError(bad)
    return code, syms


DSM5 = False


def dsm5_build():
    """DSM5 and RLE in XVM1's five executable ranges. XVH1 is gone: no DSM5 image has such a file."""
    from pathlib import Path
    from tempfile import TemporaryDirectory
    import dlib
    sys.path.insert(0, os.path.join(HERE, "..", "..", "common", "dsp"))
    import sprite5

    s = Path(D, "nspdec.S").read_text()
    part = sprite5.parts()
    head = s[:s.index("/* ====")] + sprite5.DEFINES
    y = s[s.index("/* RLE literal: L = t9 + 1"):s.index("cY_end:")]
    r = s[s.index("cR:"):s.index("/* idle-hook callback")]

    def swap(text, old, new):
        if text.count(old) != 1:
            raise ValueError(f"nspdec.S changed: {old}")
        return text.replace(old, new)
    a = r.index("        lui     $t4, 0x3148")
    r = r[:a] + "        lui     $t4, 0x354d\n        ori     $t4, $t4, 0x5344        /* 'DSM5' */\n" + r[r.index("        move    $a3, $zero\n"):]
    a = r.index("        xor     $v1, $v1, $t4\n")
    r = r[:a] + "        bne     $v1, $t4, 2f\n        addu    $t3, $v0, $t3\n" + r[r.index("4:      sltu    $v1, $a0, $t3"):]
    a = r.index("        lw      $v1, 0($a3)             /* a3 = model")
    r = r[:a] + "        nop\n        b       dsm5_dec\n        nop\n" + r[r.index("/* the game's byte RLE"):]
    r = swap(r, "        .globl", "") if ".globl" in r else r
    # tools/solo.py jumps to the start of the first range with a3 = the section
    s = (head + "xvm_dec:\n        b       dsm5_dec\n        nop\n" + part["strip"] + part["clear"] + "cS_end:\n        .org    0x800158f4 - 0x80010440\ncZ:\n" + part["rows"] +
         "cZ_end:\n        .org    0x80015bac - 0x80010440\ncX:\n" + part["setup"] + part["rare"] + part["short"] +
         "cX_end:\n        .org    0x80015dd4 - 0x80010440\ncY:\n" + y +
         "cY_end:\n        .org    0x8001b5b0 - 0x80010440\n" + r + "        .set    ahcb, dret\ncR_end:\n")
    with TemporaryDirectory() as folder:
        path = Path(folder, "xv5.S")
        path.write_text(s)
        code, syms = dlib.assemble(str(path), ORG, folder)
    bad = dlib.hazards(code, ORG, [(lo, hi) for _, lo, hi, _, _ in CHUNKS])
    if bad:
        raise ValueError(bad)
    return code, syms


def patches():
    b = open(BIN, "rb").read(); s = symbols()
    if DSM5: b, s = dsm5_build()
    if DSR: b, s = dsr_build()
    if DSM3 and not DSM5: b, s = dsm3_build()
    assert s["xvm_dec"] == ORG and s["dec_entry"] == 0x8001b5b0 and len(b) % 4 == 0
    out = []
    for i, (name, lo, hi, a, e) in enumerate(CHUNKS):
        assert (a is None or s[a] == lo) and lo < s[e] <= hi, f"chunk {name} overflows: ends at {s[e]:08x} > {hi:08x}"
        out.append((lo, b[lo - ORG:s[e] - ORG]))
        if i + 1 < len(CHUNKS):            # the hole up to the next chunk must be empty in the blob
            nlo = CHUNKS[i + 1][1]
            assert not any(b[s[e] - ORG:nlo - ORG]), f"code in the hole after chunk {name}"
    assert ORG + len(b) == CHUNKS[-1][2] or ORG + len(b) == s[CHUNKS[-1][4]]
    return out


RANGES = None


def _ranges():
    return [(a, a + len(d)) for a, d in patches()]


def apply_ram(emu):
    for addr, data in patches():
        emu.poke(addr, data)


try:
    RANGES = _ranges()
except Exception:                          # not built yet
    RANGES = [(lo, hi) for n, lo, hi, a, e in CHUNKS]

if __name__ == "__main__":
    if sys.argv[1:] == ["build"]:
        build()
        RANGES = _ranges()
    for addr, data in patches():
        print(f"{addr:08x}-{addr + len(data):08x} {len(data):4d} bytes")
