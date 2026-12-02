#!/usr/bin/env python3
"""Turn the raw per-query logs of one run into the paper's metrics."""
import glob
import json
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_CANDIDATES = [os.path.abspath(os.path.join(HERE, "..")),
               os.path.abspath(os.path.join(HERE, "..", ".."))]
_DEFAULT_ROOT = next((p for p in _CANDIDATES if os.path.isdir(
    os.path.join(p, "paper")) and os.path.isdir(os.path.join(p, "results"))),
    _CANDIDATES[-1])
ROOT = os.path.abspath(os.environ.get("DASFAA_ROOT", _DEFAULT_ROOT))
RAW = os.path.join(ROOT, "results", "raw")
OUT = os.path.join(ROOT, "results")
# The portability study re-uses this aggregator; DASFAA_SUMMARY redirects its
# output so that a MySQL summary cannot overwrite the PostgreSQL one.
OUT_FILE = os.environ.get("DASFAA_SUMMARY", os.path.join(OUT, "summary.csv"))


def pct(vals, p):
    if not vals:
        return 0.0
    v = sorted(vals)
    k = min(len(v) - 1, int(round((p / 100.0) * (len(v) - 1))))
    return v[k]


def load_run(name):
    recs = []
    for f in sorted(glob.glob(os.path.join(RAW, name + ".c*.jsonl"))):
        with open(f) as fh:
            first = fh.readline()
            try:
                meta = json.loads(first).get("meta", {})
            except Exception:
                meta = {}
            for line in fh:
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                r["_tag"] = meta.get("tag", name)
                recs.append(r)
    return recs


def analyze(name, warmup=None, duration=None):
    mp = os.path.join(RAW, "%s.meta.json" % name)
    has_meta = os.path.exists(mp)
    if has_meta and (warmup is None or duration is None):
        meta = json.load(open(mp))
        warmup = meta.get("warmup", 15.0) if warmup is None else warmup
        duration = meta.get("duration", 90.0) if duration is None else duration
    recs = load_run(name)
    if not recs:
        return None
    t0 = min(r["t_send"] for r in recs)
    if warmup is None:
        warmup = 15.0
    if duration is None:
        # The overhead driver launches the workload client directly and does
        # not emit a meta file.  Falling back to the 90 s default would make
        # the measurement window longer than the run and under-report goodput,
        # so derive the window from the observed sending span instead.
        duration = (max(r["t_send"] for r in recs) - t0) if not has_meta else 90.0
    lo, hi = t0 + warmup, t0 + duration
    w = [r for r in recs if lo <= r["t_send"] <= hi]
    if not w:
        return None

    def split(rs):
        ok = [r for r in rs if r["status"] == "ok"]
        rej = [r for r in rs if r["status"] == "rejected"]
        to = [r for r in rs if r["status"] == "timeout"]
        err = [r for r in rs if r["status"] == "error"]
        return ok, rej, to, err

    leg = [r for r in w if not r["atk"]]
    atk = [r for r in w if r["atk"]]
    lok, lrej, lto, lerr = split(leg)
    aok, arej, ato, aerr = split(atk)

    lat_all = [r["e2e_ms"] for r in lok]
    cheap = [r for r in leg if str(r.get("tpl", "")).startswith("oltp_")]
    costly = [r for r in leg if str(r.get("tpl", "")).startswith("olap_")]
    cok, crej, cto, _ = split(cheap)
    eok, erej, eto, _ = split(costly)

    TP, FP = len(arej) + len(ato), len(lrej) + len(lto)
    FN, TN = len(aok), len(lok)
    active_tp, active_fp = len(arej), len(lrej)
    prec = TP / (TP + FP) if (TP + FP) else 0.0
    rec = TP / (TP + FN) if (TP + FN) else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0

    # ---- system metrics from the proxy time series ----
    pj = os.path.join(RAW, "proxy_%s.json" % name)
    cpu = conn = infl = thr = 0.0
    series = []
    if os.path.exists(pj):
        with open(pj) as f:
            d = json.load(f)
        series = d.get("series", [])
        s = [x for x in series if warmup <= x["t"] <= duration]
        if s:
            cpu = statistics.mean(x["cpu"] for x in s)
            conn = statistics.mean(x["active_conn"] for x in s)
            infl = statistics.mean(x["inflight"] for x in s)
            thr = statistics.mean(x["tps"] for x in s)

    span = max(1e-6, hi - lo)
    m = {
        "run": name,
        "n_legit": len(leg), "n_atk": len(atk),
        "legit_ok": len(lok), "legit_rej": len(lrej),
        "legit_to": len(lto), "legit_err": len(lerr),
        "SQR": len(lok) / len(leg) if leg else 0.0,
        "FPR": (len(lrej) + len(lto)) / len(leg) if leg else 0.0,
        "P50": pct(lat_all, 50), "P95": pct(lat_all, 95), "P99": pct(lat_all, 99),
        "mean_lat": statistics.mean(lat_all) if lat_all else 0.0,
        # Per-class arrival counts let the table layer tell "this class had no
        # traffic" apart from "every query of this class was shed" -- the two
        # both yield SQR = 0 but mean very different things.
        "n_cheap": len(cheap), "n_costly": len(costly),
        "cheap_SQR": len(cok) / len(cheap) if cheap else 0.0,
        "cheap_P99": pct([r["e2e_ms"] for r in cok], 99),
        "cheap_mean": statistics.mean([r["e2e_ms"] for r in cok]) if cok else 0.0,
        "costly_SQR": len(eok) / len(costly) if costly else 0.0,
        "costly_P99": pct([r["e2e_ms"] for r in eok], 99),
        "costly_mean": statistics.mean([r["e2e_ms"] for r in eok]) if eok else 0.0,
        # DR/FPR retain the historical all-outcome definition for backward
        # compatibility.  The active/passive columns make clear whether a
        # method rejected traffic or merely let it time out.
        "DR": (len(arej) + len(ato)) / len(atk) if atk else 0.0,
        "active_DR": len(arej) / len(atk) if atk else 0.0,
        "timeout_DR": len(ato) / len(atk) if atk else 0.0,
        "active_FPR": len(lrej) / len(leg) if leg else 0.0,
        "timeout_FPR": len(lto) / len(leg) if leg else 0.0,
        "active_precision": (active_tp / (active_tp + active_fp)
                             if active_tp + active_fp else 0.0),
        "active_recall": len(arej) / len(atk) if atk else 0.0,
        "precision": prec, "recall": rec, "f1": f1,
        "atk_ok": len(aok), "atk_rej": len(arej), "atk_to": len(ato),
        "legit_goodput": len(lok) / span,
        "atk_goodput": len(aok) / span,
        "legit_db_seconds": sum(float(r.get("db_ms", 0.0) or 0.0)
                                for r in lok) / 1000.0 / span,
        "atk_db_seconds": sum(float(r.get("db_ms", 0.0) or 0.0)
                              for r in aok) / 1000.0 / span,
        "cpu": cpu, "conn": conn, "inflight": infl, "db_tps": thr,
    }
    return m


def main():
    names = sys.argv[1:]
    out_file = OUT_FILE
    if names and "DASFAA_SUMMARY" not in os.environ:
        # Calling with explicit run names writes a *partial* table; sending it
        # to summary.csv would silently overwrite the full experiment matrix
        # the paper is built from (this actually happened once).  Ad-hoc
        # inspection goes to a scratch file instead; the full no-arg rebuild
        # and the MySQL redirect (which sets DASFAA_SUMMARY) are unaffected.
        out_file = os.path.join(OUT, "summary_adhoc.csv")
    if not names:
        names = sorted({os.path.basename(f).rsplit(".c", 1)[0]
                        for f in glob.glob(os.path.join(RAW, "*.c*.jsonl"))
                        if "__" in os.path.basename(f)})
    rows = []
    for n in names:
        m = analyze(n)
        if m:
            rows.append(m)
            print("%-34s SQR=%.3f FPR=%.3f P99=%8.1f DR=%.3f F1=%.3f cpu=%.2f"
                  % (n, m["SQR"], m["FPR"], m["P99"], m["DR"], m["f1"], m["cpu"]))
    if rows:
        import csv
        p = out_file
        with open(p, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            for r in rows:
                w.writerow(r)
        print("wrote", p)


if __name__ == "__main__":
    main()
