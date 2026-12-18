"""Bounded slow-client holder for E7 (lab only): partial frames from one source."""

import socket
import struct
import sys
import time

from .common import MARKER, PORT, SERVER_IP


def main():
    count, seconds = int(sys.argv[1]), float(sys.argv[2])
    if not MARKER.exists() or not (0 < count <= 600 and 0 < seconds <= 40):
        raise SystemExit("only runs inside the isolated E6 lab, within bounds")
    held, end = [], time.monotonic() + seconds
    while time.monotonic() < end:
        alive = []
        for sock in held:
            try:
                data = sock.recv(64)
                if data:
                    sock.close()      # rejected with BUSY
                else:
                    sock.close()      # closed by the server
            except BlockingIOError:
                alive.append(sock)
            except OSError:
                sock.close()
        held = alive
        # Reopen whatever the server closed, as a persistent attacker would.
        for _ in range(min(100, count - len(held))):
            try:
                sock = socket.create_connection((SERVER_IP, PORT), timeout=2)
                sock.sendall(struct.pack("!I", 128) + b"{")
                sock.setblocking(False)
                held.append(sock)
            except OSError:
                break
        time.sleep(0.2)
    for sock in held:
        sock.close()


if __name__ == "__main__":
    main()
