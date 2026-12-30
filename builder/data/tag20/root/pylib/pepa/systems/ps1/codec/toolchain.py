"""Build R3000 decoder code at a fixed address and check load delays."""
import os
from pathlib import Path
import subprocess
import tempfile

from pepa.core import config


def assemble(src, org, outdir=None, defs=()):
    """-> (bytes, {symbol: address})"""
    if outdir is None:
        with tempfile.TemporaryDirectory() as folder:
            return assemble(src, org, folder, defs)
    GCC = config.mips_prefix()
    os.makedirs(outdir, exist_ok=True)
    base = os.path.join(outdir, os.path.splitext(os.path.basename(src))[0] + "_%08x_%d" % (org, os.getpid()))
    ld = base + ".ld"
    Path(ld).write_text("SECTIONS {\n  . = 0x%08x;\n  .text : { *(.text*) *(.rodata*) *(.data*) }\n"
                        "  /DISCARD/ : { *(.reginfo) *(.MIPS.abiflags) *(.pdr) *(.comment) *(.gnu.attributes) *(.mdebug*) *(.eh_frame) }\n}\n" % org)
    subprocess.check_call([GCC + "gcc", "-mips1", "-G0", "-mno-abicalls", "-fno-pic", *["-D" + d for d in defs], "-c", src, "-o", base + ".o"])
    subprocess.check_call([GCC + "ld", "-T", ld, base + ".o", "-o", base + ".elf"])
    subprocess.check_call([GCC + "objcopy", "-O", "binary", base + ".elf", base + ".bin"])
    sym = {}
    for l in subprocess.check_output([GCC + "nm", base + ".elf"]).decode().splitlines():
        p = l.split()
        if len(p) == 3: sym[p[2]] = int(p[0], 16) & 0xFFFFFFFF
    return Path(base + ".bin").read_bytes(), sym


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
