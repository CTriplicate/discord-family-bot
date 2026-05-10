"""Утилита для логирования."""

from __future__ import annotations

import logging
import sys

from bot.config import CONFIG


def setup_logging() -> logging.Logger:
    """Настраивает логгер бота с цветным выводом в stdout."""
    logger = logging.getLogger("family-bot")
    logger.setLevel(getattr(logging, CONFIG.log_level.upper(), logging.INFO))

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        logging.Formatter(
            fmt="%(asctime)s │ %(levelname)-8s │ %(name)s │ %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )
    logger.addHandler(handler)
    return logger
