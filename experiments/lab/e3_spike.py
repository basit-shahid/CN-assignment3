"""E3 (and E1 resources at 2,000 clients): common deadline spike within 5 s."""

import sqlite3

from . import common as c


def verify(db, tokens):
    """Check durable state for every submission the clients saw acknowledged."""
    connection = sqlite3.connect(str(db))
    submitted = {row[0] for row in connection.execute(
        "SELECT token FROM sessions WHERE submitted_at IS NOT NULL")}
    answered = {row[0] for row in connection.execute(
        "SELECT session_token FROM answers WHERE qid='q1'")}
    connection.close()
    return {"lost_acked_submits": sum(t not in submitted for t in tokens),
            "lost_acked_answers": sum(t not in answered for t in tokens)}


def one_run(config, run_dir, seed, rep):
    extra = ["--prelogin-per-ip", 2500, "--max-inflight", 2500, "--max-connections", 2500,
             "--backlog", 1024, "--tcp-nodelay", config["nodelay"]]
    if config["model"] == "async" and config["flush"] == "per-save":
        extra += ["--batch-window-ms", 0, "--max-batch-size", 1]
    server = c.Server(config["model"], run_dir, *extra)
    try:
        before, cpu = c.nstat(), server.cpu_seconds()
        with c.Sampler(server, run_dir / "samples.jsonl", period=0.5) as sampler:
            result = c.client("spike", "e6-campus", run_dir / "clients.json",
                              count=config["clients"], ramp=20, window=5, seed=seed)
        result["server_cpu_s"] = server.cpu_seconds() - cpu
        result["peaks"] = sampler.peaks
        result["counters"] = c.delta(before, c.nstat())
        server.stop()
        result["durability"] = verify(server.db, result.pop("_tokens"))
        result.pop("_rows")
        return result
    finally:
        server.stop()
        server.discard_database()


def main():
    configs = []
    for model, flush in (("threaded", "per-save"), ("async", "group"), ("async", "per-save")):
        for nodelay in ("on", "off"):
            configs.append(("{}-{}-nodelay-{}".format(model, flush, nodelay),
                            {"model": model, "flush": flush, "nodelay": nodelay,
                             "clients": 2000}))
    c.run_reps("E3-spike", configs, one_run)


if __name__ == "__main__":
    main()
