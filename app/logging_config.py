"""Structured application logging to console and the persistent data volume."""

import logging
from logging.handlers import RotatingFileHandler

from app.config import settings


def configure_logging() -> None:
    """Configure bounded file logs without recording page form values or secrets."""
    settings.ensure_directories()
    root = logging.getLogger()
    if root.handlers:
        return
    root.setLevel(getattr(logging, settings.log_level, logging.INFO))
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    console = logging.StreamHandler()
    console.setFormatter(formatter)
    file_handler = RotatingFileHandler(settings.logs_dir / "application.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    file_handler.setFormatter(formatter)
    root.addHandler(console)
    root.addHandler(file_handler)
