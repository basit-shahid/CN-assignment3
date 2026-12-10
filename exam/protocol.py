"""Length-prefixed JSON messages for the exam TCP protocol."""

import json
import struct

from .config import MAX_FRAME_BYTES


class ProtocolError(ValueError):
    """Raised when a peer sends a malformed or oversized frame."""


def encode_message(message):
    """Encode one message object as a four-byte length plus UTF-8 JSON."""
    if not isinstance(message, dict) or not isinstance(message.get("type"), str):
        raise ProtocolError("message must be an object with a string 'type'")
    try:
        body = json.dumps(message, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ProtocolError("message cannot be encoded as JSON") from exc
    if not body or len(body) > MAX_FRAME_BYTES:
        raise ProtocolError("message exceeds maximum frame size")
    return struct.pack("!I", len(body)) + body


class FrameDecoder:
    """Accumulate TCP bytes and yield each complete decoded message."""

    def __init__(self, max_frame_bytes=MAX_FRAME_BYTES):
        if not isinstance(max_frame_bytes, int) or max_frame_bytes < 1:
            raise ValueError("max_frame_bytes must be a positive integer")
        self.max_frame_bytes = max_frame_bytes
        self._buffer = bytearray()

    @property
    def pending_bytes(self):
        """Number of bytes buffered from an incomplete frame."""
        return len(self._buffer)

    def feed(self, data):
        """Add bytes and return all complete JSON message objects."""
        if not isinstance(data, (bytes, bytearray, memoryview)):
            raise TypeError("data must be bytes-like")
        self._buffer.extend(data)
        messages = []

        while len(self._buffer) >= 4:
            frame_length = struct.unpack("!I", self._buffer[:4])[0]
            if frame_length == 0 or frame_length > self.max_frame_bytes:
                self._buffer.clear()
                raise ProtocolError("invalid or oversized frame length")
            if len(self._buffer) < 4 + frame_length:
                break

            body = bytes(self._buffer[4:4 + frame_length])
            del self._buffer[:4 + frame_length]
            try:
                message = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                self._buffer.clear()
                raise ProtocolError("frame body is not valid UTF-8 JSON") from exc
            if not isinstance(message, dict) or not isinstance(message.get("type"), str):
                self._buffer.clear()
                raise ProtocolError("message must be an object with a string 'type'")
            messages.append(message)

        return messages
