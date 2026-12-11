"""Boot card renderer. Image rendering only; how a card is injected (FMV frames, a boot stub, VRAM
uploads) stays with each system / game.

The boot card is the pepasoft logo: "pepa" in gold and "soft" in teal, 5x7 pixel letters with a drop
shadow, centred on black, no other text. It needs no fonts.

The older PEPA SOFT HOUSE card (white, the title in Impact between two black bars, an optional grey
line under it) stays below for rebuilding releases that shipped with it.

usage:
  python -m pepa.gfx.splash logo OUT.png [--size 320x240] [--px 4] [--dy 0] [--scale 2]
  python -m pepa.gfx.splash preview OUT.png    (the house card) [--size 320x240] [--sub "ENGLISH TRANSLATION  v1.0  ·  2026"]
                                     [--dy -6] [--subsize 11] [--indexed [--levels 4]] [--scale 2]
  python -m pepa.gfx.splash fonts      where each font of the house card was found

    from pepa.gfx import splash
    im  = splash.logo(320, 240)                 # PIL RGB
    idx = splash.logo_indices(256, 224)         # 0 = black, 1 gold, 2 gold shadow, 3 teal, 4 teal shadow
    pal = splash.logo_palette()                 # the 16 colours for idx
    g   = splash.logo_greys(320, 224)           # 0 white .. 15 black (Saturn grey cards)
    b   = splash.logo_bits(320, 240)            # 1bpp rows, MSB left, 1 = dark (PS1 1-bpp stub)

The card_*() functions draw the logo by default; style="house" draws the house card:
    from pepa.gfx import splash
    im  = splash.card(320, 240)                                     # the logo (= splash.logo)
    im  = splash.card(320, 240, sub="ENGLISH TRANSLATION  v1.5  ·  2026", style="house")   # PIL RGB (PS1 FMV frames)
    idx = splash.card_indexed(256, 224, sub="VERSION 0.8", subsize=10, style="house")  # 0 = white, 1..4 title, 5..8 sub
    pal = splash.card_palette(style="house")                       # the 16 colours for idx
    g   = splash.card_greys(320, 224, sub=..., crop_top=8, style="house")  # 0 white .. 15 black (Saturn)
    b   = splash.card_bits(320, 240, dy=0, style="house")           # 1bpp rows, MSB left (PS1 stub)

House layout (every copy agrees): title box centred at (W/2, H/2 + dy); bars 4 px tall, title width + 24 wide,
10..14 px above / below the title box; the sub line's top 22 px under the title box's bottom.
Fonts are Windows fonts (Impact, Arial Bold) that cannot be shipped: found in FONTS (config key,
os.pathsep-separated dirs), <project>/fonts, %WINDIR%/Fonts, then the usual Linux/macOS dirs.
Other versions of the fonts rasterise slightly differently (hashes of releases will not match).
"""
from __future__ import annotations

import argparse
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from pepa.core import config

TITLE = "PEPA SOFT HOUSE"
FONT = ("impact.ttf", 26)
SUBFONT = ("arialbd.ttf", 11)
INKS = [(0, 0, 0), (90, 90, 90)]          # title, sub line
WHITE = (255, 255, 255)

REQUIRED = ["arial.ttf", "arialbd.ttf", "impact.ttf"]
ALIASES = {
    "arial.ttf": ["Arial.ttf"],
    "arialbd.ttf": ["Arial_Bold.ttf", "Arial Bold.ttf"],
    "impact.ttf": ["Impact.ttf"],
    "times.ttf": ["Times_New_Roman.ttf", "Times New Roman.ttf"],
    "msgothic.ttc": ["MS Gothic.ttc", "MSGOTHIC.TTC"],
}
SYSTEM_DIRS = [
    "/usr/share/fonts/truetype/msttcorefonts", "/usr/share/fonts/truetype", "/usr/share/fonts",
    "/usr/local/share/fonts", os.path.expanduser("~/.fonts"), os.path.expanduser("~/.local/share/fonts"),
    "/Library/Fonts", "/System/Library/Fonts", os.path.expanduser("~/Library/Fonts"),
]


# ---------------------------------------------------------------- the logo card
BLACK = (0, 0, 0)
GOLD, GOLD_SHADOW = (255, 204, 51), (122, 75, 0)
TEAL, TEAL_SHADOW = (79, 209, 197), (20, 95, 89)
LOGO = "pepasoft"
LOGO_COLOURS = [BLACK, GOLD, GOLD_SHADOW, TEAL, TEAL_SHADOW]     # index 0..4 of logo_indices()
GLYPHS = {                                                       # 5x7, rows top to bottom
    "p": [".....", "11110", "10001", "10001", "11110", "10000", "10000"],
    "e": [".....", "01110", "10001", "11111", "10000", "01110", "....."],
    "a": [".....", "01110", "00001", "01111", "10001", "01111", "....."],
    "s": [".....", "01111", "10000", "01110", "00001", "11110", "....."],
    "o": [".....", "01110", "10001", "10001", "10001", "01110", "....."],
    "f": ["00110", "01000", "11110", "01000", "01000", "01000", "....."],
    "t": ["01000", "01000", "11110", "01000", "01000", "00110", "....."],
}


def logo_indices(w: int = 320, h: int = 240, *, px: int = 4, dy: int = 0, shadow: bool = True) -> np.ndarray:
    """the logo as indices into LOGO_COLOURS: 0 background, 1 gold, 2 gold shadow, 3 teal, 4 teal shadow.
    Each font pixel is px x px; the shadow sits px // 2 down-right. The 47 x 7 letter cell is centred
    at (w/2, h/2 + dy)."""
    cols, rows = len(LOGO) * 6 - 1, 7
    lw, lh = cols * px, rows * px
    assert lw + px // 2 <= w and lh + px // 2 <= h, f"logo {lw}x{lh} does not fit {w}x{h}: lower px"
    x0, y0 = (w - lw) // 2, (h - lh) // 2 + dy
    im = np.zeros((h, w), np.uint8)
    off = px // 2
    for layer in ((1, 0) if shadow and off else (0,)):
        for i, ch in enumerate(LOGO):
            ink = (1 if i < 4 else 3) + layer
            for y, row in enumerate(GLYPHS[ch]):
                for x, c in enumerate(row):
                    if c == "1":
                        X, Y = x0 + (i * 6 + x) * px + layer * off, y0 + y * px + layer * off
                        im[Y:Y + px, X:X + px] = ink
    return im


def logo_palette(size: int = 16, bg=BLACK):
    """LOGO_COLOURS (with `bg` as index 0) padded with bg to `size`"""
    pal = [tuple(bg)] + LOGO_COLOURS[1:]
    return pal + [tuple(bg)] * (size - len(pal))


def logo(w: int = 320, h: int = 240, *, bg=BLACK, **kw):
    """the logo card as a PIL RGB image"""
    pal = np.array(logo_palette(bg=bg), np.uint8)
    return Image.fromarray(pal[logo_indices(w, h, **kw)], "RGB")


def logo_greys(w: int = 320, h: int = 224, *, greys: int = 15, **kw) -> np.ndarray:
    """the logo card as grey indices 0 (white) .. greys (black), for grey_palette(greys)"""
    a = np.asarray(logo(w, h, **kw).convert("L")).astype(np.float32)
    return np.clip(np.rint((255 - a) / 255 * greys), 0, greys).astype(np.uint8)


def logo_bits(w: int = 320, h: int = 240, *, threshold: int = 128, **kw) -> bytes:
    """1bpp rows, MSB = left pixel, 1 = dark: the PS1 1-bpp stub draws 1 black and 0 white, so the
    background and shadows come out black and the letters white"""
    a = np.asarray(logo(w, h, **kw).convert("L")) < threshold
    return np.packbits(a, axis=1).tobytes()


# ---------------------------------------------------------------- fonts (snatcher lib/sysfont.py)
def _font_dirs():
    out = [d for d in str(config.get("FONTS_DIR", "")).split(os.pathsep) if d]
    root = config.project_root()
    if root:
        out.append(os.path.join(str(root), "fonts"))
    out.append(os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
    return out + SYSTEM_DIRS


def find_font(name: str):
    """path of font file `name` (case-insensitive, one level of subdirectories), or None"""
    names = [name] + ALIASES.get(name.lower(), [])
    low = {n.lower() for n in names}
    for d in _font_dirs():
        if not os.path.isdir(d):
            continue
        for n in names:
            p = os.path.join(d, n)
            if os.path.isfile(p):
                return p
        try:
            entries = os.listdir(d)
        except OSError:
            continue
        for e in entries:
            p = os.path.join(d, e)
            if e.lower() in low and os.path.isfile(p):
                return p
        for e in entries:
            sub = os.path.join(d, e)
            if os.path.isdir(sub):
                try:
                    for f in os.listdir(sub):
                        if f.lower() in low:
                            return os.path.join(sub, f)
                except OSError:
                    pass
    return None


def truetype(name: str, size: int, **kw):
    """PIL font by file name, from the font dirs (an absolute path works too)"""
    p = name if os.path.isfile(name) else find_font(name)
    if p is None:
        sys.exit(f"font {name} not found: copy it from a Windows install (C:\\Windows\\Fonts) into a directory "
                 f"named in the FONTS config key or <project>/fonts")
    return ImageFont.truetype(p, size, **kw)


# ---------------------------------------------------------------- the house card (older releases)
def _layout(d, w, h, title, font, dy):
    f = truetype(*font)
    bb = d.textbbox((0, 0), title, font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    cx, cy = w // 2, h // 2 + dy
    return f, bb, tw, th, cx, cy


def _draw(d, w, h, title, font, dy, fill, sub=None, subfont=None, subfill=None, subdraw=None, check_fit=False):
    f, bb, tw, th, cx, cy = _layout(d, w, h, title, font, dy)
    bar_w = tw + 24
    d.rectangle([cx - bar_w // 2, cy - th // 2 - 14, cx + bar_w // 2, cy - th // 2 - 10], fill=fill)
    d.rectangle([cx - bar_w // 2, cy + th // 2 + 10, cx + bar_w // 2, cy + th // 2 + 14], fill=fill)
    d.text((cx - tw // 2 - bb[0], cy - th // 2 - bb[1]), title, font=f, fill=fill)
    if sub:
        ds = subdraw or d
        fs = truetype(*subfont)
        sb = ds.textbbox((0, 0), sub, font=fs)
        if check_fit:
            assert sb[2] - sb[0] <= w - 16, sb
        ds.text((cx - (sb[2] - sb[0]) // 2 - sb[0], cy + th // 2 + 22 - sb[1]), sub, font=fs, fill=subfill)


def _logo_only(style, sub):
    if style not in ("logo", "house"):
        raise ValueError(f"style {style!r}: 'logo' or 'house'")
    if style == "logo" and sub:
        raise ValueError("the logo card has no sub line: pass style='house' for one")
    return style == "logo"


def card(w: int = 320, h: int = 240, sub: str | None = None, *, style: str = "logo", title: str = TITLE, font=FONT,
         subfont=SUBFONT, subsize: int | None = None, dy: int | None = None, ink=INKS[0], sub_ink=INKS[1], bg=None):
    """RGB card: the logo (logo()), or style="house" (snatcher ps1/tools/splash.card(): 320x240, dy -6,
    sub in Arial Bold 11; chronoplus bootcards.render_card1_image(): dy 0, no sub)"""
    if _logo_only(style, sub):
        return logo(w, h, dy=dy or 0, bg=bg or BLACK)
    dy, bg = (-6 if dy is None else dy), (bg or WHITE)
    if subsize:
        subfont = (subfont[0], subsize)
    im = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(im)
    _draw(d, w, h, title, font, dy, tuple(ink), sub, subfont, tuple(sub_ink))
    return im


def card_layers(w: int = 256, h: int = 224, sub: str | None = None, *, title: str = TITLE, font=FONT,
                subfont=SUBFONT, subsize: int | None = None, dy: int = -6, check_fit: bool = False):
    """(title, sub) coverage masks as 'L' images, 255 = ink (pepa_card.screen / pcesplash.card_screen)"""
    if subsize:
        subfont = (subfont[0], subsize)
    t, s = Image.new("L", (w, h), 0), Image.new("L", (w, h), 0)
    _draw(ImageDraw.Draw(t), w, h, title, font, dy, 255, sub, subfont, 255, ImageDraw.Draw(s), check_fit)
    return t, s


def levels(a, n: int = 4) -> np.ndarray:
    """coverage 0..255 -> 0..n anti-alias steps"""
    return np.clip(np.rint(np.asarray(a).astype(np.float32) / 255 * n), 0, n).astype(np.uint8)


def ink_ramp(ink, n: int = 4, bg=WHITE):
    """n anti-alias steps of `ink` over `bg`, lightest first (float tuples, as pepa_card; round /
    quantize them for the target: palettes.q3, rgb_to_bgr555)"""
    return [tuple(b + (c - b) * (k + 1) / n for c, b in zip(ink, bg)) for k in range(n)]


def card_palette(n_levels: int = 4, inks=INKS, size: int = 16, bg=None, *, style: str = "logo"):
    """colours for card_indexed(): logo_palette(), or style="house": [bg] + ramp(ink) per ink, padded
    with bg to `size` (pepa_card.palette)"""
    if _logo_only(style, None):
        return logo_palette(size, bg or BLACK)
    bg = bg or WHITE
    pal = [tuple(bg)]
    for ink in inks:
        pal += ink_ramp(ink, n_levels, bg)
    return pal + [tuple(bg)] * (size - len(pal))


def card_indexed(w: int = 256, h: int = 224, sub: str | None = None, *, style: str = "logo", n_levels: int = 4,
                 subsize: int | None = 10, dy: int | None = None, check_fit: bool = False, **kw) -> np.ndarray:
    """palette indices for card_palette(): the logo (logo_indices()), or style="house": 0 bg, 1..n title
    ink, n+1..2n sub ink (pepa_card.screen: 256x224, sub size 10; pcesplash.card_screen: 256x240, check_fit)"""
    if _logo_only(style, sub):
        return logo_indices(w, h, dy=dy or 0)
    dy = -6 if dy is None else dy
    title, subl = card_layers(w, h, sub, subsize=subsize, dy=dy, check_fit=check_fit, **kw)
    im = np.zeros((h, w), np.uint8)
    for layer, base in ((title, 1), (subl, 1 + n_levels)):
        a = levels(np.asarray(layer), n_levels)
        im[a > 0] = a[a > 0] - 1 + base
    return im


def card_greys(w: int = 320, h: int = 224, sub: str | None = None, *, style: str = "logo", greys: int = 15,
               src_h: int = 240, crop_top: int = 8, **kw) -> np.ndarray:
    """grey indices 0 (white) .. greys (black): the logo (logo_greys()), or style="house": card(w, src_h)
    rows crop_top..crop_top+h (satsplash.card_image: the PS1 card cut to 224 lines)"""
    if _logo_only(style, sub):
        return logo_greys(w, h, greys=greys, dy=kw.get("dy") or 0)
    im = card(w, src_h, sub, style="house", **kw).convert("L").crop((0, crop_top, w, crop_top + h))
    a = np.asarray(im).astype(np.float32)
    return np.clip(np.rint((255 - a) / 255 * greys), 0, greys).astype(np.uint8)


def grey_palette(greys: int = 15):
    """satsplash.card_palette: white + `greys` darker greys"""
    return [WHITE] + [(round(255 - 255 * k / greys),) * 3 for k in range(1, greys + 1)]


def card_bits(w: int = 320, h: int = 240, sub: str | None = None, *, style: str = "logo", dy: int = 0,
              threshold: int = 128, **kw) -> bytes:
    """1bpp rows, MSB = left pixel, 1 = dark (the PS1 stub draws 1 black): the logo (logo_bits(), white
    letters on black), or style="house" (chronoplus bootcards.render_card1_bits)"""
    if _logo_only(style, sub):
        return logo_bits(w, h, dy=dy, threshold=threshold)
    px = card(w, h, sub, style="house", dy=dy, **kw).convert("L")
    a = np.asarray(px) < threshold
    return np.packbits(a, axis=1).tobytes()


def alpha_text(s: str, font: str, size: int) -> np.ndarray:
    """one text line's coverage (uint8), tight box + 1 px margin (pcesplash._alpha_text)"""
    f = truetype(font, size)
    bb = f.getbbox(s)
    im = Image.new("L", (bb[2] - bb[0] + 2, bb[3] - bb[1] + 2), 0)
    ImageDraw.Draw(im).text((1 - bb[0], 1 - bb[1]), s, font=f, fill=255)
    return np.asarray(im)


def text_indices(s: str, font: str, size: int, base: int, n_levels: int = 4) -> np.ndarray:
    """a text line as indices: 0 = background, base..base+n-1 = the ink's steps (satsplash.text_lines)"""
    q = levels(alpha_text(s, font, size), n_levels)
    return np.where(q > 0, q - 1 + base, 0).astype(np.uint8)


# ---------------------------------------------------------------- frame helpers (ps1 splash.build)
def crossfade(a, b, n: int):
    """n frames from image a to b, exclusive at both ends (t = k/(n+1)), uint8 arrays"""
    a = np.asarray(a).astype(np.float32)
    b = np.asarray(b).astype(np.float32)
    return [(a * (1 - t) + b * t).astype(np.uint8) for t in ((k + 1) / (n + 1) for k in range(n))]


def dim(img, k: float):
    """brightness-scaled copy (a fade step), uint8"""
    return (np.asarray(img).astype(np.float32) * k).astype(np.uint8)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("logo")
    p.add_argument("out")
    p.add_argument("--size", default="320x240")
    p.add_argument("--px", type=int, default=4)
    p.add_argument("--dy", type=int, default=0)
    p.add_argument("--scale", type=int, default=2)
    p = sub.add_parser("preview")
    p.add_argument("out")
    p.add_argument("--size", default="320x240")
    p.add_argument("--sub", default=None)
    p.add_argument("--subsize", type=int, default=11)
    p.add_argument("--dy", type=int, default=-6)
    p.add_argument("--indexed", action="store_true", help="render the anti-aliased indexed card")
    p.add_argument("--levels", type=int, default=4)
    p.add_argument("--scale", type=int, default=2)
    sub.add_parser("fonts")
    a = ap.parse_args(argv)
    if a.cmd == "fonts":
        bad = 0
        for n in REQUIRED:
            f = find_font(n)
            bad += f is None
            print(f"  {n:<14} {f or 'MISSING'}")
        return 1 if bad else 0
    w, h = (int(v) for v in a.size.lower().split("x"))
    if a.cmd == "logo":
        im = logo(w, h, px=a.px, dy=a.dy)
    elif a.indexed:
        idx = card_indexed(w, h, a.sub, style="house", n_levels=a.levels, subsize=a.subsize, dy=a.dy)
        pal = np.array([[int(round(v)) for v in c] for c in card_palette(a.levels, style="house")], np.uint8)
        im = Image.fromarray(pal[idx])
    else:
        im = card(w, h, a.sub, style="house", subsize=a.subsize, dy=a.dy)
    im.resize((w * a.scale, h * a.scale), Image.NEAREST).save(a.out)
    print(a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
