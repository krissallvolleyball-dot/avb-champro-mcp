"""Logging setup. Keeps the Champro API key out of every log line."""

from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

from dotenv import load_dotenv


class RedactKeyFilter(logging.Filter):
    """Replace the CHAMPRO_API_KEY value anywhere in a formatted log message."""

    def filter(self, record: logging.LogRecord) -> bool:
        key = (os.getenv("CHAMPRO_API_KEY") or "").strip()
        if key and len(key) >= 8:
            msg = record.getMessage()
            if key in msg:
                record.msg = msg.replace(key, "<redacted>")
                record.args = None
        return True


def setup_logging() -> None:
    """Configure logging from MCP_LOG_LEVEL / MCP_LOG_FILE."""
    if not load_dotenv():
        env_path = Path(__file__).resolve().parent.parent.parent / ".env"
        if env_path.exists():
            load_dotenv(env_path, override=False)

    level = getattr(logging, os.getenv("MCP_LOG_LEVEL", "INFO").upper(), logging.INFO)
    fmt = "%(asctime)s %(name)s %(levelname)s: %(message)s"
    logging.basicConfig(level=level, format=fmt, force=True)
    root = logging.getLogger()
    root.setLevel(level)

    log_file = os.getenv("MCP_LOG_FILE")
    if log_file:
        try:
            handler = RotatingFileHandler(log_file, maxBytes=5_000_000, backupCount=3)
            handler.setFormatter(logging.Formatter(fmt))
            root.addHandler(handler)
        except Exception:
            pass

    for handler in root.handlers:
        if not any(isinstance(f, RedactKeyFilter) for f in handler.filters):
            handler.addFilter(RedactKeyFilter())

    # httpx/httpcore log full request URLs at INFO/DEBUG, and Champro's GET URLs carry the key.
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)
