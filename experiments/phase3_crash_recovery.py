"""Verify that a save ACK survives a forced server process restart.

On Linux/macOS, the server is terminated with SIGKILL (the equivalent of
`kill -9`). On Windows, Process.kill() is a logic check, not Linux evidence.
"""

import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

from loadgen.smoke_client import ExamClient


HOST = "127.0.0.1"
PASSWORD = "exam-demo"


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((HOST, 0))
        return sock.getsockname()[1]


def _start_server(port, db_path, log_file):
    command = [
        sys.executable, "-u", "-m", "exam.server_threaded",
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


def run_crash_recovery_check():
    port = _free_port()
    project_root = Path(__file__).resolve().parents[1]
    root = project_root / "results"
    root.mkdir(parents=True, exist_ok=True)
    db_path = root / "phase3-crash-recovery.sqlite3"
    log_dir = project_root / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "phase3-crash-recovery.log"

    process = None
    try:
        with log_path.open("w", encoding="utf-8") as log_file:
            process = _start_server(port, db_path, log_file)
            _wait_until_listening(process, port)
            with ExamClient(HOST, port) as client:
                login = client.request({
                    "type": "LOGIN",
                    "student_id": "crash-test-{}".format(time.time_ns()),
                    "password": PASSWORD,
                })
                if login.get("type") != "LOGIN_OK":
                    raise AssertionError("LOGIN failed: {}".format(login))
                token = login["token"]
                ack = client.request({
                    "type": "SAVE", "seq": 1,
                    "qid": "crash-q1", "answer": "acknowledged answer",
                })
                if ack.get("type") != "ACK":
                    raise AssertionError("SAVE was not ACKed: {}".format(ack))

            _force_kill(process)
            # Give Windows time to release the killed process's listening port.
            time.sleep(0.5)
            process = _start_server(port, db_path, log_file)
            _wait_until_listening(process, port)
            time.sleep(0.1)
            with ExamClient(HOST, port) as client:
                resumed = client.request({"type": "RESUME", "token": token})
            if resumed.get("type") != "RESUME_OK":
                raise AssertionError("RESUME failed after restart: {}".format(resumed))
            if "crash-q1" not in resumed.get("saved_qids", []):
                raise AssertionError("acknowledged answer was missing after restart")
            if resumed.get("next_seq") != 2:
                raise AssertionError("sequence state was not recovered")
            return {
                "result": "PASS",
                "acknowledged_answer_recovered": True,
                "next_seq": resumed["next_seq"],
                "kill_method": "SIGKILL" if os.name == "posix" else "Windows process kill",
                "linux_kill_9_evidence": os.name == "posix",
            }
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                _force_kill(process)


if __name__ == "__main__":
    print(run_crash_recovery_check())
