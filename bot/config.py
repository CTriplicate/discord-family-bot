"""Центральная конфигурация бота через .env и переменные окружения."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class BotConfig:
    """Неизменяемая конфигурация — загружается один раз при старте."""

    token: str = field(default_factory=lambda: os.getenv("DISCORD_TOKEN", ""))
    guild_id: int = field(default_factory=lambda: int(os.getenv("GUILD_ID", "0")))
    db_path: str = field(default_factory=lambda: os.getenv("DB_PATH", os.getenv("DATABASE_URL", "./data/bot.db")))
    log_level: str = field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO"))

    def __post_init__(self) -> None:
        if not self.token:
            msg = "DISCORD_TOKEN не задан. Установите переменную окружения или добавьте в .env"
            raise ValueError(msg)


CONFIG = BotConfig()
