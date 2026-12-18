"""Client workers. Run inside a client namespace: python3 -m experiments.lab.client MODE JSON."""

import asyncio
import json
import random
import socket
import sys
import time

from exam.protocol import FrameDecoder, encode_message
from loadgen.async_client import AsyncExamClient

from .common import PORT, SERVER_IP, dist, jain


SOURCE = {"ip": None}


async def connect(timeout=40):
    local = (SOURCE["ip"], 0) if SOURCE["ip"] else None
    return await AsyncExamClient.connect(SERVER_IP, PORT, timeout=timeout, local_addr=local)


async def login(student_id, rng, attempts=6):
    """Connect and LOGIN, retrying with exponential backoff and jitter."""
    info = {"attempts": 0, "busy": 0, "errors": [], "connect_s": None}
    for attempt in range(attempts):
        info["attempts"] += 1
        client = None
        try:
            started = time.perf_counter()
            client = await connect()
            if info["connect_s"] is None:
                info["connect_s"] = time.perf_counter() - started
            reply = await client.request({"type": "LOGIN", "student_id": student_id,
                                          "password": "exam-demo"})
            if reply.get("type") == "LOGIN_OK":
                return client, reply["token"], info
            info["busy"] += reply.get("type") == "BUSY"
            info["errors"].append(reply.get("type"))
        except Exception as exc:
            info["errors"].append(type(exc).__name__)
        if client is not None:
            await close(client)
        await asyncio.sleep(min(4.0, 0.25 * 2 ** attempt) * rng.uniform(0.5, 1.5))
    return None, None, info


async def close(client):
    try:
        await client.close()
    except OSError:
        pass


async def burst(opts):
    """E2: N logins spread uniformly over an arrival window."""
    rng = random.Random(opts["seed"])
    offsets = sorted(rng.uniform(0, opts["window"]) for _ in range(opts["count"]))

    async def one(index, offset):
        await asyncio.sleep(offset)
        started = time.perf_counter()
        client, _, info = await login("b{}-{}".format(opts["seed"], index),
                                      random.Random(opts["seed"] * 7919 + index))
        info["login_s"] = time.perf_counter() - started if client else None
        if client:
            await close(client)
        return info

    started = time.perf_counter()
    rows = await asyncio.gather(*(one(i, o) for i, o in enumerate(offsets)))
    ok = [r for r in rows if r["login_s"] is not None]
    setup = [r["connect_s"] for r in ok]
    return {"requested": len(rows), "succeeded": len(ok),
            "failure_pct": 100 * (len(rows) - len(ok)) / len(rows),
            "retried_clients": sum(r["attempts"] > 1 for r in rows),
            "elapsed_s": time.perf_counter() - started,
            "setup_ms": dist([v * 1000 for v in setup]),
            "setup_over_900ms": sum(v > 0.9 for v in setup),
            "setup_over_2900ms": sum(v > 2.9 for v in setup),
            "login_ms": dist([r["login_s"] * 1000 for r in ok]), "_rows": rows}


async def spike(opts):
    """E3: N logged-in students all save and submit inside one common window."""
    count = opts["count"]
    seed = opts["seed"]
    ready = asyncio.Event()
    logged_in = []
    release = {}

    async def one(index):
        rng = random.Random(seed * 7919 + index)
        await asyncio.sleep(rng.uniform(0, opts["ramp"]))
        client, token, info = await login("s{}-{}".format(seed, index), rng)
        logged_in.append(index)
        if len(logged_in) == count:
            release["at"] = time.perf_counter() + 2
            ready.set()
        if client is None:
            return {"ok": False, "stage": "login"}
        row = {"ok": False, "stage": "wait", "token": token}
        try:
            # Keep the session alive with heartbeats until the cutoff is known.
            while not ready.is_set():
                try:
                    await asyncio.wait_for(ready.wait(), 10)
                except asyncio.TimeoutError:
                    await client.request({"type": "HEARTBEAT"})
            target = release["at"] + rng.uniform(0, opts["window"])
            await asyncio.sleep(max(0, target - time.perf_counter()))
            began = time.perf_counter()
            row["stage"] = "save"
            reply = await client.request({"type": "SAVE", "seq": 1, "qid": "q1",
                                          "answer": "final answer {}".format(index)})
            if reply.get("type") != "ACK":
                row["stage"] = "save:" + str(reply.get("type"))
                return row
            saved = time.perf_counter()
            row["save_ms"] = (saved - began) * 1000
            row["stage"] = "submit"
            reply = await client.request({"type": "SUBMIT", "seq": 2})
            if reply.get("type") != "ACK":
                row["stage"] = "submit:" + str(reply.get("type"))
                return row
            done = time.perf_counter()
            row.update(ok=True, stage="done", submit_ms=(done - saved) * 1000,
                       total_ms=(done - began) * 1000, done_after_s=done - release["at"])
        except Exception as exc:
            row["stage"] += ":" + type(exc).__name__
        finally:
            await close(client)
        return row

    rows = await asyncio.gather(*(one(i) for i in range(count)))
    ok = [r for r in rows if r["ok"]]
    stages = {}
    for row in rows:
        if not row["ok"]:
            stages[row["stage"]] = stages.get(row["stage"], 0) + 1
    return {"requested": count, "acked_submits": len(ok),
            "acked_within_10s": sum(r["done_after_s"] <= 10 for r in ok),
            "last_ack_after_s": max([r["done_after_s"] for r in ok] or [0]),
            "failure_stages": stages,
            "save_ms": dist([r["save_ms"] for r in ok]),
            "submit_ms": dist([r["submit_ms"] for r in ok]),
            "total_ms": dist([r["total_ms"] for r in ok]),
            "jain_response_time": jain([r["total_ms"] for r in ok]),
            "_tokens": [r["token"] for r in ok], "_rows": rows}


async def reuse(opts):
    """E4: many short connections, or one persistent one; who closes first."""
    mode, cycles = opts["mode"], opts["cycles"]
    latencies, errors = [], {}
    semaphore = asyncio.Semaphore(opts.get("parallel", 50))
    persistent = []

    async def one(index):
        async with semaphore:
            began = time.perf_counter()
            try:
                if mode == "persistent":
                    client = persistent[index % len(persistent)]
                    async with client[1]:
                        await client[0].request({"type": "HEARTBEAT"})
                else:
                    reader, writer = await asyncio.wait_for(
                        asyncio.open_connection(SERVER_IP, PORT), 10)
                    if mode == "client_first":
                        writer.write(encode_message({"type": "GET_PAPER"}))
                        await reader.read(4096)
                    else:
                        # An oversized length is a protocol error: the server
                        # replies and closes first; wait for its FIN.
                        writer.write(b"\xff\xff\xff\xff")
                        while await reader.read(4096):
                            pass
                    writer.close()
                    await writer.wait_closed()
                latencies.append((time.perf_counter() - began) * 1000)
            except Exception as exc:
                key = "{}:{}".format(type(exc).__name__, getattr(exc, "errno", ""))
                errors[key] = errors.get(key, 0) + 1

    if mode == "persistent":
        for index in range(50):
            client, _, _ = await login("p{}-{}".format(opts["seed"], index), random.Random(index))
            persistent.append((client, asyncio.Lock()))
    started = time.perf_counter()
    await asyncio.gather(*(one(i) for i in range(cycles)))
    elapsed = time.perf_counter() - started
    for client, _ in persistent:
        await close(client)
    return {"cycles": cycles, "succeeded": len(latencies), "failed": cycles - len(latencies),
            "errors": errors, "rate_per_s": cycles / elapsed, "latency_ms": dist(latencies)}


async def recovery(opts):
    """E5: cohort saving while a fraction disconnects and the server is restarted."""
    count, seed = opts["count"], opts["seed"]
    backoff = opts["backoff"]
    end_at = time.perf_counter() + opts["duration"]
    totals = {"attempts": 0}
    buckets = {}

    async def reconnect(token, rng, row):
        lost_at = time.perf_counter()
        attempt = 0
        while time.perf_counter() - lost_at < 40:
            attempt += 1
            totals["attempts"] += 1
            key = int(time.time() * 10)
            buckets[key] = buckets.get(key, 0) + 1
            client = None
            try:
                client = await connect(timeout=10)
                reply = await client.request({"type": "RESUME", "token": token})
                if reply.get("type") == "RESUME_OK":
                    row["outage_s"].append(time.perf_counter() - lost_at)
                    return client, reply
            except Exception:
                pass
            if client is not None:
                await close(client)
            if backoff:
                await asyncio.sleep(min(2.0, 0.1 * 2 ** min(attempt, 8)) * rng.uniform(0.5, 1.5))
            else:
                await asyncio.sleep(0.05)
        raise ConnectionError("could not resume")

    async def one(index):
        rng = random.Random(seed * 7919 + index)
        await asyncio.sleep(rng.uniform(0, 2))
        client, token, _ = await login("r{}-{}".format(seed, index), rng)
        row = {"ok": False, "token": token, "acked": {}, "outage_s": [],
               "dup_retries": 0, "bad_dup": 0, "lost_on_resume": 0, "timer_errors": 0}
        if client is None:
            return row
        unstable = index % 20 == 0          # the 5% who lose connectivity
        seq, remaining, last = 1, None, None
        try:
            while time.perf_counter() < end_at:
                message = {"type": "SAVE", "seq": seq, "qid": "q{}".format(seq % 3 + 1),
                           "answer": "v{}".format(seq)}
                try:
                    if unstable and rng.random() < 0.4:
                        # Send, then drop the link before reading the ACK.
                        client.writer.write(encode_message(message))
                        await client.writer.drain()
                        await asyncio.sleep(0.05)
                        raise ConnectionResetError("simulated link loss")
                    reply = await client.request(message)
                    if reply.get("type") != "ACK":
                        raise ConnectionError(str(reply))
                except Exception:
                    await close(client)
                    client, resumed = await reconnect(token, rng, row)
                    saved = set(resumed.get("saved_qids", []))
                    row["lost_on_resume"] += sum(q not in saved for q in row["acked"])
                    # Retry the unacknowledged request with the same sequence.
                    reply = await client.request(message)
                    row["dup_retries"] += 1
                    row["bad_dup"] += reply.get("type") != "ACK"
                    if reply.get("type") != "ACK":
                        seq = resumed["next_seq"]
                        continue
                row["timer_errors"] += remaining is not None and reply["remaining"] > remaining + 1
                remaining = reply["remaining"]
                row["acked"][message["qid"]] = [seq, message["answer"]]
                seq += 1
                await asyncio.sleep(opts["save_interval"] * rng.uniform(0.8, 1.2))
            reply = await client.request({"type": "SUBMIT", "seq": seq})
            row["ok"] = reply.get("type") == "ACK"
        except Exception as exc:
            row["error"] = type(exc).__name__
        finally:
            await close(client)
        return row

    rows = await asyncio.gather(*(one(i) for i in range(count)))
    outages = [v for r in rows for v in r["outage_s"]]
    return {"clients": count, "completed": sum(r["ok"] for r in rows),
            "resumes": len(outages), "outage_s": dist(outages),
            "connect_attempts": totals["attempts"],
            "peak_attempts_per_100ms": max(buckets.values() or [0]),
            "lost_on_resume": sum(r["lost_on_resume"] for r in rows),
            "retried_saves": sum(r["dup_retries"] for r in rows),
            "rejected_retries": sum(r["bad_dup"] for r in rows),
            "timer_errors": sum(r["timer_errors"] for r in rows), "_rows": rows}


async def legit(opts):
    """E7: well-behaved students arriving while an attack is in progress."""
    SOURCE["ip"] = opts.get("source_ip")
    async def one(index):
        rng = random.Random(opts["seed"] * 7919 + index)
        await asyncio.sleep(opts["window"] * index / opts["count"])
        began = time.perf_counter()
        client, _, info = await login("g{}-{}".format(opts["seed"], index), rng, attempts=4)
        info["login_ms"] = (time.perf_counter() - began) * 1000 if client else None
        if client:
            await asyncio.sleep(opts.get("hold", 0))
            try:
                reply = await client.request({"type": "SAVE", "seq": 1, "qid": "q1", "answer": "a"})
                info["saved"] = reply.get("type") == "ACK"
            except Exception:
                info["saved"] = False
            await close(client)
        return info

    rows = await asyncio.gather(*(one(i) for i in range(opts["count"])))
    ok = [r for r in rows if r.get("saved")]
    return {"requested": len(rows), "succeeded": len(ok),
            "success_pct": 100 * len(ok) / len(rows),
            "busy_replies": sum(r["busy"] for r in rows),
            "attempts": sum(r["attempts"] for r in rows),
            "setup_ms": dist([r["connect_s"] * 1000 for r in ok]),
            "login_ms": dist([r["login_ms"] for r in ok])}


async def download(opts):
    """E8: fetch the padded paper repeatedly over one shaped path."""
    client, _, _ = await login("d{}".format(opts["seed"]), random.Random(opts["seed"]))
    if opts.get("rcvbuf"):
        sock = client.writer.get_extra_info("socket")
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, opts["rcvbuf"])
    times, size = [], 0
    for _ in range(opts["count"]):
        began = time.perf_counter()
        reply = await client.request({"type": "GET_PAPER"})
        times.append((time.perf_counter() - began) * 1000)
        size = len(json.dumps(reply))
    await close(client)
    return {"paper_bytes": size, "download_ms": dist(times),
            "goodput_mbit": size * 8 * len(times) / (sum(times) * 1000)}


def smallrpc(opts):
    """E8: SAVE round trips with a blocking socket; optionally split each write."""
    sock = socket.create_connection((SERVER_IP, PORT), timeout=30)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, int(opts["client_nodelay"]))
    decoder = FrameDecoder()

    def request(message, split):
        frame = encode_message(message)
        if split:
            sock.sendall(frame[:4])
            sock.sendall(frame[4:])
        else:
            sock.sendall(frame)
        while True:
            data = sock.recv(65536)
            if not data:
                raise ConnectionError("closed")
            replies = decoder.feed(data)
            if replies:
                return replies[0]

    request({"type": "LOGIN", "student_id": "n{}".format(opts["seed"]),
             "password": "exam-demo"}, False)
    times = []
    for seq in range(1, opts["count"] + 1):
        began = time.perf_counter()
        request({"type": "SAVE", "seq": seq, "qid": "q1", "answer": "x"}, opts["split"])
        times.append((time.perf_counter() - began) * 1000)
    sock.close()
    return {"rtt_ms": dist(times)}


def main():
    mode, opts = sys.argv[1], json.loads(sys.argv[2])
    if mode == "smallrpc":
        result = smallrpc(opts)
    else:
        result = asyncio.run(globals()[mode](opts))
    with open(opts["out"], "w") as handle:
        json.dump(result, handle)


if __name__ == "__main__":
    main()
