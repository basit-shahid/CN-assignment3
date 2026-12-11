"""Compare persistent heartbeats with reconnect + RESUME for every request."""

import argparse
import asyncio
import json
import math
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from experiments.analyze_load import interval
from loadgen.async_client import AsyncExamClient


ROOT = Path(__file__).resolve().parents[1]


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


async def wait_server(port, process):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("server exited during startup")
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection("127.0.0.1", port), timeout=0.3)
            writer.close()
            await writer.wait_closed()
            return
        except (OSError, asyncio.TimeoutError):
            await asyncio.sleep(0.05)
    raise TimeoutError("server did not start listening")


def time_wait_count():
    result = subprocess.run(["ss", "-tan", "state", "time-wait"],
                            text=True, capture_output=True, check=False)
    if result.returncode:
        return None
    return max(0, sum(1 for line in result.stdout.splitlines()
                      if line.strip() and not line.startswith("Recv-Q")))


def tcp_fin_timeout():
    result = subprocess.run(["sysctl", "-n", "net.ipv4.tcp_fin_timeout"],
                            text=True, capture_output=True, check=False)
    return result.stdout.strip() if result.returncode == 0 else None


async def run_workload(port, mode, requests, student_id):
    login_client = await AsyncExamClient.connect("127.0.0.1", port,
                                                  local_addr=("127.0.0.2", 0))
    try:
        login = await login_client.request({"type": "LOGIN", "student_id": student_id,
                                            "password": "exam-demo"})
        if login.get("type") != "LOGIN_OK":
            raise RuntimeError("LOGIN failed: {}".format(login))
        token = login["token"]
        persistent = login_client if mode == "persistent" else None
        if persistent is None:
            await login_client.close()

        rows = []
        for index in range(requests):
            if mode == "persistent":
                client = persistent
                connect_seconds = 0.0
                resume_seconds = 0.0
                started = time.perf_counter()
                response = await client.request({"type": "HEARTBEAT"})
                cycle_seconds = time.perf_counter() - started
            else:
                started = time.perf_counter()
                connect_started = time.perf_counter()
                client = await AsyncExamClient.connect(
                    "127.0.0.1", port, local_addr=("127.0.0.2", 0))
                connect_seconds = time.perf_counter() - connect_started
                resume_started = time.perf_counter()
                resumed = await client.request({"type": "RESUME", "token": token})
                resume_seconds = time.perf_counter() - resume_started
                if resumed.get("type") != "RESUME_OK":
                    raise RuntimeError("RESUME failed: {}".format(resumed))
                response = await client.request({"type": "HEARTBEAT"})
                cycle_seconds = time.perf_counter() - started
                await client.close()
            if response.get("type") != "ACK":
                raise RuntimeError("HEARTBEAT failed: {}".format(response))
            rows.append({"request": index + 1,
                         "connect_ms": connect_seconds * 1000,
                         "resume_ms": resume_seconds * 1000,
                         "heartbeat_ms": (cycle_seconds if mode == "persistent"
                                          else cycle_seconds - connect_seconds - resume_seconds) * 1000,
                         "cycle_ms": cycle_seconds * 1000})
        if persistent is not None:
            await persistent.close()
        return rows
    except Exception:
        if not login_client.writer.is_closing():
            await login_client.close()
        raise


def stats(values):
    ordered = sorted(values)
    if not ordered:
        return {"count": 0, "mean": None, "p50": None, "p95": None, "p99": None,
                "max": None}
    def p(fraction):
        return ordered[max(0, math.ceil(fraction * len(ordered)) - 1)]
    return {"count": len(values), "mean": sum(values) / len(values),
            "p50": p(.5), "p95": p(.95), "p99": p(.99), "max": ordered[-1]}


def run_case(model, mode, requests, repetition, out_root):
    port = free_port()
    run_dir = out_root / model / mode / "rep-{}".format(repetition)
    run_dir.mkdir(parents=True, exist_ok=True)
    module = "exam.server_threaded" if model == "threaded" else "exam.server_async"
    log = (run_dir / "server.log").open("w", encoding="utf-8")
    db_path = run_dir / "exam.sqlite3"
    process = subprocess.Popen(
        [sys.executable, "-u", "-m", module, "--host", "127.0.0.1",
         "--port", str(port), "--db-path", str(db_path), "--no-metrics"],
        cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        asyncio.run(wait_server(port, process))
        before = time_wait_count()
        rows = asyncio.run(run_workload(port, mode, requests,
                                        "reuse-{}-{}-{}".format(model, mode, repetition)))
        after = time_wait_count()
        (run_dir / "requests.jsonl").write_text(
            "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        metrics = {key: stats([row[key] for row in rows])
                   for key in ("connect_ms", "resume_ms", "heartbeat_ms", "cycle_ms")}
        result = {"model": model, "mode": mode, "requests": requests,
                  "repetition": repetition, "tcp_fin_timeout_seconds": tcp_fin_timeout(),
                  "time_wait_before": before, "time_wait_after": after,
                  "time_wait_delta": after - before if before is not None and after is not None else None,
                  "metrics": metrics,
                  "started_at_utc": datetime.now(timezone.utc).isoformat()}
        (run_dir / "summary.json").write_text(json.dumps(result, indent=2) + "\n",
                                              encoding="utf-8")
        return result
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        log.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", nargs="+", choices=("threaded", "async"),
                        default=("threaded", "async"))
    parser.add_argument("--requests", type=int, default=200)
    parser.add_argument("--repetitions", type=int, default=5)
    parser.add_argument("--output", type=Path, default=ROOT / "results" / "raw" / "E4")
    args = parser.parse_args()
    if sys.platform != "linux":
        parser.error("connection-reuse and TIME_WAIT measurements require Linux")
    if args.requests < 1 or args.repetitions < 2:
        parser.error("requests must be positive and repetitions at least two")
    results = []
    for model in args.models:
        for mode in ("persistent", "reconnect-per-request"):
            for repetition in range(1, args.repetitions + 1):
                print("Running {} {} rep={}".format(model, mode, repetition), flush=True)
                result = run_case(model, mode, args.requests, repetition, args.output)
                results.append(result)
                print(json.dumps(result), flush=True)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "index.json").write_text(json.dumps(results, indent=2) + "\n",
                                            encoding="utf-8")

    groups = {}
    for model in args.models:
        groups[model] = {}
        for mode in ("persistent", "reconnect-per-request"):
            runs = [row for row in results if row["model"] == model and row["mode"] == mode]
            groups[model][mode] = {
                metric: interval([run["metrics"][metric]["mean"] for run in runs])
                for metric in ("connect_ms", "resume_ms", "heartbeat_ms", "cycle_ms")}
            groups[model][mode]["time_wait_delta"] = interval(
                [run["time_wait_delta"] for run in runs if run["time_wait_delta"] is not None])
    (args.output / "analysis.json").write_text(json.dumps({
        "method": "Student-t 95% intervals over per-repetition means",
        "requests_per_repetition": args.requests,
        "tcp_fin_timeout_seconds": tcp_fin_timeout(),
        "groups": groups,
        "limitations": "Reconnect mode includes RESUME before HEARTBEAT to restore the session on each new TCP connection. No sysctl settings are changed.",
    }, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
