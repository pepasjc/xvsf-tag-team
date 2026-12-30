"""Compile C/asm hooks into a blob at a fixed RAM address and splice it into a PS-EXE.

    python -m pepa.systems.ps1.hooks_build compile OUT_DIR HOOKS.ld SRC[:OPT] ... \
        [-I DIR] [-D NAME[=V]] [--dead .text.sec=0xADDR:0xCAP ...] [--blob-end 0xADDR]
    python -m pepa.systems.ps1.hooks_build sig FILE          # calc_sig() of a raw blob

Steps:
  compile_blob()   gcc each unit (its own -O level: hot decoders -O2, cold glue -Os),
                   link with the project's linker script (gcc -T), objcopy
                   .text/.rodata/.data to the blob, every `dead` section
                   (code placed into verified-dead slots of the original exe,
                   one MEMORY region each in the .ld) to its own chunk, nm.
  place_blob()     grow the exe image to cover the blob (BSS area past the
                   original image), write the blob and the hook words.
  j/jal/ins        hook encoders; calc_sig() the FNV-1a sampler the resident
                   code uses to check a streamed blob; deflate() for packed
                   resources (libdeflate level 12 as the original, zlib fallback).
The DEFLATE decoder (c/inflate.c + c/inflate_asm.S + c/inflate.h) is in
INFLATE_SOURCES / C_DIR: add them to the units and -I C_DIR. Game hooks,
the ResPack layout and the per-game patch list stay in the project.
Compiler prefix: pepa.core.config.mips_prefix().
"""
from __future__ import annotations

import argparse
import os
import re
import struct
import subprocess
import sys
import warnings
import zlib

from pepa.core import config

C_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "c")
INFLATE_SOURCES = [(os.path.join(C_DIR, "inflate_asm.S"), "-O2"), (os.path.join(C_DIR, "inflate.c"), "-Os")]

CFLAGS = ["-O2", "-G0", "-march=r3000", "-mno-abicalls", "-fno-pic", "-mno-gpopt",
          "-msoft-float", "-fno-builtin", "-fno-tree-loop-distribute-patterns",
          "-nostdlib", "-ffreestanding", "-fno-toplevel-reorder", "-Wall"]

# Kernel RAM ranges occupied on real PS1 + PSIO (SCPH-5500 + PSIO) or read by BIOS.
# Emulators (Beetle, SwanStation) and MiSTer leave C000-C0FF and C800-EFFF zero, so linking
# resident code there passes emulator/MiSTer tests and black-screens on real PS1 + PSIO!
PSIO_RESERVED_RANGES: tuple[tuple[int, int, str], ...] = (
    (0x80008700, 0x80008900, "BIOS reads this range even when zero (hangs boot)"),
    (0x8000C000, 0x8000C100, "PSIO live resident kernel data on real PS1 (black screen at boot)"),
    (0x8000C800, 0x8000F000, "PSIO live resident kernel data + BIOS patch area 0x8000DF80 + kernel heap"),
    (0x8000FFE0, 0x80010000, "Top-of-kernel-RAM safety margin below 0x80010000"),
)

# Kernel RAM holes that LOOKED free in a SCPH-5500 + PSIO dump (14,448 B, 0x40 margins).
# NOT proven safe: a snapshot showing zeros does not mean nothing uses them later. Default
# for resident code/data is user RAM (pepa.systems.ps1.memmap: the bottom of the game's
# main stack, below its measured low-water mark). Use these only per game, as a last
# resort, after checking that game on real hardware (KOF '96 itself uses 0x80009A10..
# 0x80009CF0 and 0x8000BF00..0x8000BFFF; some games are more flexible than others).
PSIO_SAFE_SPANS: tuple[tuple[int, int], ...] = (
    (0x8000F040, 0x8000FFE0),  # 4,000 B
    (0x8000A040, 0x8000AFF0),  # 4,016 B
    (0x8000B110, 0x8000B7F0),  # 1,760 B
    (0x8000C110, 0x8000C7F0),  # 1,760 B
    (0x80007600, 0x80007CC0),  # 1,728 B
    (0x80008000, 0x800083C0),  #   960 B
    (0x80009410, 0x800094F0),  #   224 B
)


def check_psio_safe(start: int, end: int, *, strict: bool = True, label: str = "range") -> list[str]:
    """Check whether `[start, end)` overlaps any real-PS1/PSIO reserved kernel RAM range.

    Returns a list of human-readable overlap messages (empty when safe). When `strict=True`,
    raises ValueError on overlap so builds fail fast instead of black-screening on real PS1 + PSIO.
    """
    hits: list[str] = []
    for r_start, r_end, reason in PSIO_RESERVED_RANGES:
        if start < r_end and end > r_start:
            hits.append(
                f"{label} 0x{start:08X}..0x{end:08X} overlaps reserved kernel RAM "
                f"0x{r_start:08X}..0x{r_end:08X}: {reason}"
            )
    if hits:
        msg = (
            "; ".join(hits)
            + ". Use hooks_build.PSIO_SAFE_SPANS / compile_spanned_blob() or User RAM (>= 0x80010000); "
            "pass allow_psio_unsafe=True only for explicit non-PSIO experiments (see docs/systems/ps1.md)."
        )
        if strict:
            raise ValueError(msg)
        warnings.warn(msg, UserWarning, stacklevel=2)
    return hits


def j(target: int) -> bytes:
    return struct.pack("<I", (2 << 26) | ((target >> 2) & 0x3FFFFFF))


def jal(target: int) -> bytes:
    return struct.pack("<I", (3 << 26) | ((target >> 2) & 0x3FFFFFF))


def ins(*words: int) -> bytes:
    return b"".join(struct.pack("<I", w) for w in words)


def hook(target: int) -> bytes:
    """`j target; nop` - the usual 8-byte hook at a function's first instruction."""
    return j(target) + ins(0)


def deflate(raw: bytes, level: int = 12) -> bytes:
    """Raw DEFLATE. libdeflate (pip `deflate`) at `level` like the original; without it,
    zlib level 9 (valid stream, different bytes and slightly larger)."""
    try:
        import deflate as libdeflate
    except ImportError:
        c = zlib.compressobj(9, zlib.DEFLATED, -15, 9)
        return c.compress(raw) + c.flush()
    return libdeflate.deflate_compress(raw, level)


def inflate(data: bytes) -> bytes:
    return zlib.decompress(data, -15)


def calc_sig(buf: bytes) -> int:
    """FNV-1a over every 64th word plus the last one (cheap blob identity check)."""
    nw = len(buf) // 4
    h = 0x811C9DC5
    for i in range(0, nw, 64):
        w = struct.unpack_from("<I", buf, i * 4)[0]
        h = ((h ^ w) * 16777619) & 0xFFFFFFFF
    if nw:
        w = struct.unpack_from("<I", buf, (nw - 1) * 4)[0]
        h = ((h ^ w) * 16777619) & 0xFFFFFFFF
    return h


def nm(elf: str, prefix: str | None = None) -> dict[str, int]:
    gcc = prefix if prefix is not None else config.mips_prefix()
    syms = {}
    for line in subprocess.check_output([gcc + "nm", elf]).decode().splitlines():
        p = line.split()
        if len(p) == 3:
            syms[p[2]] = int(p[0], 16) & 0xFFFFFFFF
    return syms


def linker_script(blob_at: int, blob_len: int, dead=(), symbols=None, entry_section: str = ".text.start",
                  region: str = "BLOB", *, allow_psio_unsafe: bool = False) -> str:
    """A linker script with one MEMORY region for the
    blob (text/rodata/data/bss, `entry_section` first, __bss_start/__bss_end/__blob_end)
    plus one region per (section, addr, cap) dead-code slot, and absolute game symbols
    {name: addr} (functions the hooks call).

    Refuses kernel RAM addresses that overlap real-PS1/PSIO reserved ranges unless
    `allow_psio_unsafe=True`."""
    if not allow_psio_unsafe:
        check_psio_safe(blob_at, blob_at + blob_len, strict=True, label=region)
        for sec, addr, cap in dead:
            check_psio_safe(addr, addr + cap, strict=True, label=sec)
    mem = [f"    {region:<9}(rwx) : ORIGIN = 0x{blob_at:08X}, LENGTH = 0x{blob_len:04X}"]
    secs = []
    for sec, addr, cap in dead:
        r = sec.split(".")[-1].upper()
        mem.append(f"    {r:<9}(rwx) : ORIGIN = 0x{addr:08X}, LENGTH = 0x{cap:04X}")
        secs.append(f"    {sec} : {{ KEEP(*({sec})) }} > {r}")
    syms = "".join(f"    {n} = 0x{a:08X};\n" for n, a in (symbols or {}).items())
    return ("MEMORY {\n" + "\n".join(mem) + "\n}\nSECTIONS\n{\n" + "".join(s + "\n" for s in secs)
            + f"    .text : {{ KEEP(*({entry_section})) *(.text*) }} > {region}\n"
            f"    .rodata : {{ *(.rodata*) }} > {region}\n"
            f"    .data : {{ *(.data*) *(.sdata*) }} > {region}\n"
            "    __bss_start = .;\n"
            f"    .bss : {{ *(.sbss*) *(.bss*) *(COMMON) }} > {region}\n"
            "    __bss_end = .;\n    . = ALIGN(4);\n    __blob_end = .;\n" + syms
            + "    /DISCARD/ : { *(.comment) *(.MIPS.*) *(.reginfo) *(.pdr) *(.gnu.*) }\n}\n")


def compile_blob(units, ld_script: str, out_dir: str, includes=(), defines=(), dead=(),
                 blob_end: int | None = None, name: str = "hooks", prefix: str | None = None,
                 cflags=None):
    """units: [(source, opt flag)]; dead: [(section, addr, cap)] placed by the .ld into
    dead code slots. Returns (blob bytes, {symbol: address}, [(addr, bytes)] dead chunks).
    The linker script must define __blob_end when blob_end is given."""
    gcc = prefix if prefix is not None else config.mips_prefix()
    os.makedirs(out_dir, exist_ok=True)
    base_flags = [f for f in (cflags or CFLAGS) if f != "-O2"] + ["-I" + d for d in includes] \
        + ["-D" + d for d in defines]
    objs = []
    for src, opt in units:
        obj = os.path.join(out_dir, os.path.basename(src) + ".o")
        subprocess.check_call([gcc + "gcc", opt] + base_flags + ["-c", src, "-o", obj])
        objs.append(obj)
    elf = os.path.join(out_dir, name + ".elf")
    subprocess.check_call([gcc + "gcc", "-Os"] + base_flags + ["-T", ld_script, "-o", elf] + objs)
    binf = os.path.join(out_dir, name + ".bin")
    subprocess.check_call([gcc + "objcopy", "-O", "binary", "-j", ".text", "-j", ".rodata",
                           "-j", ".data", elf, binf])
    dead_chunks = []
    for sec, addr, cap in dead:
        sf = os.path.join(out_dir, sec.lstrip(".") + ".bin")
        subprocess.check_call([gcc + "objcopy", "-O", "binary", "-j", sec, elf, sf])
        raw = open(sf, "rb").read()
        assert len(raw) <= cap, f"{sec} too big: {len(raw)} > {cap}"
        if raw:
            dead_chunks.append((addr, raw))
    syms = nm(elf, gcc)
    blob = open(binf, "rb").read()
    if blob_end is not None:
        assert syms["__blob_end"] <= blob_end, "hook blob too big"
    return blob, syms, dead_chunks


def compile_spanned_blob(
    units,
    spans=PSIO_SAFE_SPANS,
    out_dir: str = "work/spanned",
    *,
    includes=(),
    defines=(),
    symbols=None,
    keep_syms=(),
    entry: str | None = None,
    entry_section: str = ".text.start",
    name: str = "resident",
    prefix: str | None = None,
    cflags=None,
    allow_psio_unsafe: bool = False,
) -> tuple[list[tuple[int, bytes]], dict[str, int]]:
    """Compile and first-fit pack C/asm units across multiple non-contiguous RAM spans
    (defaults to `PSIO_SAFE_SPANS` so real PS1 + PSIO kernel RAM is never clobbered).

    Each span's `.bss` is allocated inside its span and zero-padded in the returned
    `[(dst_va, padded_bytes), ...]` list so a table-driven boot copier initializes code,
    data, and BSS in one linear pass.
    """
    span_list = list(spans)
    if not allow_psio_unsafe:
        for i, (a, b) in enumerate(span_list):
            check_psio_safe(a, b, strict=True, label=f"span K{i}")

    gcc = prefix if prefix is not None else config.mips_prefix()
    os.makedirs(out_dir, exist_ok=True)
    base_flags = (
        [f for f in (cflags or CFLAGS) if f != "-O2"]
        + ["-ffunction-sections", "-fdata-sections", "-fno-merge-constants"]
        + [f"-I{d}" for d in includes]
        + [f"-D{d}" for d in defines]
    )
    objs: list[str] = []
    for src, opt in units:
        obj = os.path.join(out_dir, os.path.basename(src) + ".o")
        subprocess.check_call([gcc + "gcc", opt] + base_flags + ["-c", src, "-o", obj])
        objs.append(obj)

    sym_lines = "".join(f"    {k} = 0x{v:08X};\n" for k, v in (symbols or {}).items())
    undef_flags = [a for s in keep_syms for a in ("-Wl,-u," + s,)]
    entry_line = f"ENTRY({entry})\n" if entry else ""

    # Pass 1: discover surviving sections after --gc-sections
    ld1 = os.path.join(out_dir, f"{name}_p1.ld")
    open(ld1, "w", encoding="utf-8").write(
        f"{entry_line}"
        f"SECTIONS {{\n"
        f"  . = 0x{span_list[0][0]:08X};\n"
        f"  .all : {{ KEEP(*({entry_section})) *(.text*) *(.rodata*) *(.data*) *(.sdata*) *(.sbss*) *(.bss*) *(COMMON) }}\n"
        f"{sym_lines}"
        f"  /DISCARD/ : {{ *(.comment) *(.MIPS.*) *(.reginfo) *(.pdr) *(.gnu.*) *(.note*) }}\n"
        f"}}\n"
    )
    elf1 = os.path.join(out_dir, f"{name}_p1.elf")
    r = subprocess.run(
        [gcc + "gcc", "-Os"]
        + base_flags
        + ["-Wl,--gc-sections", "-Wl,--print-gc-sections"]
        + undef_flags
        + ["-T", ld1, "-o", elf1]
        + objs,
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        raise RuntimeError(f"Pass-1 link failed:\n{r.stderr}")

    gone: set[tuple[str, str]] = set()
    for line in r.stderr.splitlines():
        m = re.search(r"removing unused section '([^']+)' in file '([^']+)'", line)
        if m:
            gone.add((os.path.basename(m.group(2)), m.group(1)))

    # Measure all surviving ALLOC sections via objdump -h
    secs: list[tuple[str, str, int, int, bool]] = []
    for obj in objs:
        bname = os.path.basename(obj)
        out = subprocess.check_output([gcc + "objdump", "-h", obj], text=True)
        lines = out.splitlines()
        i = 0
        while i < len(lines):
            p = lines[i].split()
            if len(p) >= 7 and p[0].isdigit():
                secname = p[1]
                size = int(p[2], 16)
                align = 2 ** int(p[6].split("**")[1]) if "**" in p[6] else 4
                flags = lines[i + 1] if i + 1 < len(lines) else ""
                is_alloc = "ALLOC" in flags
                is_bss = is_alloc and ("CONTENTS" not in flags)
                if (
                    is_alloc
                    and size > 0
                    and (bname, secname) not in gone
                    and not secname.startswith((".reginfo", ".MIPS.", ".pdr", ".comment", ".gnu."))
                ):
                    secs.append((bname, secname, size, max(align, 4), is_bss))
                i += 2
            else:
                i += 1

    # Greedy first-fit: pin entry_section first in K0, then largest-first
    pinned = [s for s in secs if s[1] == entry_section]
    rest = sorted([s for s in secs if s[1] != entry_section], key=lambda s: (-s[2], s[1]))

    def try_pack(best_fit: bool) -> tuple[list[list[tuple[str, str, int, int, bool]]], list[int]] | None:
        bks: list[list[tuple[str, str, int, int, bool]]] = [[] for _ in span_list]
        crs = [a for a, _ in span_list]

        def place(sec: tuple[str, str, int, int, bool], forced_idx: int | None = None) -> bool:
            _, _, sz, al, _ = sec
            indices = [forced_idx] if forced_idx is not None else range(len(span_list))
            chosen: tuple[int, int, int] | None = None
            for idx in indices:
                cur = (crs[idx] + al - 1) & ~(al - 1)
                rem = span_list[idx][1] - (cur + sz)
                if rem >= 0:
                    if not best_fit:
                        chosen = (rem, idx, cur)
                        break
                    if chosen is None or rem < chosen[0]:
                        chosen = (rem, idx, cur)
            if chosen is None:
                return False
            _, idx, cur = chosen
            bks[idx].append(sec)
            crs[idx] = cur + sz
            return True

        for s in pinned:
            if not place(s, forced_idx=0):
                return None
        for s in rest:
            if not place(s):
                return None
        return bks, crs

    packed = try_pack(best_fit=False) or try_pack(best_fit=True)
    if packed is None:
        # Report exact failure with first-fit for diagnostics
        bks_dbg: list[list[tuple[str, str, int, int, bool]]] = [[] for _ in span_list]
        crs_dbg = [a for a, _ in span_list]
        for s in pinned + rest:
            _, _, sz, al, _ = s
            idxs = [0] if s in pinned else range(len(span_list))
            ok = False
            for idx in idxs:
                cur = (crs_dbg[idx] + al - 1) & ~(al - 1)
                if cur + sz <= span_list[idx][1]:
                    bks_dbg[idx].append(s)
                    crs_dbg[idx] = cur + sz
                    ok = True
                    break
            if not ok:
                raise RuntimeError(
                    f"Section {s[0]}:{s[1]} ({sz} B, align {al}) does not fit in any span; "
                    f"remaining={[b - c for (_, b), c in zip(span_list, crs_dbg)]}"
                )
    buckets, cursors = packed

    # Pass 2: final link placing each span's content sections before its NOLOAD BSS
    mem_defs = []
    sec_defs = []
    for idx, (a, b) in enumerate(span_list):
        mem_defs.append(f"  K{idx} (rwx) : ORIGIN = 0x{a:08X}, LENGTH = 0x{b - a:04X}")
        c_secs = [s for s in buckets[idx] if not s[4]]
        b_secs = [s for s in buckets[idx] if s[4]]
        if not c_secs and not b_secs:
            continue
        lines_c = [f"    *{s[0]}({s[1]})" for s in c_secs]
        lines_b = [f"    *{s[0]}({s[1]})" for s in b_secs]
        if idx == 0:
            lines_c.append("    *(COMMON)")
        body_c = "\n".join(lines_c)
        body_b = "\n".join(lines_b)
        sec_defs.append(
            f"  .k{idx} : {{\n{body_c}\n    . = ALIGN(4);\n  }} > K{idx}\n"
            f"  _k{idx}_data_end = .;\n"
            f"  .k{idx}_bss (NOLOAD) : {{\n{body_b}\n    . = ALIGN(4);\n  }} > K{idx}\n"
            f"  _k{idx}_end = .;"
        )

    ld2 = os.path.join(out_dir, f"{name}.ld")
    open(ld2, "w", encoding="utf-8").write(
        f"{entry_line}MEMORY {{\n"
        + "\n".join(mem_defs)
        + "\n}\nSECTIONS {\n"
        + "\n".join(sec_defs)
        + "\n"
        + sym_lines
        + "  /DISCARD/ : { *(.comment) *(.MIPS.*) *(.reginfo) *(.pdr) *(.gnu.*) *(.note*) }\n}\n"
    )
    elf2 = os.path.join(out_dir, f"{name}.elf")
    subprocess.check_call(
        [gcc + "gcc", "-Os"]
        + base_flags
        + ["-Wl,--gc-sections"]
        + undef_flags
        + ["-T", ld2, "-o", elf2]
        + objs
    )
    syms = nm(elf2, gcc)

    span_images: list[tuple[int, bytes]] = []
    for idx, (a, b) in enumerate(span_list):
        if f"_k{idx}_end" not in syms:
            continue
        end_va = syms[f"_k{idx}_end"]
        assert end_va <= b, f"Span K{idx} overflow: 0x{end_va:08x} > 0x{b:08x}"
        binf = os.path.join(out_dir, f"{name}_k{idx}.bin")
        subprocess.check_call([gcc + "objcopy", "-O", "binary", "-j", f".k{idx}", elf2, binf])
        raw = open(binf, "rb").read()
        total_len = ((end_va - a) + 3) & ~3
        assert len(raw) <= total_len
        if total_len > 0:
            span_images.append((a, raw + b"\x00" * (total_len - len(raw))))
    return span_images, syms


def set_words(blob: bytes, blob_at: int, syms: dict, name: str, *vals: int, fmt: str = "I") -> bytes:
    """Fill a .data variable of the blob after linking (LBAs, sizes found later)."""
    out = bytearray(blob)
    off = syms[name] - blob_at
    size = struct.calcsize("<" + fmt * len(vals))
    assert 0 <= off and off + size <= len(out), f"{name} not in the blob's .data"
    struct.pack_into("<" + fmt * len(vals), out, off, *vals)
    return bytes(out)


def place_blob(exe: bytes, blob: bytes, blob_at: int, writes=(), text_end: int | None = None,
               align: int = 0x800) -> bytes:
    """PS-EXE with its image grown to cover blob_at + len(blob) (zero filled between),
    the blob written there and every (addr, bytes) in writes applied (hooks, dead-slot
    chunks). t_size is raised; the header is otherwise kept."""
    hdr, text = bytearray(exe[:0x800]), exe[0x800:]
    t_addr = struct.unpack_from("<I", hdr, 0x18)[0]
    if text_end is not None:
        assert len(text) == text_end - t_addr, "unexpected image size (already patched?)"
    size = max(len(text), blob_at - t_addr + len(blob))
    size = (size + align - 1) & ~(align - 1)
    img = bytearray(size)
    img[:len(text)] = text
    img[blob_at - t_addr:blob_at - t_addr + len(blob)] = blob
    for addr, data in writes:
        o = addr - t_addr
        assert 0 <= o and o + len(data) <= size, f"write at {addr:#x} outside the image"
        img[o:o + len(data)] = data
    struct.pack_into("<I", hdr, 0x1C, size)
    return bytes(hdr + img)


def ram_extra(exe: bytes, blob_at: int, blob_end: int, extras=()):
    """What a savestate needs poked to run a new build without rebooting: the blob as
    placed in the exe (it sits in zeroed BSS) plus [(addr, bytes)] extras."""
    t_addr = struct.unpack_from("<I", exe, 0x18)[0]
    o = 0x800 + blob_at - t_addr
    out = [{"addr": "%08x" % blob_at, "hex": exe[o:o + blob_end - blob_at].hex()}]
    for addr, data in extras:
        if data:
            out.append({"addr": "%08x" % addr, "hex": bytes(data).hex()})
    return out


def _int(s):
    return int(s, 0)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["sig"]:
        print("%08x" % calc_sig(open(argv[1], "rb").read()))
        return 0
    if argv[:1] != ["compile"]:
        print(__doc__)
        return 1
    ap = argparse.ArgumentParser(prog="hooks_build compile")
    ap.add_argument("out_dir")
    ap.add_argument("ld")
    ap.add_argument("srcs", nargs="+")
    ap.add_argument("-I", dest="inc", action="append", default=[])
    ap.add_argument("-D", dest="defs", action="append", default=[])
    ap.add_argument("--dead", action="append", default=[], help=".text.sec=0xADDR:0xCAP")
    ap.add_argument("--blob-end", type=_int)
    ap.add_argument("--with-inflate", action="store_true", help="add c/inflate.c + inflate_asm.S")
    a = ap.parse_args(argv[1:])
    units = [(s.rsplit(":", 1)[0], s.rsplit(":", 1)[1]) if s.rsplit(":", 1)[-1].startswith("-O")
             else (s, "-Os") for s in a.srcs]
    inc = list(a.inc)
    if a.with_inflate:
        units += INFLATE_SOURCES
        inc.append(C_DIR)
    dead = []
    for d in a.dead:
        sec, rest = d.split("=")
        addr, cap = rest.split(":")
        dead.append((sec, int(addr, 0), int(cap, 0)))
    blob, syms, chunks = compile_blob(units, a.ld, a.out_dir, inc, a.defs, dead, a.blob_end)
    print(f"blob {len(blob)} B, {len(syms)} symbols, {len(chunks)} dead-slot chunks; sig {calc_sig(blob):08x}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
