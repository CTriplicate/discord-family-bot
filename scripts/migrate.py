#!/usr/bin/env python3
"""Скрипт миграции — применение схемы БД вручную."""

import asyncio
from bot.database import init_db


async def main() -> None:
    print("Запуск миграции…")
    await init_db()
    print("✅ Миграция завершена.")


if __name__ == "__main__":
    asyncio.run(main())
