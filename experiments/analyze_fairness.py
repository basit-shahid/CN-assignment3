"""Summarize per-client SAVE success and Jain fairness for one E6 run.

The manifest lists every expected student, including clients that produced no
latency rows. The latency CSV files are written by loadgen.cohort or launcher.
"""

import argparse
import csv
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path


def percentile(values, fraction):
    """Return the nearest-rank percentile, or None for an empty list."""
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(fraction * len(ordered)) - 1)
    return ordered[index]


def jain_index(values):
    """Return Jain's fairness index, or None when every value is zero."""
    total = sum(values)
    squares = sum(value * value for value in values)
    if not values or squares == 0:
        return None
    return (total * total) / (len(values) * squares)


def load_manifest(path):
    """Read student_id,group rows and retain expected zero-result clients."""
    members = {}
    with Path(path).open(newline="", encoding="utf-8") as source:
        reader = csv.DictReader(source)
        if not reader.fieldnames or not {"student_id", "group"}.issubset(reader.fieldnames):
            raise ValueError("manifest needs student_id and group columns")
        for row in reader:
            student_id = (row.get("student_id") or "").strip()
            group = (row.get("group") or "").strip()
            if not student_id or not group:
                raise ValueError("manifest student_id and group cannot be empty")
            if student_id in members:
                raise ValueError("duplicate student_id in manifest: {}".format(student_id))
            members[student_id] = group
    if not members:
        raise ValueError("manifest has no student rows")
    return members


def load_save_records(paths, members):
    """Count acknowledged and failed SAVE replies and retain ACK latencies."""
    records = {student_id: {"acknowledged_saves": 0,
                            "failed_save_responses": 0,
                            "save_ack_latency_ms": []}
               for student_id in members}
    for path in paths:
        with Path(path).open(newline="", encoding="utf-8") as source:
            reader = csv.DictReader(source)
            required = {"student_id", "operation", "response_type", "latency_ms"}
            if not reader.fieldnames or not required.issubset(reader.fieldnames):
                raise ValueError("{} lacks required latency CSV columns".format(path))
            for row in reader:
                if row.get("operation") != "SAVE":
                    continue
                student_id = row.get("student_id", "")
                if student_id not in records:
                    raise ValueError("SAVE row absent from manifest: {}".format(student_id))
                if row.get("response_type") == "ACK":
                    try:
                        latency = float(row["latency_ms"])
                    except (TypeError, ValueError):
                        raise ValueError("invalid SAVE latency for {}".format(student_id))
                    if not math.isfinite(latency) or latency < 0:
                        raise ValueError("SAVE latency must be finite and nonnegative")
                    records[student_id]["acknowledged_saves"] += 1
                    records[student_id]["save_ack_latency_ms"].append(latency)
                else:
                    records[student_id]["failed_save_responses"] += 1
    return records


def summarize(manifest, records):
    """Build per-client and per-path-group fairness summaries."""
    grouped = defaultdict(list)
    clients = []
    for student_id, group in manifest.items():
        record = records[student_id]
        latencies = record["save_ack_latency_ms"]
        saves = record["acknowledged_saves"]
        grouped[group].append(saves)
        clients.append({
            "student_id": student_id,
            "group": group,
            "acknowledged_saves": saves,
            "failed_save_responses": record["failed_save_responses"],
            "mean_save_ack_latency_ms": (
                statistics.fmean(latencies) if latencies else None
            ),
            "p95_save_ack_latency_ms": percentile(latencies, 0.95),
            "max_save_ack_latency_ms": max(latencies) if latencies else None,
        })
    groups = {}
    for group, counts in sorted(grouped.items()):
        groups[group] = {
            "clients": len(counts),
            "acknowledged_saves_total": sum(counts),
            "acknowledged_saves_per_client_mean": statistics.fmean(counts),
            "jain_fairness_index": jain_index(counts),
        }
    counts = [row["acknowledged_saves"] for row in clients]
    return {
        "metric": "acknowledged SAVE replies per expected student",
        "interpretation": (
            "Compare only runs with the same session duration and save schedule. "
            "Jain index is computed over per-client acknowledged SAVE counts."
        ),
        "expected_clients": len(clients),
        "overall_jain_fairness_index": jain_index(counts),
        "groups": groups,
        "clients": clients,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path,
                        help="CSV with student_id,group for all expected clients")
    parser.add_argument("--latencies", required=True, nargs="+", type=Path,
                        help="one or more worker latency CSVs from the same run")
    parser.add_argument("--output", type=Path,
                        help="write JSON summary here (default: stdout)")
    args = parser.parse_args()
    manifest = load_manifest(args.manifest)
    records = load_save_records(args.latencies, manifest)
    result = summarize(manifest, records)
    rendered = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")


if __name__ == "__main__":
    main()
