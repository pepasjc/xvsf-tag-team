"""Shared harness for MIPS decoder work (from XvSF tools/speed/decode/dlib.py, generic parts):
  assemble()   gcc/ld/objcopy a .S at a fixed address (toolchain: pepa.core.config.mips_prefix())
  image()      2 MB RAM image = a PS-EXE text section at EXE_BASE + patches
  tiles()      every sec1 entry of an XvSF .NSP-layout file -> (sec2 offset, [(offset, nbytes)])
  UC           unicorn runner: call a decoder on one tile, read the output back (checks callee-saved regs)
  hazards()    R3000 load-delay checker for assembled code (capstone)

    python -m pepa.engines.capcom_dsp.dlib hazards FILE.bin ORG     list load-delay hazards of a raw code blob
    python -m pepa.engines.capcom_dsp.dlib asm FILE.S ORG OUT.bin    assemble at ORG, print symbols
Defaults (FILEBASE, DST, SECTAB, ...) are the XvSF 1.0.1 test layout; pass other values to UC() / load() / call().
"""
import os, sys, struct, subprocess
from pepa.core import config
from pepa.engines.capcom_dsp import paths as WP
EXE_BASE = 0x80010000
SECTAB = 0x8005c830                                   # XvSF section-pointer table (UC.load)
FILEBASE, DST, SLACK = 0x80100000, 0x80180000, 64
STACK = 0x801ff000


def gcc_prefix():
    return config.mips_prefix()


def assemble(src, org, outdir=None, defs=()):
    """-> (bytes, {symbol: address})"""
    GCC = gcc_prefix()
    outdir = outdir or WP.obj_dir()
    os.makedirs(outdir, exist_ok=True)
    base = os.path.join(outdir, os.path.splitext(os.path.basename(src))[0] + "_%08x_%d" % (org, os.getpid()))
    ld = base + ".ld"
    open(ld, "w").write("SECTIONS {\n  . = 0x%08x;\n  .text : { *(.text*) *(.rodata*) *(.data*) }\n"
                        "  /DISCARD/ : { *(.reginfo) *(.MIPS.abiflags) *(.pdr) *(.comment) *(.gnu.attributes) *(.mdebug*) *(.eh_frame) }\n}\n" % org)
    subprocess.check_call([GCC + "gcc", "-mips1", "-G0", "-mno-abicalls", "-fno-pic", *["-D" + d for d in defs], "-c", src, "-o", base + ".o"])
    subprocess.check_call([GCC + "ld", "-T", ld, base + ".o", "-o", base + ".elf"])
    subprocess.check_call([GCC + "objcopy", "-O", "binary", base + ".elf", base + ".bin"])
    sym = {}
    for l in subprocess.check_output([GCC + "nm", base + ".elf"]).decode().splitlines():
        p = l.split()
        if len(p) == 3: sym[p[2]] = int(p[0], 16) & 0xFFFFFFFF
    return open(base + ".bin", "rb").read(), sym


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


# ------------------------------------------------------------------------------------------- R3000 hazards
def hazards(code, org, ranges=None):
    """load-delay violations: an instruction that reads the register loaded by the instruction before it
    (also across a branch: the delay-slot load vs the target's first instruction).  -> list of strings"""
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_MIPS, capstone.CS_MODE_MIPS32 | capstone.CS_MODE_LITTLE_ENDIAN)
    md.detail = True
    ins = {}
    for i in md.disasm(code, org):
        ins[i.address] = i
    LOADS = {"lb", "lbu", "lh", "lhu", "lw", "lwl", "lwr", "mfc0"}
    BR = {"b", "beq", "bne", "beqz", "bnez", "bgez", "bgtz", "blez", "bltz", "bgezal", "bltzal", "j", "jal", "jr", "jalr", "bal"}
    ALLREAD = {"sb", "sh", "sw", "swl", "swr", "mult", "multu", "div", "divu", "mthi", "mtlo", "jr", "jalr", "mtc0",
               "beq", "bne", "beqz", "bnez", "bgez", "bgtz", "blez", "bltz", "bgezal", "bltzal", "teq"}
    def regs_read(i):
        names = set()
        for k, op in enumerate(i.operands):
            if op.type == capstone.mips.MIPS_OP_REG and (k > 0 or i.mnemonic in ALLREAD):
                names.add(i.reg_name(op.reg))
            elif op.type == capstone.mips.MIPS_OP_MEM:
                names.add(i.reg_name(op.mem.base))
        if i.mnemonic in ("lwl", "lwr"): names.add(i.reg_name(i.operands[0].reg))
        if i.mnemonic == "mtc0": names = {i.reg_name(i.operands[0].reg)}
        return names
    def dest(i):
        return i.reg_name(i.operands[0].reg)
    def target(i):
        for op in i.operands:
            if op.type == capstone.mips.MIPS_OP_IMM: return op.imm
        return None
    bad = []
    for a, i in ins.items():
        if ranges and not any(lo <= a < hi for lo, hi in ranges): continue
        if i.mnemonic not in LOADS: continue
        d = dest(i)
        if d == "zero": continue
        nxt = []
        prev = ins.get(a - 4)
        if prev is not None and prev.mnemonic in BR:          # load in a delay slot
            t = target(prev) if prev.mnemonic not in ("jr", "jalr") else None
            if t is not None and t in ins: nxt.append(ins[t])
            if prev.mnemonic not in ("b", "j", "jr", "jal", "jalr", "bal") and a + 4 in ins: nxt.append(ins[a + 4])
        elif a + 4 in ins:
            nxt.append(ins[a + 4])
        for n in nxt:
            if d in regs_read(n) and not (i.mnemonic in ("lwl", "lwr") and n.mnemonic in ("lwl", "lwr")):
                bad.append("%08x %s %s -> %08x %s %s" % (a, i.mnemonic, i.op_str, n.address, n.mnemonic, n.op_str))
    return bad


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
