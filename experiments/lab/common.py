"""Shared helpers for experiments run inside the isolated namespace lab.

Everything here assumes `labnet/run_lab.sh` has created the private namespaces
(no uplink, no default route). Server processes run in e6-server and client
workers in a client namespace.
"""

import gzip
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from experiments.analyze_load import interval

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "results" / "raw" / "lab"
PROCESSED = ROOT / "results" / "processed"
SERVER_NS, SERVER_IP, PORT = "e6-server", "10.77.0.1", 9001
MARKER = Path("/run/cn-assignment3-e6-lab")
MIN_FREE_BYTES = 350 * 1024 * 1024
NETEM = {
    "e6-campus": "delay 1ms loss 0% rate 100mbit",
    "e6-broadband": "delay 7.5ms loss 0.1% rate 10mbit",
    "e6-mobile": "delay 30ms 10ms distribution normal loss 2% rate 2mbit",
}
HOST_SIDE = {"e6-campus": "e6camp0", "e6-broadband": "e6broad0", "e6-mobile": "e6mob0"}
COUNTERS = ("TcpExtListenOverflows", "TcpExtListenDrops", "TcpRetransSegs",
            "TcpExtTCPSynRetrans", "TcpExtSyncookiesSent", "TcpExtSyncookiesRecv",
            "TcpExtSyncookiesFailed", "TcpExtTCPReqQFullDrop",
            "TcpExtTCPReqQFullDoCookies", "TcpExtTCPTimeouts",
            "TcpExtDelayedACKs", "TcpInSegs", "TcpOutSegs")


def require_lab():
    if not MARKER.exists():
        raise SystemExit("run this through: bash labnet/run_lab.sh python3 -m ...")
    routes = subprocess.check_output(["ip", "route", "show", "default"], text=True)
    if routes.strip():
        raise SystemExit("refusing to run: the lab namespace has a default route")


def sh(command, ns=None, check=True):
    prefix = ["ip", "netns", "exec", ns] if ns else []
    return subprocess.run(prefix + command, check=check, text=True,
                          capture_output=True).stdout


def set_netem(ns, spec):
    """Replace the shaping on both ends of one client link."""
    sh(["tc", "qdisc", "replace", "dev", "eth0", "root", "netem"] + spec.split(), ns)
    sh(["tc", "qdisc", "replace", "dev", HOST_SIDE[ns], "root", "netem"] + spec.split())


def sysctl(name, value=None, ns=SERVER_NS):
    if value is None:
        return sh(["sysctl", "-n", name], ns).strip()
    sh(["sysctl", "-qw", "{}={}".format(name, value)], ns)
    return str(value)


def nstat(ns=SERVER_NS):
    values = {}
    for line in sh(["nstat", "-az"], ns).splitlines():
        parts = line.split()
        if len(parts) >= 2 and not line.startswith("#"):
            values[parts[0]] = int(parts[1])
    return values


def delta(before, after):
    return {key: after.get(key, 0) - before.get(key, 0) for key in COUNTERS}


class Server:
    """One exam server in the server namespace with a throwaway database."""

    def __init__(self, model, run_dir, *extra):
        self.model = model
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        # Databases stay on the real disk so fsync cost is measured.
        self.db_dir = Path(tempfile.mkdtemp(prefix="db-", dir=str(self.run_dir)))
        self.db = self.db_dir / "exam.sqlite3"
        self.extra = [str(item) for item in extra]
        self.process = None
        self.start()

    def start(self):
        with (self.run_dir / "server.log").open("a") as log:
            self.process = subprocess.Popen(
                ["ip", "netns", "exec", SERVER_NS, sys.executable, "-u", "-m",
                 "exam.server_" + self.model, "--host", "0.0.0.0", "--port", str(PORT),
                 "--db-path", str(self.db), "--no-metrics"] + self.extra,
                cwd=str(ROOT), stdout=log, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError("server exited; see " + str(self.run_dir))
            if ":{} ".format(PORT) in sh(["ss", "-lnt"], SERVER_NS):
                return
            time.sleep(0.05)
        raise TimeoutError("server did not listen")

    def kill(self):
        self.process.kill()
        self.process.wait()

    def stop(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(10)
            except subprocess.TimeoutExpired:
                self.kill()
        # One log line per client adds up; keep the evidence compressed.
        log = self.run_dir / "server.log"
        if log.exists():
            with gzip.open(str(log) + ".gz", "ab") as out, log.open("rb") as source:
                shutil.copyfileobj(source, out)
            log.unlink()

    def discard_database(self):
        shutil.rmtree(self.db_dir, ignore_errors=True)

    def cpu_seconds(self):
        fields = Path("/proc/{}/stat".format(self.process.pid)).read_text().split()
        return (int(fields[13]) + int(fields[14])) / os.sysconf("SC_CLK_TCK")


class Sampler:
    """Record peak server resources and queue depths while a workload runs."""

    def __init__(self, server, path=None, period=0.25):
        self.server, self.path, self.period = server, path, period
        self.peaks = {"fds": 0, "threads": 0, "rss_kb": 0, "syn_recv": 0,
                      "accept_queue": 0, "established": 0}
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _sample(self):
        pid = self.server.process.pid
        now = {}
        try:
            now["fds"] = len(os.listdir("/proc/{}/fd".format(pid)))
            status = Path("/proc/{}/status".format(pid)).read_text()
        except OSError:
            return None
        for line in status.splitlines():
            if line.startswith("Threads:"):
                now["threads"] = int(line.split()[1])
            if line.startswith("VmRSS:"):
                now["rss_kb"] = int(line.split()[1])
        rows = sh(["ss", "-ant"], SERVER_NS, check=False).splitlines()[1:]
        states = [row.split() for row in rows if row.split()]
        now["syn_recv"] = sum(row[0] == "SYN-RECV" for row in states)
        now["established"] = sum(row[0] == "ESTAB" for row in states)
        now["accept_queue"] = max([int(row[1]) for row in states
                                   if row[0] == "LISTEN"] or [0])
        return now

    def _run(self):
        start = time.monotonic()
        handle = open(self.path, "w") if self.path else None
        while not self._stop.is_set():
            now = self._sample()
            if now:
                for key, value in now.items():
                    self.peaks[key] = max(self.peaks[key], value)
                if handle:
                    now["t"] = round(time.monotonic() - start, 2)
                    handle.write(json.dumps(now) + "\n")
            self._stop.wait(self.period)
        if handle:
            handle.close()

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join()


class Pcap:
    """Header-only capture on the server link, gzip-compressed afterwards."""

    def __init__(self, path, enabled=True, packets=6000, expression="tcp", snaplen=96):
        self.path, self.enabled = Path(path), enabled
        # dumpcap rather than tcpdump: Ubuntu's AppArmor profile for tcpdump
        # stops an unprivileged lab from signalling it to finish a capture.
        self.command = ["ip", "netns", "exec", SERVER_NS, "dumpcap", "-q", "-P",
                        "-i", "eth0", "-s", str(snaplen), "-c", str(packets),
                        "-f", expression, "-w", str(path)]

    def __enter__(self):
        if self.enabled:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.process = subprocess.Popen(self.command, stdout=subprocess.DEVNULL,
                                            stderr=subprocess.DEVNULL)
            time.sleep(1.0)
        return self

    def __exit__(self, *exc):
        if not self.enabled:
            return
        time.sleep(0.3)
        if self.process.poll() is None:
            self.process.send_signal(2)
        self.process.wait()
        if self.path.exists():
            with self.path.open("rb") as source, gzip.open(str(self.path) + ".gz", "wb") as out:
                shutil.copyfileobj(source, out)
            self.path.unlink()


def client(worker, ns, out, timeout=600, **options):
    """Run one client worker in a namespace and return its JSON result."""
    process = start_client(worker, ns, out, **options)
    return finish_client(process, out, timeout)


def start_client(worker, ns, out, **options):
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    options["out"] = str(out)
    return subprocess.Popen(
        ["ip", "netns", "exec", ns, sys.executable, "-m", "experiments.lab.client",
         worker, json.dumps(options)], cwd=str(ROOT))


def finish_client(process, out, timeout=600):
    if process.wait(timeout):
        raise RuntimeError("client worker failed: " + str(out))
    # Keep the per-client records as evidence, but compressed.
    text = Path(out).read_text()
    with gzip.open(str(out) + ".gz", "wt") as handle:
        handle.write(text)
    Path(out).unlink()
    return json.loads(text)


def pct(values, fraction):
    """Nearest-rank percentile."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, -(-round(fraction * 1000) * len(ordered) // 1000) - 1)]


def dist(values):
    """Summarise one repetition's samples."""
    if not values:
        return None
    return {"n": len(values), "mean": statistics.fmean(values), "p50": pct(values, .5),
            "p95": pct(values, .95), "p99": pct(values, .99), "max": max(values)}


def jain(values):
    squares = sum(v * v for v in values)
    return (sum(values) ** 2) / (len(values) * squares) if squares else None


def aggregate(rows):
    """Mean and 95% Student-t interval for every numeric leaf across repetitions."""
    first = next((row for row in rows if row is not None), None)
    if isinstance(first, dict):
        keys = sorted({key for row in rows if row for key in row})
        return {key: aggregate([(row or {}).get(key) for row in rows]) for key in keys}
    if isinstance(first, (int, float)) and not isinstance(first, bool):
        numbers = [float(v) for v in rows if v is not None]
        result = interval(numbers)
        return {key: round(v, 4) if isinstance(v, float) else v for key, v in result.items()}
    return first


def save(name, payload):
    PROCESSED.mkdir(parents=True, exist_ok=True)
    (PROCESSED / (name + ".json")).write_text(json.dumps(payload, indent=2) + "\n")


def run_reps(name, configs, one_run, reps=5, seed_base=1000):
    """Run every configuration with `reps` seeds; write raw and processed files."""
    require_lab()
    groups, raw = [], []
    for label, config in configs:
        rows = []
        for rep in range(1, reps + 1):
            run_dir = RAW / name / label / "rep-{}".format(rep)
            run_dir.mkdir(parents=True, exist_ok=True)
            if shutil.disk_usage(str(run_dir)).free < MIN_FREE_BYTES:
                raise SystemExit("stopping: less than 350 MB of disk free")
            done = run_dir / "summary.json"
            if done.exists():          # resume an interrupted sweep
                row = json.loads(done.read_text())
            else:
                row = one_run(config, run_dir, seed_base + rep, rep)
                done.write_text(json.dumps(row, indent=2) + "\n")
                print(name, label, rep, json.dumps(row)[:200], flush=True)
            rows.append(row)
            raw.append({"label": label, "rep": rep, "seed": seed_base + rep, "result": row})
        groups.append({"label": label, "config": config, "repetitions": reps,
                       "metrics": aggregate(rows)})
        save(name, {"method": "mean and 95% Student-t interval over {} seeded repetitions".format(reps),
                    "groups": groups})
    (RAW / name / "index.json").write_text(json.dumps(raw, indent=2) + "\n")
