"""Evaluate recorded defensive scores on disjoint runs, without database I/O."""

import csv
import json
from collections import Counter
from pathlib import Path

from reportlab.pdfgen.canvas import Canvas


ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "results" / "raw"
VALIDATION = "E4_lowcost__proposed_s02"
TEST_RUNS = {
    "PostgreSQL": ["E4_lowcost__proposed_s03", "E5_highcost__proposed"],
    "MySQL": ["E4_lowcost__proposed_my", "E5_highcost__proposed_my"],
}
SCORES = {"risk": "GuardSQL risk", "anom": "Isolation Forest"}
GRID = range(0, 10001, 25)


def read_scores(run):
    timing = json.loads((RAW / f"{run}.meta.json").read_text())
    shards = sorted(RAW.glob(f"{run}.c*.jsonl"))
    if len(shards) != 3:
        raise ValueError(f"{run}: expected three recorded components")
    histograms = {score: (Counter(), Counter()) for score in SCORES}
    eligible = [0, 0]
    with shards[0].open() as stream:
        start = json.loads(next(stream))["meta"]["start"]
    for shard in shards:
        with shard.open() as stream:
            next(stream)
            for line in stream:
                request = json.loads(line)
                elapsed = request["t_send"] - start
                if not timing["warmup"] <= elapsed < timing["duration"]:
                    continue
                label = request["atk"]
                eligible[label] += 1
                if request["trust"] < 0 or not all(
                    0 <= request[score] <= 1 for score in SCORES
                ):
                    continue
                for score, by_label in histograms.items():
                    by_label[label][round(10000 * request[score])] += 1
    return histograms, eligible


def sweep(by_label):
    benign, attack = by_label
    negatives, positives = sum(benign.values()), sum(attack.values())
    if min(negatives, positives) == 0:
        raise ValueError("Both classes must have scored requests")
    fp, tp = negatives, positives
    previous = 0
    for threshold in GRID:
        for score in range(previous, threshold):
            fp -= benign[score]
            tp -= attack[score]
        previous = threshold
        tpr, fpr = tp / positives, fp / negatives
        accuracy = (tp + negatives - fp) / (positives + negatives)
        yield {
            "threshold": threshold / 10000,
            "accuracy": accuracy,
            "balanced_accuracy": (tpr + 1 - fpr) / 2,
            "tpr": tpr,
            "fpr": fpr,
            "benign": negatives,
            "attack": positives,
        }


def plot_validation(curve, selected, output):
    figure = Canvas(str(output), pagesize=(380, 116), invariant=True)
    figure.setTitle("Validation accuracy of recorded GuardSQL risk scores")
    left, bottom, width, height = 41, 26, 325, 72
    figure.setFont("Helvetica", 8)
    for fraction in (0, .25, .5, .75, 1):
        y = bottom + height * fraction
        figure.setStrokeColorRGB(.84, .87, .89)
        figure.line(left, y, left + width, y)
        figure.drawRightString(left - 4, y - 2, f"{fraction:.2f}")
    for fraction in (0, .2, .4, .6, .8, 1):
        figure.drawCentredString(left + width * fraction, bottom - 10, f"{fraction:g}")
    figure.drawCentredString(left + width / 2, 3, "Offline decision threshold")
    x = left + width * selected["threshold"]
    figure.setStrokeColorRGB(.42, .42, .42)
    figure.setDash(2, 2)
    figure.line(x, bottom, x, bottom + height)
    figure.setDash()
    for metric, label, color, legend_x in (
        ("accuracy", "Accuracy", "#404040", 48),
        ("balanced_accuracy", "Balanced accuracy", "#006F9C", 133),
    ):
        figure.setStrokeColor(color)
        path = figure.beginPath()
        path.moveTo(left, bottom + height * curve[0][metric])
        for row in curve[1:]:
            path.lineTo(left + width * row["threshold"], bottom + height * row[metric])
        figure.drawPath(path)
        figure.line(legend_x, 108, legend_x + 12, 108)
        figure.drawString(legend_x + 16, 105, label)
    figure.drawRightString(366, 105, f"Selected = {selected['threshold']:.4f}")
    figure.save()


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    validation, eligible = read_scores(VALIDATION)
    curves = {score: list(sweep(hist)) for score, hist in validation.items()}
    selected = {
        score: max(curve, key=lambda row: (row["balanced_accuracy"], -row["fpr"]))
        for score, curve in curves.items()
    }
    output = ROOT / "results"
    write_csv(output / "risk_split_validation.csv", [
        {"run": VALIDATION, "score": score, **row,
         "eligible_benign": eligible[0], "eligible_attack": eligible[1]}
        for score, curve in curves.items() for row in curve
    ])
    rows = []
    for engine, runs in TEST_RUNS.items():
        for run in runs:
            histograms, eligible = read_scores(run)
            for score, hist in histograms.items():
                row = next(row for row in sweep(hist)
                           if row["threshold"] == selected[score]["threshold"])
                rows.append({"engine": engine, "run": run, "score": score, **row,
                             "eligible_benign": eligible[0], "eligible_attack": eligible[1]})
    write_csv(output / "risk_split_test.csv", rows)
    plot_validation(curves["risk"], selected["risk"],
                    ROOT / "paper" / "figures" / "fig_validation_accuracy.pdf")
    print(json.dumps(selected, indent=2))
    for row in rows:
        print(row)


if __name__ == "__main__":
    main()
