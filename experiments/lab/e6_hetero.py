"""E6: campus, broadband and mobile cohorts together, plus dead-peer detection."""

import csv
import gzip
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

from . import common as c

GROUPS = ("campus", "broadband", "mobile")
PER_GROUP = 50


def one_run(config, run_dir, seed, rep):
    model = config["model"]
    server = c.Server(model, run_dir)
    try:
        before = c.nstat()
        with c.Pcap(run_dir / "paths.pcap", rep == 1, packets=20000), \
                c.Sampler(server, run_dir / "samples.jsonl", period=1) as sampler:
            workers = []
            for group in GROUPS:
                log = (run_dir / (group + ".log")).open("w")
                workers.append(subprocess.Popen(
                    ["ip", "netns", "exec", "e6-" + group, sys.executable, "-m",
                     "loadgen.launcher", "--host", c.SERVER_IP, "--port", str(c.PORT),
                     "--total-clients", str(PER_GROUP), "--processes", "1",
                     "--concurrency-per-process", str(PER_GROUP), "--duration", "60",
                     "--save-interval", "5", "--heartbeat-interval", "15",
                     "--ramp-seconds", "10", "--seed", str(seed), "--student-prefix", group,
                     "--latency-dir", str(run_dir / group)],
                    cwd=str(c.ROOT), stdout=log, stderr=subprocess.STDOUT))
                log.close()
            time.sleep(35)
            (run_dir / "ss-ti-midrun.txt").write_text(c.sh(["ss", "-tin"], c.SERVER_NS))
            exit_codes = [worker.wait(300) for worker in workers]
        counters = c.delta(before, c.nstat())
    finally:
        server.stop()
        server.discard_database()
    manifest = run_dir / "clients.csv"
    c.sh([sys.executable, "-m", "experiments.make_e6_manifest", "--output", str(manifest)]
         + [a for g in GROUPS for a in ("--group", "{}={}".format(g, PER_GROUP))])
    csvs = [str(path) for g in GROUPS for path in sorted((run_dir / g).glob("*.csv"))]
    fairness_path = run_dir / "fairness.json"
    c.sh([sys.executable, "-m", "experiments.analyze_fairness", "--manifest", str(manifest),
          "--output", str(fairness_path), "--latencies"] + csvs)
    import json
    fairness = json.loads(fairness_path.read_text())
    latencies = defaultdict(lambda: defaultdict(list))
    for path in csvs:
        with open(path, newline="") as handle:
            for row in csv.DictReader(handle):
                group = row["student_id"].rsplit("-", 1)[0]
                latencies[group][row["operation"]].append(float(row["latency_ms"]))
    means = {g: [r["mean_save_ack_latency_ms"] for r in fairness["clients"]
                 if r["group"] == g and r["mean_save_ack_latency_ms"]] for g in GROUPS}
    for path in [Path(x) for x in csvs] + [run_dir / (g + ".log") for g in GROUPS]:
        with gzip.open(str(path) + ".gz", "wb") as out, path.open("rb") as source:
            out.write(source.read())
        path.unlink()
    result = {"exit_codes_nonzero": sum(code != 0 for code in exit_codes),
              "jain_saves_overall": fairness["overall_jain_fairness_index"],
              "jain_latency_overall": c.jain([v for g in GROUPS for v in means[g]]),
              "peaks": sampler.peaks, "counters": counters}
    for group in GROUPS:
        result[group] = {
            "jain_saves": fairness["groups"][group]["jain_fairness_index"],
            "jain_latency": c.jain(means[group]),
            "clients_with_acks": len(means[group]),
            "save_ms": c.dist(latencies[group]["SAVE"]),
            "login_ms": c.dist(latencies[group]["LOGIN"]),
            "connect_ms": c.dist(latencies[group]["CONNECT"]),
        }
    return result


def detect(config, run_dir, seed, rep):
    """Time from blackhole until the server's socket to the client disappears."""
    server = c.Server(config["model"], run_dir, "--tcp-keepalive", config["keepalive"],
                      "--read-timeout-seconds", config["read_timeout"],
                      "--keepalive-idle-seconds", 3, "--keepalive-interval-seconds", 1,
                      "--keepalive-count", 3)
    holder = None
    try:
        with c.Pcap(run_dir / "deadpeer.pcap", rep == 1, packets=300):
            holder = subprocess.Popen(
                ["ip", "netns", "exec", "e6-mobile", sys.executable, "-c",
                 "import socket,time\n"
                 "from exam.protocol import encode_message as e\n"
                 "s=socket.create_connection(('10.77.0.1',9001),30)\n"
                 "s.sendall(e({'type':'LOGIN','student_id':'d%d','password':'exam-demo'}))\n"
                 "s.recv(4096); print('ready',flush=True); time.sleep(120)" % seed],
                cwd=str(c.ROOT), stdout=subprocess.PIPE, text=True)
            holder.stdout.readline()
            time.sleep(0.5)
            c.set_netem("e6-mobile", "loss 100%")
            began = time.monotonic()

            def half_open():
                return any(row.split()[0] == "ESTAB" for row in
                           c.sh(["ss", "-Hant", "src", ":9001"], c.SERVER_NS).splitlines())

            while half_open() and time.monotonic() - began < 90:
                time.sleep(0.1)
            elapsed = time.monotonic() - began
        return {"server_detects_dead_peer_s": elapsed, "still_half_open": int(half_open())}
    finally:
        if holder:
            holder.kill()
        c.set_netem("e6-mobile", c.NETEM["e6-mobile"])
        server.stop()
        server.discard_database()


def main():
    c.run_reps("E6-heterogeneous",
               [(m, {"model": m}) for m in ("threaded", "async")], one_run)
    configs = []
    for model in ("threaded", "async"):
        for label, keepalive, read_timeout in (("keepalive-only", "on", 80),
                                               ("app-timeout-only", "off", 30),
                                               ("neither-within-60s", "off", 80)):
            configs.append(("{}-{}".format(model, label),
                            {"model": model, "keepalive": keepalive,
                             "read_timeout": read_timeout}))
    c.run_reps("E6-dead-peer", configs, detect)


if __name__ == "__main__":
    main()
