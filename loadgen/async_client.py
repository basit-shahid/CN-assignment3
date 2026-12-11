"""Small asyncio client used as a building block for the load generator."""

import asyncio

from exam.protocol import FrameDecoder, encode_message


class AsyncExamClient:
    """Keep one TCP connection open and exchange framed exam messages."""

    def __init__(self, reader, writer, timeout=5.0):
        self.reader = reader
        self.writer = writer
        self.timeout = timeout
        self.decoder = FrameDecoder()
        self.pending = []

    @classmethod
    async def connect(cls, host="127.0.0.1", port=9000, timeout=5.0,
                      local_addr=None):
        """Open a TCP connection without blocking other asyncio clients."""
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port, local_addr=local_addr),
            timeout=timeout,
        )
        return cls(reader, writer, timeout=timeout)

    async def request(self, message):
        """Send one message and wait until its response frame is decoded."""
        self.writer.write(encode_message(message))
        await self.writer.drain()

        while not self.pending:
            data = await asyncio.wait_for(
                self.reader.read(4096), timeout=self.timeout
            )
            if not data:
                raise ConnectionError("server closed the connection")
            self.pending.extend(self.decoder.feed(data))

        return self.pending.pop(0)

    async def close(self):
        """Close this client's TCP connection cleanly."""
        self.writer.close()
        await self.writer.wait_closed()
