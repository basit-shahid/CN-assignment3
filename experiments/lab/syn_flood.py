"""Bounded SYN generator for E7. Refuses to run outside the private namespace lab."""

import random
import socket
import struct
import subprocess
import sys
import time

from .common import MARKER, PORT, SERVER_IP

MAX_RATE = 3000
MAX_SECONDS = 30


def checksum(data):
    if len(data) % 2:
        data += b"\0"
    total = sum(struct.unpack("!%dH" % (len(data) // 2), data))
    while total >> 16:
        total = (total & 0xffff) + (total >> 16)
    return ~total & 0xffff


def syn(source, sport):
    src, dst = socket.inet_aton(source), socket.inet_aton(SERVER_IP)
    ip = struct.pack("!BBHHHBBH4s4s", 0x45, 0, 40, random.getrandbits(16), 0, 64,
                     socket.IPPROTO_TCP, 0, src, dst)
    tcp = struct.pack("!HHLLBBHHH", sport, PORT, random.getrandbits(32), 0, 5 << 4, 2,
                      64240, 0, 0)
    pseudo = src + dst + struct.pack("!BBH", 0, socket.IPPROTO_TCP, len(tcp))
    return ip + tcp[:16] + struct.pack("!H", checksum(pseudo + tcp)) + tcp[18:]


def main():
    rate, seconds = int(sys.argv[1]), float(sys.argv[2])
    route = subprocess.check_output(["ip", "route", "show", "default"], text=True)
    if not MARKER.exists() or route.strip():
        raise SystemExit("only runs inside the isolated E6 lab")
    if not (0 < rate <= MAX_RATE and 0 < seconds <= MAX_SECONDS):
        raise SystemExit("rate/duration outside the bounded range")
    sock = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_RAW)
    end, sent, start = time.monotonic() + seconds, 0, time.monotonic()
    while time.monotonic() < end:
        # Unused addresses inside the lab subnet, so SYN-ACKs are never answered.
        sock.sendto(syn("10.77.0.{}".format(random.randint(100, 250)),
                        random.randint(1024, 65000)), (SERVER_IP, 0))
        sent += 1
        time.sleep(max(0, start + sent / rate - time.monotonic()))
    print(sent)


if __name__ == "__main__":
    main()
