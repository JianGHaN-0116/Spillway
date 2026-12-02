#!/usr/bin/env python3
"""Index raw JSONL shards for every run in summary.csv."""
from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CANDIDATES = (HERE.parent, HERE.parent.parent)
DEFAULT_ROOT = next(
    (p for p in CANDIDATES if (p / "results" / "summary.csv").is_file()),
    CANDIDATES[0],
)


def read_runs(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT,
                        help="repository root containing results/")
    args = parser.parse_args()
    root = args.root.resolve()
    results = root / "results"
    raw = results / "raw"
    summary_path = results / "summary.csv"
    primary_path = results / "summary_primary.csv"
    output_path = results / "raw_log_index.csv"
    if not summary_path.is_file() or not raw.is_dir():
        parser.error(f"expected {summary_path} and {raw}/")

    rows = read_runs(summary_path)
    primary = {row["run"] for row in read_runs(primary_path)} if primary_path.is_file() else set()
    names = [row["run"] for row in rows]
    if len(names) != len(set(names)):
        raise ValueError("summary.csv contains duplicate run identifiers")

    missing_primary: list[str] = []
    missing_any: list[str] = []
    fields = ("run", "primary", "shard_count", "raw_bytes", "raw_jsonl_files",
              "meta_json", "status")
    with output_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for run in names:
            shards = sorted(raw.glob(f"{run}.c*.jsonl"))
            meta = raw / f"{run}.meta.json"
            is_primary = run in primary
            if not shards:
                missing_any.append(run)
                if is_primary:
                    missing_primary.append(run)
            writer.writerow({
                "run": run,
                "primary": int(is_primary),
                "shard_count": len(shards),
                "raw_bytes": sum(p.stat().st_size for p in shards),
                "raw_jsonl_files": ";".join(
                    p.relative_to(root).as_posix() for p in shards
                ),
                "meta_json": meta.relative_to(root).as_posix() if meta.is_file() else "",
                "status": "indexed" if shards else "missing",
            })

    print(f"summary_rows={len(rows)} primary_rows={len(primary)} indexed={len(rows)-len(missing_any)} missing={len(missing_any)} primary_missing={len(missing_primary)}")
    print(f"wrote={output_path}")
    if missing_primary:
        print("missing primary runs:", ", ".join(missing_primary), file=sys.stderr)
        return 1
    if missing_any:
        print("missing non-primary runs:", ", ".join(missing_any), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
