"""E2: login burst while varying listen backlog and somaxconn, plus SYN loss."""

from . import common as c

SERVER_ARGS = ["--prelogin-per-ip", 2500, "--max-inflight", 2000]


def one_run(config, run_dir, seed, rep):
    somaxconn = c.sysctl("net.core.somaxconn", config["somaxconn"])
    server = c.Server(config["model"], run_dir, "--backlog", config["backlog"], *SERVER_ARGS)
    if config.get("syn_loss"):
        c.sh(["tc", "qdisc", "replace", "dev", "eth0", "root", "netem", "delay", "1ms",
              "loss", "{}%".format(config["syn_loss"])], "e6-campus")
    try:
        before = c.nstat()
        # Capture only SYN / SYN-ACK so retransmission times are visible.
        with c.Pcap(run_dir / "syn.pcap", rep == 1, packets=8000,
                    expression="tcp[tcpflags] & tcp-syn != 0"), \
                c.Sampler(server, run_dir / "samples.jsonl", period=0.1) as sampler:
            result = c.client("burst", "e6-campus", run_dir / "clients.json",
                              count=config["clients"], window=config["window"], seed=seed)
        result.pop("_rows")
        result["counters"] = c.delta(before, c.nstat())
        result["peak_accept_queue"] = sampler.peaks["accept_queue"]
        result["peak_syn_recv"] = sampler.peaks["syn_recv"]
        result["somaxconn"] = int(somaxconn)
        return result
    finally:
        server.stop()
        server.discard_database()
        c.sysctl("net.core.somaxconn", 4096)
        c.set_netem("e6-campus", c.NETEM["e6-campus"])


def main():
    configs = []
    for model in ("threaded", "async"):
        for window, pairs in ((1, ((16, 4096), (128, 4096), (1024, 4096), (1024, 128))),
                              (10, ((16, 4096), (128, 4096), (1024, 4096))),
                              (60, ((16, 4096), (128, 4096)))):
            for backlog, somaxconn in pairs:
                configs.append(("{}-w{}-b{}-s{}".format(model, window, backlog, somaxconn),
                                {"model": model, "clients": 2000, "window": window,
                                 "backlog": backlog, "somaxconn": somaxconn}))
    configs.append(("synloss-30pct", {"model": "async", "clients": 400, "window": 5,
                                      "backlog": 1024, "somaxconn": 4096, "syn_loss": 30}))
    c.run_reps("E2-backlog", configs, one_run)


if __name__ == "__main__":
    main()
