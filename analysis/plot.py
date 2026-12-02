#!/usr/bin/env python3
"""Generate the paper figures from results/summary.csv + raw time series.

Two rules drive the layout.

1. *Size for the printed width.*  LNCS single-column text is 4.8 in wide, so a
   figure drawn at 4.8 in and included with ``width=\\textwidth`` prints at
   100 % and an 8 pt label stays 8 pt.  Drawing at 9--10 in and letting LaTeX
   scale it down to ``\\textwidth`` shrinks an 8 pt label to ~4 pt, which is
   what made the earlier revision illegible.
2. *One x-axis per figure.*  The four per-scenario metrics (DR, FPR, SQR, P99)
   share a scenario axis and a method legend, so they live in one 2x2 figure;
   likewise the rate sweep and the parameter sweep share a "robustness" story.
   Stacking them separately repeated the same legend and x-axis four times and
   pushed the paper over the page limit.
"""
import csv
import json
import os
import re
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.ticker import FuncFormatter, LogLocator

HERE = os.path.dirname(os.path.abspath(__file__))
_CANDIDATES = [os.path.abspath(os.path.join(HERE, "..")),
               os.path.abspath(os.path.join(HERE, "..", ".."))]
_DEFAULT_ROOT = next((p for p in _CANDIDATES if os.path.isdir(
    os.path.join(p, "paper")) and os.path.isdir(os.path.join(p, "results"))),
    _CANDIDATES[-1])
ROOT = os.path.abspath(os.environ.get("DASFAA_ROOT", _DEFAULT_ROOT))
RES = os.path.join(ROOT, "results")
FIG = os.path.join(RES, "figures")
os.makedirs(FIG, exist_ok=True)

plt.rcParams.update({
    "font.size": 8, "axes.labelsize": 8, "axes.titlesize": 8,
    "legend.fontsize": 6.5, "xtick.labelsize": 7, "ytick.labelsize": 7,
    "figure.dpi": 200, "savefig.dpi": 300, "savefig.bbox": "tight",
    # The default 0.1 in of bbox padding is 14.4 pt of pure white around every
    # figure: paid for on the page budget, and it drags the scale factor down
    # (printed font = design font x textwidth / PDF width), so it costs
    # legibility too.  plot_arch.py already saves with 0.01 in; match it.
    "savefig.pad_inches": 0.02,
    "axes.grid": True, "grid.alpha": 0.3, "grid.linewidth": 0.4,
    "axes.linewidth": 0.7, "xtick.major.width": 0.7, "ytick.major.width": 0.7,
    "xtick.major.size": 2.5, "ytick.major.size": 2.5,
    "legend.handlelength": 1.5, "legend.columnspacing": 1.0,
    "legend.handletextpad": 0.5, "legend.borderpad": 0.25,
    "legend.labelspacing": 0.3,
})

METHOD_LABEL = {
    "none": "No defense", "qps": "QPS limit", "anomaly": "Anomaly (IF)",
    "autoencoder": "Anomaly (AE)", "cost": "Cost-aware", "proposed": "Proposed",
    "wo_semantic": "w/o semantic", "wo_cost": "w/o cost",
    "wo_behavior": "w/o behavior", "wo_system": "w/o system state",
    "wo_feedback": "w/o feedback", "wo_trust": "w/o trust",
}
METHOD_COLOR = {
    "none": "#8c8c8c", "qps": "#4c72b0", "anomaly": "#dd8452",
    "autoencoder": "#c44e52", "cost": "#8172b3", "proposed": "#55a868",
}
SCEN_LABEL = {
    "E1_oltp": "E1 OLTP", "E2_olap": "E2 OLAP", "E3_burst": "E3 burst",
    "E4_lowcost": "E4 low-cost flood", "E5_highcost": "E5 high-cost flood",
    "E6_slow": "E6 slow flood", "E7_repeat": "E7 semantic repetition",
    "E8_mixed": "E8 mixed attack", "E9_burst_atk": "E9 burst + attack",
    "E10_adaptive": "E10 adaptive",
}
ATTACK_SCEN = ["E4_lowcost", "E5_highcost", "E6_slow", "E7_repeat",
               "E8_mixed", "E9_burst_atk", "E10_adaptive"]


def short(s):
    """E4_lowcost -> E4.  Full names live in the tables."""
    return s.split("_")[0]


def clean_log(ax):
    """Decade ticks with compact labels.

    Matplotlib's default log formatter prints ``4x10^4`` style labels, which
    clutter a 2.4 in half-panel; 10 / 100 / 1k / 10k read better in print.
    """
    def f(v, _):
        return "%gk" % (v / 1000.0) if v >= 1000 else "%g" % v
    ax.yaxis.set_major_locator(LogLocator(base=10.0, subs=(1.0,), numticks=8))
    ax.yaxis.set_major_formatter(FuncFormatter(f))
    ax.yaxis.set_minor_locator(LogLocator(
        base=10.0, subs=tuple(i / 10.0 for i in range(2, 10)), numticks=20))


def load_summary(path=None):
    path = path or os.path.join(RES, "summary.csv")
    rows = []
    with open(path) as f:
        for r in csv.DictReader(f):
            for k in list(r):
                try:
                    r[k] = float(r[k])
                except (TypeError, ValueError):
                    pass
            sc, _, rest = r["run"].partition("__")
            meth, tag = rest, ""
            m = re.match(r"^(.*?)_([a-z]\d{2,4})$", rest)
            if m:
                meth, tag = m.group(1), m.group(2)
            r["scenario"], r["method"], r["tag"] = sc, meth, tag
            rows.append(r)
    return rows


def group(rows, key="method"):
    d = {}
    for r in rows:
        d.setdefault(r[key], []).append(r)
    return d


def _save(fig, name):
    for ext in ("pdf", "png"):
        p = os.path.join(FIG, "%s.%s" % (name, ext))
        fig.savefig(p)
        # The paper compiles out of paper/figures, so keep the two directories
        # in step here; forgetting this step silently compiles the *previous*
        # version of every figure.
        dst = os.path.join(ROOT, "paper", "figures",
                           "%s.%s" % (name, ext))
        if os.path.isdir(os.path.dirname(dst)):
            import shutil
            shutil.copyfile(p, dst)
    w, h = fig.get_size_inches()
    print("figure -> %-28s design %.2f x %.2f in" % (name, w, h))
    plt.close(fig)


def _toplegend(fig, ncol, anchors=0.997, top=0.86, **kw):
    """One shared legend above the panels, then a manual layout pass."""
    handles, labels = fig.axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.5, anchors),
               ncol=ncol, frameon=False, fontsize=6.5)
    adj = dict(top=top, bottom=0.13, left=0.085, right=0.99, wspace=0.26)
    adj.update(kw)
    fig.subplots_adjust(**adj)


def _bars(ax, rows, scen, meths, key, title, ylab, log=False):
    x = np.arange(len(scen))
    w = 0.78 / max(1, len(meths))
    for i, m in enumerate(meths):
        vals = []
        for s in scen:
            v = [r[key] for r in rows if r["scenario"] == s and r["method"] == m]
            vals.append(v[0] if v else 0.0)
        ax.bar(x + (i - len(meths) / 2 + 0.5) * w, vals, w,
               label=METHOD_LABEL.get(m, m), color=METHOD_COLOR.get(m, None),
               linewidth=0)
    ax.set_xticks(x)
    ax.set_xticklabels([short(s) for s in scen])
    ax.set_ylabel(ylab)
    ax.set_title(title)
    if log:
        ax.set_yscale("log")
        clean_log(ax)
    else:
        ax.set_ylim(0, 1.05)


# --------------------------------------------------------------------------
def fig_quality(rows):
    """DR, FPR, SQR and P99 for every defence across the six attack scenarios.

    The four panels share the scenario axis and the method legend; the top row
    therefore drops its tick labels.
    """
    meths = [m for m in ["none", "qps", "anomaly", "autoencoder", "cost",
                         "proposed"] if any(r["method"] == m for r in rows)]
    scen = [s for s in ATTACK_SCEN if any(r["scenario"] == s for r in rows)]
    panels = [("DR", "(a) Attack mitigation rate", "DR", False),
              ("FPR", "(b) False positives (legitimate)", "FPR", False),
              ("SQR", "(c) Legitimate success ratio", "SQR", False),
              ("P99", "(d) Legitimate P99 latency", "ms (log)", True)]
    fig, axes = plt.subplots(2, 2, figsize=(4.9, 2.85), sharex="col")
    for ax, (key, title, ylab, log) in zip(axes.ravel(), panels):
        _bars(ax, rows, scen, meths, key, title, ylab, log)
    _toplegend(fig, len(meths), top=0.865, hspace=0.40, bottom=0.10)
    _save(fig, "fig_quality")


def fig_cost_fairness(rows):
    """Cheap vs expensive legitimate queries - the core claim."""
    meths = [m for m in ["none", "qps", "anomaly", "cost", "proposed"]
             if any(r["method"] == m for r in rows)]
    scen = ["E4_lowcost", "E5_highcost", "E8_mixed"]
    scen = [s for s in scen if any(r["scenario"] == s for r in rows)]
    x = np.arange(len(scen))
    w = 0.78 / max(1, len(meths))
    fig, axes = plt.subplots(1, 2, figsize=(4.9, 1.82))
    for ax, key, title in ((axes[0], "cheap_P99", "(a) Low-cost legitimate P99 (ms)"),
                           (axes[1], "costly_P99", "(b) High-cost legitimate P99 (ms)")):
        for i, m in enumerate(meths):
            vals = []
            for s in scen:
                v = [r[key] for r in rows if r["scenario"] == s and r["method"] == m]
                vals.append(v[0] if v else 0.0)
            ax.bar(x + (i - len(meths) / 2 + 0.5) * w, vals, w,
                   label=METHOD_LABEL.get(m, m), color=METHOD_COLOR.get(m, None),
                   linewidth=0)
        ax.set_xticks(x)
        ax.set_xticklabels([short(s) for s in scen])
        ax.set_title(title)
        ax.set_ylabel("ms")
        ax.set_yscale("log")
        clean_log(ax)
        # Both classes on one scale: the point is that a defence can hold (a)
        # down only by driving (b) up.
        ax.set_ylim(0.4, 1.0e5)
    _toplegend(fig, len(meths), top=0.80)
    _save(fig, "fig_cost_fairness")


def fig_quality_fairness(rows):
    """Detection, QoS and cost fairness in one six-panel figure.

    The three figures used to be separate floats; the page budget is tight, so
    the shared scenario axis and the shared method legend are packed into a
    single 2x3 grid.  The top row covers all six attack scenarios, the bottom
    row the three in which both legitimate classes carry traffic.
    """
    meths = [m for m in ["none", "qps", "anomaly", "autoencoder", "cost",
                         "proposed"] if any(r["method"] == m for r in rows)]
    meths5 = [m for m in ["none", "qps", "anomaly", "cost", "proposed"]
              if any(r["method"] == m for r in rows)]
    scen = [s for s in ATTACK_SCEN if any(r["scenario"] == s for r in rows)]
    scen2 = [s for s in ("E4_lowcost", "E5_highcost", "E8_mixed")
             if any(r["scenario"] == s for r in rows)]
    # Canvas height is a page-budget knob: the figure is included at
    # width=\textwidth, so the printed height scales with it while the point
    # sizes (and therefore the printed font) do not.  2.18 in buys back ~0.4 in
    # of page without touching legibility -- do NOT narrow the canvas instead,
    # that shrinks the printed font.
    fig, axes = plt.subplots(2, 3, figsize=(5.15, 2.38))
    top = [("DR", "(a) Attack mitigation", "DR", False),
           ("FPR", "(b) False positives", "FPR", False),
           ("cheap_SQR", "(c) Cheap-legit success", "SQR", False)]
    bot = [("cheap_P99", "(d) Low-cost legit P99", "ms (log)", True),
           ("costly_P99", "(e) High-cost legit P99", "ms (log)", True),
           ("costly_SQR", "(f) High-cost legit success", "SQR", False)]
    for ax, (key, title, ylab, log) in zip(axes[0], top):
        _bars(ax, rows, scen, meths, key, title, ylab, log)
    for ax, (key, title, ylab, log) in zip(axes[1], bot):
        _bars(ax, rows, scen2, meths5, key, title, ylab, log)
        if log:
            ax.set_ylim(0.4, 1.0e5)
    # `top` is a legibility knob as well as a space one: the shared legend sits
    # at the figure top, so lowering `top` buys blank rows between it and the
    # panel titles (measured 1.0 pt of ink gap at 0.90) and shortens the crop.
    # The two bottom latency panels both carry a vertical unit label.  Keep
    # enough horizontal gutter for panel (e)'s label to clear panel (d)'s
    # right spine after the figure is scaled to text width.
    _toplegend(fig, len(meths), top=0.78, hspace=0.92, bottom=0.11,
               left=0.075, right=0.995, wspace=0.52)
    _save(fig, "fig_quality_fairness")


def fig_timeseries(names, title="fig_timeseries"):
    # Explicit colours: only panel (b) carries a legend, so the "none" trace
    # has to be the same colour in (a), (b) and (c) or the shared legend
    # mislabels the backlog curves.
    col = {"none": "#8c8c8c", "proposed": "#55a868"}
    fig, axes = plt.subplots(3, 1, figsize=(4.8, 2.24), sharex=True)
    for n in names:
        p = os.path.join(RES, "raw", "proxy_%s.json" % n)
        if not os.path.exists(p):
            continue
        d = json.load(open(p))
        s = d["series"]
        t = [x["t"] for x in s]
        lbl = n.split("__")[-1]
        c = col.get(lbl, None)
        axes[0].plot(t, [x["cpu"] for x in s], color=c, label=lbl, lw=0.9)
        axes[1].plot(t, [x["inflight_H"] for x in s], color=c,
                     label=lbl + " H", lw=0.9)
        axes[1].plot(t, [x["inflight_L"] for x in s], "--", color=c,
                     label=lbl + " L", lw=0.9)
        axes[2].plot(t, [x["q_h"] + x["q_m"] + x["q_l"] for x in s], color=c,
                     label=lbl, lw=0.9)
    axes[0].set_ylabel("CPU util.")
    axes[1].set_ylabel("in-flight")
    axes[2].set_ylabel("queue depth")
    axes[2].set_xlabel("time (s)")
    axes[0].set_title("(a) host CPU")
    axes[1].set_title("(b) admitted concurrency by queue")
    axes[2].set_title("(c) admission queue backlog")
    # A single legend above the stack: inside panel (b) it sat on top of the
    # four in-flight traces it is supposed to identify.
    h, l = axes[1].get_legend_handles_labels()
    fig.legend(h, l, loc="upper center", bbox_to_anchor=(0.5, 1.0), ncol=4,
               frameon=False, fontsize=6.5)
    fig.subplots_adjust(top=0.855, hspace=0.55, left=0.095, right=0.99)
    _save(fig, title)


def _ratefamily(tags):
    """Sort the sweep tags by family and return the family spans."""
    fam = {"w": "window (s)", "t": r"$\theta_H$ (x100)", "q": "quota (%)"}
    order = ["q", "t", "w"]
    tags = sorted(tags, key=lambda t: (order.index(t[0]), int(t[1:])))
    spans = {}
    for i, t in enumerate(tags):
        spans.setdefault(t[0], [i, i])[1] = i
    return tags, fam, order, spans


def fig_robustness(rows):
    """Attack-rate sweep (top) and parameter sweep (bottom).

    SQR is deliberately not an axis of the rate sweep.  Every legitimate query
    still completes inside the 40 s driver timeout even when the host is
    saturated, so SQR sits at 1.00 for the undefended system across the whole
    sweep and hides the damage; the tail latency is what degrades.  That is the
    same "not a sufficient statistic" argument the paper makes for DR/FPR.
    """
    meths = [m for m in ["none", "qps", "anomaly", "proposed"]
             if any(r["method"] == m for r in rows)]
    # Only the rate-sweep runs belong on the top row.  Taking every tag would
    # also pull in the sensitivity sweep (w/t/q) and the seed repeats (s02/s03)
    # and spread the x-axis over irrelevant positions.
    rates = sorted({r["tag"] for r in rows
                    if isinstance(r["tag"], str) and re.match(r"^r\d+$", r["tag"])},
                   key=lambda t: int(t[1:]))
    tags = [t for t in {r["tag"] for r in rows if isinstance(r["tag"], str)}
            if re.match(r"^[wtq]\d+$", t)]
    if not rates or not tags:
        return
    tags, fam, order, spans = _ratefamily(tags)

    # Use a wide top row for the attack-rate sweep and three independent
    # parameter panels below.  The previous 2x2 layout put twelve q/t/w
    # labels on one axis, so the labels and family annotations collided.
    import matplotlib.gridspec as gridspec
    fig = plt.figure(figsize=(5.15, 2.62))
    gs = gridspec.GridSpec(2, 6, height_ratios=(1.0, 1.05),
                           hspace=1.0, wspace=0.72)
    axes_top = [fig.add_subplot(gs[0, :3]), fig.add_subplot(gs[0, 3:])]
    for ax, key, title, ylab, log in (
            (axes_top[0], "P99", "(a) Legit. P99 vs attack rate", "ms (log)", True),
            (axes_top[1], "DR", "(b) Mitigation rate vs attack rate", "DR", False)):
        for m in meths:
            xs, ys = [], []
            for t in rates:
                v = [r[key] for r in rows if r["method"] == m and r["tag"] == t]
                if v:
                    xs.append(t)
                    ys.append(np.mean(v))
            if xs:
                ax.plot(range(len(xs)), ys, "o-", ms=3, lw=1.0,
                        label=METHOD_LABEL.get(m, m), color=METHOD_COLOR.get(m, None))
        ax.set_xticks(range(len(rates)))
        ax.set_xticklabels(["%.1fk" % (int(t[1:]) / 1000.0) for t in rates])
        ax.set_xlabel("attack rate (q/s)", labelpad=1)
        ax.set_title(title)
        ax.set_ylabel(ylab)
        if log:
            ax.set_yscale("log")
            clean_log(ax)
        else:
            ax.set_ylim(0, 1.05)

    # Parameter sweeps are proposed-policy runs.  Plot SQR and FPR together
    # in one small panel per parameter family, with only that family's values
    # on the x-axis; this keeps the sensitivity evidence readable in print.
    panel_specs = [("q", "quota (%)", "(c) Quota sensitivity"),
                   ("t", r"$\theta_H$", "(d) Risk-threshold sensitivity"),
                   ("w", "window (s)", "(e) Window sensitivity")]
    for col, (prefix, xlabel, title) in enumerate(panel_specs):
        ax = fig.add_subplot(gs[1, 2 * col:2 * col + 2])
        fam_tags = sorted({t for t in tags if t.startswith(prefix)
                           and any(r["method"] == "proposed" and
                                   r["tag"] == t for r in rows)},
                          key=lambda t: int(t[1:]))
        for key, label, style in (("SQR", "SQR", "o-"),
                                  ("FPR", "FPR", "s--")):
            vals = []
            for t in fam_tags:
                v = [r[key] for r in rows
                     if r["method"] == "proposed" and r["tag"] == t]
                vals.append(float(np.mean(v)) if v else np.nan)
            ax.plot(range(len(fam_tags)), vals, style, ms=2.8, lw=0.9,
                    label=label, color="#55a868" if key == "SQR" else "#c44e52")
        ax.set_xticks(range(len(fam_tags)))
        ax.set_xticklabels([t[1:] for t in fam_tags], fontsize=6.5)
        ax.set_xlabel(xlabel, labelpad=1)
        ax.set_ylim(0, 1.05)
        ax.set_title(title, pad=2)
        ax.grid(axis="y", alpha=0.3)
        if col == 0:
            ax.set_ylabel("ratio")
        ax.legend(frameon=False, fontsize=5.5, ncol=2, loc="lower left",
                  handlelength=1.2, columnspacing=0.7, borderpad=0.1)
    # Only the top row needs the method legend; it is kept in a separate band.
    handles, labels = axes_top[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.5, 1.01),
               ncol=len(meths), frameon=False, fontsize=6.5,
               handlelength=1.4, columnspacing=0.9)
    fig.subplots_adjust(top=0.82, bottom=0.16, left=0.08, right=0.995)
    _save(fig, "fig_robustness")


def fig_overhead(rows):
    keys = ["direct", "passthrough", "none", "proposed"]
    keys = [k for k in keys if any(r["method"] == k and r["scenario"] == "OH1"
                                   for r in rows)]
    if not keys:
        return
    th = []
    for k in keys:
        v = [r["legit_goodput"] for r in rows
             if r["method"] == k and r["scenario"] == "OH1"]
        th.append(sum(v) / len(v) if v else 0.0)
    base = th[0] if th and th[0] > 0 else None
    p50 = []
    for k in keys:
        v = [r["P50"] for r in rows if r["method"] == k and r["scenario"] == "OH1"]
        p50.append(sum(v) / len(v) if v else 0.0)
    lbl = {"direct": "DBMS\nonly", "passthrough": "+proxy",
           "none": "+features", "proposed": "+risk\n+ sched."}
    fig, axes = plt.subplots(1, 2, figsize=(4.6, 1.74))
    cols = ["#8c8c8c", "#4c72b0", "#dd8452", "#55a868"]
    axes[0].bar([lbl.get(k, k) for k in keys], th,
                color=[cols[keys.index(k)] if k in cols else "#4c72b0" for k in keys],
                linewidth=0)
    axes[0].set_ylabel("goodput (q/s)")
    axes[0].set_title("(a) throughput")
    if base:
        for i, v in enumerate(th):
            axes[0].text(i, v, "%.1f%%" % (100.0 * (1 - v / base)) if i else "",
                         ha="center", va="bottom", fontsize=6)
    axes[1].bar([lbl.get(k, k) for k in keys], p50, color="#dd8452", linewidth=0)
    axes[1].set_ylabel("P50 latency (ms)")
    axes[1].set_title("(b) latency")
    fig.subplots_adjust(top=0.86, bottom=0.20, left=0.09, right=0.99, wspace=0.30)
    _save(fig, "fig_overhead")


def fig_scatter_cost(rows):
    """Estimated cost vs observed latency for every template (RQ1)."""
    p = os.path.join(RES, "template_probe.json")
    if not os.path.exists(p):
        return
    d = json.load(open(p))
    fig, ax = plt.subplots(figsize=(3.1, 1.95))
    for pool, col, mk in (("oltp", "#4c72b0", "o"), ("olap", "#c44e52", "s")):
        xs = [r["cost"] for r in d if r["pool"] == pool]
        ys = [r["lat_ms"] for r in d if r["pool"] == pool]
        ax.scatter(xs, ys, s=15, c=col, marker=mk, label=pool.upper(),
                   linewidths=0)
    for pool, col, mk in (("atk_low_cost", "#55a868", "^"),
                          ("atk_high_cost", "#8172b3", "^"),
                          ("atk_slow_flood", "#c44e52", "^"),
                          ("atk_semantic_repeat", "#8c8c8c", "^")):
        xs = [r["cost"] for r in d if r["pool"] == pool]
        ys = [r["lat_ms"] for r in d if r["pool"] == pool]
        if xs:
            ax.scatter(xs, ys, s=15, c=col, marker=mk,
                       label=pool.replace("atk_", "atk. "), linewidths=0)
    ax.set_yscale("log")
    ax.set_xlabel("composite cost score")
    ax.set_ylabel("observed latency (ms)")
    # Single column, tucked into the empty top-left corner: a two-column legend
    # puts its right half on top of the OLAP cluster.
    ax.legend(frameon=False, fontsize=5.5, ncol=1, loc="upper left",
              handletextpad=0.4, labelspacing=0.22)
    fig.subplots_adjust(left=0.17, right=0.99, top=0.975, bottom=0.15)
    _save(fig, "fig_cost_scatter")


def main():
    rows = load_summary()
    if not rows:
        print("no rows in summary.csv")
        return
    fig_quality_fairness(rows)
    fig_robustness(rows)
    fig_overhead(rows)
    fig_scatter_cost(rows)
    # fig_timeseries is kept available but is no longer part of the paper: the
    # mechanism it illustrated is now reported in the prose, and the page budget
    # goes to the per-scenario comparison instead.
    for sc in ("E8_mixed", "E4_lowcost"):
        if any(r["scenario"] == sc and r["method"] == "proposed" for r in rows):
            fig_timeseries(["%s__none" % sc, "%s__proposed" % sc],
                           "fig_timeseries_%s" % sc)
            break


if __name__ == "__main__":
    main()
