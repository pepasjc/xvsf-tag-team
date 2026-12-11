"""A small two-pass MIPS R3000 assembler with labels, for patch payloads.

    from pepa.systems.ps1.mipsasm import Asm
    a = Asm(0x80010000)
    a.label("top"); a.lui("$t0", 0x8001); a.lw("$t1", 0x10, "$t0"); a.nop()
    a.bne("$t1", "$zero", "top"); a.nop()
    code = a.assemble(); syms = a.labels()

    python -m pepa.systems.ps1.mipsasm selftest      # print a few encodings

Two passes, so labels can be referenced before they are defined. Every load is
followed by an explicit `nop` in the caller's code - the R3000 load-delay slot
is real on this hardware and silently returns the stale register otherwise.
No pseudo-instruction expands to more than its words except li/la (always two
words: lui + ori/addiu, so sizes never depend on values).

Branch targets and j/jal targets may be a label name or an absolute address.
Registers: "$t0" style names, "t0" without the dollar, or "$8" / 8.
"""
import struct

REG = {"$zero": 0, "$at": 1, "$v0": 2, "$v1": 3, "$a0": 4, "$a1": 5, "$a2": 6,
       "$a3": 7, "$s0": 16, "$s1": 17, "$s2": 18, "$s3": 19, "$ra": 31,
       "$sp": 29, "$gp": 28, "$fp": 30, "$k0": 26, "$k1": 27}
REG.update({f"$t{i}": 8 + i for i in range(8)})
REG["$t8"] = 24
REG["$t9"] = 25
# additions over the project copies (same numbering)
REG.update({f"$s{i}": 16 + i for i in range(4, 8)})
REG["$s8"] = 30
REG["$0"] = 0
REG.update({f"${i}": i for i in range(32)})
REG.update({k[1:]: v for k, v in list(REG.items()) if not k[1:].isdigit()})

NAMES = ["zero", "at", "v0", "v1", "a0", "a1", "a2", "a3", "t0", "t1", "t2", "t3", "t4", "t5", "t6", "t7",
         "s0", "s1", "s2", "s3", "s4", "s5", "s6", "s7", "t8", "t9", "k0", "k1", "gp", "sp", "fp", "ra"]


def reg(r):
    """Register number from a name ("$t0", "t0", "$8") or an int."""
    if isinstance(r, int):
        if not 0 <= r < 32:
            raise ValueError(f"register {r}")
        return r
    return REG[r]


def hi16(addr):
    """%hi for a signed low half (lui of a lui+addiu/load/store pair)."""
    return ((addr + 0x8000) >> 16) & 0xFFFF


def lo16(addr):
    return addr & 0xFFFF


class Asm:
    def __init__(self, org):
        self.org = org
        self.items = []          # (kind, payload)

    # --- structure ---------------------------------------------------------
    def label(self, name):
        self.items.append(("label", name))

    def word(self, value):
        self.items.append(("word", value))

    def blob(self, data):
        assert len(data) % 4 == 0
        for i in range(0, len(data), 4):
            self.items.append(("word", struct.unpack_from("<I", data, i)[0]))

    def addr(self, target):
        """A data word holding the address of a label (pointer tables)."""
        self._i(lambda pc, L: self._abs(target, L))

    def align(self, n=8):
        """Pad with zero words up to an n-byte boundary (n a multiple of 4)."""
        while (self.org + self.size()) % n:
            self.word(0)

    # --- helpers -------------------------------------------------------------
    def _i(self, fn):
        self.items.append(("ins", fn))

    @staticmethod
    def _abs(target, L):
        return L[target] if isinstance(target, str) else target

    @staticmethod
    def _rel(target, pc, L):
        t = L[target] if isinstance(target, str) else target
        return ((t - (pc + 4)) >> 2) & 0xFFFF

    def _imm(self, op, rt, rs, imm):
        rt, rs = reg(rt), reg(rs)
        self._i(lambda pc, L: op << 26 | rs << 21 | rt << 16 | (imm & 0xFFFF))

    def _r(self, fn, rd, rs, rt, sh=0):
        rd, rs, rt = reg(rd), reg(rs), reg(rt)
        self._i(lambda pc, L: rs << 21 | rt << 16 | rd << 11 | (sh & 0x1F) << 6 | fn)

    def _mem(self, op, rt, off, base):
        rt, base = reg(rt), reg(base)
        self._i(lambda pc, L: op << 26 | base << 21 | rt << 16 | (off & 0xFFFF))

    # --- instructions (the original set, same encodings) ---------------------
    def lui(self, rt, imm):
        self._imm(0x0F, rt, 0, imm)

    def ori(self, rt, rs, imm):
        self._imm(0x0D, rt, rs, imm)

    def xori(self, rt, rs, imm):
        self._imm(0x0E, rt, rs, imm)

    def andi(self, rt, rs, imm):
        self._imm(0x0C, rt, rs, imm)

    def addiu(self, rt, rs, imm):
        self._imm(0x09, rt, rs, imm)

    def sltiu(self, rt, rs, imm):
        self._imm(0x0B, rt, rs, imm)

    def slt(self, rd, rs, rt):
        self._r(0x2A, rd, rs, rt)

    def sltu(self, rd, rs, rt):
        self._r(0x2B, rd, rs, rt)

    def addu(self, rd, rs, rt):
        self._r(0x21, rd, rs, rt)

    def subu(self, rd, rs, rt):
        self._r(0x23, rd, rs, rt)

    def and_(self, rd, rs, rt):
        self._r(0x24, rd, rs, rt)

    def or_(self, rd, rs, rt):
        self._r(0x25, rd, rs, rt)

    def sll(self, rd, rt, sh):
        self._r(0x00, rd, 0, rt, sh)

    def srl(self, rd, rt, sh):
        self._r(0x02, rd, 0, rt, sh)

    def lw(self, rt, off, base):
        self._mem(0x23, rt, off, base)

    def lb(self, rt, off, base):
        self._mem(0x20, rt, off, base)

    def lbu(self, rt, off, base):
        self._mem(0x24, rt, off, base)

    def lhu(self, rt, off, base):
        self._mem(0x25, rt, off, base)

    def lh(self, rt, off, base):
        self._mem(0x21, rt, off, base)

    def sh(self, rt, off, base):
        self._mem(0x29, rt, off, base)

    def sb(self, rt, off, base):
        self._mem(0x28, rt, off, base)

    def sw(self, rt, off, base):
        self._mem(0x2B, rt, off, base)

    def beq(self, rs, rt, target):
        rs, rt = reg(rs), reg(rt)
        self._i(lambda pc, L: 0x10000000 | rs << 21 | rt << 16 | self._rel(target, pc, L))

    def bne(self, rs, rt, target):
        rs, rt = reg(rs), reg(rt)
        self._i(lambda pc, L: 0x14000000 | rs << 21 | rt << 16 | self._rel(target, pc, L))

    def bgez(self, rs, target):
        rs = reg(rs)
        self._i(lambda pc, L: 0x04010000 | rs << 21 | self._rel(target, pc, L))

    def bltz(self, rs, target):
        rs = reg(rs)
        self._i(lambda pc, L: 0x04000000 | rs << 21 | self._rel(target, pc, L))

    def b(self, target):
        self._i(lambda pc, L: 0x10000000 | self._rel(target, pc, L))

    def j(self, target):
        self._i(lambda pc, L: 0x08000000 | ((self._abs(target, L) >> 2) & 0x03FFFFFF))

    def jal(self, target):
        self._i(lambda pc, L: 0x0C000000 | ((self._abs(target, L) >> 2) & 0x03FFFFFF))

    def jalr(self, rs, rd="$ra"):
        rs, rd = reg(rs), reg(rd)
        self._i(lambda pc, L: 0x09 | rs << 21 | rd << 11)

    def jr(self, rs):
        rs = reg(rs)
        self._i(lambda pc, L: 0x08 | rs << 21)

    def nop(self):
        self._i(lambda pc, L: 0)

    # --- additions: the rest of the R3000 user set -----------------------------
    def addi(self, rt, rs, imm):
        self._imm(0x08, rt, rs, imm)

    def slti(self, rt, rs, imm):
        self._imm(0x0A, rt, rs, imm)

    def add(self, rd, rs, rt):
        self._r(0x20, rd, rs, rt)

    def sub(self, rd, rs, rt):
        self._r(0x22, rd, rs, rt)

    def xor(self, rd, rs, rt):
        self._r(0x26, rd, rs, rt)

    def nor(self, rd, rs, rt):
        self._r(0x27, rd, rs, rt)

    def sra(self, rd, rt, sh):
        self._r(0x03, rd, 0, rt, sh)

    def sllv(self, rd, rt, rs):
        self._r(0x04, rd, rs, rt)

    def srlv(self, rd, rt, rs):
        self._r(0x06, rd, rs, rt)

    def srav(self, rd, rt, rs):
        self._r(0x07, rd, rs, rt)

    def mult(self, rs, rt):
        self._r(0x18, 0, rs, rt)

    def multu(self, rs, rt):
        self._r(0x19, 0, rs, rt)

    def div(self, rs, rt):
        self._r(0x1A, 0, rs, rt)

    def divu(self, rs, rt):
        self._r(0x1B, 0, rs, rt)

    def mfhi(self, rd):
        self._r(0x10, rd, 0, 0)

    def mthi(self, rs):
        self._r(0x11, 0, rs, 0)

    def mflo(self, rd):
        self._r(0x12, rd, 0, 0)

    def mtlo(self, rs):
        self._r(0x13, 0, rs, 0)

    def syscall(self, code=0):
        self._i(lambda pc, L: 0x0C | (code & 0xFFFFF) << 6)

    def break_(self, code=0):
        self._i(lambda pc, L: 0x0D | (code & 0xFFFFF) << 6)

    def lwl(self, rt, off, base):
        self._mem(0x22, rt, off, base)

    def lwr(self, rt, off, base):
        self._mem(0x26, rt, off, base)

    def swl(self, rt, off, base):
        self._mem(0x2A, rt, off, base)

    def swr(self, rt, off, base):
        self._mem(0x2E, rt, off, base)

    def blez(self, rs, target):
        rs = reg(rs)
        self._i(lambda pc, L: 0x18000000 | rs << 21 | self._rel(target, pc, L))

    def bgtz(self, rs, target):
        rs = reg(rs)
        self._i(lambda pc, L: 0x1C000000 | rs << 21 | self._rel(target, pc, L))

    def bltzal(self, rs, target):
        rs = reg(rs)
        self._i(lambda pc, L: 0x04100000 | rs << 21 | self._rel(target, pc, L))

    def bgezal(self, rs, target):
        rs = reg(rs)
        self._i(lambda pc, L: 0x04110000 | rs << 21 | self._rel(target, pc, L))

    def beqz(self, rs, target):
        self.beq(rs, "$zero", target)

    def bnez(self, rs, target):
        self.bne(rs, "$zero", target)

    def bal(self, target):
        self.bgezal("$zero", target)

    # coprocessors (cop0 = system control, cop2 = GTE)
    def mfc0(self, rt, rd):
        rt = reg(rt)
        self._i(lambda pc, L: 0x40000000 | rt << 16 | (rd & 31) << 11)

    def mtc0(self, rt, rd):
        rt = reg(rt)
        self._i(lambda pc, L: 0x40800000 | rt << 16 | (rd & 31) << 11)

    def rfe(self):
        self._i(lambda pc, L: 0x42000010)

    def mfc2(self, rt, rd):
        rt = reg(rt)
        self._i(lambda pc, L: 0x48000000 | rt << 16 | (rd & 31) << 11)

    def mtc2(self, rt, rd):
        rt = reg(rt)
        self._i(lambda pc, L: 0x48800000 | rt << 16 | (rd & 31) << 11)

    def cfc2(self, rt, rd):
        rt = reg(rt)
        self._i(lambda pc, L: 0x48400000 | rt << 16 | (rd & 31) << 11)

    def ctc2(self, rt, rd):
        rt = reg(rt)
        self._i(lambda pc, L: 0x48C00000 | rt << 16 | (rd & 31) << 11)

    def lwc2(self, rt, off, base):
        base = reg(base)
        self._i(lambda pc, L: 0xC8000000 | base << 21 | (rt & 31) << 16 | (off & 0xFFFF))

    def swc2(self, rt, off, base):
        base = reg(base)
        self._i(lambda pc, L: 0xE8000000 | base << 21 | (rt & 31) << 16 | (off & 0xFFFF))

    def cop2(self, cmd):
        """GTE command word (e.g. 0x0180001 RTPS, 0x0280030 RTPT)."""
        self._i(lambda pc, L: 0x4A000000 | (cmd & 0x1FFFFFF))

    # pseudo-instructions
    def move(self, rd, rs):
        self.addu(rd, rs, "$zero")

    def li(self, rt, value):
        """Always lui + ori (two words), any 32-bit value."""
        self.lui(rt, (value >> 16) & 0xFFFF)
        self.ori(rt, rt, value & 0xFFFF)

    def la(self, rt, target):
        """lui + addiu of a label or address (two words, signed-low convention)."""
        rt = reg(rt)
        self._i(lambda pc, L: 0x3C000000 | rt << 16 | hi16(self._abs(target, L)))
        self._i(lambda pc, L: 0x24000000 | rt << 21 | rt << 16 | lo16(self._abs(target, L)))

    def neg(self, rd, rs):
        self.subu(rd, "$zero", rs)

    def not_(self, rd, rs):
        self.nor(rd, rs, "$zero")

    # --- output ------------------------------------------------------------
    def labels(self):
        out, pc = {}, self.org
        for kind, payload in self.items:
            if kind == "label":
                out[payload] = pc
            else:
                pc += 4
        return out

    def assemble(self):
        L = self.labels()
        out, pc = bytearray(), self.org
        for kind, payload in self.items:
            if kind == "label":
                continue
            w = payload if kind == "word" else payload(pc, L)
            out += struct.pack("<I", w & 0xFFFFFFFF)
            pc += 4
        return bytes(out)

    def size(self):
        return sum(1 for k, _ in self.items if k != "label") * 4


def j_word(target, link=False):
    """Encoded j / jal to an absolute address (patch helper)."""
    return (0x0C000000 if link else 0x08000000) | ((target >> 2) & 0x03FFFFFF)


def main(argv=None):
    import sys
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] != "selftest":
        print(__doc__)
        return 1
    a = Asm(0x80010000)
    a.label("top")
    a.lui("$t0", 0x8001); a.lw("$t1", 0x10, "$t0"); a.nop()
    a.bne("$t1", "$zero", "top"); a.nop()
    a.jal(0x80020000); a.jr("$ra"); a.nop()
    for i in range(0, a.size(), 4):
        print(f"{a.org + i:08x}  {struct.unpack_from('<I', a.assemble(), i)[0]:08x}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
