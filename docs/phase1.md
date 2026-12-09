# Phase 1 Guide: Proposal and Message Protocol

This note explains the Phase 1 deliverables and the protocol code in beginner-friendly terms. The implementation is in `exam/protocol.py`; tests are in `tests/test_protocol.py`.

## What Phase 1 completed

- `docs/proposal.md` records the stakeholders, requirements, architecture, experiments, calculations, risks, solo work plan, and limitations.
- `exam/protocol.py` encodes a message as length-prefixed JSON and decodes a stream of incoming bytes into complete messages.
- `tests/test_protocol.py` checks one complete frame, split frames, multiple frames together, oversized frames, invalid JSON, and missing message types.
- `AI_USAGE.md` records that the initial proposal, implementation, and tests were AI-generated and need to be understood and declared.

The project compares **two required server models**: thread-per-connection and asyncio. They should share this protocol and the same storage/session/limit behavior so the measured difference is the connection-handling model. The bounded thread-pool model is optional.

## Why framing is needed

TCP carries an ordered stream of bytes. It does not preserve the sender's message boundaries. A single read may contain only part of a message, exactly one message, or several messages. The protocol puts a four-byte unsigned length before each JSON body:

```text
+----------------------+-----------------------------+
| 4-byte body length   | that many UTF-8 JSON bytes  |
+----------------------+-----------------------------+
```

The length counts **bytes after UTF-8 encoding**, not Python characters. For example, some non-ASCII characters use multiple UTF-8 bytes. `!I` in Python's `struct` format means an unsigned 4-byte integer in network (big-endian) byte order.

## How `exam/protocol.py` works

### Imports and shared limit

`json` converts between Python values and JSON text. `struct` packs and unpacks the fixed-width length. `MAX_FRAME_BYTES` comes from `exam/config.py` so both server models can use the same limit.

### `ProtocolError`

`ProtocolError` is a `ValueError` subclass used for malformed protocol input. Server code can catch this error and close or reject a bad connection without confusing it with an unrelated programming error.

### `encode_message(message)`

1. It checks that the value is a dictionary and that its `type` field is a string. This is the minimum structure every protocol message needs.
2. `json.dumps(...)` converts the dictionary to compact JSON text. Compact separators reduce extra whitespace.
3. `.encode("utf-8")` converts that text to bytes, because TCP sends bytes.
4. It checks the encoded byte count against the maximum frame size.
5. `struct.pack("!I", len(body))` creates the four-byte big-endian length.
6. It returns the length bytes followed by the JSON body bytes.

### `FrameDecoder.__init__`

The decoder stores a maximum frame length and starts with an empty `bytearray`. A bytearray can be extended as new network data arrives and has bytes removed after a complete frame is processed. A custom smaller limit is useful for focused tests.

### `FrameDecoder.feed(data)`

1. It accepts bytes-like input and appends it to the saved buffer. Other input types are programming errors and raise `TypeError`.
2. While at least four bytes are buffered, it unpacks the next length prefix.
3. A zero or over-limit length is rejected immediately. This prevents waiting for an invalid frame and limits memory abuse.
4. If the whole body has not arrived yet, the loop stops and leaves the partial frame buffered for the next call.
5. If the body is complete, it copies those body bytes and removes the full frame (prefix plus body) from the buffer.
6. It decodes UTF-8 and parses JSON. Invalid text or JSON raises `ProtocolError`.
7. It checks that the decoded JSON value is an object with a string `type` field.
8. It adds each valid message to a list and continues. This is why one call can return several messages.
9. It returns all complete messages. Any unfinished trailing bytes remain for the next `feed` call.

## What the tests demonstrate

| Test | Behavior checked |
|---|---|
| One complete message | A normal frame turns into the original message object. |
| Split frame | The first partial input returns no message; the rest completes it. |
| Multiple frames | Two frames in one TCP chunk both get decoded. |
| Oversized length | A length above the configured maximum is rejected before its body is received. |
| Invalid JSON | A complete frame with malformed JSON is rejected. |
| Missing `type` | Valid JSON that does not follow the protocol shape is rejected. |

On Windows, run the logic tests from the repository root with:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

These tests check protocol correctness only; they are not performance measurements.

## Viva review

1. Why can't a program assume one `recv()` call equals one application message?
2. Why does the decoder keep incomplete bytes instead of discarding them?
3. What does `!I` mean in `struct.pack` and `struct.unpack`?
4. Why is the maximum length checked before waiting for a body?
5. Why can one `feed` call return multiple decoded messages?

## Deferred item

The Ubuntu environment check is still pending. The friend running the Ubuntu tests should fill in `docs/environment.md`. Windows results must not be reported as performance evidence.
