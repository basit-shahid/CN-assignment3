"""Shared configuration defaults for the exam server project.

Keep values centralized so both server implementations use the same settings.
Tune them only with documented measurements.
"""

MAX_FRAME_BYTES = 64 * 1024
LISTEN_BACKLOG = 128
IDLE_TIMEOUT_SECONDS = 60
READ_TIMEOUT_SECONDS = 10
HEADER_TIMEOUT_SECONDS = 5
HEARTBEAT_INTERVAL_SECONDS = 15
MAX_CONNECTIONS = 2000
MAX_INFLIGHT_REQUESTS = 512
PRELOGIN_PER_IP_LIMIT = 64
PER_SESSION_CONNECTION_LIMIT = 2
BUSY_RETRY_AFTER_SECONDS = 1
