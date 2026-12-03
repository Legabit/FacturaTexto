"""Structured JSON logging and secret scrubbing utilities."""

import json
import logging
import re
from datetime import UTC, datetime
from typing import Any

_SENSITIVE_KEY_PATTERN = re.compile(
    r"(password|passwd|secret|token|api_key|private_key|authorization|cookie|csd_key)",
    re.IGNORECASE,
)
_REDACTED = "[REDACTED]"


def scrub_mapping(value: Any) -> Any:
    """Recursively redact sensitive fields in dicts/lists prior to log emission."""
    if isinstance(value, dict):
        return {
            k: (_REDACTED if _SENSITIVE_KEY_PATTERN.search(str(k)) else scrub_mapping(v))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [scrub_mapping(item) for item in value]
    if isinstance(value, tuple):
        return tuple(scrub_mapping(item) for item in value)
    return value


class SecretScrubbingFilter(logging.Filter):
    """Logging filter that scrubs sensitive attributes from LogRecords."""

    def filter(self, record: logging.LogRecord) -> bool:
        for attr in ("org_id", "user_id", "draft_id", "wamid", "extra_data"):
            if hasattr(record, attr):
                setattr(record, attr, scrub_mapping(getattr(record, attr)))
        if isinstance(record.args, (dict, tuple)):
            record.args = scrub_mapping(record.args)
        return True


class JsonFormatter(logging.Formatter):
    """Formats log records as single-line JSON payloads."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for attr in ("org_id", "user_id", "draft_id", "wamid"):
            val = getattr(record, attr, None)
            if val is not None:
                payload[attr] = str(val)
        extra_data = getattr(record, "extra_data", None)
        if extra_data is not None:
            payload["extra"] = scrub_mapping(extra_data)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)
