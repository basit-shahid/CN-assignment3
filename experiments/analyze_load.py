"""Summarize repeated load_measure runs with Student-t 95% confidence intervals."""

import argparse
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path


# Two-sided 95% t critical values for degrees of freedom 1 through 29.
T95 = (None, 12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306,
       2.262, 2.228, 2.201, 2.179, 2.160, 2.145, 2.131, 2.120, 2.110,
       2.101, 2.093, 2.086, 2.080, 2.074, 2.069, 2.064, 2.060, 2.056,
       2.052, 2.048, 2.045, 2.042)


def interval(values):
    mean = statistics.fmean(values)
    if len(values) < 2:
        return {"mean": mean, "ci95_low": None, "ci95_high": None,
                "n": len(values), "note": "need at least 2 repetitions for CI"}
    df = len(values) - 1
    critical = T95[df] if df < len(T95) else 1.96
    half = critical * statistics.stdev(values) / math.sqrt(len(values))
    lower = mean - half
    if min(values) >= 0:
        lower = max(0.0, lower)
    return {"mean": mean, "ci95_low": lower, "ci95_high": mean + half,
            "n": len(values)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=Path,
                        help="index.json written by experiments.load_measure")
    parser.add_argument("--output", type=Path, help="write JSON summary (default: stdout)")
    args = parser.parse_args()
    runs = json.loads(args.index.read_text(encoding="utf-8"))
    groups = defaultdict(list)
    for run in runs:
        key = (run["model"], run["clients"], run["ramp_seconds"],
               run["saves_per_client"], run["max_inflight_clients"],
               run.get("exam_duration_seconds", 7200),
               run.get("submit_before_deadline_seconds", 0),
               run.get("save_interval_seconds", 0), run.get("disconnect_rate", 0),
               run.get("source_ip_count", 1), run.get("workload", "exam"),
               run.get("heartbeat_interval_seconds", 5),
               run.get("listen_backlog", 128),
               run.get("tcp_nodelay", True), run.get("tcp_keepalive", True),
               run.get("send_buffer_bytes_requested"),
               run.get("receive_buffer_bytes_requested"),
               run.get("read_timeout_seconds", 10),
               run.get("keepalive_idle_seconds", 60),
               run.get("keepalive_interval_seconds", 15),
               run.get("keepalive_count", 3))
        groups[key].append(run)

    summaries = []
    for key, repetitions in sorted(
            groups.items(),
            key=lambda item: tuple(-1 if value is None else value
                                   for value in item[0])):
        def ci(path):
            values = []
            for run in repetitions:
                item = run
                for field in path:
                    if not isinstance(item, dict) or field not in item:
                        item = None
                        break
                    item = item[field]
                if item is not None:
                    values.append(float(item))
            return interval(values) if values else None

        operations = sorted({operation for run in repetitions
                             for operation in run.get("operation_latency_ms", {})})
        summaries.append({
            "model": key[0], "clients": key[1], "ramp_seconds": key[2],
            "saves_per_client": key[3], "max_inflight_clients": key[4],
            "exam_duration_seconds": key[5],
            "submit_before_deadline_seconds": key[6],
            "save_interval_seconds": key[7], "disconnect_rate": key[8],
            "source_ip_count": key[9],
            "workload": key[10],
            "heartbeat_interval_seconds": key[11],
            "listen_backlog": key[12],
            "tcp_nodelay": key[13], "tcp_keepalive": key[14],
            "send_buffer_bytes_requested": key[15],
            "receive_buffer_bytes_requested": key[16],
            "read_timeout_seconds": key[17],
            "keepalive_idle_seconds": key[18],
            "keepalive_interval_seconds": key[19],
            "keepalive_count": key[20],
            "repetitions": len(repetitions),
            "successful_clients_mean": ci(("successful_clients",)),
            "request_rate_per_second": ci(("request_rate_per_second",)),
            "server_cpu_seconds": ci(("server_cpu_seconds",)),
            "peak_server_rss_kb": ci(("peak_server_rss_kb",)),
            "peak_loadgen_rss_kb": ci(("peak_loadgen_rss_kb",)),
            "loadgen_cpu_seconds": ci(("loadgen_cpu_seconds",)),
            "loadgen_cpu_percent_of_one_core": ci(("loadgen_cpu_percent_of_one_core",)),
            "latency_ms_mean": ci(("latency_ms", "mean")),
            "latency_ms_p95": ci(("latency_ms", "p95")),
            "latency_ms_p99": ci(("latency_ms", "p99")),
            "peak_server_fds": ci(("peak_server_fds",)),
            "jain_response": ci(("jain_response",)),
            "operation_latency_ms_p99": {
                operation: ci(("operation_latency_ms", operation, "p99"))
                for operation in operations},
            "operation_latency_ms_p95": {
                operation: ci(("operation_latency_ms", operation, "p95"))
                for operation in operations},
            "at_least_five_repetitions": len(repetitions) >= 5,
        })

    output = {"source": str(args.index), "method": "95% two-sided Student-t interval over repetition-level metrics; lower bound constrained to zero for nonnegative metrics",
              "caution": "Intervals with fewer than five repetitions are pilot-only; intervals summarize one host and workload.",
              "groups": summaries}
    rendered = json.dumps(output, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")


if __name__ == "__main__":
    main()
