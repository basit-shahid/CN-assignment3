"""E4: TIME_WAIT, ephemeral-port exhaustion, who closes first, tcp_fin_timeout."""

import time

from . import common as c

SERVER_ARGS = ["--prelogin-per-ip", 2000]


def time_wait(ns):
    return len(c.sh(["ss", "-Hant", "state", "time-wait"], ns).splitlines())


def one_run(config, run_dir, seed, rep):
    c.sysctl("net.ipv4.ip_local_port_range", "40000 {}".format(39999 + config["ports"]),
             ns="e6-campus")
    for ns in ("e6-campus", c.SERVER_NS):
        c.sysctl("net.ipv4.tcp_fin_timeout", config["fin_timeout"], ns=ns)
    server = c.Server("async", run_dir, *SERVER_ARGS)
    try:
        with c.Pcap(run_dir / "close.pcap", rep == 1, packets=400):
            result = c.client("reuse", "e6-campus", run_dir / "clients.json",
                              mode=config["mode"], cycles=config["cycles"], seed=seed)
        result["time_wait_client"] = time_wait("e6-campus")
        result["time_wait_server"] = time_wait(c.SERVER_NS)
        if config.get("watch"):
            done = time.monotonic()
            for at in (15, 45, 70):
                time.sleep(max(0, done + at - time.monotonic()))
                result["time_wait_after_{}s".format(at)] = (time_wait("e6-campus")
                                                            + time_wait(c.SERVER_NS))
        return result
    finally:
        server.stop()
        server.discard_database()
        # Abort remaining TIME_WAIT state so repetitions start clean.
        for ns in ("e6-campus", c.SERVER_NS):
            c.sh(["ss", "-K", "state", "time-wait"], ns, check=False)
            c.sysctl("net.ipv4.tcp_fin_timeout", 60, ns=ns)
        if time_wait("e6-campus") or time_wait(c.SERVER_NS):
            time.sleep(61)


def main():
    configs = [(mode, {"mode": mode, "cycles": 3000, "ports": 2000, "fin_timeout": 60})
               for mode in ("persistent", "client_first", "server_first")]
    for fin in (60, 10):
        configs.append(("fin-timeout-{}".format(fin),
                        {"mode": "client_first", "cycles": 500, "ports": 2000,
                         "fin_timeout": fin, "watch": True}))
    c.run_reps("E4-ports", configs, one_run)


if __name__ == "__main__":
    main()
