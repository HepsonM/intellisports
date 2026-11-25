"""Logs estruturados em JSON. Só campos de uma lista fechada entram no registro."""

import json
import logging
import sys
from datetime import UTC, datetime

_EXTRA_FIELDS = (
    "method",
    "path",
    "status",
    "duration_ms",
    "provider",
    "result",
    "user_id",
    "error_type",
    "n",
)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, object] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        entry.update({name: getattr(record, name) for name in _EXTRA_FIELDS if hasattr(record, name)})
        if record.exc_info and record.exc_info[0]:
            # Só o tipo da exceção: a mensagem e o traceback podem conter dados sensíveis.
            entry["exception"] = record.exc_info[0].__name__
        return json.dumps(entry, ensure_ascii=False)


def configure_logging() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.INFO)
