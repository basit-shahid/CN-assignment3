"""Split a client cohort across multiple Python worker processes."""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

try:
    import resource
except ImportError:  # resource is not available on Windows
    resource = None


def split_clients(total_clients, process_count):
    """Return an even list of per-process client counts."""
    if total_clients < 1 or process_count < 1:
        raise ValueError("client and process counts must both be positive")
    process_count = min(total_clients, process_count)
    base, remainder = divmod(total_clients, process_count)
    return [base + (1 if index < remainder else 0)
            for index in range(process_count)]


def build_worker_command(args, worker_index, client_count, first_arrival_index):
    """Build one child process command with a unique ID prefix and CSV file."""
    worker_name = "worker-{:02d}".format(worker_index)
    student_prefix = args.student_prefix or worker_name
    if args.student_prefix and args.processes > 1:
        student_prefix = "{}-{}".format(student_prefix, worker_name)
    latency_csv = Path(args.latency_dir) / (worker_name + ".csv")
    command = [
        args.python, "-m", "loadgen.cohort",
        "--host", args.host,
        "--port", str(args.port),
        "--count", str(client_count),
        "--concurrency", str(args.concurrency_per_process),
        "--password", args.password,
        "--duration", str(args.duration),
        "--save-interval", str(args.save_interval),
        "--heartbeat-interval", str(args.heartbeat_interval),
        "--ramp-seconds", str(args.ramp_seconds),
        "--disconnect-probability", str(args.disconnect_probability),
        "--seed", str(args.seed),
        "--max-reconnects", str(args.max_reconnects),
        "--think-time", str(args.think_time),
        "--slow-client-probability", str(args.slow_client_probability),
        "--slow-client-delay", str(args.slow_client_delay),
        "--source-ips", args.source_ips,
        "--latency-csv", str(latency_csv),
        "--student-prefix", student_prefix,
        "--arrival-index-start", str(first_arrival_index),
        "--total-arrivals", str(args.total_clients),
        "--cohort-start-at", str(args.cohort_start_at),
    ]
    if args.deadline_spike:
        command.append("--deadline-spike")
    return command


def child_cpu_seconds():
    """Return accumulated CPU seconds for completed child processes, if supported."""
    if resource is None:
        return None
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def main():
    parser = argparse.ArgumentParser(
        description="Run a load cohort across multiple Python processes"
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9000)
    parser.add_argument("--total-clients", type=int, default=20)
    parser.add_argument("--processes", type=int, default=1)
    parser.add_argument("--concurrency-per-process", type=int, default=20)
    parser.add_argument("--password", default="exam-demo")
    parser.add_argument("--duration", type=float, default=60.0)
    parser.add_argument("--save-interval", type=float, default=30.0)
    parser.add_argument("--heartbeat-interval", type=float, default=15.0)
    parser.add_argument("--ramp-seconds", type=float, default=0.0)
    parser.add_argument("--disconnect-probability", type=float, default=0.0)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--max-reconnects", type=int, default=1)
    parser.add_argument("--think-time", type=float, default=0.0)
    parser.add_argument("--slow-client-probability", type=float, default=0.0)
    parser.add_argument("--slow-client-delay", type=float, default=1.0)
    parser.add_argument("--source-ips", default="",
                        help="comma-separated local source IP aliases")
    parser.add_argument("--deadline-spike", action="store_true")
    parser.add_argument("--latency-dir", default="logs/phase5_workers")
    parser.add_argument("--student-prefix",
                        help="optional student ID prefix; multi-process workers add unique suffixes")
    parser.add_argument("--python", default=sys.executable)
    args = parser.parse_args()
    # Give every worker one common monotonic start point so the global ramp and
    # optional shared submission deadline line up across processes.
    args.cohort_start_at = time.monotonic() + 2.0

    counts = split_clients(args.total_clients, args.processes)
    processes = []
    first_arrival_index = 0
    cpu_before = child_cpu_seconds()
    started = time.perf_counter()
    try:
        for worker_index, client_count in enumerate(counts, start=1):
            command = build_worker_command(
                args, worker_index, client_count, first_arrival_index
            )
            processes.append(subprocess.Popen(command))
            first_arrival_index += client_count
        exit_codes = [process.wait() for process in processes]
    except KeyboardInterrupt:
        for process in processes:
            if process.poll() is None:
                process.terminate()
        exit_codes = [process.wait() for process in processes]
    elapsed_seconds = time.perf_counter() - started
    cpu_after = child_cpu_seconds()
    if cpu_before is not None and cpu_after is not None:
        cpu_seconds = max(0.0, cpu_after - cpu_before)
        cpu_percent = (100.0 * cpu_seconds / elapsed_seconds
                       if elapsed_seconds > 0 else 0.0)
        cpu_report = {
            "available": True,
            "method": "resource.RUSAGE_CHILDREN user+system CPU time",
            "cpu_seconds": round(cpu_seconds, 3),
            "average_percent_of_one_core": round(cpu_percent, 1),
        }
    else:
        cpu_report = {
            "available": False,
            "method": "resource module unavailable on this platform",
            "cpu_seconds": None,
            "average_percent_of_one_core": None,
        }

    result = {
        "requested_clients": args.total_clients,
        "worker_processes": len(processes),
        "clients_per_process": counts,
        "exit_codes": exit_codes,
        "elapsed_seconds": round(elapsed_seconds, 3),
        "load_generator_cpu": cpu_report,
        "latency_dir": args.latency_dir,
    }
    print(json.dumps(result, indent=2))
    return 0 if exit_codes and all(code == 0 for code in exit_codes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
