# Ported Arbox core: legacy DTOs, comments and fixture codes are not verified Fizikal contracts.
"""An in-place reply to one actionable notification, on its source channel."""
from dataclasses import dataclass, field


@dataclass
class NotificationReply:
    text: str
    buttons: list[list[dict]] = field(default_factory=list)
    tag: str | None = None
    result: dict | None = None
