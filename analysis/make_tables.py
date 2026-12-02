#!/usr/bin/env python3
"""Emit the LaTeX result tables of the paper from results/summary.csv."""
import csv
import json
import os
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_CANDIDATES = [os.path.abspath(os.path.join(HERE, "..")),
               os.path.abspath(os.path.join(HERE, "..", ".."))]
_DEFAULT_ROOT = next((p for p in _CANDIDATES if os.path.isdir(
    os.path.join(p, "paper")) and os.path.isdir(os.path.join(p, "results"))),
    _CANDIDATES[-1])
ROOT = os.path.abspath(os.environ.get("DASFAA_ROOT", _DEFAULT_ROOT))
RES = os.path.join(ROOT, "results")
PAPER = os.path.join(ROOT, "paper")
os.makedirs(PAPER, exist_ok=True)

ORDER = ["none", "qps", "anomaly", "autoencoder", "cost", "proposed"]
LABEL = {
    "none": "No defense", "qps": "QPS limit", "anomaly": "Anomaly (IF)",
    "autoencoder": "Anomaly (AE)", "cost": "Cost-aware", "proposed": "\\textbf{Proposed}",
}
ATTACK_SCEN = ["E4_lowcost", "E5_highcost", "E6_slow", "E7_repeat",
               "E8_mixed", "E9_burst_atk", "E10_adaptive"]
SCEN_LABEL = {
    "E1_oltp": "E1 OLTP only", "E2_olap": "E2 OLAP only", "E3_burst": "E3 burst",
    "E4_lowcost": "E4 low-cost flood", "E5_highcost": "E5 high-cost flood",
    "E6_slow": "E6 slow flood", "E7_repeat": "E7 semantic repetition",
    "E8_mixed": "E8 mixed attack", "E9_burst_atk": "E9 burst + attack",
    "E10_adaptive": "E10 adaptive",
}
ABL = ["proposed", "wo_semantic", "wo_cost", "wo_behavior", "wo_system",
       "wo_feedback"]
ABL_LABEL = {
    "proposed": "\\textbf{Full model}", "wo_semantic": "w/o semantic features",
    "wo_cost": "w/o cost features", "wo_behavior": "w/o behaviour window",
    "wo_system": "w/o system state", "wo_feedback": "w/o feedback control",
}


def load():
    rows = []
    with open(os.path.join(RES, "summary.csv")) as f:
        for r in csv.DictReader(f):
            for k in list(r):
                try:
                    r[k] = float(r[k])
                except (TypeError, ValueError):
                    pass
            sc, _, rest = r["run"].partition("__")
            import re
            m = re.match(r"^(.*?)_([a-z]\d{2,4})$", rest)
            meth, tag = (m.group(1), m.group(2)) if m else (rest, "")
            r["scenario"], r["method"], r["tag"] = sc, meth, tag
            rows.append(r)
    return rows


def get(rows, sc, meth, key, default=None):
    v = [r[key] for r in rows if r["scenario"] == sc and r["method"] == meth
         and not r["tag"]]
    return v[0] if v else default


def getrow(rows, sc, meth):
    v = [r for r in rows if r["scenario"] == sc and r["method"] == meth
         and not r["tag"]]
    return v[0] if v else {}


def nz(row, key):
    """False only when a per-class arrival count is present and zero.

    Missing counts (older summaries) are treated as "has traffic" so the
    guard degrades to the previous behaviour instead of blanking every cell.
    """
    if key not in row:
        return True
    return row.get(key) not in (None, 0, 0.0)


def fmt(v, nd=3, pct=False):
    if v is None:
        return "--"
    if pct:
        return "%.1f" % (100.0 * v)
    return ("%%.%df" % nd) % v


def short_scen(s):
    """E8_mixed -> E8; the full names are spelled out in Table 1."""
    return SCEN_LABEL.get(s, s).split(" ")[0]


def ms(v):
    if v is None:
        return "--"
    if v >= 10000:
        return "%.1fs" % (v / 1000.0)
    return "%.0f" % v


def table(rows, scen, meths, cols, caption, label, colsep="2.5pt",
          shrink=False, font="\\scriptsize"):
    """cols: list of (header, key, formatter).

    Each formatter is called as ``f(value, ctx)`` where ``ctx`` carries the
    scenario, method and the full summary row, so a column can suppress a cell
    when the relevant traffic class was never exercised.

    A per-scenario table has ``len(meths) * len(cols)`` data columns.  With six
    baselines that is only inside the LNCS text block (~347 pt) when ``cols``
    holds two metrics; the previous revision carried three and hid the overflow
    behind ``\\resizebox``, which printed the numbers at ~4.5 pt.  The tables
    are therefore built two metrics wide and set at their natural size.
    """
    out = []
    out.append("\\begin{table}[t]")
    out.append("\\centering")
    out.append("\\caption{%s}\\label{%s}" % (caption, label))
    out.append("\\setlength{\\tabcolsep}{%s}" % colsep)
    out.append(font)
    colspec = "l" + "|" + "|".join(["c" * len(cols)] * len(meths))
    if shrink:
        out.append("\\resizebox{\\textwidth}{!}{%")
    out.append("\\begin{tabular}{%s}" % colspec)
    hdr = ["Scenario"]
    for m in meths:
        hdr.append("\\multicolumn{%d}{c|}{%s}" % (len(cols), LABEL.get(m, m)))
    out.append(" & ".join(hdr) + " \\\\")
    out.append(" & ".join([""] + [c[0] for c in cols] * len(meths)) + " \\\\")
    out.append("\\hline")
    for s in scen:
        cells = [SCEN_LABEL.get(s, s)]
        for m in meths:
            ctx = {"scenario": s, "method": m, "row": getrow(rows, s, m)}
            for _, key, f in cols:
                cells.append(f(get(rows, s, m, key), ctx))
        out.append(" & ".join(cells) + " \\\\")
    out.append("\\hline")
    out.append("\\end{tabular}" + ("}" if shrink else ""))
    out.append("\\end{table}")
    return "\n".join(out)


def main():
    rows = load()
    meths = [m for m in ORDER if any(r["method"] == m for r in rows)]
    scen = [s for s in ATTACK_SCEN if any(r["scenario"] == s for r in rows)]
    if not scen:
        scen = sorted({r["scenario"] for r in rows})
    parts = []

    # The detection table (DR/FPR per method per scenario) is not emitted:
    # panels (a) and (b) of the comparison figure plot exactly those two
    # quantities for every scenario and method, and the prose quotes the
    # per-scenario values wherever they carry an argument.
    if False:
        parts.append(table(
            rows, scen, meths,
            [("DR", "DR", lambda v, c: fmt(v, 2)),
             ("FPR", "FPR", lambda v, c: fmt(v, 3))],
            "Attack mitigation (DR) and false positives (FPR) under the seven "
            "attack scenarios.",
            "tab:detection"))

    # The QoS table (SQR + P99) is deliberately not emitted: every one of its
    # numbers is already plotted in panels (c) and (d) of the detection figure,
    # and the page budget is better spent on the figures themselves.  The
    # headline SQR/P99 values are quoted in the RQ3 prose instead.

    def cls_fmt(guard):
        def f(v, c):
            return fmt(v, 3) if nz(c["row"], guard) else "--"
        return f

    def cls_ms(guard):
        def f(v, c):
            return ms(v) if nz(c["row"], guard) else "--"
        return f

    parts.append(table(
        rows, scen, meths,
        [("$lo$", "cheap_SQR", cls_fmt("n_cheap")),
         ("$hi$", "costly_SQR", cls_fmt("n_costly"))],
        "Cost fairness: success ratio of the low-cost ($lo$, OLTP) and "
        "high-cost ($hi$, analytical) legitimate classes.  A cost-blind defence "
        "prefers cheap queries; E9 has no $hi$.  Seed spread $\\le$0.02 (DR), "
        "0.09 ($hi$).",
        "tab:fairness", colsep="2pt"))

    # ---- ablation ----
    # `proposed` is both the full model and a member of ABL, so it has runs in
    # every scenario while each `wo_*` variant only ran in the ablation
    # scenarios.  Averaging them over different scenario sets would compare
    # incomparable numbers (the attack-free scenarios drag DR down to 0), so
    # restrict every variant to the scenarios where *all* variants were run.
    #
    # The ablation table is deliberately not emitted: its six variants and four
    # metrics are all quoted in the RQ5 prose, so the float would only repeat
    # them and the page budget is better spent on the figures.
    abl_meths = [m for m in ABL
                 if any(r["method"] == m and not r["tag"] for r in rows)]
    scen_sets = [{r["scenario"] for r in rows
                  if r["method"] == m and not r["tag"]} for m in abl_meths]
    common = sorted(set.intersection(*scen_sets)) if scen_sets else []
    abl_rows = []
    if abl_rows and common:
        scen_a = common
        ms_ = [m for m in abl_meths if any(r["method"] == m for r in abl_rows)]
        out = ["\\begin{table}[t]", "\\centering",
               "\\caption{Ablation study (mean over %s).}\\label{tab:ablation}"
               % ", ".join(SCEN_LABEL.get(s, s) for s in scen_a),
               "\\setlength{\\tabcolsep}{5pt}", "\\small",
               "\\begin{tabular}{lcccc}",
               "Variant & DR & FPR & SQR & P99 (ms) \\\\", "\\hline"]
        for m in ms_:
            vals = {}
            for k in ("DR", "FPR", "SQR", "P99"):
                v = [r[k] for r in abl_rows if r["method"] == m]
                vals[k] = sum(v) / len(v) if v else None
            out.append("%s & %s & %s & %s & %s \\\\" % (
                ABL_LABEL.get(m, m), fmt(vals["DR"], 3), fmt(vals["FPR"], 3),
                fmt(vals["SQR"], 3), ms(vals["P99"])))
        out += ["\\hline", "\\end{tabular}", "\\end{table}"]
        parts.append("\n".join(out))

    # ---- overhead ----
    # The overhead table is deliberately not emitted: all four of its rows are
    # already quoted, with the same values, in the RQ7 prose (proxy hop,
    # feature extraction, risk scoring, total, plus the P95 delta), so the
    # float would buy nothing and the page budget is better spent on figures.
    oh = []
    if oh:
        out = ["\\begin{table}[t]", "\\centering",
               "\\caption{Per-query overhead of the pipeline on a pure-OLTP "
               "load below DBMS saturation.  Every configuration reaches the "
               "offered rate, so the pipeline costs no throughput.  The P99 tail "
               "is host-level scheduling jitter, visible even in the DBMS-only "
               "row.}\\label{tab:overhead}",
               "\\setlength{\\tabcolsep}{5pt}", "\\small",
               "\\begin{tabular}{lcccc}",
               "Configuration & goodput (q/s) & P50 (ms) & P95 (ms) & P99 (ms) \\\\",
               "\\hline"]
        names = {"direct": "DBMS only (no proxy)",
                 "passthrough": "+ proxy passthrough",
                 "none": "+ feature extraction",
                 "proposed": "+ risk scoring and scheduling"}
        for m in ("direct", "passthrough", "none", "proposed"):
            v = [r for r in oh if r["method"] == m]
            if not v:
                continue
            v = v[0]
            out.append("%s & %s & %s & %s & %s \\\\" % (
                names[m], fmt(v["legit_goodput"], 0), fmt(v["P50"], 2),
                fmt(v["P95"], 2), fmt(v["P99"], 2)))
        out += ["\\hline", "\\end{tabular}", "\\end{table}"]
        parts.append("\n".join(out))

    # ---- seed repeatability ----
    # Reported in the text and in the caption of Table fairness rather than as
    # its own float: the table cost a page third and the numbers are three, so
    # the space is better spent on legible figures.
    HEAD = ("E8_mixed", "E4_lowcost")
    groups = {}
    for r in rows:
        if r["scenario"] not in HEAD:
            continue
        tg = r["tag"] if isinstance(r["tag"], str) else ""
        if tg and not re.match(r"^s\d{2}$", tg):
            continue
        if r["method"] not in ORDER:
            continue
        groups.setdefault((r["scenario"], r["method"]), []).append(r)
    if any(len(v) > 1 for v in groups.values()):
        print("make_tables: repeatability over %d seed groups (text only)"
              % len(groups))

    # ---- workload characterisation ----
    # Not emitted as a float: the per-class cost and latency ranges it would
    # list are quoted in the RQ1 and setup prose, so the table would only repeat
    # them, and the page budget is spent on the churn limitation instead.
    pj = os.path.join(RES, "template_probe.json")
    if os.path.exists(pj) and False:
        d = json.load(open(pj))
        groups = {}
        for r in d:
            groups.setdefault(r["pool"], []).append(r)
        out = ["\\begin{table}[t]", "\\centering",
               "\\caption{Workload characterisation: planner-estimated cost "
               "and standalone execution time per query class.}\\label{tab:workload}",
               "\\setlength{\\tabcolsep}{5pt}", "\\small",
               "\\begin{tabular}{lcccc}",
               "Class & \\#templates & cost score & standalone latency & role \\\\",
               "\\hline"]
        roles = {
            "oltp": "legitimate OLTP", "olap": "legitimate OLAP",
            "atk_low_cost": "attack A", "atk_high_cost": "attack B",
            "atk_semantic_repeat": "attack C", "atk_slow_flood": "attack D",
            "atk_adaptive": "attack F (legit mix)"}
        for k in ("oltp", "olap", "atk_low_cost", "atk_high_cost",
                  "atk_semantic_repeat", "atk_slow_flood"):
            g = groups.get(k, [])
            if not g:
                continue
            c = sum(x["cost"] for x in g) / len(g)
            l = sum(x["lat_ms"] for x in g) / len(g)
            out.append("%s & %d & %.1f--%.1f & %s & %s \\\\" % (
                k.replace("_", "\\_"), len(g),
                min(x["cost"] for x in g), max(x["cost"] for x in g),
                ("%.1f ms" % l) if l < 10 else
                ("%.0f ms" % l) if l < 1000 else ("%.1f s" % (l / 1000)),
                roles.get(k, "")))
        # Attack F issues the legitimate template mix (twelve transactional
        # plus three analytical templates), so its row is derived from those
        # probe groups rather than from a class of its own.
        g = list(groups.get("oltp", [])) + list(groups.get("olap", []))[:3]
        if g:
            lo_l = min(x["lat_ms"] for x in g)
            hi_l = max(x["lat_ms"] for x in g)
            out.append("%s & %d & %.1f--%.1f & %s & %s \\\\" % (
                "atk\\_adaptive", len(g),
                min(x["cost"] for x in g), max(x["cost"] for x in g),
                ("%.1f ms--%.1f s" % (lo_l, hi_l / 1000.0)) if hi_l > 1000
                else ("%.1f--%.0f ms" % (lo_l, hi_l)),
                roles.get("atk_adaptive", "")))
        out += ["\\hline", "\\end{tabular}", "\\end{table}"]
        parts.append("\n".join(out))

    with open(os.path.join(PAPER, "tables.tex"), "w") as f:
        f.write("\n\n".join(parts) + "\n")
    print("wrote", os.path.join(PAPER, "tables.tex"),
          len(parts), "tables")


if __name__ == "__main__":
    main()
