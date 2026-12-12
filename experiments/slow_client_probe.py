"""Bounded partial-frame client probe for loopback or the isolated E6 lab."""

import argparse
import asyncio
import json
import struct
import time
from pathlib import Path


E6_MARKER = Path("/run/cn-assignment3-e6-lab")
ALLOWED_HOSTS = {"127.0.0.1", "10.77.0.1"}
MAX_CONNECTIONS = 20
MAX_HOLD_SECONDS = 30.0


async def probe_one(host, port, index, hold_seconds):
    started = time.monotonic()
    writer = None
    received_bytes = 0
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), timeout=3.0
        )
        # Declare a 128-byte JSON frame, then send only one body byte. The
        # server should close this incomplete frame at its header timeout.
        writer.write(struct.pack("!I", 128) + b"{")
        await writer.drain()
        deadline = time.monotonic() + hold_seconds
        while time.monotonic() < deadline:
            remaining = deadline - time.monotonic()
            try:
                data = await asyncio.wait_for(reader.read(4096), timeout=remaining)
            except asyncio.TimeoutError:
                return {"connection": index, "closed": False,
                        "elapsed_seconds": round(time.monotonic() - started, 3),
                        "response_bytes": received_bytes,
                        "error": "server did not close within hold window"}
            if not data:
                return {"connection": index, "closed": True,
                        "elapsed_seconds": round(time.monotonic() - started, 3),
                        "response_bytes": received_bytes}
            received_bytes += len(data)
        return {"connection": index, "closed": False,
                "elapsed_seconds": round(time.monotonic() - started, 3),
                "response_bytes": received_bytes,
                "error": "observation window ended"}
    except Exception as exc:
        return {"connection": index, "closed": False,
                "elapsed_seconds": round(time.monotonic() - started, 3),
                "response_bytes": received_bytes,
                "error": "{}: {}".format(type(exc).__name__, exc)}
    finally:
        if writer is not None:
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass


async def run(host, port, connections, hold_seconds):
    results = await asyncio.gather(*(
        probe_one(host, port, index, hold_seconds)
        for index in range(1, connections + 1)
    ))
    return {
        "target": "{}:{}".format(host, port),
        "requested_connections": connections,
        "closed_by_server": sum(row["closed"] for row in results),
        "not_closed_or_failed": sum(not row["closed"] for row in results),
        "max_hold_seconds": hold_seconds,
        "connections": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9000)
    parser.add_argument("--connections", type=int, default=5,
                        help="maximum 20, to keep this probe bounded")
    parser.add_argument("--hold-seconds", type=float, default=15.0,
                        help="maximum observation time per incomplete frame")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.host not in ALLOWED_HOSTS:
        parser.error("target must be 127.0.0.1 or the isolated E6 server 10.77.0.1")
    if args.host == "10.77.0.1" and not E6_MARKER.exists():
        parser.error("10.77.0.1 is allowed only while the E6 isolated lab is prepared")
    if not 1 <= args.connections <= MAX_CONNECTIONS:
        parser.error("connections must be between 1 and {}".format(MAX_CONNECTIONS))
    if not 0 < args.hold_seconds <= MAX_HOLD_SECONDS or args.port < 1:
        parser.error("port or hold duration is outside the allowed range")
    result = asyncio.run(run(args.host, args.port, args.connections,
                             args.hold_seconds))
    rendered = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0 if result["not_closed_or_failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
