"""Measure client heartbeat timeout and server close after an isolated blackhole.

Run as root only inside the E6 namespace lab. The probe drops client-to-server
traffic on e6-mobile, records timings, and restores the original mobile profile.
"""

import argparse
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

from exam.protocol import FrameDecoder, encode_message


MARKER = Path("/run/cn-assignment3-e6-lab")
MOBILE_PROFILE = [
    "delay", "30ms", "10ms", "distribution", "normal",
    "loss", "2%", "rate", "2mbit",
]


def set_mobile_loss(arguments):
    subprocess.run(
        ["tc", "qdisc", "change", "dev", "eth0", "root", "netem"] + arguments,
        check=True,
    )


def receive_message(sock, decoder, timeout):
    sock.settimeout(timeout)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        data = sock.recv(4096)
        if not data:
            raise ConnectionError("server closed the connection")
        messages = decoder.feed(data)
        if messages:
            return messages.pop(0)
    raise TimeoutError("response timed out")


def request(sock, decoder, message, timeout):
    sock.sendall(encode_message(message))
    return receive_message(sock, decoder, timeout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="10.77.0.1")
    parser.add_argument("--port", type=int, default=9001)
    parser.add_argument("--student-id", default="keepalive-probe")
    parser.add_argument("--password", default="exam-demo")
    parser.add_argument("--heartbeat-interval-seconds", type=float, default=1.0)
    parser.add_argument("--response-timeout-seconds", type=float, default=2.0)
    parser.add_argument("--wait-for-server-close-seconds", type=float, default=45.0)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if sys.platform != "linux" or not MARKER.exists():
        parser.error("requires the isolated E6 namespace lab on Linux")
    if os.geteuid() != 0:
        parser.error("run as root inside the e6-mobile namespace")
    try:
        current_namespace = os.readlink("/proc/self/ns/net")
        mobile_namespace = subprocess.check_output(
            ["ip", "netns", "exec", "e6-mobile", "readlink", "/proc/self/ns/net"],
            text=True,
        ).strip()
    except (OSError, subprocess.CalledProcessError) as exc:
        parser.error("cannot verify the E6 mobile namespace: {}".format(exc))
    if current_namespace != mobile_namespace:
        parser.error("run with: sudo ip netns exec e6-mobile python3 -m experiments.keepalive_probe")
    if (args.heartbeat_interval_seconds <= 0
            or args.response_timeout_seconds <= 0
            or args.wait_for_server_close_seconds <= 0):
        parser.error("all timing values must be positive")

    result = {"student_id": args.student_id, "tcp_blackhole_applied": False}
    sock = None
    decoder = FrameDecoder()
    try:
        sock = socket.create_connection((args.host, args.port), timeout=5)
        login = request(sock, decoder, {
            "type": "LOGIN", "student_id": args.student_id,
            "password": args.password,
        }, args.response_timeout_seconds)
        if login.get("type") != "LOGIN_OK":
            raise RuntimeError("LOGIN failed: {}".format(login))
        heartbeat = request(sock, decoder, {"type": "HEARTBEAT"},
                            args.response_timeout_seconds)
        if heartbeat.get("type") != "ACK":
            raise RuntimeError("initial HEARTBEAT failed: {}".format(heartbeat))

        # Drop only client egress in the private E6 mobile namespace. The
        # server's keep-alive probes receive no TCP ACK after this point.
        set_mobile_loss(["loss", "100%"])
        dropped_at = time.monotonic()
        result["tcp_blackhole_applied"] = True
        try:
            time.sleep(args.heartbeat_interval_seconds)
            request(sock, decoder, {"type": "HEARTBEAT"},
                    args.response_timeout_seconds)
            result["heartbeat_response"] = "unexpectedly received"
        except (TimeoutError, socket.timeout):
            result["heartbeat_timeout_seconds"] = round(
                time.monotonic() - dropped_at, 3
            )

        close_deadline = dropped_at + args.wait_for_server_close_seconds
        sock.settimeout(0.25)
        while time.monotonic() < close_deadline:
            try:
                data = sock.recv(4096)
            except socket.timeout:
                continue
            except OSError:
                result["server_close_seconds"] = round(
                    time.monotonic() - dropped_at, 3
                )
                result["server_close_signal"] = "socket error/reset"
                break
            if not data:
                result["server_close_seconds"] = round(
                    time.monotonic() - dropped_at, 3
                )
                break
            # Discard any response already in flight; continue until peer close.
            decoder.feed(data)
        else:
            result["server_close_seconds"] = None
            result["note"] = "server stayed open until the observation window ended"
    except Exception as exc:
        result["error"] = "{}: {}".format(type(exc).__name__, exc)
    finally:
        if result["tcp_blackhole_applied"]:
            try:
                set_mobile_loss(MOBILE_PROFILE)
                result["mobile_profile_restored"] = True
            except Exception as exc:
                result["mobile_profile_restored"] = False
                result["restore_error"] = "{}: {}".format(type(exc).__name__, exc)
        if sock is not None:
            sock.close()

    rendered = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    clean = "error" not in result
    if result["tcp_blackhole_applied"]:
        clean = clean and result.get("mobile_profile_restored", False)
    return 0 if clean else 1


if __name__ == "__main__":
    raise SystemExit(main())
