"""Unified logging helpers."""

import logging


LOGGER = logging.getLogger("camera_server")


def configure(level: str = "INFO") -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def log_frame(
    frame_type: str,
    size: int,
    timestamp: object,
    elapsed_ms: float,
    remote: object = None,
) -> None:
    LOGGER.info(
        "frame remote=%s type=%s size=%d timestamp=%s processing_ms=%.2f",
        remote,
        frame_type,
        size,
        timestamp,
        elapsed_ms,
    )
