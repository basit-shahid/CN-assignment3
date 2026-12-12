"""Aggregate E6 fairness summaries across seeded repetitions with 95% CIs."""

import argparse
import json
from collections import defaultdict
from pathlib import Path

from experiments.analyze_load import interval


def aggregate(paths):
    summaries = [json.loads(Path(path).read_text(encoding="utf-8"))
                 for path in paths]
    if len(summaries) < 2:
        raise ValueError("provide at least two seeded fairness summaries")
    group_names = sorted(summaries[0].get("groups", {}))
    if not group_names or any(set(row.get("groups", {})) != set(group_names)
                              for row in summaries):
        raise ValueError("all repetitions must contain the same path groups")

    result = {
        "repetitions": len(summaries),
        "at_least_five_repetitions": len(summaries) >= 5,
        "method": "Student-t 95% intervals over per-repetition fairness summaries",
        "overall_jain_fairness_index": interval([
            row["overall_jain_fairness_index"] for row in summaries
            if row.get("overall_jain_fairness_index") is not None
        ]),
        "groups": {},
    }
    group_rows = defaultdict(list)
    for summary in summaries:
        clients_by_group = defaultdict(list)
        for client in summary.get("clients", []):
            if client.get("p95_save_ack_latency_ms") is not None:
                clients_by_group[client["group"]].append(
                    client["p95_save_ack_latency_ms"]
                )
        for group in group_names:
            row = summary["groups"][group]
            client_p95s = clients_by_group[group]
            group_rows[group].append({
                "jain_fairness_index": row.get("jain_fairness_index"),
                "acknowledged_saves_per_client_mean": row.get(
                    "acknowledged_saves_per_client_mean"
                ),
                "mean_client_p95_save_ack_latency_ms": (
                    sum(client_p95s) / len(client_p95s) if client_p95s else None
                ),
            })

    for group, runs in group_rows.items():
        result["groups"][group] = {
            "jain_fairness_index": interval([
                row["jain_fairness_index"] for row in runs
                if row["jain_fairness_index"] is not None
            ]),
            "acknowledged_saves_per_client_mean": interval([
                row["acknowledged_saves_per_client_mean"] for row in runs
                if row["acknowledged_saves_per_client_mean"] is not None
            ]),
            "mean_client_p95_save_ack_latency_ms": interval([
                row["mean_client_p95_save_ack_latency_ms"] for row in runs
                if row["mean_client_p95_save_ack_latency_ms"] is not None
            ]),
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summaries", nargs="+", type=Path,
                        help="one fairness.json per independent seed")
    parser.add_argument("--output", type=Path, help="write JSON (default: stdout)")
    args = parser.parse_args()
    try:
        result = aggregate(args.summaries)
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        parser.error(str(exc))
    rendered = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")


if __name__ == "__main__":
    main()
