"""E7: SYN flood with/without cookies, slow clients, and NAT side effects."""

import itertools
import subprocess
import sys
import time

from . import common as c

FRESH = itertools.count(20)


def attacker(module, *args):
    return subprocess.Popen(
        ["ip", "netns", "exec", "e6-broadband", sys.executable, "-m",
         "experiments.lab." + module] + [str(a) for a in args],
        cwd=str(c.ROOT), stdout=subprocess.PIPE, text=True)


def syn_flood(config, run_dir, seed, rep):
    c.sysctl("net.ipv4.tcp_syncookies", config["cookies"])
    c.sysctl("net.ipv4.tcp_max_syn_backlog", 128)
    # Linux keeps the last quarter of the SYN queue for peers whose metrics it
    # has cached. A never-used source address models a first-time student; the
    # unprivileged lab is not allowed to flush that cache.
    address = "10.77.0.{}".format(next(FRESH))
    c.sh(["ip", "addr", "add", address + "/24", "dev", "eth0"], "e6-campus", check=False)
    server = c.Server(config["model"], run_dir, "--prelogin-per-ip", 500)
    if config["known_client"]:
        c.client("legit", "e6-campus", run_dir / "prime.json", count=5, window=1,
                 seed=seed + 500, source_ip=address)
    flood = None
    try:
        before, cpu = c.nstat(), server.cpu_seconds()
        with c.Pcap(run_dir / "syn.pcap", rep == 1, packets=4000), \
                c.Sampler(server, run_dir / "samples.jsonl", period=0.25) as sampler:
            if config["rate"]:
                flood = attacker("syn_flood", config["rate"], 25)
                time.sleep(2)
            result = c.client("legit", "e6-campus", run_dir / "clients.json",
                              count=200, window=15, seed=seed, source_ip=address)
            if flood:
                result["syn_sent"] = int(flood.communicate(timeout=60)[0] or 0)
        result["server_cpu_s"] = server.cpu_seconds() - cpu
        result["peak_syn_recv"] = sampler.peaks["syn_recv"]
        result["counters"] = c.delta(before, c.nstat())
        return result
    finally:
        if flood and flood.poll() is None:
            flood.kill()
        server.stop()
        server.discard_database()
        c.sysctl("net.ipv4.tcp_syncookies", 1)
        c.sysctl("net.ipv4.tcp_no_metrics_save", 0)
        c.sysctl("net.ipv4.tcp_max_syn_backlog", 512)


def slow(config, run_dir, seed, rep):
    server = c.Server(config["model"], run_dir, "--max-connections", 400, "--backlog", 1024,
                      "--header-timeout-seconds", config["header_timeout"],
                      "--prelogin-per-ip", config["per_ip"],
                      "--read-timeout-seconds", 60)
    attack = None
    try:
        before = c.nstat()
        with c.Sampler(server, run_dir / "samples.jsonl", period=0.5) as sampler:
            if config["slow"]:
                attack = attacker("slow_attack", config["slow"], 30)
                time.sleep(3)
            result = c.client("legit", "e6-campus", run_dir / "clients.json",
                              count=100, window=15, seed=seed)
        result["peak_established"] = sampler.peaks["established"]
        result["peak_threads"] = sampler.peaks["threads"]
        result["peak_rss_kb"] = sampler.peaks["rss_kb"]
        result["counters"] = c.delta(before, c.nstat())
        return result
    finally:
        if attack:
            attack.kill()
        server.stop()
        server.discard_database()


def nat(config, run_dir, seed, rep):
    """A lab of students behind one address, holding sessions after LOGIN."""
    server = c.Server("async", run_dir, "--prelogin-per-ip", config["per_ip"], "--backlog", 1024)
    try:
        return c.client("legit", "e6-campus", run_dir / "clients.json",
                        count=300, window=0.2, seed=seed, hold=3)
    finally:
        server.stop()
        server.discard_database()


def main():
    configs = []
    for model in ("threaded", "async"):
        for label, rate, cookies, known in (
                ("no-attack", 0, 1, False), ("flood-cookies-off-first-time", 2000, 0, False),
                ("flood-cookies-off-returning", 2000, 0, True),
                ("flood-cookies-on", 2000, 1, False)):
            configs.append(("{}-{}".format(model, label),
                            {"model": model, "rate": rate, "cookies": cookies,
                             "known_client": known}))
    c.run_reps("E7-synflood", configs, syn_flood)
    configs = []
    for model in ("threaded", "async"):
        for label, slow_count, header, per_ip in (
                ("baseline", 0, 5, 64), ("attack-no-defence", 500, 3600, 5000),
                ("attack-header-timeout", 500, 5, 5000), ("attack-ip-limit", 500, 3600, 64),
                ("attack-both", 500, 5, 64)):
            configs.append(("{}-{}".format(model, label),
                            {"model": model, "slow": slow_count, "header_timeout": header,
                             "per_ip": per_ip}))
    c.run_reps("E7-slowclients", configs, slow)
    c.run_reps("E7-nat", [("per-ip-{}".format(n), {"per_ip": n}) for n in (16, 64, 256, 2000)],
               nat)


if __name__ == "__main__":
    main()
