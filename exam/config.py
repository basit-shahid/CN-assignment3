"""Shared configuration defaults for the exam server project.

Keep values centralized so both server implementations use the same settings.
Tune them only with documented measurements.
"""

MAX_FRAME_BYTES = 64 * 1024
LISTEN_BACKLOG = 128
IDLE_TIMEOUT_SECONDS = 60
READ_TIMEOUT_SECONDS = 10
HEARTBEAT_INTERVAL_SECONDS = 15
