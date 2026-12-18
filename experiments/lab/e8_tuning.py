"""E8: Nagle/delayed ACK, socket buffers and flow control, congestion control."""

import subprocess
import sys
import threading
import time

from . import common as c


def nagle(config, run_dir, seed, rep):
    server = c.Server("async", run_dir, "--tcp-nodelay", config["server_nodelay"])
    try:
        before = c.nstat()
        with c.Pcap(run_dir / "nagle.pcap", rep == 1, packets=400):
            result = c.client("smallrpc", "e6-campus", run_dir / "clients.json", count=100,
                              client_nodelay=config["client_nodelay"], split=config["split"],
                              seed=seed)
        result["counters"] = c.delta(before, c.nstat())
        return result
    finally:
        server.stop()
        server.discard_database()


def download(config, run_dir, seed, rep):
    ns = "e6-" + config["path"]
    c.sysctl("net.ipv4.tcp_congestion_control", config["cc"])
    extra = ["--paper-pad-bytes", 60000]
    if config["sndbuf"]:
        extra += ["--send-buffer-bytes", config["sndbuf"]]
    server = c.Server("async", run_dir, *extra)
    stop = threading.Event()
    samples = []

    def watch():
        while not stop.is_set():
            samples.append(c.sh(["ss", "-tinm", "src", ":9001"], c.SERVER_NS))
            stop.wait(0.5)

    watcher = threading.Thread(target=watch, daemon=True)
    try:
        before = c.nstat()
        with c.Pcap(run_dir / "download.pcap", rep == 1, packets=1500):
            watcher.start()
            result = c.client("download", ns, run_dir / "clients.json", count=30,
                              rcvbuf=config["rcvbuf"], seed=seed)
        result["counters"] = c.delta(before, c.nstat())
        return result
    finally:
        stop.set()
        if watcher.is_alive():
            watcher.join()
        (run_dir / "ss-tinm.txt").write_text("".join(samples[1::2][:40]))
        server.stop()
        server.discard_database()
        c.sysctl("net.ipv4.tcp_congestion_control", "cubic")


def main():
    configs = []
    for label, client_nodelay, split, server_nodelay in (
            ("nodelay-both", True, False, "on"), ("server-nagle", True, False, "off"),
            ("client-nagle-one-write", False, False, "on"),
            ("client-nagle-split-write", False, True, "on"),
            ("client-nodelay-split-write", True, True, "on")):
        configs.append((label, {"client_nodelay": client_nodelay, "split": split,
                                "server_nodelay": server_nodelay}))
    c.run_reps("E8-nagle", configs, nagle)
    configs = []
    for path in ("broadband", "mobile"):
        for label, sndbuf, rcvbuf, cc in (("default", 0, 0, "cubic"), ("sndbuf-4k", 4096, 0, "cubic"),
                                          ("sndbuf-64k", 65536, 0, "cubic"),
                                          ("rcvbuf-4k", 0, 4096, "cubic"), ("reno", 0, 0, "reno")):
            configs.append(("{}-{}".format(path, label),
                            {"path": path, "sndbuf": sndbuf, "rcvbuf": rcvbuf, "cc": cc}))
    c.run_reps("E8-download", configs, download)


if __name__ == "__main__":
    main()
