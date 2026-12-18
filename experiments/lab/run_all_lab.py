"""Run every isolated-lab experiment in turn (E2-E8). Finished repetitions are skipped."""

import importlib
import platform
import subprocess
import sys
import time
import traceback

from . import common as c

MODULES = ("e3_spike", "e6_hetero", "e7_security", "e2_backlog", "e5_recovery",
           "e4_ports", "e8_tuning")


def environment():
    commands = [["uname", "-a"], ["nproc"], ["free", "-h"], ["python3", "--version"],
                ["git", "rev-parse", "HEAD"], ["git", "status", "--short"],
                ["sysctl", "net.core.somaxconn", "net.ipv4.tcp_max_syn_backlog",
                 "net.ipv4.tcp_syncookies", "net.ipv4.tcp_fin_timeout",
                 "net.ipv4.ip_local_port_range", "net.ipv4.tcp_congestion_control",
                 "net.ipv4.tcp_tw_reuse", "net.ipv4.tcp_syn_retries",
                 "net.ipv4.tcp_synack_retries"],
                ["ip", "route"], ["ip", "-brief", "address"]]
    text = ["Python " + platform.python_version()]
    for command in commands:
        text.append("$ " + " ".join(command))
        text.append(subprocess.run(command, cwd=str(c.ROOT), text=True,
                                   capture_output=True).stdout.strip() or "(no output)")
    c.RAW.mkdir(parents=True, exist_ok=True)
    (c.RAW / "environment.txt").write_text("\n".join(text) + "\n")


def main():
    c.require_lab()
    environment()
    failed = []
    for name in sys.argv[1:] or MODULES:
        print("=== {} start {}".format(name, time.strftime("%H:%M:%S")), flush=True)
        try:
            importlib.import_module("experiments.lab." + name).main()
        except (Exception, SystemExit):
            traceback.print_exc()
            failed.append(name)
        print("=== {} end {}".format(name, time.strftime("%H:%M:%S")), flush=True)
    print("failed modules:", failed)


if __name__ == "__main__":
    main()
