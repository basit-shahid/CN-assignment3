"""Small thread-safe counters and latency histogram with optional CSV output."""

import csv
import threading
import time
from pathlib import Path


class Metrics:
    BUCKETS = (0.001, 0.005, 0.01, 0.05, 0.1, 0.5, 1.0)

    def __init__(self):
        self._lock = threading.Lock()
        self._counters = {}
        self._latency_counts = {bound: 0 for bound in self.BUCKETS}
        self._latency_counts["+Inf"] = 0
        self._csv_thread = None
        self._stop_event = threading.Event()

    def increment(self, name, amount=1):
        with self._lock:
            self._counters[name] = self._counters.get(name, 0) + amount

    def observe_latency(self, name, seconds):
        """Record a duration in seconds in fixed upper-bound buckets."""
        if seconds < 0:
            raise ValueError("latency cannot be negative")
        self.increment(name + "_latency_observations")
        with self._lock:
            for bound in self.BUCKETS:
                if seconds <= bound:
                    self._latency_counts[bound] += 1
            self._latency_counts["+Inf"] += 1

    def snapshot(self):
        with self._lock:
            values = dict(self._counters)
            for bound, count in self._latency_counts.items():
                key = ("latency_le_" + str(bound) if bound != "+Inf"
                       else "latency_all")
                values[key] = count
            return values

    def start_csv_writer(self, path, interval_seconds=1.0):
        if interval_seconds <= 0:
            raise ValueError("interval_seconds must be positive")
        if self._csv_thread is not None:
            raise RuntimeError("CSV writer already started")
        self._stop_event.clear()
        self._csv_thread = threading.Thread(
            target=self._write_csv_loop,
            args=(Path(path), float(interval_seconds)),
            name="metrics-csv-writer",
            daemon=True,
        )
        self._csv_thread.start()

    def _write_csv_loop(self, path, interval):
        while not self._stop_event.wait(interval):
            path.parent.mkdir(parents=True, exist_ok=True)
            exists = path.exists() and path.stat().st_size > 0
            with path.open("a", newline="", encoding="utf-8") as output:
                writer = csv.writer(output)
                if not exists:
                    writer.writerow(("timestamp", "metric", "value"))
                timestamp = time.time()
                for name, value in self.snapshot().items():
                    writer.writerow((timestamp, name, value))

    def stop_csv_writer(self):
        self._stop_event.set()
        if self._csv_thread is not None:
            self._csv_thread.join()
            self._csv_thread = None
