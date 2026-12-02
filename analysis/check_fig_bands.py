#!/usr/bin/env python3
"""Row-darkness band analysis of a figure PNG.

Text bounding boxes from matplotlib are ascent+descent boxes, so two labels can
"overlap" by 3-7 pt in box space and still be visually separated.  This script
settles the question with pixels: it renders nothing, it just counts dark pixels
per image row and reports the horizontal ink bands and the blank gaps between
them.  Two labels that really touch show up as a single band.

Rows are converted to points with the PNG's known 300 dpi (1 row = 0.24 pt), so
the gaps are directly comparable to the text sizes in the figure.

Usage: venv/bin/python analysis/check_fig_bands.py [png ...]
"""
import os
import sys

import numpy as np
from PIL import Image

DPI = 300.0
ROW_PT = 72.0 / DPI

DEFAULT = ["fig_quality_fairness", "fig_robustness", "fig_architecture"]


def bands_for(path, top_frac):
    im = Image.open(path).convert("L")
    a = np.asarray(im, dtype=np.uint8)
    h, w = a.shape
    dark = a < 200
    upto = int(h * top_frac)
    rows = dark[:upto].sum(axis=1)
    out, start = [], None
    for y, n in enumerate(rows):
        if n > 0 and start is None:
            start = y
        elif n == 0 and start is not None:
            out.append((start, y - 1))
            start = None
    if start is not None:
        out.append((start, upto - 1))
    return out, h


def main():
    names = sys.argv[1:] or DEFAULT
    top = 0.42
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "..", "..", "results", "figures")
    for rel in ("../../results/figures", "../results/figures"):
        d = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), rel))
        if os.path.isdir(d):
            root = d
            break
    for name in names:
        p = os.path.join(root, "%s.png" % name)
        if not os.path.exists(p):
            print("%-22s missing %s" % (name, p))
            continue
        b, h = bands_for(p, top)
        print("%-22s image %d rows (top %.0f%% = %.0f rows)" % (name, h, top * 100, h * top))
        prev = None
        for y0, y1 in b:
            gap = "" if prev is None else "  gap above %.1f pt" % ((y0 - prev - 1) * ROW_PT)
            print("    band rows %4d-%4d  (%.1f pt tall)%s"
                  % (y0, y1, (y1 - y0 + 1) * ROW_PT, gap))
            prev = y1


if __name__ == "__main__":
    main()
