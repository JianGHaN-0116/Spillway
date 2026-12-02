#!/usr/bin/env python3
"""System architecture figure (vector PDF), drawn at print size.

Design rules (see plot.py): the canvas is 5.2 in wide -- the width the figure
is printed at -- so an 8 pt label stays 8 pt in the PDF.  At 5.2 in over a
0-100 unit canvas one unit is roughly one character of 7.5 pt text, and every
label below is kept to that budget.

The figure shows the six mechanisms the paper contributes: the four feature
views, the trust-discounted risk fusion, the three queues, the per-identity
allowance (Eq. 3), the cost-isolated concurrency budgets, and the feedback
controller.  Layout is a single top-to-bottom spine with the DBMS and the
controller on the right rail, so every arrow runs downhill.
"""
import os
import shutil

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

OUT = "/root/dasfaa/results/figures"
PAPER = "/root/dasfaa/paper/figures"
os.makedirs(OUT, exist_ok=True)

# ---------------------------------------------------------------- palette
C_LEGIT = "#eaf3de"
C_ATTACK = "#fcebeb"
C_SQL = "#e6f1fb"
C_FS = "#e1f5ee"
C_FC = "#faeeda"
C_FB = "#eeedfe"
C_FR = "#f1efe8"
C_RISK = "#faece7"
C_RISK_EDGE = "#993c1d"
C_H = "#e1f5ee"
C_M = "#faeeda"
C_L = "#fcebeb"
C_ALLOW = "#eeedfe"
C_ALLOW_EDGE = "#534ab7"
C_DB = "#f1efe8"
C_CTRL = "#fcebeb"
C_CTRL_EDGE = "#a32d2d"
C_EDGE = "#444441"
C_TXT = "#1a1a1a"
FS = 7.5
FS_SMALL = 6.7


def box(ax, x, y, w, h, text, fc, ec=C_EDGE, fs=FS, bold=False, tc=C_TXT,
        ls="-", lw=0.8, dash=None):
    ax.add_patch(FancyBboxPatch((x, y), w, h,
                                boxstyle="round,pad=0.012,rounding_size=0.03",
                                linewidth=lw, edgecolor=ec, facecolor=fc,
                                linestyle=ls, zorder=2))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center",
            fontsize=fs, zorder=3, color=tc,
            fontweight="bold" if bold else "normal", linespacing=1.12)


def arrow(ax, x1, y1, x2, y2, color=C_EDGE, rad=0.0, style="-|>", lw=0.9,
          ls="-"):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2),
                                 connectionstyle="arc3,rad=%f" % rad,
                                 arrowstyle=style, mutation_scale=8,
                                 linewidth=lw, color=color, zorder=1,
                                 linestyle=ls))


def main():
    fig, ax = plt.subplots(figsize=(5.2, 2.45))
    ax.set_xlim(0, 100)
    ax.set_ylim(3, 52)
    ax.axis("off")
    fig.subplots_adjust(left=0.004, right=0.996, top=0.996, bottom=0.004)

    # ---------------------------------------------------------- inputs
    box(ax, 9, 47.5, 22, 4.4, "Legitimate users", C_LEGIT)
    box(ax, 37, 47.5, 22, 4.4, "Attack identities", C_ATTACK)

    # ---------------------------------------------------------- proxy frame
    ax.add_patch(FancyBboxPatch((2, 3.2), 70, 42.0,
                                boxstyle="round,pad=0.01,rounding_size=0.4",
                                linewidth=1.0, edgecolor=C_EDGE,
                                facecolor="none", linestyle="--", zorder=0))
    ax.text(4.2, 42.6, " admission-control proxy ", fontsize=FS_SMALL,
            style="italic", color=C_EDGE, ha="left", va="center", zorder=4,
            bbox=dict(facecolor="white", edgecolor="none", pad=1.1))

    # ---------------------------------------------------------- SQL + identity
    box(ax, 18, 36.5, 34, 5.2, "SQL text + identity\n(literal-masked template)",
        C_SQL, bold=True)
    arrow(ax, 20, 47.4, 26, 41.9)
    arrow(ax, 48, 47.4, 44, 41.9)

    # ---------------------------------------------------------- feature views
    feats = [
        (4,  C_FS, "$F_s$ semantic", "types, joins"),
        (20, C_FC, "$F_c$ planner cost", "EXPLAIN, cached"),
        (36, C_FB, "$F_b$ behaviour", "rate, entropy"),
        (52, C_FR, "$F_r$ DBMS state", "CPU, backends"),
    ]
    for x, c, t1, t2 in feats:
        box(ax, x, 27.0, 15, 5.8, t1 + "\n" + t2, c, fs=FS_SMALL)
    for sx, dx in zip((27, 31, 39, 43), (11.5, 27.5, 43.5, 59.5)):
        arrow(ax, sx, 36.4, dx, 32.9)
    for sx, dx in zip((11.5, 27.5, 43.5, 59.5), (30, 33, 37, 40)):
        arrow(ax, sx, 27.0, dx, 22.7)

    # ---------------------------------------------------------- risk fusion
    box(ax, 13, 16.4, 44, 6.2,
        "risk  $R(q) = 0.45\\,A(1-\\kappa T) + 0.40\\,B + 0.15\\,S$\n"
        "anomaly discounted by trust $T$",
        C_RISK, ec=C_RISK_EDGE, bold=True)
    ax.text(35, 17.8, "($T$ updated on every arrival)", ha="center",
            va="center", fontsize=FS_SMALL, color=C_RISK_EDGE, zorder=3)

    # ---------------------------------------------------------- queues
    qs = [(4, "H \u00b7 trusted", C_H),
          (23, "M \u00b7 suspect", C_M),
          (42, "L \u00b7 risky", C_L)]
    for x, t, c in qs:
        box(ax, x, 8.6, 18, 5.0, t, c)
    arrow(ax, 27, 16.3, 13, 13.9)
    arrow(ax, 35, 16.3, 32, 13.9)
    arrow(ax, 43, 16.3, 51, 13.9)
    ax.text(16.5, 14.6, "$R<\\theta_L$", fontsize=FS_SMALL, color=C_EDGE)
    ax.text(45.5, 14.6, "$R\\geq\\theta_H$", fontsize=FS_SMALL, color=C_EDGE)

    # ---------------------------------------------------------- allowance note
    box(ax, 23, 2.6, 38, 4.6,
        "per-identity allowance (in M, L)\n"
        "$A_u = 8 + 12\\,T^{2}\\ \\mathrm{q/s}$", C_ALLOW, ec=C_ALLOW_EDGE,
        ls=(0, (3, 2)), fs=FS_SMALL)
    arrow(ax, 32, 8.5, 35, 7.4, color=C_ALLOW_EDGE, ls=(0, (3, 2)))
    arrow(ax, 51, 8.5, 48, 7.4, color=C_ALLOW_EDGE, ls=(0, (3, 2)))

    # ---------------------------------------------------------- DBMS
    box(ax, 77, 15.5, 20, 7.5, "PostgreSQL\n$K = 16$ slots", C_DB, bold=True)
    arrow(ax, 60, 11.2, 77, 17.5)
    ax.text(86.5, 11.5, "cost-isolated budgets\n$\\phi$ cheap / $1-\\phi$ expensive",
            fontsize=FS_SMALL, color=C_EDGE, ha="center", va="center",
            linespacing=1.15)

    # ---------------------------------------------------------- controller
    # The controller is part of the proxy, so it gets its own dashed frame on
    # the right rail; the DBMS stays outside any frame -- it is the target,
    # not the defence.
    ax.add_patch(FancyBboxPatch((74.5, 28.0), 24.5, 10.0,
                                boxstyle="round,pad=0.01,rounding_size=0.4",
                                linewidth=0.9, edgecolor=C_CTRL_EDGE,
                                facecolor="none", linestyle="--", zorder=0))
    ax.text(76.3, 36.6, " proxy (feedback loop) ", fontsize=FS_SMALL,
            style="italic", color=C_CTRL_EDGE, ha="left", va="center", zorder=4,
            bbox=dict(facecolor="white", edgecolor="none", pad=1.1))
    box(ax, 77, 28.9, 20, 6.6,
        "feedback controller\n$\\mathrm{rate}_L = \\mathrm{rate}_{\\max}"
        "(1-L_t)(1-0.8\\,R_t)$",
        C_CTRL, ec=C_CTRL_EDGE, fs=FS_SMALL)
    # flagged fraction from the risk box to the controller, arcing over the DBMS
    arrow(ax, 57, 21.5, 77, 29.2, color=C_CTRL_EDGE, rad=-0.18, ls="--")
    ax.text(67, 26.6, "flagged $R_t$", fontsize=FS_SMALL, color=C_CTRL_EDGE)
    # controller output to the L queue's token bucket
    arrow(ax, 77, 30.2, 57, 12.0, color=C_CTRL_EDGE, rad=0.12, ls="--")
    ax.text(63, 19.5, "token-bucket rate", fontsize=FS_SMALL,
            color=C_CTRL_EDGE)
    # DBMS state up to the controller
    arrow(ax, 87, 23.2, 87, 28.8, color=C_CTRL_EDGE, ls="--")
    ax.text(90.2, 26.0, "state $L_t$", fontsize=FS_SMALL, color=C_CTRL_EDGE)

    for ext in ("pdf", "png"):
        p = os.path.join(OUT, "fig_architecture.%s" % ext)
        fig.savefig(p, dpi=300, bbox_inches="tight", pad_inches=0.01)
        if os.path.isdir(PAPER):
            shutil.copyfile(p, os.path.join(PAPER, os.path.basename(p)))
    print("wrote fig_architecture (design 5.20 x 2.45 in)")
    plt.close(fig)


if __name__ == "__main__":
    main()
