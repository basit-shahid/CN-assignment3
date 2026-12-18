"""Repeatable loopback load measurements for the threaded and asyncio servers.

Each repetition starts a fresh server and SQLite database, staggers client
arrivals over a configurable ramp, and records per-request latencies as JSONL.
Run this only on the Ubuntu measurement host when collecting assignment data.
"""

import argparse
import asyncio
import json
import math
import os
import random
import signal
import socket
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from exam.config import (
    LISTEN_BACKLOG,
    READ_TIMEOUT_SECONDS,
    TCP_KEEPALIVE_COUNT,
    TCP_KEEPALIVE_IDLE_SECONDS,
    TCP_KEEPALIVE_INTERVAL_SECONDS,
    TCP_KEEPALIVE_DEFAULT,
    TCP_NODELAY_DEFAULT,
)
from loadgen.async_client import AsyncExamClient

try:
    import resource
except ImportError:  # Windows has no resource module; measurements require Linux.
    resource = None


ROOT = Path(__file__).resolve().parents[1]


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


async def wait_server(port, process, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("server exited during startup; see server.log")
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection("127.0.0.1", port), timeout=0.3
            )
            writer.close()
            await writer.wait_closed()
            return
        except (OSError, asyncio.TimeoutError):
            await asyncio.sleep(0.05)
    raise TimeoutError("server did not start listening")


async def timed_request(client, message, records, student_id, kind):
    started = time.perf_counter()
    response = await client.request(message)
    elapsed = time.perf_counter() - started
    records.append({"student_id": student_id, "operation": kind,
                    "latency_seconds": elapsed, "response_type": response.get("type"),
                    "response_code": response.get("code")})
    return response


def response_fairness(records, clients):
    """Jain index over client mean response times, only for complete cohorts."""
    times = {}
    for row in records:
        times.setdefault(row["student_id"], []).append(row["latency_seconds"])
    if not clients or len(times) != clients:
        return None
    means = [statistics.fmean(samples) for samples in times.values()]
    squares = sum(x*x for x in means)
    return sum(means)**2 / (clients * squares) if squares else None


async def run_clients(port, clients, ramp_seconds, saves, max_inflight, seed,
                      exam_duration_seconds, submit_before_deadline,
                      save_interval, heartbeat_interval, disconnect_rate, source_ip_count,
                      workload, output):
    semaphore = asyncio.Semaphore(max_inflight)
    records = []
    failures = []
    reconnects = 0
    started_at = time.perf_counter()
    loadgen_cpu_before = resource.getrusage(resource.RUSAGE_SELF).ru_utime + \
        resource.getrusage(resource.RUSAGE_SELF).ru_stime

    async def student(index):
        nonlocal reconnects
        rng = random.Random(seed + index)
        if ramp_seconds and clients > 1:
            slot = ramp_seconds / (clients - 1)
            jitter = rng.uniform(-slot * 0.2, slot * 0.2)
            await asyncio.sleep(max(0, ramp_seconds * (index - 1) / (clients - 1) + jitter))
        student_id = "bench-{:05d}".format(index)
        source_ip = "127.0.0.{}".format(2 + ((index - 1) % source_ip_count))
        async with semaphore:
            client = None
            try:
                client = await AsyncExamClient.connect(
                    "127.0.0.1", port, timeout=15, local_addr=(source_ip, 0))
                login = await timed_request(client, {
                    "type": "LOGIN", "student_id": student_id,
                    "password": "exam-demo"}, records, student_id, "LOGIN")
                if login.get("type") != "LOGIN_OK":
                    raise RuntimeError("LOGIN: {}".format(login))
                if workload == "login-only":
                    return
                session_started = asyncio.get_running_loop().time()
                paper = await timed_request(client, {"type": "GET_PAPER"},
                                            records, student_id, "GET_PAPER")
                if paper.get("type") != "PAPER" or not paper.get("questions"):
                    raise RuntimeError("GET_PAPER: {}".format(paper))
                for seq in range(1, saves + 1):
                    qid = "q{}".format((seq - 1) % len(paper["questions"]) + 1)
                    response = await timed_request(client, {
                        "type": "SAVE", "seq": seq, "qid": qid,
                        "answer": "measurement answer {}".format(seq)},
                        records, student_id, "SAVE")
                    if response.get("type") != "ACK" or response.get("seq") != seq:
                        raise RuntimeError("SAVE {}: {}".format(seq, response))
                    if save_interval > 0 and seq < saves:
                        await asyncio.sleep(save_interval)
                    if disconnect_rate and rng.random() < disconnect_rate:
                        await client.close()
                        client = await AsyncExamClient.connect("127.0.0.1", port,
                                                               timeout=15,
                                                               local_addr=(source_ip, 0))
                        resumed = await timed_request(client, {
                            "type": "RESUME", "token": login["token"]},
                            records, student_id, "RESUME")
                        if (resumed.get("type") != "RESUME_OK"
                                or resumed.get("next_seq") != seq + 1
                                or qid not in resumed.get("saved_qids", [])):
                            raise RuntimeError("resume lost acknowledged save {}: {}".format(
                                seq, resumed))
                        reconnects += 1
                submit_seq = saves + 1
                if submit_before_deadline > 0:
                    remaining_hold = (exam_duration_seconds - submit_before_deadline
                                      - (asyncio.get_running_loop().time() - session_started))
                    deadline_at = asyncio.get_running_loop().time() + max(0, remaining_hold)
                    while deadline_at - asyncio.get_running_loop().time() > heartbeat_interval:
                        await asyncio.sleep(heartbeat_interval)
                        heartbeat = await timed_request(
                            client, {"type": "HEARTBEAT"}, records, student_id,
                            "HEARTBEAT_DEADLINE")
                        if heartbeat.get("type") != "ACK":
                            raise RuntimeError("deadline HEARTBEAT: {}".format(heartbeat))
                    await asyncio.sleep(max(0, deadline_at - asyncio.get_running_loop().time()))
                    response = await timed_request(client, {
                        "type": "SAVE", "seq": submit_seq,
                        "qid": "q1", "answer": "final deadline save"},
                        records, student_id, "SAVE_DEADLINE")
                    if response.get("type") != "ACK" or response.get("seq") != submit_seq:
                        raise RuntimeError("deadline SAVE: {}".format(response))
                    submit_seq += 1
                submitted = await timed_request(client, {
                    "type": "SUBMIT", "seq": submit_seq}, records,
                    student_id, "SUBMIT")
                if submitted.get("type") != "ACK" or not submitted.get("final"):
                    raise RuntimeError("SUBMIT: {}".format(submitted))
            except Exception as exc:  # Preserve the failure as measurement data.
                failures.append({"student_id": student_id, "error": str(exc)})
            finally:
                if client is not None:
                    try:
                        await client.close()
                    except OSError:
                        pass

    await asyncio.gather(*(student(index) for index in range(1, clients + 1)))
    elapsed = time.perf_counter() - started_at
    usage = resource.getrusage(resource.RUSAGE_SELF)
    loadgen_cpu_seconds = usage.ru_utime + usage.ru_stime - loadgen_cpu_before
    output.write_text("".join(json.dumps(row) + "\n" for row in records),
                      encoding="utf-8")
    return {"requested_clients": clients,
            "jain_response": None if failures else response_fairness(records, clients),
            "successful_clients": clients - len(failures),
            "failed_clients": len(failures), "failures": failures,
            "reconnects": reconnects,
            "source_ip_count": source_ip_count,
            "workload": workload,
            "requests": len(records), "elapsed_seconds": elapsed,
            "loadgen_cpu_seconds": loadgen_cpu_seconds,
            "loadgen_cpu_percent_of_one_core":
            100 * loadgen_cpu_seconds / elapsed if elapsed else 0,
            "request_rate_per_second": len(records) / elapsed if elapsed else 0,
            "latencies": [row["latency_seconds"] for row in records],
            "latencies_by_operation": {
                operation: [row["latency_seconds"] for row in records
                            if row["operation"] == operation]
                for operation in sorted({row["operation"] for row in records})}}


def percentile(values, fraction):
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(fraction * len(ordered)) - 1)
    return ordered[index]


def server_cpu_seconds(pid):
    """Read Linux process CPU time from /proc; return None off Linux."""
    try:
        fields = Path("/proc/{}/stat".format(pid)).read_text().split()
        ticks = os.sysconf(os.sysconf_names["SC_CLK_TCK"])
        return (int(fields[13]) + int(fields[14])) / ticks
    except (OSError, ValueError, IndexError, KeyError):
        return None


def process_rss_kb(pid):
    try:
        for line in Path("/proc/{}/status".format(pid)).read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
    except (OSError, ValueError, IndexError):
        return None
    return None


def sample_peak_rss(pids, stop, peaks):
    while True:
        for label, pid in pids.items():
            try:
                count = len(os.listdir(f"/proc/{pid}/fd"))
                peaks[label + "_fds"] = max(peaks.get(label + "_fds", 0), count)
            except OSError:
                pass
            rss = process_rss_kb(pid)
            if rss is not None:
                peaks[label] = max(peaks.get(label, 0), rss)
        if stop.wait(0.1):
            return


def run_one(model, clients, ramp_seconds, saves, max_inflight, rep, seed,
            exam_duration_seconds, submit_before_deadline, save_interval,
            heartbeat_interval, disconnect_rate, source_ip_count, workload,
            backlog, tcp_nodelay, tcp_keepalive, send_buffer_bytes,
            receive_buffer_bytes, read_timeout_seconds,
            keepalive_idle_seconds, keepalive_interval_seconds,
            keepalive_count, out_dir):
    port = free_port()
    run_dir = out_dir / model / "clients-{}".format(clients) / "rep-{}".format(rep)
    run_dir.mkdir(parents=True, exist_ok=True)
    server_module = "exam.server_threaded" if model == "threaded" else "exam.server_async"
    server_log = (run_dir / "server.log").open("w", encoding="utf-8")
    command = [sys.executable, "-u", "-m", server_module, "--host", "127.0.0.1",
               "--port", str(port), "--db-path", str(run_dir / "exam.sqlite3"),
               "--exam-duration", str(exam_duration_seconds),
               "--backlog", str(backlog),
               "--tcp-nodelay", "on" if tcp_nodelay else "off",
               "--tcp-keepalive", "on" if tcp_keepalive else "off",
               "--read-timeout-seconds", str(read_timeout_seconds),
               "--keepalive-idle-seconds", str(keepalive_idle_seconds),
               "--keepalive-interval-seconds", str(keepalive_interval_seconds),
               "--keepalive-count", str(keepalive_count),
               "--no-metrics"]
    if send_buffer_bytes is not None:
        command.extend(("--send-buffer-bytes", str(send_buffer_bytes)))
    if receive_buffer_bytes is not None:
        command.extend(("--receive-buffer-bytes", str(receive_buffer_bytes)))
    process = subprocess.Popen(command, cwd=ROOT, stdout=server_log,
                               stderr=subprocess.STDOUT, start_new_session=True)
    try:
        asyncio.run(wait_server(port, process))
        cpu_before = server_cpu_seconds(process.pid)
        peaks = {}
        stop_monitor = threading.Event()
        monitor = threading.Thread(
            target=sample_peak_rss,
            args=({"server": process.pid, "load_generator": os.getpid()},
                  stop_monitor, peaks), daemon=True)
        monitor.start()
        t0 = time.monotonic()
        result = asyncio.run(run_clients(port, clients, ramp_seconds, saves,
                                         max_inflight, seed, exam_duration_seconds,
                                         submit_before_deadline, save_interval,
                                         heartbeat_interval, disconnect_rate, source_ip_count,
                                         workload,
                                         run_dir / "requests.jsonl"))
        elapsed = time.monotonic() - t0
        stop_monitor.set()
        monitor.join()
        cpu_after = server_cpu_seconds(process.pid)
        result.update({"model": model, "clients": clients, "ramp_seconds": ramp_seconds,
                       "saves_per_client": saves, "max_inflight_clients": max_inflight,
                       "exam_duration_seconds": exam_duration_seconds,
                       "submit_before_deadline_seconds": submit_before_deadline,
                       "save_interval_seconds": save_interval,
                       "heartbeat_interval_seconds": heartbeat_interval,
                       "disconnect_rate": disconnect_rate,
                       "source_ip_count": source_ip_count,
                       "listen_backlog": backlog,
                       "tcp_nodelay": tcp_nodelay,
                       "tcp_keepalive": tcp_keepalive,
                       "send_buffer_bytes_requested": send_buffer_bytes,
                       "receive_buffer_bytes_requested": receive_buffer_bytes,
                       "read_timeout_seconds": read_timeout_seconds,
                       "keepalive_idle_seconds": keepalive_idle_seconds,
                       "keepalive_interval_seconds": keepalive_interval_seconds,
                       "keepalive_count": keepalive_count,
                       "workload": workload,
                       "repetition": rep, "seed": seed, "server_cpu_seconds":
                       cpu_after - cpu_before if cpu_before is not None and cpu_after is not None else None,
                       "peak_server_fds": peaks.get("server_fds"),
                       "peak_server_rss_kb": peaks.get("server"),
                       "peak_loadgen_rss_kb": peaks.get("load_generator"),
                       "wall_seconds": elapsed, "started_at_utc": datetime.now(timezone.utc).isoformat()})
        latencies = result.pop("latencies")
        operation_latencies = result.pop("latencies_by_operation")
        result["latency_ms"] = {"count": len(latencies),
                                 "mean": statistics.fmean(latencies) * 1000 if latencies else None,
                                 "p50": percentile(latencies, .50) * 1000 if latencies else None,
                                 "p95": percentile(latencies, .95) * 1000 if latencies else None,
                                 "p99": percentile(latencies, .99) * 1000 if latencies else None,
                                 "max": max(latencies) * 1000 if latencies else None}
        result["operation_latency_ms"] = {
            operation: {"count": len(values),
                        "mean": statistics.fmean(values) * 1000,
                        "p50": percentile(values, .50) * 1000,
                        "p95": percentile(values, .95) * 1000,
                        "p99": percentile(values, .99) * 1000,
                        "max": max(values) * 1000}
            for operation, values in operation_latencies.items() if values}
        (run_dir / "summary.json").write_text(json.dumps(result, indent=2) + "\n",
                                              encoding="utf-8")
        return result
    finally:
        if "stop_monitor" in locals():
            stop_monitor.set()
        if "monitor" in locals() and monitor.is_alive():
            monitor.join()
        if process.poll() is None:
            process.send_signal(signal.SIGTERM)
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        server_log.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", nargs="+", choices=("threaded", "async"),
                        default=("threaded", "async"))
    parser.add_argument("--clients", nargs="+", type=int, default=(10, 50, 100))
    parser.add_argument("--ramp-seconds", type=float, default=10)
    parser.add_argument("--saves", type=int, default=3)
    parser.add_argument("--max-inflight", type=int, default=200)
    parser.add_argument("--repetitions", type=int, default=5)
    parser.add_argument("--seed-base", type=int, default=1)
    parser.add_argument("--exam-duration-seconds", type=float, default=7200)
    parser.add_argument("--submit-before-deadline", type=float, default=0,
                        help="wait until this many seconds remain, then final SAVE and SUBMIT")
    parser.add_argument("--save-interval", type=float, default=0,
                        help="delay between saves to keep sessions active (seconds)")
    parser.add_argument("--heartbeat-interval", type=float, default=5,
                        help="heartbeat cadence while waiting for near-deadline operations")
    parser.add_argument("--disconnect-rate", type=float, default=0,
                        help="probability of disconnecting and RESUME after each ACKed save")
    parser.add_argument("--source-ip-count", type=int, default=1,
                        help="spread loopback clients across 127.0.0.2+ aliases to avoid one-IP cap")
    parser.add_argument("--workload", choices=("exam", "login-only"), default="exam",
                        help="login-only is for E2 admission bursts; exam runs paper/save/submit")
    parser.add_argument("--backlog", type=int, default=LISTEN_BACKLOG,
                        help="requested server listen backlog for both models")
    parser.add_argument("--tcp-nodelay", choices=("on", "off"),
                        default="on" if TCP_NODELAY_DEFAULT else "off")
    parser.add_argument("--tcp-keepalive", choices=("on", "off"),
                        default="on" if TCP_KEEPALIVE_DEFAULT else "off")
    parser.add_argument("--send-buffer-bytes", type=int)
    parser.add_argument("--receive-buffer-bytes", type=int)
    parser.add_argument("--read-timeout-seconds", type=int,
                        default=READ_TIMEOUT_SECONDS)
    parser.add_argument("--keepalive-idle-seconds", type=int,
                        default=TCP_KEEPALIVE_IDLE_SECONDS)
    parser.add_argument("--keepalive-interval-seconds", type=int,
                        default=TCP_KEEPALIVE_INTERVAL_SECONDS)
    parser.add_argument("--keepalive-count", type=int, default=TCP_KEEPALIVE_COUNT)
    parser.add_argument("--output", type=Path, default=ROOT / "results" / "raw" / "load")
    args = parser.parse_args()
    if sys.platform != "linux" or resource is None:
        parser.error("load measurements must run on Linux; Windows is for logic checks only")
    if (min(args.clients) < 1 or args.saves < 0 or args.repetitions < 1
            or args.exam_duration_seconds <= 0 or args.submit_before_deadline < 0
            or args.submit_before_deadline >= args.exam_duration_seconds
            or args.save_interval < 0 or args.heartbeat_interval <= 0
            or not 0 <= args.disconnect_rate <= 1
            or not 1 <= args.source_ip_count <= 253 or args.backlog < 1
            or (args.send_buffer_bytes is not None and args.send_buffer_bytes < 1)
            or (args.receive_buffer_bytes is not None
                and args.receive_buffer_bytes < 1)
            or min(args.read_timeout_seconds, args.keepalive_idle_seconds,
                   args.keepalive_interval_seconds, args.keepalive_count) < 1):
        parser.error("clients/repetitions/duration must be positive; saves and deadline offset must be valid")
    all_results = []
    for clients in args.clients:
        for model in args.models:
            for rep in range(1, args.repetitions + 1):
                print("Running {} clients={} repetition={}".format(model, clients, rep),
                      flush=True)
                seed = args.seed_base + rep - 1
                result = run_one(model, clients, args.ramp_seconds, args.saves,
                                 args.max_inflight, rep, seed,
                                 args.exam_duration_seconds,
                                 args.submit_before_deadline, args.save_interval,
                                 args.heartbeat_interval, args.disconnect_rate,
                                 args.source_ip_count,
                                 args.workload, args.backlog,
                                 args.tcp_nodelay == "on",
                                 args.tcp_keepalive == "on",
                                 args.send_buffer_bytes,
                                 args.receive_buffer_bytes,
                                 args.read_timeout_seconds,
                                 args.keepalive_idle_seconds,
                                 args.keepalive_interval_seconds,
                                 args.keepalive_count, args.output)
                all_results.append(result)
                print(json.dumps({k: v for k, v in result.items()
                                  if k != "failures"}), flush=True)
    index = args.output / "index.json"
    index.parent.mkdir(parents=True, exist_ok=True)
    index.write_text(json.dumps(all_results, indent=2) + "\n", encoding="utf-8")
    print("Wrote repetition summaries to {}".format(index))


if __name__ == "__main__":
    main()
