"""Logs as NDJSON on stderr, tagged with the request id of the envelope."""

import json
import logging
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime


class NdjsonFormatter(logging.Formatter):
    def __init__(self, request_id: str) -> None:
        super().__init__()
        self._request_id = request_id

    def format(self, record: logging.LogRecord) -> str:
        # `extra={"progress": (stage, percent)}` is the progress line of the contract.
        if progress := getattr(record, "progress", None):
            stage, percent = progress
            said = {"type": "progress", "stage": stage, "pct": percent}
            return json.dumps(said | {"request_id": self._request_id})
        line = {
            "type": "log",
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": self._request_id,
        }
        if record.exc_info:
            line["exception"] = self.formatException(record.exc_info)
        return json.dumps(line, ensure_ascii=False)


@contextmanager
def ndjson_logging(request_id: str) -> Iterator[None]:
    """Route logs and Python warnings to stderr while a command runs."""
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(NdjsonFormatter(request_id))
    root = logging.getLogger()
    previous_handlers, previous_level = root.handlers, root.level
    # `httpx` logs each address at INFO, and one may carry what is not to be said, as the
    # number of a paid job.
    requests = logging.getLogger("httpx")
    previous_requests_level = requests.level
    requests.setLevel(logging.WARNING)
    root.handlers = [handler]
    root.setLevel(logging.INFO)
    logging.captureWarnings(True)
    try:
        yield
    finally:
        logging.captureWarnings(False)
        root.handlers = previous_handlers
        root.setLevel(previous_level)
        requests.setLevel(previous_requests_level)
