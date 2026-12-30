"""Relocation of the MvC special-partner assist files DAT/DAxx_11.A0 / DAxx_21.A0 (copy of games/mvc/tools/reloc.py,
parametrised with the assist link addresses).

A0 file: u32 2, (off, size) x 2: section 0 = code (+ data) at 0x14, section 1 = kind-8 sprite DSP.
    _11: code base (section 0) linked at 0x80150d00 (P1), _21: at 0x801eda00 (P2), delta 0x9cd00.
Relocations exist only in section 0 (checked by daprep.py: section 1 identical in both links).

The table here indexes words from the CODE BASE (section 0 start), not from the file start:
    reloc((u32 *)codebase, T, newbase - 0x80150d00)        (tagload.c reloc(), unchanged)
Format = tools/reloc.py table(): u16  PTR.. 0xffff  J26.. 0xffff  LO.. 0xffff  (HI, target low half).. 0xffff
"""
import struct, collections

A11, A21 = 0x~~~~~~~~, 0x~~~~~~~~
LO_OPS = {0x09: "addiu", 0x20: "lb", 0x21: "lh", 0x23: "lw", 0x24: "lbu", 0x25: "lhu",
          0x28: "sb", 0x29: "sh", 0x2B: "sw", 0x22: "lwl", 0x26: "lwr", 0x2A: "swl", 0x2E: "swr"}


def sext(v):
    return v - 0x10000 if v & 0x8000 else v


class Reloc:
    def __init__(self, a, b, B10=A11, B20=A21):
        """a, b: code sections (bytes) of the two links"""
        assert len(a) == len(b) and len(a) % 4 == 0
        self.a, self.b, self.B10, self.B20 = a, b, B10, B20
        n = self.n = len(a) // 4
        A = self.A = struct.unpack_from(f"<{n}I", a)
        B = self.B = struct.unpack_from(f"<{n}I", b)
        D = B20 - B10
        self.ptr, self.j26, self.hi, self.lo, self.noise = [], [], [], [], []
        for i in range(n):
            x, y = A[i], B[i]
            if x == y:
                continue
            op = x >> 26
            if (y - x) & 0xFFFFFFFF == D and B10 <= x < B10 + 0x200000:
                self.ptr.append(i)
            elif op in (2, 3) and (y >> 26) == op and ((y - x) & 0x3FFFFFF) == D >> 2:
                self.j26.append(i)
            elif op == 0x0F and (y >> 16) == (x >> 16) and ((y - x) & 0xFFFF) in (D >> 16, (D >> 16) + 1):
                self.hi.append(i)
            elif op in LO_OPS and (y >> 16) == (x >> 16) and ((y - x) & 0xFFFF) == (D & 0xFFFF):
                self.lo.append(i)
            else:
                self.noise.append(i)
        self._pair()

    def _good(self, h, l):
        A, B = self.A, self.B
        ta = ((A[h] & 0xFFFF) << 16) + sext(A[l] & 0xFFFF)
        tb = ((B[h] & 0xFFFF) << 16) + sext(B[l] & 0xFFFF)
        return tb - ta == self.B20 - self.B10

    def _pair(self):
        A = self.A
        hiset, loset = set(self.hi), set(self.lo)
        self.hi_t, self.hi_los = {}, collections.defaultdict(list)
        self.unpaired = []
        for l in self.lo:
            rs = (A[l] >> 21) & 31
            found = None
            for rng in (range(l - 1, max(-1, l - 4096), -1), range(l + 1, min(self.n, l + 64))):
                for h in rng:
                    if h in hiset and ((A[h] >> 16) & 31) == rs and self._good(h, l):
                        found = h
                        break
                if found is not None:
                    break
            if found is None:
                self.unpaired.append(l)
            else:
                self.hi_los[found].append(l)
        for h in self.hi:
            if not self.hi_los[h]:
                rt = (A[h] >> 16) & 31
                for k in range(1, 64):
                    for l in (h + k, h - k):
                        if l in loset and ((A[l] >> 21) & 31) == rt and self._good(h, l):
                            self.hi_los[h].append(l)
                    if self.hi_los[h]:
                        break
            if not self.hi_los[h] and h > 0:
                p = A[h - 1]; op = p >> 26
                t = None
                if op in (1, 4, 5, 6, 7) or (op & 0x3C) == 0x14:
                    t = h + sext(p & 0xFFFF)
                elif op in (2, 3):
                    t = ((p & 0x3FFFFFF) * 4 - (self.B10 & 0x0FFFFFFF)) // 4
                if t is not None:
                    for l in range(max(0, t), min(self.n, t + 32)):
                        if l in loset and ((A[l] >> 21) & 31) == rt and self._good(h, l):
                            self.hi_los[h].append(l)
                            break
            if self.hi_los[h]:
                self.hi_t[h] = self.target(h, min(self.hi_los[h], key=lambda l: (abs(l - h), l < h)))
        self.orphan = [h for h in self.hi if not self.hi_los[h]]

    def target(self, h, l, W=None):
        W = W or self.A
        return ((W[h] & 0xFFFF) << 16) + sext(W[l] & 0xFFFF)

    def forbidden(self):
        """[(lo, hi)) intervals of (newbase - 0x80150d00) mod 0x10000 where a lui's lo16 users need different highs"""
        iv = []
        for h, los in self.hi_los.items():
            ts = sorted({self.target(h, l) + 0x8000 for l in los})
            if ts and ts[0] != ts[-1]:
                iv.append(((-ts[-1]) & 0xFFFF, (-ts[0]) & 0xFFFF))
        return sorted(set(iv))

    def safe(self, base):
        if base & 3 or self.unpaired:
            return False
        r = (base - self.B10) & 0xFFFF
        return not any((a <= r < b) if a <= b else (r >= a or r < b) for a, b in self.forbidden())

    def relocate(self, base):
        S = self.A
        W = list(S)
        d = base - self.B10
        for i in self.ptr:
            W[i] = (S[i] + d) & 0xFFFFFFFF
        for i in self.j26:
            W[i] = (S[i] & 0xFC000000) | ((S[i] + (d >> 2)) & 0x3FFFFFF)
        for l in self.lo:
            W[l] = (S[l] & 0xFFFF0000) | ((S[l] + d) & 0xFFFF)
        for h in self.hi:
            lo = self.hi_t.get(h, 0) & 0xFFFF
            t = ((S[h] & 0xFFFF) << 16) + sext(lo) + d
            W[h] = (S[h] & 0xFFFF0000) | (((t + 0x8000) >> 16) & 0xFFFF)
        return struct.pack(f"<{self.n}I", *W)

    def targets(self):
        """link-_11 addresses the relocations refer to: (kind, word index, target)"""
        A = self.A; out = []
        for i in self.ptr: out.append(("PTR", i, A[i]))
        for i in self.j26: out.append(("J26", i, (self.B10 & 0xF0000000) | ((A[i] & 0x3FFFFFF) << 2)))
        for h, los in self.hi_los.items():
            for l in los: out.append(("HILO", l, self.target(h, l) & 0xFFFFFFFF))
        return out

    def counts(self):
        return dict(words=self.n, PTR=len(self.ptr), J26=len(self.j26), HI=len(self.hi), LO=len(self.lo),
                    noise=len(self.noise), unpaired=len(self.unpaired), dead_lui=len(self.orphan),
                    forbidden=len(self.forbidden()))

    def table(self):
        assert self.n < 0xFFFF
        out = list(self.ptr) + [0xFFFF] + list(self.j26) + [0xFFFF] + list(self.lo) + [0xFFFF]
        for h in self.hi:
            out += [h, self.hi_t.get(h, 0) & 0xFFFF]
        out.append(0xFFFF)
        return struct.pack(f"<{len(out)}H", *out)


def apply_table(img, tab, d):
    """Python model of tagload.c reloc(W = code base, T, d)"""
    W = list(struct.unpack_from(f"<{len(img) // 4}I", img))
    T = struct.unpack_from(f"<{len(tab) // 2}H", tab)
    p = 0
    for k in range(4):
        while T[p] != 0xFFFF:
            i = T[p]; p += 1
            if k == 0:
                W[i] = (W[i] + d) & 0xFFFFFFFF
            elif k == 1:
                W[i] = (W[i] & 0xFC000000) | ((W[i] + (d >> 2)) & 0x3FFFFFF)
            elif k == 2:
                W[i] = (W[i] & 0xFFFF0000) | ((W[i] + d) & 0xFFFF)
            else:
                lo = T[p]; p += 1
                t = ((W[i] & 0xFFFF) << 16) + sext(lo) + d
                W[i] = (W[i] & 0xFFFF0000) | (((t + 0x8000) >> 16) & 0xFFFF)
        p += 1
    return struct.pack(f"<{len(W)}I", *W) + img[len(W) * 4:]
