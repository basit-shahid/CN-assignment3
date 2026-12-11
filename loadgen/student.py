"""One simulated student's exam-session behavior."""

import argparse
import asyncio
import datetime
import json
import random
import time

from loadgen.async_client import AsyncExamClient


def _record_latency(rows, student_id, operation, sequence, started, result):
    """Store one client-observed operation duration for later CSV output."""
    rows.append({
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "student_id": student_id,
        "operation": operation,
        "seq": "" if sequence is None else sequence,
        "response_type": result,
        "latency_ms": round((time.perf_counter() - started) * 1000.0, 3),
    })


async def _timed_request(client, message, student_id, rows):
    """Send one request and record its client-side round-trip time."""
    started = time.perf_counter()
    result = "EXCEPTION"
    try:
        response = await client.request(message)
        result = response.get("type", "UNKNOWN")
        return response
    except Exception as exc:
        result = type(exc).__name__
        raise
    finally:
        _record_latency(
            rows, student_id, message.get("type", "UNKNOWN"),
            message.get("seq"), started, result,
        )


async def resume_with_backoff(
    host, port, token, rng, max_attempts=4, base_delay=0.1, max_delay=2.0,
    source_ip=None,
):
    """Reconnect and resume, backing off after network errors or BUSY replies."""
    last_error = None
    for attempt in range(1, max_attempts + 1):
        client = None
        try:
            local_addr = (source_ip, 0) if source_ip else None
            client = await AsyncExamClient.connect(
                host, port, local_addr=local_addr
            )
            response = await client.request({"type": "RESUME", "token": token})
            if response.get("type") == "RESUME_OK":
                return client, response, attempt
            if response.get("type") != "BUSY":
                raise RuntimeError("resume failed: {}".format(response))
            last_error = RuntimeError("server is busy during resume")
        except (OSError, asyncio.TimeoutError) as exc:
            last_error = exc
        except Exception:
            if client is not None:
                try:
                    await client.close()
                except OSError:
                    pass
            raise

        if client is not None:
            try:
                await client.close()
            except OSError:
                pass
        if attempt == max_attempts:
            raise ConnectionError("resume retry limit reached: {}".format(last_error))

        nominal_delay = min(max_delay, base_delay * (2 ** (attempt - 1)))
        delay = min(max_delay, nominal_delay * rng.uniform(0.5, 1.5))
        await asyncio.sleep(delay)


async def run_student(
    host, port, student_id, password, duration, save_interval, heartbeat_interval,
    disconnect_after_saves=0, disconnect_probability=0.0, seed=1,
    max_reconnects=1, latency_rows=None, think_time=0.0, source_ip=None,
    submit_at=None, slow_client_probability=0.0, slow_client_delay=0.0,
):
    """Login, fetch the paper, periodically save and heartbeat, then submit."""
    if duration < 0 or save_interval <= 0 or heartbeat_interval <= 0:
        raise ValueError("duration must be nonnegative and intervals must be positive")
    if disconnect_after_saves < 0:
        raise ValueError("disconnect_after_saves must be nonnegative")
    if not 0.0 <= disconnect_probability <= 1.0:
        raise ValueError("disconnect_probability must be between 0 and 1")
    if max_reconnects < 0:
        raise ValueError("max_reconnects must be nonnegative")
    if think_time < 0:
        raise ValueError("think_time must be nonnegative")
    if not 0.0 <= slow_client_probability <= 1.0:
        raise ValueError("slow_client_probability must be between 0 and 1")
    if slow_client_delay < 0:
        raise ValueError("slow_client_delay must be nonnegative")

    if latency_rows is None:
        latency_rows = []
    rng = random.Random(seed)
    connect_started = time.perf_counter()
    try:
        local_addr = (source_ip, 0) if source_ip else None
        client = await AsyncExamClient.connect(
            host, port, local_addr=local_addr
        )
        connect_result = "CONNECTED"
    except Exception as exc:
        _record_latency(latency_rows, student_id, "CONNECT", None,
                        connect_started, type(exc).__name__)
        raise
    _record_latency(latency_rows, student_id, "CONNECT", None,
                    connect_started, connect_result)
    try:
        is_slow_client = rng.random() < slow_client_probability
        actual_slow_delay = (
            rng.uniform(0, slow_client_delay)
            if is_slow_client and slow_client_delay else 0.0
        )
        if actual_slow_delay:
            # Hold an accepted but unauthenticated connection briefly before
            # the first application frame arrives.
            await asyncio.sleep(actual_slow_delay)
        login = await _timed_request(client, {
            "type": "LOGIN", "student_id": student_id, "password": password
        }, student_id, latency_rows)
        if login.get("type") != "LOGIN_OK":
            raise RuntimeError("login failed: {}".format(login))
        token = login["token"]

        paper = await _timed_request(
            client, {"type": "GET_PAPER"}, student_id, latency_rows
        )
        if paper.get("type") != "PAPER":
            raise RuntimeError("paper request failed: {}".format(paper))
        questions = paper.get("questions", [])
        if not questions:
            raise RuntimeError("server returned an empty paper")

        loop = asyncio.get_running_loop()
        actual_think_time = rng.uniform(0, think_time) if think_time else 0.0
        if actual_think_time:
            await asyncio.sleep(actual_think_time)
        started = loop.time()
        end_at = submit_at if submit_at is not None else started + duration
        next_save = started + save_interval
        next_heartbeat = started + heartbeat_interval
        sequence = 1
        saves = 0
        heartbeats = 0
        resumes = 0
        reconnect_attempts = 0
        resumed_saved_qids = []

        while loop.time() < end_at:
            due_at = min(next_save, next_heartbeat, end_at)
            await asyncio.sleep(max(0, due_at - loop.time()))
            now = loop.time()
            if now >= end_at:
                break

            if now >= next_save:
                question = questions[(sequence - 1) % len(questions)]
                save_message = {
                    "type": "SAVE",
                    "seq": sequence,
                    "qid": question["qid"],
                    "answer": "simulated answer {}".format(sequence),
                }
                response = await _timed_request(
                    client, save_message, student_id, latency_rows
                )
                if response.get("type") != "ACK" or response.get("seq") != sequence:
                    raise RuntimeError("save was not acknowledged: {}".format(response))
                sequence += 1
                saves += 1
                next_save = loop.time() + save_interval

                forced_disconnect = (
                    disconnect_after_saves and saves == disconnect_after_saves
                    and resumes == 0
                )
                random_disconnect = (
                    resumes < max_reconnects
                    and rng.random() < disconnect_probability
                )
                if forced_disconnect or random_disconnect:
                    await client.close()
                    resume_started = time.perf_counter()
                    try:
                        client, resumed, attempts = await resume_with_backoff(
                            host, port, token, rng, source_ip=source_ip
                        )
                        resume_result = resumed.get("type", "UNKNOWN")
                    except Exception as exc:
                        _record_latency(
                            latency_rows, student_id, "RECONNECT_RESUME", None,
                            resume_started, type(exc).__name__,
                        )
                        raise
                    _record_latency(
                        latency_rows, student_id, "RECONNECT_RESUME", None,
                        resume_started, resume_result,
                    )
                    next_sequence = resumed.get("next_seq")
                    if (isinstance(next_sequence, bool)
                            or not isinstance(next_sequence, int)
                            or next_sequence < 1):
                        raise RuntimeError("resume returned an invalid next_seq")
                    sequence = next_sequence
                    resumed_saved_qids = resumed.get("saved_qids", [])
                    resumes += 1
                    reconnect_attempts += attempts

            if loop.time() < end_at and loop.time() >= next_heartbeat:
                response = await _timed_request(
                    client, {"type": "HEARTBEAT"}, student_id, latency_rows
                )
                if response.get("type") != "ACK":
                    raise RuntimeError("heartbeat failed: {}".format(response))
                heartbeats += 1
                next_heartbeat = loop.time() + heartbeat_interval

        submitted = await _timed_request(
            client, {"type": "SUBMIT", "seq": sequence}, student_id, latency_rows
        )
        if submitted.get("type") != "ACK" or submitted.get("final") is not True:
            raise RuntimeError("submission was not acknowledged: {}".format(submitted))

        return {
            "student_id": student_id,
            "source_ip": source_ip,
            "think_time_seconds": round(actual_think_time, 3),
            "slow_client": is_slow_client,
            "slow_start_delay_seconds": round(actual_slow_delay, 3),
            "paper_question_count": len(questions),
            "saves": saves,
            "heartbeats": heartbeats,
            "resumes": resumes,
            "reconnect_attempts": reconnect_attempts,
            "resumed_saved_qids": resumed_saved_qids,
            "latencies": latency_rows,
            "submit_ack": submitted,
        }
    finally:
        await client.close()


def main():
    parser = argparse.ArgumentParser(description="Simulate one exam student")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9000)
    parser.add_argument("--student-id", default="phase5-student-001")
    parser.add_argument("--password", default="exam-demo")
    parser.add_argument("--duration", type=float, default=60.0)
    parser.add_argument("--save-interval", type=float, default=30.0)
    parser.add_argument("--heartbeat-interval", type=float, default=15.0)
    parser.add_argument("--disconnect-after-saves", type=int, default=0)
    parser.add_argument("--disconnect-probability", type=float, default=0.0)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--max-reconnects", type=int, default=1)
    parser.add_argument("--think-time", type=float, default=0.0,
                        help="maximum seeded random pause after fetching the paper")
    parser.add_argument("--source-ip",
                        help="local source IP address to bind this client's socket")
    parser.add_argument("--slow-client-probability", type=float, default=0.0)
    parser.add_argument("--slow-client-delay", type=float, default=1.0,
                        help="maximum pre-login connection hold in seconds")
    args = parser.parse_args()
    result = asyncio.run(run_student(
        args.host, args.port, args.student_id, args.password,
        args.duration, args.save_interval, args.heartbeat_interval,
        args.disconnect_after_saves, args.disconnect_probability, args.seed,
        args.max_reconnects, think_time=args.think_time,
        source_ip=args.source_ip,
        slow_client_probability=args.slow_client_probability,
        slow_client_delay=args.slow_client_delay,
    ))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
