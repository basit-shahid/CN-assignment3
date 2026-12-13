"""Shared configuration defaults for the exam server project.

Keep values centralized so both server implementations use the same settings.
Tune them only with documented measurements.
"""

MAX_FRAME_BYTES = 64 * 1024
LISTEN_BACKLOG = 128
TCP_NODELAY_DEFAULT = True
TCP_KEEPALIVE_DEFAULT = True
IDLE_TIMEOUT_SECONDS = 60
# Allow the default 15-second application heartbeat plus scheduling jitter;
# two missed heartbeat opportunities (30 seconds) close an idle peer.
READ_TIMEOUT_SECONDS = 30
HEADER_TIMEOUT_SECONDS = 5
HEARTBEAT_INTERVAL_SECONDS = 15
TCP_KEEPALIVE_IDLE_SECONDS = IDLE_TIMEOUT_SECONDS
TCP_KEEPALIVE_INTERVAL_SECONDS = HEARTBEAT_INTERVAL_SECONDS
TCP_KEEPALIVE_COUNT = 3
MAX_CONNECTIONS = 2000
MAX_INFLIGHT_REQUESTS = 512
PRELOGIN_PER_IP_LIMIT = 64
PER_SESSION_CONNECTION_LIMIT = 2
BUSY_RETRY_AFTER_SECONDS = 1
