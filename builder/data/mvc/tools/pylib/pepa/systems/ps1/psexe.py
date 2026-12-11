"""PS-EXE (PlayStation executable) header: parse, patch, load, grow.

    python -m pepa.systems.ps1.psexe info  GAME.EXE
    python -m pepa.systems.ps1.psexe set   GAME.EXE OUT.EXE pc0=0x80010000 [gp0=.. t_addr=.. s_addr=.. s_size=..]

Layout (0x800-byte header, then t_size bytes loaded at t_addr):
  0x00  "PS-X EXE"        0x10 pc0 (entry)   0x14 gp0
  0x18  t_addr            0x1C t_size        0x20 d_addr  0x24 d_size
  0x28  b_addr            0x2C b_size        0x30 s_addr  0x34 s_size
  0x4C  region marker     "Sony Computer Entertainment Inc. for North America area" etc.

The BIOS loads exactly t_size bytes; anything grown past the original image
must raise t_size (grow()). b_addr/b_size are normally 0 (the game's own
crt0 clears its BSS) - which means a tail appended to the image lands in BSS
and is wiped by the game's entry code unless it is copied out first.
"""
from __future__ import annotations

import struct
import sys
from dataclasses import dataclass, field

MAGIC = b"PS-X EXE"
HDR = 0x800
REGIONS = {
    "NA": b"Sony Computer Entertainment Inc. for North America area",
    "JP": b"Sony Computer Entertainment Inc. for Japan area",
    "EU": b"Sony Computer Entertainment Inc. for Europe area",
}
_FIELDS = ("pc0", "gp0", "t_addr", "t_size", "d_addr", "d_size", "b_addr", "b_size", "s_addr", "s_size")


@dataclass
class PsExe:
    pc0: int = 0
    gp0: int = 0
    t_addr: int = 0x80010000
    t_size: int = 0
    d_addr: int = 0
    d_size: int = 0
    b_addr: int = 0
    b_size: int = 0
    s_addr: int = 0
    s_size: int = 0
    marker: bytes = REGIONS["NA"]
    header: bytes = field(default=b"", repr=False)   # original 0x800 bytes (kept verbatim)
    text: bytes = field(default=b"", repr=False)

    # --- parse / serialise ---------------------------------------------------
    @classmethod
    def parse(cls, data: bytes) -> "PsExe":
        if data[:8] != MAGIC:
            raise ValueError("not a PS-X EXE (bad magic)")
        vals = struct.unpack_from("<10I", data, 0x10)
        marker = bytes(data[0x4C:HDR]).split(b"\0", 1)[0]
        e = cls(*vals, marker=marker, header=bytes(data[:HDR]))
        e.text = bytes(data[HDR:HDR + e.t_size])
        return e

    def build(self) -> bytes:
        """Header (original bytes with the fields rewritten) + text, t_size = len(text)."""
        hdr = bytearray(self.header or bytes(HDR))
        hdr[:8] = MAGIC
        self.t_size = len(self.text)
        struct.pack_into("<10I", hdr, 0x10, *(getattr(self, f) & 0xFFFFFFFF for f in _FIELDS))
        if self.marker is not None and bytes(hdr[0x4C:HDR]).split(b"\0", 1)[0] != self.marker:
            hdr[0x4C:HDR] = bytes(HDR - 0x4C)
            hdr[0x4C:0x4C + len(self.marker)] = self.marker
        return bytes(hdr) + self.text

    # --- addressing ------------------------------------------------------------
    @property
    def end(self) -> int:
        return self.t_addr + len(self.text)

    def off(self, va: int) -> int:
        """Offset in text of a RAM address."""
        o = va - self.t_addr
        if not 0 <= o <= len(self.text):
            raise ValueError(f"{va:#010x} outside the image {self.t_addr:#010x}..{self.end:#010x}")
        return o

    def read32(self, va: int) -> int:
        return struct.unpack_from("<I", self.text, self.off(va))[0]

    def write(self, va: int, data: bytes) -> None:
        o = self.off(va)
        if o + len(data) > len(self.text):
            raise ValueError(f"write at {va:#010x} (+{len(data)}) runs past the image end")
        t = bytearray(self.text)
        t[o:o + len(data)] = data
        self.text = bytes(t)

    def write32(self, va: int, v: int) -> None:
        self.write(va, struct.pack("<I", v & 0xFFFFFFFF))

    def grow(self, data: bytes, align: int = 0x800) -> int:
        """Append data at the image end (padded to `align`); returns its RAM address."""
        at = self.end
        t = self.text + data
        t += bytes(-len(t) % align) if align else b""
        self.text = t
        self.t_size = len(t)
        return at

    def ram(self, size: int = 0x200000, base: int = 0x80000000) -> bytearray:
        """A RAM image (2 MB by default) with the text loaded at t_addr."""
        m = bytearray(size)
        o = (self.t_addr - base) & 0x1FFFFF
        m[o:o + len(self.text)] = self.text
        return m


def parse(data: bytes) -> PsExe:
    return PsExe.parse(data)


def header_fields(data: bytes) -> dict:
    e = PsExe.parse(data)
    out = {f: getattr(e, f) for f in _FIELDS}
    out["marker"] = e.marker.decode("latin-1")
    return out


def set_fields(data: bytes, **kw) -> bytes:
    """Rewrite header fields in place (text unchanged unless t_size is given)."""
    out = bytearray(data)
    for k, v in kw.items():
        struct.pack_into("<I", out, 0x10 + 4 * _FIELDS.index(k), v & 0xFFFFFFFF)
    return bytes(out)


def redirect_entry(data: bytes, tail_at_end, align: int = 0x800):
    """Grow the image by tail_at_end(org, orig_pc0) -> bytes placed at the old image end,
    and point pc0 at it. Returns (new exe bytes, org, orig_pc0)."""
    e = PsExe.parse(data)
    if len(data) != HDR + e.t_size:
        raise ValueError("exe already grown? (file size != 0x800 + t_size)")
    org, pc = e.end, e.pc0
    e.grow(tail_at_end(org, pc), align)
    e.pc0 = org
    return e.build(), org, pc


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in ("info", "set"):
        print(__doc__)
        return 1
    data = open(argv[1], "rb").read()
    if argv[0] == "info":
        for k, v in header_fields(data).items():
            print(f"{k:8s} {v:#010x}" if isinstance(v, int) else f"{k:8s} {v}")
        return 0
    kw = {k: int(v, 0) for k, v in (a.split("=", 1) for a in argv[3:])}
    open(argv[2], "wb").write(set_fields(data, **kw))
    return 0


if __name__ == "__main__":
    sys.exit(main())
