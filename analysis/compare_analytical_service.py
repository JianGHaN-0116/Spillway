"""Standardize archived PostgreSQL analytical outcomes to a common template mix."""

import csv
from collections import defaultdict
from pathlib import Path
from statistics import mean

from aggregate import load_run


ROOT = Path(__file__).resolve().parents[1]
POLICIES = ("cost", "cost_fair_revision", "cost_rate_revision",
            "cost_anomaly_revision", "proposed")
SCENARIOS = ("E4_lowcost", "E5_highcost")
DEADLINES_MS = (5000, 10000, 20000, 40000)


def analytical_requests(run):
    records = load_run(run)
    start = min(r["t_send"] for r in records)
    templates = defaultdict(list)
    strata = defaultdict(list)
    for r in records:
        if (start + 30 <= r["t_send"] <= start + 90
                and not r["atk"] and r["tpl"].startswith("olap_")):
            latency = r["e2e_ms"] if r["status"] == "ok" else float("inf")
            templates[r["tpl"]].append(latency)
            third = min(2, int((r["t_send"] - start - 30) / 20))
            strata[r["tpl"], third].append(latency)
    return templates, strata


def fraction(values, limit):
    return sum(value <= limit for value in values) / len(values)


def main():
    with (ROOT / "results" / "summary.csv").open(newline="") as stream:
        archive = {row["run"]: row for row in csv.DictReader(stream)}
    output = []
    for scenario in SCENARIOS:
        runs = {p: f"{scenario}__{p}" for p in POLICIES}
        measurements, phases = {}, {}
        for policy, run in runs.items():
            measurements[policy], phases[policy] = analytical_requests(run)
        shared = sorted(set.intersection(*(set(data) for data in measurements.values())))
        shared_phases = sorted(set.intersection(*(set(data) for data in phases.values())))
        if not shared or not shared_phases:
            raise ValueError(f"{scenario}: no shared analytical strata")
        for policy, templates in measurements.items():
            all_requests = [value for series in templates.values() for value in series]
            completed = sum(value < float("inf") for value in all_requests)
            original = archive[runs[policy]]
            if (len(all_requests) != int(original["n_costly"])
                    or abs(completed / len(all_requests) - float(original["costly_SQR"])) > 1e-10):
                raise ValueError(f"{runs[policy]} disagrees with the revision summary")
            result = dict(scenario=scenario, policy=policy, run=runs[policy],
                          common_templates=len(shared), arrivals=len(all_requests),
                          arrivals_on_common_templates=sum(len(templates[t]) for t in shared),
                          common_template_phases=len(shared_phases),
                          arrivals_on_common_phases=sum(len(phases[policy][key])
                                                        for key in shared_phases),
                          equal_weight_sqr=mean(
                              sum(v < float("inf") for v in templates[t]) / len(templates[t])
                              for t in shared))
            for deadline in DEADLINES_MS:
                result[f"equal_weight_within_{deadline // 1000}s"] = mean(
                    fraction(templates[t], deadline) for t in shared)
                result[f"phase_adjusted_within_{deadline // 1000}s"] = mean(
                    fraction(phases[policy][key], deadline) for key in shared_phases)
            output.append(result)
    with (ROOT / "results" / "analytical_service_comparison.csv").open(
            "w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(output[0]))
        writer.writeheader()
        writer.writerows(output)


if __name__ == "__main__":
    main()
