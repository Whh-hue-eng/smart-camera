"""Extensible message-type router."""

from collections.abc import Awaitable, Callable
from typing import Any

from .handlers.image_frame import handle as image_frame_handler

Handler = Callable[[dict, Any], Awaitable[dict]]

ROUTES: dict[str, Handler] = {
    "image_frame": image_frame_handler,
}


def register(message_type: str, handler: Handler) -> None:
    """Register a new message type without changing main.py."""

    ROUTES[message_type] = handler


async def dispatch(message: dict, session: Any) -> dict:
    """Dispatch a decoded JSON object to its registered handler."""

    message_type = message.get("type")
    if not isinstance(message_type, str):
        raise ValueError("message type is required")
    handler = ROUTES.get(message_type)
    if handler is None:
        raise ValueError(f"unsupported message type: {message_type}")
    return await handler(message, session)
