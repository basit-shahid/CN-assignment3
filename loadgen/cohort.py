"""Run a bounded cohort of simulated students concurrently."""

import argparse
import asyncio
import csv
import datetime
import json
from pathlib import Path

from loadgen.student import run_student


def write_latency_csv(path, run_id, results, host, port):
    """Append all collected client timing rows after the cohort has finished."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "run_id", "timestamp_utc", "student_id", "host", "port",
        "operation", "seq", "response_type", "latency_ms",
    ]
    needs_header = not path.exists() or path.stat().st_size == 0
    row_count = 0
    with path.open("a", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=fields)
        if needs_header:
            writer.writeheader()
        for result in results:
            for timing in result.get("latencies", []):
                writer.writerow({
                    "run_id": run_id,
                    "timestamp_utc": timing["timestamp_utc"],
                    "student_id": timing["student_id"],
                    "host": host,
                    "port": port,
                    "operation": timing["operation"],
                    "seq": timing["seq"],
                    "response_type": timing["response_type"],
                    "latency_ms": timing["latency_ms"],
                })
                row_count += 1
    return row_count


async def run_cohort(
    host, port, count, max_concurrent, password,
    duration, save_interval, heartbeat_interval, ramp_seconds=0.0,
    disconnect_probability=0.0, seed=1, max_reconnects=1,
    latency_csv="logs/client_latency.csv",
):
    """Start unique student sessions with a cap on simultaneous clients."""
    if count < 1 or max_concurrent < 1:
        raise ValueError("count and max_concurrent must both be positive")
    if ramp_seconds < 0:
        raise ValueError("ramp_seconds must be nonnegative")
    if not 0.0 <= disconnect_probability <= 1.0:
        raise ValueError("disconnect_probability must be between 0 and 1")

    semaphore = asyncio.Semaphore(max_concurrent)
    cohort_started = asyncio.get_running_loop().time()

    async def run_one(index):
        student_id = "cohort-student-{:05d}".format(index)
        if count > 1:
            launch_offset = ramp_seconds * (index - 1) / (count - 1)
        else:
            launch_offset = 0.0
        wait_until = cohort_started + launch_offset
        await asyncio.sleep(max(0.0, wait_until - asyncio.get_running_loop().time()))
        async with semaphore:
            latency_rows = []
            try:
                return await run_student(
                    host, port, student_id, password, duration,
                    save_interval, heartbeat_interval,
                    disconnect_probability=disconnect_probability,
                    seed=seed + index,
                    max_reconnects=max_reconnects,
                    latency_rows=latency_rows,
                )
            except Exception as exc:
                return {
                    "student_id": student_id, "error": str(exc),
                    "latencies": latency_rows,
                }

    results = await asyncio.gather(
        *(run_one(index) for index in range(1, count + 1))
    )
    failures = [result for result in results if "error" in result]
    successes = [result for result in results if "error" not in result]
    run_id = datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y%m%dT%H%M%S.%fZ"
    )
    latency_count = await asyncio.to_thread(
        write_latency_csv, latency_csv, run_id, results, host, port
    )
    return {
        "run_id": run_id,
        "requested_students": count,
        "ramp_seconds": ramp_seconds,
        "disconnect_probability": disconnect_probability,
        "seed": seed,
        "successful_students": count - len(failures),
        "failed_students": len(failures),
        "total_resumes": sum(result["resumes"] for result in successes),
        "total_reconnect_attempts": sum(
            result["reconnect_attempts"] for result in successes
        ),
        "latency_csv": str(latency_csv),
        "latency_records": latency_count,
        "failures": failures,
    }


def main():
    parser = argparse.ArgumentParser(description="Run concurrent exam students")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9000)
    parser.add_argument("--count", type=int, default=10)
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--password", default="exam-demo")
    parser.add_argument("--duration", type=float, default=60.0)
    parser.add_argument("--save-interval", type=float, default=30.0)
    parser.add_argument("--heartbeat-interval", type=float, default=15.0)
    parser.add_argument("--ramp-seconds", type=float, default=0.0)
    parser.add_argument("--disconnect-probability", type=float, default=0.0)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--max-reconnects", type=int, default=1)
    parser.add_argument("--latency-csv", default="logs/client_latency.csv")
    args = parser.parse_args()
    result = asyncio.run(run_cohort(
        args.host, args.port, args.count, args.concurrency, args.password,
        args.duration, args.save_interval, args.heartbeat_interval,
        args.ramp_seconds, args.disconnect_probability, args.seed,
        args.max_reconnects, args.latency_csv,
    ))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
