"""Shared harness for MIPS decoder work:
  assemble()   gcc/ld/objcopy a .S at a fixed address (toolchain: pepa.core.config.mips_prefix())
  image()      2 MB RAM image = a PS-EXE text section at EXE_BASE + patches
  tiles()      every sec1 entry of an XvSF .NSP-layout file -> (sec2 offset, [(offset, nbytes)])
  UC           unicorn runner: call a decoder on one tile, read the output back (checks callee-saved regs)
  hazards()    R3000 load-delay checker for assembled code (capstone)

    python -m pepa.engines.capcom_dsp.dlib hazards FILE.bin ORG     list load-delay hazards of a raw code blob
    python -m pepa.engines.capcom_dsp.dlib asm FILE.S ORG OUT.bin    assemble at ORG, print symbols
Defaults (FILEBASE, DST, SECTAB, ...) are an XvSF .NSP test layout; pass other values to UC() / load() / call().
"""
import sys, struct
from pepa.systems.ps1.codec import toolchain
from pepa.systems.ps1.codec.toolchain import hazards
from pepa.engines.capcom_dsp import paths as WP
EXE_BASE = 0x80010000
SECTAB = 0x8005c830                                   # XvSF section-pointer table (UC.load)
FILEBASE, DST, SLACK = 0x80100000, 0x80180000, 64
STACK = 0x801ff000


def assemble(src, org, outdir=None, defs=()):
    return toolchain.assemble(src, org, outdir or WP.obj_dir(), defs)


def image(patches=(), exe=None):
    """exe = the PS-EXE file bytes (2 KB header + text loaded at EXE_BASE)"""
    assert exe is not None, "image() needs the game's PS-EXE bytes"
    m = bytearray(0x200000)
    t = exe[0x800:]
    m[EXE_BASE & 0x1fffff:(EXE_BASE & 0x1fffff) + len(t)] = t
    for a, d in patches:
        m[a & 0x1fffff:(a & 0x1fffff) + len(d)] = d
    return m


def tiles(data):
    """-> (sec2 offset in file, [(offset in sec2, nbytes)])  every sec1 entry whose bytes and offset are inside the file"""
    o = struct.unpack_from("<4I", data, 0)
    s1 = data[o[1]:o[2]]; s2len = o[3] - o[2]
    out = []
    for i in range(len(s1) // 4):
        w = struct.unpack_from("<I", s1, i * 4)[0]
        off = w & 0x3FFFFF; n = ((w >> 24 & 15) + 1) * 8 * ((w >> 28) + 1) * 16
        if off < s2len: out.append((off, n))
    return o[2], out


def magic(data):
    o = struct.unpack_from("<4I", data, 0)
    return data[o[2]:o[2] + 4]


# ------------------------------------------------------------------------------------------- unicorn
class UC:
    def __init__(self, mem):
        import unicorn as U, unicorn.mips_const as M
        self.U, self.M = U, M
        mu = self.mu = U.Uc(U.UC_ARCH_MIPS, U.UC_MODE_MIPS32 | U.UC_MODE_LITTLE_ENDIAN)
        mu.mem_map(0, 0x200000)
        mu.mem_write(0, bytes(mem))
        self.R = {n: getattr(M, "UC_MIPS_REG_" + n.upper()) for n in
                  "zero at v0 v1 a0 a1 a2 a3 t0 t1 t2 t3 t4 t5 t6 t7 s0 s1 s2 s3 s4 s5 s6 s7 t8 t9 k0 k1 gp sp fp ra".split()}

    def load(self, data, slot):
        """file at FILEBASE, section table: only `slot` -> its sec2"""
        self.mu.mem_write(FILEBASE & 0x1fffff, data + bytes(64))
        self.mu.mem_write(SECTAB & 0x1fffff, bytes(0x28 * 4))
        o2 = struct.unpack_from("<I", data, 8)[0]
        self.mu.mem_write((SECTAB + 4 * slot) & 0x1fffff, struct.pack("<I", FILEBASE + o2))
        return FILEBASE + o2

    def call(self, fn, a0, a1, a2, a3=0, fill=0xCC, n_read=None, count=False):
        mu, R = self.mu, self.R
        n_read = n_read if n_read is not None else max(a2, 0) + SLACK
        mu.mem_write(a1 & 0x1fffff, bytes([fill]) * n_read)
        for i, r in enumerate(("s0", "s1", "s2", "s3", "s4", "s5", "s6", "s7", "fp", "gp")):
            mu.reg_write(R[r], 0x5A5A0000 + i)
        mu.reg_write(R["sp"], STACK); mu.reg_write(R["ra"], 0x80001000)
        for r, v in (("a0", a0), ("a1", a1), ("a2", a2 & 0xFFFFFFFF), ("a3", a3)): mu.reg_write(R[r], v)
        cnt = [0]
        if count:
            h = mu.hook_add(self.U.UC_HOOK_BLOCK, lambda uc, addr, size, ud: cnt.__setitem__(0, cnt[0] + size // 4))
        mu.emu_start(fn, 0x80001000, count=200_000_000)
        if count: mu.hook_del(h)
        assert mu.reg_read(R["pc"] if "pc" in R else self.M.UC_MIPS_REG_PC) == 0x80001000, "decoder did not return"
        for i, r in enumerate(("s0", "s1", "s2", "s3", "s4", "s5", "s6", "s7", "fp", "gp")):
            assert mu.reg_read(R[r]) == 0x5A5A0000 + i, "callee-saved %s clobbered" % r
        assert mu.reg_read(R["sp"]) == STACK
        out = bytes(mu.mem_read(a1 & 0x1fffff, n_read))
        return (out, cnt[0]) if count else out

    def mem(self):
        return bytes(self.mu.mem_read(0, 0x200000))


def main():
    a = WP.take_flags(sys.argv[1:])
    if len(a) >= 3 and a[0] == "hazards":
        bad = hazards(open(a[1], "rb").read(), int(a[2], 16))
        print("\n".join(bad) or "no load-delay hazards"); sys.exit(1 if bad else 0)
    if len(a) >= 4 and a[0] == "asm":
        code, sym = assemble(a[1], int(a[2], 16))
        open(a[3], "wb").write(code)
        for k, v in sorted(sym.items(), key=lambda kv: kv[1]): print("%08x %s" % (v, k))
        return
    sys.exit(__doc__)


if __name__ == "__main__":
    main()
