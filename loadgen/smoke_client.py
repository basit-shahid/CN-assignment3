"""Small synchronous client for manually exercising the exam protocol."""

import argparse
import json
import socket

from exam.protocol import FrameDecoder, encode_message


class ExamClient:
    def __init__(self, host="127.0.0.1", port=9000, timeout=5.0):
        self.socket = socket.create_connection((host, port), timeout=timeout)
        self.socket.settimeout(timeout)
        self.decoder = FrameDecoder()
        self._pending = []

    def request(self, message):
        self.socket.sendall(encode_message(message))
        while not self._pending:
            chunk = self.socket.recv(4096)
            if not chunk:
                raise ConnectionError("server closed the connection")
            self._pending.extend(self.decoder.feed(chunk))
        return self._pending.pop(0)

    def close(self):
        self.socket.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()


def run_smoke_flow(host, port, student_id, password):
    with ExamClient(host, port) as client:
        login = client.request({
            "type": "LOGIN", "student_id": student_id, "password": password
        })
        if login.get("type") != "LOGIN_OK":
            raise RuntimeError("login failed: {}".format(login))
        token = login["token"]
        paper = client.request({"type": "GET_PAPER"})
        saved = client.request({
            "type": "SAVE", "seq": 1, "qid": "q1", "answer": "TCP is reliable"
        })
        heartbeat = client.request({"type": "HEARTBEAT"})
        submitted = client.request({"type": "SUBMIT", "seq": 2})
        return {
            "login": login,
            "paper_question_count": len(paper.get("questions", [])),
            "save_ack": saved,
            "heartbeat_ack": heartbeat,
            "submit_ack": submitted,
            "token": token,
        }


def main():
    parser = argparse.ArgumentParser(description="Exercise a running exam server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9000)
    parser.add_argument("--student-id", default="student-001")
    parser.add_argument("--password", default="exam-demo")
    args = parser.parse_args()
    result = run_smoke_flow(args.host, args.port, args.student_id, args.password)
    # Avoid displaying the session token in the terminal transcript.
    result["login"].pop("token", None)
    result.pop("token", None)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
