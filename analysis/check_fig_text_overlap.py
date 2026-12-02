#!/usr/bin/env python3
"""Detect colliding text inside the paper's result figures.

The figures are included at \\textwidth and cannot be inspected on this machine
(PNG reads are filtered), so legibility has to be checked numerically.  Pulling
word boxes out of the PDF with `pdftotext -bbox` is useless for this: poppler
reports the font ascent/descent box, which for 7 pt rotated tick labels overlaps
its neighbours even when the ink does not.  This script asks matplotlib itself
for the window extent of every Text artist and reports real collisions, so
"the canvas got 8% shorter" can be answered with a number instead of a guess.

It also prints the *printed* point size of every text tier: a figure is included
at width=\\textwidth, so `printed = design x textwidth / pdf_width`.  The
architecture figure is drawn at 5.2 in but the LNCS text block is only 4.80 in,
so everything in it prints about 9% smaller than designed -- this is where a
label quietly drops below the 6 pt floor.

Usage: venv/bin/python analysis/check_fig_text_overlap.py [--tol 0.5]
"""
import argparse
import sys

import matplotlib
matplotlib.use("Agg")

import plot  # noqa: E402  (same directory)

TEXTWIDTH_PT = 345.8   # measured from the compiled PDF (12.15 cm)


def text_artists(fig):
    """Every visible Text artist in the figure, with a label for reporting."""
    out = []
    for ax in fig.axes:
        for t in ax.texts + [ax.title, ax.xaxis.label, ax.yaxis.label]:
            out.append((t, "ax"))
        for t in ax.get_xticklabels() + ax.get_yticklabels():
            out.append((t, "tick"))
    for leg in getattr(fig, "legends", []):
        for t in leg.get_texts():
            out.append((t, "legend"))
    return out


def ensure_agg(fig):
    """plot_arch builds its figure outside pyplot's Agg canvas factory, so give
    it one before asking for window extents."""
    if not hasattr(fig.canvas, "get_renderer"):
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        try:
            fig.set_canvas(FigureCanvasAgg(fig))
        except AttributeError:                  # matplotlib < 3.6
            fig.canvas = FigureCanvasAgg(fig)


def collisions(fig, tol):
    """Every pair of text boxes overlapping by more than `tol` on BOTH axes."""
    ensure_agg(fig)
    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    items = []
    for t, kind in text_artists(fig):
        s = t.get_text()
        if not s.strip() or not t.get_visible():
            continue
        try:
            bb = t.get_window_extent(renderer=r)
        except Exception:
            continue
        items.append((bb, kind, s))
    bad = []
    # window extents come back in display pixels at fig.dpi; the tolerances and
    # the printed size are in points, so normalise before comparing.
    k = 72.0 / fig.dpi
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            a, b = items[i][0], items[j][0]
            ix = (min(a.x1, b.x1) - max(a.x0, b.x0)) * k
            iy = (min(a.y1, b.y1) - max(a.y0, b.y0)) * k
            if ix > tol and iy > tol:
                bad.append((items[i][2], items[j][2], round(ix, 1), round(iy, 1)))
    return bad, len(items)


def build_result_figs(rows):
    """Build the two result figures without writing them to disk."""
    captured = []
    real_save = plot._save
    plot._save = lambda fig, name: captured.append((name, fig))
    try:
        plot.fig_quality_fairness(rows)
        plot.fig_robustness(rows)
    finally:
        plot._save = real_save
    return captured


def build_arch_fig():
    """Build the architecture figure; it saves through Figure.savefig directly."""
    import plot_arch
    captured = []
    real = matplotlib.figure.Figure.savefig
    matplotlib.figure.Figure.savefig = lambda self, *a, **k: captured.append(self)
    try:
        plot_arch.main()
    finally:
        matplotlib.figure.Figure.savefig = real
    out, seen = [], set()
    for f in captured:                          # main() saves pdf and png
        if id(f) in seen:
            continue
        seen.add(id(f))
        out.append(("fig_architecture", f))
    return out


def pdf_width_pt(path):
    """MediaBox width of a (possibly tight-cropped) figure PDF, or None."""
    import os
    import re
    if not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        head = f.read(400000).decode("latin-1", "replace")
    m = re.findall(r"/MediaBox\s*\[\s*0(?:\.0+)?\s+0(?:\.0+)?\s+([\d.]+)", head)
    return float(m[0]) if m else None


def font_tiers(fig, name):
    """Design point sizes actually used, plus the printed size after scaling."""
    ensure_agg(fig)
    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    sizes = {}
    for t, _ in text_artists(fig):
        if not t.get_text().strip() or not t.get_visible():
            continue
        try:
            t.get_window_extent(renderer=r)
        except Exception:
            continue
        sizes.setdefault(round(float(t.get_size()), 2), 0)
        sizes[round(float(t.get_size()), 2)] += 1
    import os
    w = None
    for d in (plot.FIG, os.path.join(plot.ROOT, "paper", "figures")):
        w = pdf_width_pt(os.path.join(d, "%s.pdf" % name))
        if w:
            break
    if not w:                                   # fall back to the design width
        w = fig.get_size_inches()[0] * 72.0 + 2 * 0.02 * 72
    return sizes, TEXTWIDTH_PT / w


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tol", type=float, default=2.0,
                    help="overlap (pt) on BOTH axes that counts as a real "
                         "collision; below this the boxes merely touch, which "
                         "happens because window extents use ascent+descent "
                         "boxes rather than ink (default 2.0)")
    args = ap.parse_args()

    rows = plot.load_summary()
    if not rows:
        print("no rows in summary.csv")
        return 1

    figs = build_result_figs(rows) + build_arch_fig()

    rc = 0
    for name, fig in figs:
        pairs, n = collisions(fig, 0.5)
        gross = [p for p in pairs if p[2] > args.tol and p[3] > args.tol]
        w, h = fig.get_size_inches()
        tiers, scale = font_tiers(fig, name)
        smallest = min(tiers) if tiers else 0
        print("%-22s design %.2f x %.2f in  scale %.3f  %d boxes  "
              "touches %d  collisions %d"
              % (name, w, h, scale, n, len(pairs), len(gross)))
        print("    design sizes %s -> smallest printed %.2f pt"
              % (sorted(tiers), smallest * scale))
        for a, b, ix, iy in gross[:8]:
            print("    %-20r <-> %-20r  %.1f x %.1f pt" % (a, b, ix, iy))
        if gross:
            rc = 2
        if smallest * scale < 6.0:
            print("    !! smallest printed size is below the 6 pt floor")
            rc = 3
        matplotlib.pyplot.close(fig)
    return rc


if __name__ == "__main__":
    sys.exit(main())
