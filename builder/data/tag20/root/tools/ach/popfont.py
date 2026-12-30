"""The popup font for popup.S, from the toolkit's header (the table of pepa.gfx.popup.FONT: 37 glyphs, 5 column bytes, bit 0 = top row).

    asm() -> the text of popfont.S: the columns with the top row in bit 7, and an empty glyph 37 (the space)

Label characters: 0-9 = 0..9, A-Z = 10..35, the cup 36, space 37."""
import re
from pathlib import Path

import pepa.systems.ps1


def _font():
    """read here, not through pepa.gfx.popup: that module needs Pillow, which a user of the builder does not have"""
    text = (Path(pepa.systems.ps1.__file__).parent / "c" / "ach_popup.h").read_text(encoding="utf-8")
    return bytes(int(n, 0) for n in re.findall(r"0x[0-9a-f]+|\d+", text.split("popup_font[][5] = {")[1].split("};")[0]))


FONT = _font()

SPACE = 37


def table():
    assert len(FONT) == 37 * 5
    return bytes(int("{:08b}".format(b)[::-1], 2) for b in FONT) + bytes(5)


def asm():
    t = table()
    return "\t.section .rodata.popup_font,\"a\"\n\t.globl popup_font\npopup_font:\n" + "".join(
        "\t.byte %s\n" % ", ".join(str(x) for x in t[i:i + 5]) for i in range(0, len(t), 5))


def code(ch):
    """label character -> font index"""
    return 36 if ch == "*" else SPACE if ch == " " else int(ch, 36)


def label(title, points):
    """the strip's characters for popup_blit: "* TITLE N PTS", 0x80 = gold"""
    t = title.upper()
    return bytes([code("*") | 0x80, SPACE] + [code(c) for c in t] + [code(c) | 0x80 for c in " %d PTS" % points])
