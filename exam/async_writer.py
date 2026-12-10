"""Dedicated SQLite writer thread for asyncio save requests."""

import asyncio
import queue
import threading
import time


class WriterClosed(RuntimeError):
    """Raised when a save is submitted after the writer has shut down."""


class WriterQueueFull(RuntimeError):
    """Raised when the bounded save queue has no free slot."""


class AsyncSaveWriter:
    """Batch saves on a worker thread and resolve futures only after commit."""

    def __init__(self, store, batch_window_seconds=0.005,
                 max_batch_size=100, max_pending=512):
        if batch_window_seconds < 0:
            raise ValueError("batch_window_seconds cannot be negative")
        if max_batch_size < 1 or max_pending < 1:
            raise ValueError("batch and queue sizes must be positive")
        self.store = store
        self.batch_window_seconds = float(batch_window_seconds)
        self.max_batch_size = int(max_batch_size)
        self._queue = queue.Queue(maxsize=max_pending)
        self._state_lock = threading.Lock()
        self._closed = False
        self._thread = threading.Thread(
            target=self._run,
            name="sqlite-group-commit-writer",
            daemon=True,
        )
        self._thread.start()

    async def save(self, token, seq, qid, answer, now=None):
        """Await one durable SAVE result from the writer thread."""
        loop = asyncio.get_running_loop()
        future = loop.create_future()
        request = {
            "token": token,
            "seq": seq,
            "qid": qid,
            "answer": answer,
            "now": now,
            "loop": loop,
            "future": future,
        }
        with self._state_lock:
            if self._closed:
                raise WriterClosed("writer has been closed")
            try:
                self._queue.put_nowait(request)
            except queue.Full as exc:
                raise WriterQueueFull("save queue is full") from exc
        return await future

    def close(self, timeout=10.0):
        """Drain queued saves, then stop and join the writer thread."""
        with self._state_lock:
            if self._closed:
                return
            self._closed = True
            self._queue.put(None)
        self._thread.join(timeout)
        if self._thread.is_alive():
            raise TimeoutError("SQLite writer did not stop before timeout")

    def _run(self):
        stopping = False
        while not stopping:
            first = self._queue.get()
            if first is None:
                break
            batch = [first]
            deadline = time.monotonic() + self.batch_window_seconds
            while len(batch) < self.max_batch_size:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                try:
                    item = self._queue.get(timeout=remaining)
                except queue.Empty:
                    break
                if item is None:
                    stopping = True
                    break
                batch.append(item)
            self._commit_batch(batch)

    def _commit_batch(self, batch):
        requests = [
            {key: item[key] for key in ("token", "seq", "qid", "answer", "now")}
            for item in batch
        ]
        try:
            results = self.store.save_answers_batch(requests)
        except Exception as exc:
            for item in batch:
                self._deliver(item, error=exc)
            return

        for item, result in zip(batch, results):
            if isinstance(result, Exception):
                self._deliver(item, error=result)
            else:
                self._deliver(item, result=result)

    @staticmethod
    def _deliver(item, result=None, error=None):
        def finish_future():
            future = item["future"]
            if future.done():
                return
            if error is not None:
                future.set_exception(error)
            else:
                future.set_result(result)

        try:
            item["loop"].call_soon_threadsafe(finish_future)
        except RuntimeError:
            # The event loop has already shut down. The transaction remains
            # committed; no handler remains to receive this result.
            pass
