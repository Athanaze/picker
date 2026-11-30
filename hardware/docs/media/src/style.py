"""Shared look for every generated figure in docs/media.

One palette, one font, two themes. Every figure is written twice:
  <name>.svg / <name>.png            light theme (GitHub light, print)
  <name>-dark.svg / <name>-dark.png  dark theme (GitHub dark mode)
The READMEs pick the right one with <picture> + prefers-color-scheme.

Colours follow a validated categorical palette (CVD-checked adjacent pairs, light and dark
steps chosen separately). Text never uses a series colour: identity comes from the mark
beside the text (line, swatch, dot).
"""

FONT = "Noto Sans"          # installed on most Linux desktops; matplotlib turns text into paths
FONT_FALLBACK = "Noto Sans, DejaVu Sans, Liberation Sans, Arial, Helvetica, sans-serif"

THEMES = {
    "light": {
        "surface": "#fcfcfb",
        "ink": "#0b0b0b",
        "ink2": "#52514e",
        "muted": "#898781",
        "grid": "#e1e0d9",
        "axis": "#c3c2b7",
        "wash": "#f0efec",       # neutral band / highlight zone
        "border": "#dcdbd4",
        "series": ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"],
        "critical": "#d03b3b",
    },
    "dark": {
        "surface": "#1a1a19",
        "ink": "#f0efec",
        "ink2": "#c3c2b7",
        "muted": "#898781",
        "grid": "#2c2c2a",
        "axis": "#383835",
        "wash": "#262624",
        "border": "#3a3a37",
        "series": ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#008300", "#9085e9", "#e66767"],
        "critical": "#d03b3b",
    },
}

# role -> categorical slot (fixed order, never cycled)
BLUE, ORANGE, AQUA, YELLOW, MAGENTA, GREEN, VIOLET, RED = range(8)


def suffix(theme):
    return "" if theme == "light" else "-dark"


def mix(hex_a, hex_b, t):
    """Blend two #rrggbb colours: t=0 -> a, t=1 -> b."""
    a = [int(hex_a[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(hex_b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join("%02x" % round(x + (y - x) * t) for x, y in zip(a, b))


def mpl_setup(theme):
    """Configure matplotlib rcParams for a theme; returns the theme dict."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    t = THEMES[theme]
    plt.rcdefaults()
    plt.rcParams.update({
        "font.family": [FONT, "DejaVu Sans"],   # per-glyph fallback (arrows, symbols) to DejaVu
        "font.size": 10.5,
        "text.parse_math": False,               # "$22.45 ... $32.53" is money, not TeX
        "axes.facecolor": t["surface"],
        "figure.facecolor": t["surface"],
        "savefig.facecolor": t["surface"],
        "axes.edgecolor": t["axis"],
        "axes.labelcolor": t["ink2"],
        "axes.titlecolor": t["ink"],
        "axes.titlesize": 12,
        "axes.titleweight": "bold",
        "axes.titlelocation": "left",
        "axes.titlepad": 10,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "axes.axisbelow": True,
        "grid.color": t["grid"],
        "grid.linewidth": 0.8,
        "xtick.color": t["muted"],
        "ytick.color": t["muted"],
        "xtick.labelcolor": t["ink2"],
        "ytick.labelcolor": t["ink2"],
        "legend.frameon": False,
        "legend.labelcolor": t["ink2"],
        "lines.linewidth": 2.0,
        "lines.solid_capstyle": "round",
        "lines.solid_joinstyle": "round",
        "svg.fonttype": "path",        # text as outlines: looks the same on every viewer
        "svg.hashsalt": "picker-docs",  # stable element ids -> reproducible SVG
    })
    return t


def mpl_save(fig, out_base, theme):
    """Save <out_base>{,-dark}.svg and .png with no timestamps in the metadata."""
    s = suffix(theme)
    fig.savefig(out_base + s + ".svg", metadata={"Date": None, "Creator": None})
    fig.savefig(out_base + s + ".png", dpi=160, metadata={"Software": None})
