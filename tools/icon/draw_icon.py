"""Draws the app icon (a white coin cut in two shares, on gold) at every size it is used.

    pip install cairocffi && python tools/icon/draw_icon.py
"""
import math
from pathlib import Path

import cairocffi as cairo

S = 1024  # design size; each output is drawn scaled, so it stays sharp
SIZES = (("app/static/icons/apple-touch-icon.png", 180), ("app/static/icons/icon-192.png", 192),
         ("app/static/icons/icon-512.png", 512), ("icon.png", 128), ("logo.png", 250))


def rgb(h):
    return int(h[1:3], 16) / 255, int(h[3:5], 16) / 255, int(h[5:7], 16) / 255


def draw(c):
    g = cairo.LinearGradient(0, 0, S, S)
    g.add_color_stop_rgb(0, *rgb("#ffc62e"))
    g.add_color_stop_rgb(1, *rgb("#eda200"))
    c.set_source(g)
    c.paint()
    # A coin in two unequal shares, pulled apart: 60/40, not half and half
    r, cut = 300, math.radians(-50)
    share = math.radians(216)
    for start, sweep, gap in ((cut, share, 14), (cut + share, 2 * math.pi - share, 46)):
        mid = start + sweep / 2
        x, y = S / 2 + gap * math.cos(mid), S / 2 + gap * math.sin(mid)
        c.move_to(x, y)
        c.arc(x, y, r, start, start + sweep)
        c.close_path()
        c.set_line_join(cairo.LINE_JOIN_ROUND)
        c.set_line_width(30)
        c.set_source_rgb(1, 1, 1)
        c.fill_preserve()
        c.stroke()


def main():
    base = Path(__file__).resolve().parents[2] / "finance"
    for path, n in SIZES:
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, n, n)
        c = cairo.Context(surf)
        c.scale(n / S, n / S)
        draw(c)
        surf.write_to_png(str(base / path))


if __name__ == "__main__":
    main()
