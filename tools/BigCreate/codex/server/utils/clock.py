"""Clock helpers shared by the server and handlers."""

import time


def now_ms() -> int:
    """Return the current Unix timestamp in milliseconds."""

    return time.time_ns() // 1_000_000
