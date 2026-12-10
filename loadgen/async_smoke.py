"""Run one exam flow through the asynchronous load-generator client."""

import argparse
import asyncio
import json

from loadgen.async_client import AsyncExamClient


async def run_smoke_flow(host, port, student_id, password):
    client = await AsyncExamClient.connect(host, port)
    try:
        login = await client.request({
            "type": "LOGIN", "student_id": student_id, "password": password
        })
        if login.get("type") != "LOGIN_OK":
            raise RuntimeError("login failed: {}".format(login))

        paper = await client.request({"type": "GET_PAPER"})
        saved = await client.request({
            "type": "SAVE", "seq": 1, "qid": "q1", "answer": "TCP is reliable"
        })
        heartbeat = await client.request({"type": "HEARTBEAT"})
        submitted = await client.request({"type": "SUBMIT", "seq": 2})

        expected = ("PAPER", "ACK", "ACK", "ACK")
        actual = tuple(message.get("type") for message in
                       (paper, saved, heartbeat, submitted))
        if actual != expected or submitted.get("final") is not True:
            raise RuntimeError("unexpected server responses: {}".format(actual))

        return {
            "login": "LOGIN_OK",
            "paper_question_count": len(paper.get("questions", [])),
            "save_ack": saved,
            "heartbeat_ack": heartbeat,
            "submit_ack": submitted,
        }
    finally:
        await client.close()


def main():
    parser = argparse.ArgumentParser(description="Smoke-test the async TCP client")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9000)
    parser.add_argument("--student-id", default="phase5-smoke")
    parser.add_argument("--password", default="exam-demo")
    args = parser.parse_args()
    result = asyncio.run(run_smoke_flow(
        args.host, args.port, args.student_id, args.password
    ))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
