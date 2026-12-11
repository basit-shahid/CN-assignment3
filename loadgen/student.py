"""One simulated student's exam-session behavior."""

import argparse
import asyncio
import json

from loadgen.async_client import AsyncExamClient


async def run_student(
    host, port, student_id, password, duration, save_interval, heartbeat_interval
):
    """Login, fetch the paper, periodically save and heartbeat, then submit."""
    if duration < 0 or save_interval <= 0 or heartbeat_interval <= 0:
        raise ValueError("duration must be nonnegative and intervals must be positive")

    client = await AsyncExamClient.connect(host, port)
    try:
        login = await client.request({
            "type": "LOGIN", "student_id": student_id, "password": password
        })
        if login.get("type") != "LOGIN_OK":
            raise RuntimeError("login failed: {}".format(login))

        paper = await client.request({"type": "GET_PAPER"})
        if paper.get("type") != "PAPER":
            raise RuntimeError("paper request failed: {}".format(paper))
        questions = paper.get("questions", [])
        if not questions:
            raise RuntimeError("server returned an empty paper")

        loop = asyncio.get_running_loop()
        started = loop.time()
        end_at = started + duration
        next_save = started + save_interval
        next_heartbeat = started + heartbeat_interval
        sequence = 1
        saves = 0
        heartbeats = 0

        while loop.time() < end_at:
            due_at = min(next_save, next_heartbeat, end_at)
            await asyncio.sleep(max(0, due_at - loop.time()))
            now = loop.time()
            if now >= end_at:
                break

            if now >= next_save:
                question = questions[(sequence - 1) % len(questions)]
                response = await client.request({
                    "type": "SAVE",
                    "seq": sequence,
                    "qid": question["qid"],
                    "answer": "simulated answer {}".format(sequence),
                })
                if response.get("type") != "ACK" or response.get("seq") != sequence:
                    raise RuntimeError("save was not acknowledged: {}".format(response))
                sequence += 1
                saves += 1
                next_save = loop.time() + save_interval

            if loop.time() < end_at and loop.time() >= next_heartbeat:
                response = await client.request({"type": "HEARTBEAT"})
                if response.get("type") != "ACK":
                    raise RuntimeError("heartbeat failed: {}".format(response))
                heartbeats += 1
                next_heartbeat = loop.time() + heartbeat_interval

        submitted = await client.request({"type": "SUBMIT", "seq": sequence})
        if submitted.get("type") != "ACK" or submitted.get("final") is not True:
            raise RuntimeError("submission was not acknowledged: {}".format(submitted))

        return {
            "student_id": student_id,
            "paper_question_count": len(questions),
            "saves": saves,
            "heartbeats": heartbeats,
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
    args = parser.parse_args()
    result = asyncio.run(run_student(
        args.host, args.port, args.student_id, args.password,
        args.duration, args.save_interval, args.heartbeat_interval,
    ))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
