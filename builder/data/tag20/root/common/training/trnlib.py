"""Build the images of the shared training mode: command text, compile, seal (common/training/README.md).

A game's tools/training/build.py calls compile_module() for its core and its training image. An image is
read to img_va; whoever reads it checks check(), then calls word 2 of it, which puts the pieces in their
places and runs the module's init.
"""
from __future__ import annotations

import re
import struct
import subprocess
from collections import Counter
from pathlib import Path

from pepa.core import config
from pepa.systems.ps1 import hooks_build

HERE = Path(__file__).resolve().parent
MAGIC = 0x314E5254
BUTTONS = {"p": 0, "k": 1, "ppp": 2, "kkk": 3, "pk": 4, "a": 5, "b": 6, "c": 7, "d": 8, "e": 9, "f": 10,
           "pp": 11, "kk": 12, "b+d": 13}


# ---------------------------------------------------------------- command text
def pack(strings: list[bytes], most: int = 128) -> tuple[list[tuple[int, int]], list[list[int]]]:
    """Byte pairs: the pair used most becomes one code from 0x80 on, again and again.
    The marks '+' and '>' at the start of a name stay as they are."""
    texts, pairs = [list(s) for s in strings], []
    while len(pairs) < most:
        count = Counter()
        for t in texts:
            count.update(p for i, p in enumerate(zip(t, t[1:])) if i or t[0] not in b"+>")
        if not count:
            break
        pair, uses = count.most_common(1)[0]
        if uses < 3:
            break
        for t in texts:
            i = int(bool(t) and t[0] in b"+>")
            while i < len(t) - 1:
                if (t[i], t[i + 1]) == pair:
                    t[i:i + 2] = [0x80 + len(pairs)]
                i += 1
        pairs.append(pair)
    return pairs, texts


def read_commands(path) -> tuple[list[list[str]], list[str]]:
    """A game's trn_commands.h: ([strings of a fighter], shared strings). The strings of a fighter are its
    name, then move and command in turn; the shared ones are move and command in turn."""
    source = re.sub(r"/\*.*?\*/", "", Path(path).read_text(encoding="utf-8"), flags=re.S)
    fighters, common = re.split(r"\n\};", source.split("= {", 1)[1], maxsplit=1)
    blocks = [b for b in re.split(r'",[ \t]*\n', fighters + '",\n') if '"' in b]
    cells = [[c for c in "".join(re.findall(r'"([^"]*)"', b + '"')).split("\\0") if c]
             for b in (*blocks, common.split("=", 1)[1].rstrip().rstrip(";"))]
    assert all(len(b) % 2 for b in cells[:-1]) and not len(cells[-1]) % 2, "a row without a command"
    return cells[:-1], cells[-1]


def packed_commands(path) -> str:
    """The C source the core includes: trn_pairs, trn_commands[], trn_common."""
    fighters, common = read_commands(path)
    blocks = [*fighters, common]
    pairs, texts = pack([s.encode("ascii") for b in blocks for s in b])
    print(f"[training] command list: {sum(len(s) + 1 for b in blocks for s in b)} B of text in "
          f"{2 * len(pairs) + sum(len(t) + 1 for t in texts)}")
    text = iter(texts)
    rows = ["".join("".join(f"\\{c:03o}" for c in next(text)) + "\\000" for _ in b) for b in blocks]
    return "\n".join([
        f"/* Written by common/training/trnlib.py from {Path(path).name} */",
        "static const u8 trn_pairs[][2] = {" + ",".join(f"{{{a},{b}}}" for a, b in pairs) + "};",
        f"static const char *const trn_commands[{len(fighters)}] = {{", *(f'"{r}",' for r in rows[:-1]), "};",
        f'static const char trn_common[] = "{rows[-1]}";', ""])


def moves_header(fighters: list[list[str]], moves: list[dict], base: int) -> str:
    """trn_moves.h: the moves the dummy can answer with. moves: one dict a fighter, name of the row:
    (slot of the command from the start of the struct, last step, buttons). Slot 0: buttons only."""
    out = ["/* Written by the game's tools/training/moves.py */",
           f"/* Row of the command list, slot of the command (from {base:#x}, in words), last step, buttons */",
           "static const move_t trn_moves[] = {"]
    first = [0]
    for i, (names, own) in enumerate(zip(fighters, moves, strict=True)):
        rows = names[1::2]
        cells = [f"{{{rows.index(name)},{(slot - base) // 4 if slot else 0},{step},{BUTTONS[btn]}}}"
                 for name, (slot, step, btn) in own.items()]
        out.append("    " + "".join(c + ", " for c in cells) + f" /* {i} {names[0]} */")
        first.append(first[-1] + len(cells))
    kind = "u8" if first[-1] < 256 else "u16"
    out += ["};", f"static const {kind} trn_first[{len(first)}] = {{ {', '.join(map(str, first))} }};", ""]
    return "\n".join(out)


# ---------------------------------------------------------------- images
def _head(folder: Path, img_va: int) -> bytes:
    gcc = config.mips_prefix()
    script = folder / "head.ld"
    script.write_text(f"""SECTIONS {{
  . = 0x{img_va:08X};
  .head : {{ *(.text*) . = ALIGN(4); table = .; }}
  /DISCARD/ : {{ *(.bss*) *(.data*) *(.comment) *(.MIPS.*) *(.reginfo) *(.pdr) *(.gnu.*) *(.note*) }}
}}
""", encoding="utf-8")
    obj, elf, out = (folder / f"head.{x}" for x in ("o", "elf", "bin"))
    subprocess.check_call([gcc + "gcc", *hooks_build.CFLAGS, "-c", str(HERE / "trn_unpack.S"), "-o", str(obj)])
    subprocess.check_call([gcc + "ld", "-EL", "-T", str(script), "-e", hex(img_va), str(obj), "-o", str(elf)])
    subprocess.check_call([gcc + "objcopy", "-O", "binary", "-j", ".head", str(elf), str(out)])
    return out.read_bytes()


def seal(head: bytes, chunks, init: int, sectors: int | None = None) -> bytes:
    """Unpacker, pieces and padding to whole sectors, with a last word that makes the word sum 0."""
    out = bytearray(head)
    for va, blob in chunks:
        blob = blob.ljust((len(blob) + 3) & ~3, b"\0")
        data = blob.rstrip(b"\0")
        data = data.ljust((len(data) + 3) & ~3, b"\0")
        out += struct.pack("<3I", va, va + len(data), va + len(blob)) + data
    out += struct.pack("<2I", 0, init)
    need = (len(out) + 4 + 2047) // 2048
    sectors = sectors or need
    assert need <= sectors, f"image of {len(out)} B does not fit in {sectors} sectors"
    struct.pack_into("<I", out, 4, (len(out) + 3) // 4)
    out = out.ljust(sectors * 2048 - 4, b"\0")
    return bytes(out) + struct.pack("<I", -sum(struct.unpack(f"<{len(out) // 4}I", out)) & 0xFFFFFFFF)


def check(image: bytes) -> bool:
    """What the reader on the console tests: the magic and a word sum of 0."""
    words = struct.unpack(f"<{len(image) // 4}I", image)
    return words[0] == MAGIC and not sum(words) & 0xFFFFFFFF


def compile_module(name: str, source, spans, init: str, folder, *, img_va: int, sectors: int | None = None,
                   includes=(), defines=(), symbols=None, keep=()) -> tuple[bytes, dict[str, int], list]:
    """(image, symbols, [(address, bytes)]) of one module, linked over the free spans."""
    folder = Path(folder) / name
    folder.mkdir(parents=True, exist_ok=True)
    chunks, syms = hooks_build.compile_spanned_blob(
        [(str(source), "-Os")], spans=spans, out_dir=str(folder),
        includes=[str(HERE), str(Path(source).parent), *map(str, includes)], defines=list(defines),
        symbols=dict(symbols or {}), keep_syms=[init, *keep], entry=init, name=name, allow_psio_unsafe=True)
    image = seal(_head(folder, img_va), chunks, syms[init], sectors)
    print(f"[training] {name}: {sum(len(b) for _, b in chunks)} of {sum(b - a for a, b in spans)} B in RAM, "
          f"{len(image) // 2048} sectors, " + ", ".join(f"0x{va:08x}+{len(b)}" for va, b in chunks))
    return image, syms, chunks
