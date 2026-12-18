"""Verify that a save ACK survives a forced server process restart.

On Linux/macOS, the server is terminated with SIGKILL (the equivalent of
`kill -9`). On Windows, Process.kill() is a logic check, not Linux evidence.
"""

import json
import sqlite3
import os
import argparse
import asyncio
import platform
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from datetime import datetime, timezone

from loadgen.smoke_client import ExamClient
from loadgen.async_client import AsyncExamClient


HOST = "127.0.0.1"
PASSWORD = "exam-demo"


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((HOST, 0))
        return sock.getsockname()[1]


def _start_server(port, db_path, log_file, model):
    module = "exam.server_threaded" if model == "threaded" else "exam.server_async"
    command = [
        sys.executable, "-u", "-m", module,
        "--host", HOST,
        "--port", str(port),
        "--db-path", str(db_path),
        "--no-metrics",
    ]
    return subprocess.Popen(
        command,
        stdout=log_file,
        stderr=subprocess.STDOUT,
        cwd=Path(__file__).resolve().parents[1],
    )


def _wait_until_listening(process, port, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("server exited before listening; inspect its log")
        try:
            with socket.create_connection((HOST, port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.05)
    raise TimeoutError("server did not start listening in time")


def _force_kill(process):
    if process.poll() is None:
        if os.name == "posix":
            os.kill(process.pid, signal.SIGKILL)
        else:
            process.kill()
        process.wait(timeout=5)


async def _async_save(port, student_id):
    client = await AsyncExamClient.connect(HOST, port)
    try:
        login = await client.request({"type": "LOGIN", "student_id": student_id,
                                      "password": PASSWORD})
        if login.get("type") != "LOGIN_OK":
            raise AssertionError("LOGIN failed: {}".format(login))
        ack = await client.request({"type": "SAVE", "seq": 1, "qid": "crash-q1",
                                    "answer": "acknowledged answer"})
        if ack.get("type") != "ACK":
            raise AssertionError("SAVE was not ACKed: {}".format(ack))
        return login["token"]
    finally:
        await client.close()


async def _async_resume(port, token):
    client = await AsyncExamClient.connect(HOST, port)
    try:
        return await client.request({"type": "RESUME", "token": token})
    finally:
        await client.close()


def run_crash_recovery_check(model="threaded"):
    if model not in ("threaded", "async"):
        raise ValueError("model must be threaded or async")
    port = _free_port()
    project_root = Path(__file__).resolve().parents[1]
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    root = project_root / "results" / "crash-recovery" / model / run_id
    root.mkdir(parents=True, exist_ok=True)
    db_path = root / "exam.sqlite3"
    log_dir = project_root / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "phase3-crash-recovery-{}-{}.log".format(model, run_id)

    process = None
    try:
        with log_path.open("w", encoding="utf-8") as log_file:
            process = _start_server(port, db_path, log_file, model)
            _wait_until_listening(process, port)
            student_id = "crash-test-{}".format(time.time_ns())
            if model == "threaded":
                with ExamClient(HOST, port) as client:
                    login = client.request({"type": "LOGIN", "student_id": student_id,
                                            "password": PASSWORD})
                    if login.get("type") != "LOGIN_OK":
                        raise AssertionError("LOGIN failed: {}".format(login))
                    token = login["token"]
                    ack = client.request({"type": "SAVE", "seq": 1,
                                          "qid": "crash-q1",
                                          "answer": "acknowledged answer"})
                    if ack.get("type") != "ACK":
                        raise AssertionError("SAVE was not ACKed: {}".format(ack))
            else:
                token = asyncio.run(_async_save(port, student_id))

            _force_kill(process)
            # Give Windows time to release the killed process's listening port.
            time.sleep(0.5)
            process = _start_server(port, db_path, log_file, model)
            _wait_until_listening(process, port)
            time.sleep(0.1)
            if model == "threaded":
                with ExamClient(HOST, port) as client:
                    resumed = client.request({"type": "RESUME", "token": token})
            else:
                resumed = asyncio.run(_async_resume(port, token))
            if resumed.get("type") != "RESUME_OK":
                raise AssertionError("RESUME failed after restart: {}".format(resumed))
            if "crash-q1" not in resumed.get("saved_qids", []):
                raise AssertionError("acknowledged answer was missing after restart")
            if resumed.get("next_seq") != 2:
                raise AssertionError("sequence state was not recovered")
            # RESUME reports IDs only. Verify the stored payload independently.
            db = sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)
            try:
                rows = db.execute(
                    "SELECT seq, answer_json FROM answers "
                    "WHERE session_token = ? AND qid = ?", (token, "crash-q1")
                ).fetchall()
            finally:
                db.close()
            if (len(rows) != 1 or rows[0][0] != 1
                    or json.loads(rows[0][1]) != "acknowledged answer"):
                raise AssertionError("saved payload changed after restart")
            return {
                "payload_verified": True,
                "result": "PASS",
                "model": model,
                "acknowledged_answer_recovered": True,
                "next_seq": resumed["next_seq"],
                "kill_method": "SIGKILL" if os.name == "posix" else "Windows process kill",
                "linux_kill_9_evidence": platform.system() == "Linux",
                "evidence_dir": str(root),
                "server_log": str(log_path),
            }
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                _force_kill(process)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=("threaded", "async", "both"), default="both")
    args = parser.parse_args()
    models = ("threaded", "async") if args.model == "both" else (args.model,)
    for selected_model in models:
        print(run_crash_recovery_check(selected_model))
