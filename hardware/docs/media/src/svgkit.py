"""Tiny helpers for the hand-drawn SVG figures (pinout, signal chain).

The figures are written with real <text> (font: style.FONT) into a temporary SVG, then
Inkscape converts the text to outlines so GitHub shows exactly the same glyphs on every
machine, and rsvg-convert makes the PNG. Text widths are measured with the installed
font file, so labels and pills fit without guessing.
"""
import os
import shutil
import subprocess
import tempfile
from xml.sax.saxutils import escape

import style

_FONT_FILES = {}


def _font_file(bold):
    key = "bold" if bold else "regular"
    if key not in _FONT_FILES:
        pat = style.FONT + (":bold" if bold else "")
        try:
            path = subprocess.run(["fc-match", "-f", "%{file}", pat], capture_output=True, text=True,
                                  check=True).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            path = ""
        _FONT_FILES[key] = path
    return _FONT_FILES[key]


def text_width(s, size, bold=False):
    """Advance width of s in px at font size `size` (falls back to an estimate without PIL)."""
    try:
        from PIL import ImageFont
        f = ImageFont.truetype(_font_file(bold), size=100)
        return f.getlength(s) * size / 100.0
    except Exception:
        return len(s) * size * (0.60 if bold else 0.55)


class Svg:
    def __init__(self, w, h, bg):
        self.w, self.h = w, h
        self.items = ['<rect x="0" y="0" width="%d" height="%d" rx="14" fill="%s"/>' % (w, h, bg)]

    def add(self, s):
        self.items.append(s)

    def text(self, x, y, s, size=13, fill="#000", weight="normal", anchor="start", italic=False):
        self.add('<text x="%.1f" y="%.1f" font-family="%s" font-size="%.1f" font-weight="%s"%s '
                 'text-anchor="%s" fill="%s">%s</text>'
                 % (x, y, style.FONT_FALLBACK, size, weight, ' font-style="italic"' if italic else "",
                    anchor, fill, escape(s)))

    def line(self, x1, y1, x2, y2, stroke, w=2, dash=None, cap="round"):
        d = ' stroke-dasharray="%s"' % dash if dash else ""
        self.add('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="%.2f" '
                 'stroke-linecap="%s"%s/>' % (x1, y1, x2, y2, stroke, w, cap, d))

    def path(self, d, stroke="none", w=2, fill="none", dash=None, join="round"):
        dd = ' stroke-dasharray="%s"' % dash if dash else ""
        self.add('<path d="%s" stroke="%s" stroke-width="%.2f" fill="%s" stroke-linejoin="%s" '
                 'stroke-linecap="round"%s/>' % (d, stroke, w, fill, join, dd))

    def rect(self, x, y, w, h, fill="none", stroke="none", sw=1, rx=0, dash=None):
        dd = ' stroke-dasharray="%s"' % dash if dash else ""
        self.add('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="%.1f" fill="%s" stroke="%s" '
                 'stroke-width="%.2f"%s/>' % (x, y, w, h, rx, fill, stroke, sw, dd))

    def circle(self, cx, cy, r, fill="none", stroke="none", sw=1):
        self.add('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="%s" stroke="%s" stroke-width="%.2f"/>'
                 % (cx, cy, r, fill, stroke, sw))

    def source(self):
        return ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">\n%s\n</svg>\n'
                % (self.w, self.h, self.w, self.h, "\n".join(self.items)))


def write(svg, out_base, theme, png_zoom=1.5):
    """Write <out_base>{,-dark}.svg (text as paths if Inkscape is available) and .png."""
    s = style.suffix(theme)
    svg_out, png_out = out_base + s + ".svg", out_base + s + ".png"
    with tempfile.TemporaryDirectory(prefix=".tmp-media-", dir=os.path.dirname(os.path.abspath(out_base))) as td:
        raw = os.path.join(td, "raw.svg")
        with open(raw, "w", encoding="utf-8") as f:
            f.write(svg.source())
        if shutil.which("inkscape"):
            subprocess.run(["inkscape", raw, "--export-text-to-path", "--export-plain-svg",
                            "--export-type=svg", "--export-filename=" + svg_out],
                           check=True, capture_output=True)
        else:
            print("warning: inkscape not found, %s keeps live <text> (font: %s)" % (svg_out, style.FONT))
            shutil.copy(raw, svg_out)
        subprocess.run(["rsvg-convert", "-z", str(png_zoom), "-o", png_out, raw], check=True)
