"""Точка входа бота.

Запуск: python -m bot.main
"""

from __future__ import annotations

import asyncio
import pathlib

import discord
from discord import app_commands
from discord.ext import commands

from bot.config import CONFIG
from bot.database import init_db
from bot.utils.logger import setup_logging

logger = setup_logging()

COGS_DIR = pathlib.Path(__file__).parent / "cogs"


class FamilyBot(commands.Bot):
    """Кастомный класс бота с инициализацией БД и автозагрузкой когов."""

    def __init__(self) -> None:
        intents = discord.Intents.default()
        intents.members = True
        intents.message_content = True
        intents.reactions = True

        super().__init__(
            command_prefix="!",
            intents=intents,
        )

    async def setup_hook(self) -> None:
        """Вызывается один раз при старте — загружаем когив и инициализируем БД."""
        logger.info("Инициализация базы данных...")
        await init_db()
        logger.info("БД готова.")

        # Автозагрузка всех когов из bot/cogs/
        for cog_file in COGS_DIR.glob("*.py"):
            if cog_file.name.startswith("_"):
                continue
            cog_name = f"bot.cogs.{cog_file.stem}"
            try:
                await self.load_extension(cog_name)
                logger.info("Загружен ког: %s", cog_name)
            except Exception:
                logger.exception("Ошибка загрузки кога %s", cog_name)

        # Синхронизируем слэш-команды с конкретной гильдией (мгновенно)
        # или глобально (до 1 часа)
        if CONFIG.guild_id:
            guild = discord.Object(id=CONFIG.guild_id)
            # Копируем глобальные команды в гильдию и синхронизируем
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
            logger.info(
                "Слэш-команды синхронизированы с гильдией %s (%d команд)",
                CONFIG.guild_id,
                len(synced),
            )
        else:
            logger.warning(
                "GUILD_ID не задан! Синхронизация глобальная — может занять до 1 часа. "
                "Рекомендуется задать GUILD_ID в переменных окружения."
            )
            synced = await self.tree.sync()
            logger.info(
                "Слэш-команды синхронизированы глобально (%d команд).", len(synced)
            )

    async def on_ready(self) -> None:
        logger.info(
            "Бот запущен: %s (ID: %s) | Гильдий: %d",
            self.user,
            self.user.id if self.user else "N/A",
            len(self.guilds),
        )

    async def on_app_command_error(
        self,
        interaction: discord.Interaction,
        error: app_commands.AppCommandError,
    ) -> None:
        """Глобальный обработчик ошибок слэш-команд — чтобы interaction не зависал."""
        # Если уже ответили — используем followup
        if interaction.response.is_done():
            send = interaction.followup.send
        else:
            send = interaction.response.send_message

        if isinstance(error, app_commands.CheckFailure):
            await send(
                "❌ У вас нет прав для использования этой команды.",
                ephemeral=True,
            )
        elif isinstance(error, app_commands.CommandOnCooldown):
            await send(
                f"⏳ Команда на перезарядке. Попробуйте через {error.retry_after:.0f} сек.",
                ephemeral=True,
            )
        else:
            logger.exception(
                "Ошибка в команде /%s: %s", interaction.command, error
            )
            await send(
                "❌ Произошла ошибка при выполнении команды. Попробуйте позже.",
                ephemeral=True,
            )


async def main() -> None:
    async with FamilyBot() as bot:
        await bot.start(CONFIG.token)


if __name__ == "__main__":
    asyncio.run(main())
