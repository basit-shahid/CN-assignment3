"""E5: 5% lossy clients, server SIGKILL and restart mid-exam, reconnection storm."""

import json
import sqlite3
import threading
import time

from . import common as c

ARGS = ["--prelogin-per-ip", 1000, "--max-inflight", 1000, "--backlog", 128]


def verify(db, rows):
    """Compare every ACK a client received with what the database holds."""
    connection = sqlite3.connect(str(db))
    lost = 0
    for row in rows:
        stored = {q: (s, json.loads(a)) for q, s, a in connection.execute(
            "SELECT qid, seq, answer_json FROM answers WHERE session_token=?", (row["token"],))}
        for qid, (seq, answer) in row["acked"].items():
            have = stored.get(qid)
            lost += not (have and (have[0] > seq or have == (seq, answer)))
    duplicates = connection.execute(
        "SELECT COUNT(*) FROM (SELECT 1 FROM requests GROUP BY session_token, seq "
        "HAVING COUNT(*) > 1)").fetchone()[0]
    connection.close()
    return {"lost_acked_answers": lost, "duplicate_rows": duplicates}


def one_run(config, run_dir, seed, rep):
    server = c.Server(config["model"], run_dir, *ARGS)
    try:
        before = c.nstat()
        out = run_dir / "clients.json"
        with c.Pcap(run_dir / "restart.pcap", rep == 1, packets=4000,
                    expression="tcp[tcpflags] & (tcp-syn|tcp-rst|tcp-fin) != 0"):
            worker = c.start_client("recovery", "e6-campus", out, count=config["clients"],
                                    duration=config["duration"], save_interval=3,
                                    backoff=config["backoff"], seed=seed)
            restart = None
            if config["crash"]:
                time.sleep(config["duration"] / 2)
                server.kill()
                killed = time.monotonic()
                time.sleep(config["downtime"])
                server.start()
                restart = time.monotonic() - killed
            result = c.finish_client(worker, out)
        rows = result.pop("_rows")
        result["server_down_s"] = restart
        result["counters"] = c.delta(before, c.nstat())
        server.stop()
        result["durability"] = verify(server.db, rows)
        return result
    finally:
        server.stop()
        server.discard_database()


def main():
    configs = []
    for model in ("threaded", "async"):
        for label, crash, backoff in (("flaky-only", False, True),
                                      ("crash-backoff", True, True),
                                      ("crash-no-backoff", True, False)):
            configs.append(("{}-{}".format(model, label),
                            {"model": model, "clients": 400, "duration": 30, "crash": crash,
                             "downtime": 3, "backoff": backoff}))
    c.run_reps("E5-recovery", configs, one_run)


if __name__ == "__main__":
    main()
