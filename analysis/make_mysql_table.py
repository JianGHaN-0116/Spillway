#!/usr/bin/env python3
"""Emit the cross-engine (MySQL) table of the paper from summary_mysql.csv.

Kept apart from make_tables.py so that the PostgreSQL tables can be
regenerated without a MySQL summary present, and vice versa: the portability
study is a separate artefact, not part of the main result matrix.
"""
import csv
import os

RES = "/root/dasfaa/results"
PAPER = "/root/dasfaa/paper"
SRC = os.path.join(RES, "summary_mysql.csv")

ORDER = ["none", "qps", "cost", "proposed"]
LABEL = {"none": "No defence", "qps": "QPS limit", "cost": "Cost-aware",
         "proposed": "\\sys"}
SCEN = [("E4_lowcost", "E4 low-cost flood"),
        ("E5_highcost", "E5 high-cost flood")]


def load():
    rows = {}
    with open(SRC) as f:
        for r in csv.DictReader(f):
            for k in list(r):
                try:
                    r[k] = float(r[k])
                except (TypeError, ValueError):
                    pass
            sc, _, meth = r["run"].partition("__")
            if meth.endswith("_my"):
                meth = meth[:-3]
            rows[(sc, meth)] = r
    return rows


def fmt(v, nd=3):
    return "--" if v is None else ("%.*f" % (nd, v))


def ms(v):
    if v is None:
        return "--"
    return ("%.1f\\,s" % (v / 1000.0)) if v >= 1000 else ("%.0f\\,ms" % v)


def bold(s, on):
    return ("\\textbf{%s}" % s) if on else s


def main():
    rows = load()
    out = ["\\begin{table}[t]", "\\centering",
           "\\caption{Cross-engine check (MySQL~8.0.46): the same proxy, cost "
           "model, risk engine, scheduler and workload driver, re-run against a "
           "second planner.  Only the engine adapter and the calibration "
           "differ.  E4 is the 2\\,500\\,q/s low-cost flood, E5 the high-cost "
           "flood.}\\label{tab:mysql}",
           "\\setlength{\\tabcolsep}{3pt}", "\\small",
           "\\begin{tabular}{llrrrr}", "\\hline",
           "Scenario & Method & SQR & FPR & DR & legit.\\ P99 \\\\", "\\hline"]
    for sc, name in SCEN:
        first = True
        for m in ORDER:
            r = rows.get((sc, m))
            if not r:
                continue
            on = (m == "proposed")
            lead = ("\\multirow{%d}{*}{%s}" % (len(ORDER), name)) if first else ""
            out.append("%s & %s & %s & %s & %s & %s \\\\" % (
                lead, bold(LABEL[m], on), bold(fmt(r["SQR"]), on),
                bold(fmt(r["FPR"]), on), bold(fmt(r["DR"]), on),
                bold(ms(r["P99"]), on)))
            first = False
        out.append("\\hline")
    out += ["\\end{tabular}", "\\end{table}"]
    with open(os.path.join(PAPER, "tables_mysql.tex"), "w") as f:
        f.write("\n".join(out) + "\n")
    print("wrote", os.path.join(PAPER, "tables_mysql.tex"))


if __name__ == "__main__":
    main()
