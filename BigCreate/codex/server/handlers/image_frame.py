"""Handler for image_frame messages."""

import asyncio
import base64
import binascii
import importlib
import uuid
from pathlib import Path
from typing import Any

from .. import config


def _processor_module():
    if config.MOCK_MODE:
        return importlib.import_module("server.handlers.mock_processor")
    return importlib.import_module(config.PROCESSOR_MODULE)


def _decode_frame(value: Any) -> bytes:
    if not isinstance(value, str) or not value:
        raise ValueError("data must be a non-empty base64 string")
    if value.startswith("data:"):
        raise ValueError("data must not include a data URL prefix")
    try:
        decoded = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("data is not valid base64") from exc
    if not decoded:
        raise ValueError("decoded image is empty")
    return decoded


async def handle(message: dict, session: Any) -> dict:
    """Validate, decode, optionally save, and process one image frame."""

    required = ("type", "data", "timestamp")
    missing = [field for field in required if field not in message]
    if missing:
        raise ValueError("missing required fields: " + ", ".join(missing))
    if message["type"] != "image_frame":
        raise ValueError("type must be image_frame")
    if not isinstance(message["timestamp"], (int, float)):
        raise ValueError("timestamp must be a number")

    jpeg_bytes = _decode_frame(message["data"])
    timestamp = int(message["timestamp"])
    session.last_frame = jpeg_bytes
    session.last_timestamp = timestamp

    if config.SAVE_FRAMES:
        Path(config.SAVED_FRAMES_DIR).mkdir(parents=True, exist_ok=True)
        target = Path(config.SAVED_FRAMES_DIR) / f"{timestamp}_{uuid.uuid4().hex}.jpg"
        target.write_bytes(jpeg_bytes)

    processor = _processor_module()
    result = await asyncio.to_thread(processor.process, jpeg_bytes, timestamp)
    if not isinstance(result, dict):
        raise TypeError("processor.process() must return a dict")
    return result
