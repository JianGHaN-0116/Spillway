#!/usr/bin/env python3
"""Check that the result bundle covers every claim made by the paper.

The checker is intentionally strict about scenario coverage but does not
invent missing results. Run it before regenerating tables and headline
macros; use ``--strict`` in a release/CI job.
"""
import argparse
import csv
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_CANDIDATES = [os.path.abspath(os.path.join(HERE, "..")),
               os.path.abspath(os.path.join(HERE, "..", ".."))]
_DEFAULT_ROOT = next((p for p in _CANDIDATES if os.path.isdir(
    os.path.join(p, "paper")) and os.path.isdir(os.path.join(p, "results"))),
    _CANDIDATES[-1])
ROOT = os.path.abspath(os.environ.get("DASFAA_ROOT", _DEFAULT_ROOT))
RESULTS = os.path.join(ROOT, "results")

EXPECTED_SCENARIOS = {
    "E1_oltp", "E2_olap", "E3_burst", "E4_lowcost", "E5_highcost",
    "E6_slow", "E7_repeat", "E8_mixed", "E9_burst_atk", "E10_adaptive",
    "E14_low_slow",
}
EXPECTED_METHODS = {"none", "qps", "anomaly", "autoencoder", "cost", "proposed"}
# E1/E2 are attack-free controls and were intentionally run with only the
# undefended and proposed pipelines.  E3 is a legitimate burst control and
# uses the methods that were meaningful for that driver.  Full baseline
# coverage is required for the attack scenarios E4--E10.
REQUIRED_METHODS = {
    "E1_oltp": {"none", "proposed"},
    "E2_olap": {"none", "proposed"},
    "E3_burst": {"none", "qps", "anomaly", "proposed"},
    **{s: EXPECTED_METHODS for s in (
        "E4_lowcost", "E5_highcost", "E6_slow", "E7_repeat",
        "E8_mixed", "E9_burst_atk", "E10_adaptive")},
    "E14_low_slow": {"none", "qps", "cost_rate", "cost_fair",
                      "cost_anomaly", "proposed_full"},
}


def read_rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def split_run(name):
    scenario, _, method = name.partition("__")
    # Revision low-and-slow cells use ``method_u200_r2``.  Remove the
    # compound population/rate suffix before the generic seed/tag suffix;
    # otherwise the first regex leaves ``method_u200`` behind.
    method = re.sub(r"_u\d+_r\d+$", "", method)
    method = re.sub(r"_(?:s\d{2}|r\d+|q\d+|t\d+|w\d+|my|revision)$", "", method)
    return scenario, method


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--strict", action="store_true",
                    help="exit non-zero when expected artifacts are missing")
    ap.add_argument("--write-manifest", action="store_true",
                    help="write results/audit_manifest.json")
    args = ap.parse_args()

    summary = os.path.join(RESULTS, "summary.csv")
    rows = read_rows(summary) if os.path.exists(summary) else []
    coverage = {}
    for row in rows:
        sc, method = split_run(row.get("run", ""))
        coverage.setdefault(sc, set()).add(method)

    missing_scenarios = sorted(EXPECTED_SCENARIOS - set(coverage))
    missing_methods = {
        sc: sorted(REQUIRED_METHODS.get(sc, EXPECTED_METHODS)
                   - coverage.get(sc, set()))
        for sc in sorted(EXPECTED_SCENARIOS)
        if REQUIRED_METHODS.get(sc, EXPECTED_METHODS) - coverage.get(sc, set())
    }
    artifacts = {
        "summary.csv": os.path.exists(summary),
        "raw_directory": os.path.isdir(os.path.join(RESULTS, "raw")),
        "models/calib.pkl": os.path.exists(os.path.join(ROOT, "models", "calib.pkl")),
        "models/calib_ae.pkl": os.path.exists(os.path.join(ROOT, "models", "calib_ae.pkl")),
        "summary_mysql.csv": os.path.exists(os.path.join(RESULTS, "summary_mysql.csv")),
    }
    report = {
        "root": ROOT,
        "summary_rows": len(rows),
        "scenario_methods": {k: sorted(v) for k, v in sorted(coverage.items())},
        "missing_scenarios": missing_scenarios,
        "missing_methods": missing_methods,
        "artifacts": artifacts,
    }
    print(json.dumps(report, indent=2, sort_keys=True))
    if args.write_manifest:
        with open(os.path.join(RESULTS, "audit_manifest.json"), "w",
                  encoding="utf-8") as f:
            json.dump(report, f, indent=2, sort_keys=True)

    failed = bool(missing_scenarios or missing_methods or not artifacts["summary.csv"])
    return 1 if args.strict and failed else 0


if __name__ == "__main__":
    sys.exit(main())
