"""Cog: Система роллов (/roll).

Команды (ровно 4):
  /roll time <duration> <prize> [places]    — ролл с регистрацией по кнопке (30-18000 сек)
  /roll start <delay> <prize> [places]      — отложенный ролл по реакциям (30-172800 сек)
  /roll emergency <message_id> <prize> [places] — мгновенный ролл из реакций
  /roll set <role> [action]                 — добавить/удалить роль для участия

Рандом: Fisher-Yates shuffle + secrets.randbelow (cryptographically secure).
"""

from __future__ import annotations

import asyncio
import secrets

import discord
from discord import app_commands
from discord.ext import commands

from bot.database import Database


# ─────────── View для сбора участников по кнопке ───────────

class RollTimeView(discord.ui.View):
    """Кнопка «Участвовать» для /roll time."""

    def __init__(
        self,
        prize: str,
        places: int,
        allowed_role_ids: list[int],
        timeout: float,
    ) -> None:
        super().__init__(timeout=timeout)
        self.prize = prize
        self.places = places
        self.allowed_role_ids = allowed_role_ids
        self.participants: set[int] = set()
        self.finished = False

    @discord.ui.button(
        label="🎲 Участвовать",
        style=discord.ButtonStyle.green,
        custom_id="roll_join",
    )
    async def join_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if self.finished:
            await interaction.response.send_message(
                "Ролл уже завершён.", ephemeral=True
            )
            return

        # Проверяем роль
        if self.allowed_role_ids:
            user_role_ids = {r.id for r in interaction.user.roles}  # type: ignore[union-attr]
            if not user_role_ids & set(self.allowed_role_ids):
                await interaction.response.send_message(
                    "❌ У вас нет разрешённой роли.", ephemeral=True
                )
                return

        if interaction.user.id in self.participants:
            await interaction.response.send_message(
                "⚠️ Вы уже участвуете!", ephemeral=True
            )
            return

        self.participants.add(interaction.user.id)
        await interaction.response.send_message(
            f"✅ Вы участвуете! Участников: {len(self.participants)}", ephemeral=True
        )

    async def on_timeout(self) -> None:
        self.finished = True
        self.stop()


# ─────────── Cog ───────────

class RollCog(commands.Cog, name="Rolls"):
    """Система случайных роллов."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    group = app_commands.Group(
        name="roll",
        description="Система роллов",
    )

    # ═══════════════════════════════════════════════════════════
    #   /roll time — ролл с кнопкой-регистрацией
    # ═══════════════════════════════════════════════════════════

    @group.command(name="time", description="Начать ролл с регистрацией по кнопке")
    @app_commands.describe(
        duration="Время на регистрацию в секундах (30-18000)",
        prize="Что разыгрывается",
        places="Количество призовых мест (1-10)",
    )
    @app_commands.checks.has_permissions(manage_messages=True)
    async def roll_time(
        self,
        interaction: discord.Interaction,
        duration: app_commands.Range[int, 30, 18000],
        prize: str,
        places: app_commands.Range[int, 1, 10] = 1,
    ) -> None:
        guild_id = interaction.guild_id  # type: ignore[assignment]
        allowed_role_ids = await Database.get_roll_allowed_roles(guild_id)

        # Форматируем время
        mins, secs = divmod(duration, 60)
        hours, mins = divmod(mins, 60)
        parts = []
        if hours:
            parts.append(f"{hours} ч")
        if mins:
            parts.append(f"{mins} мин")
        if secs:
            parts.append(f"{secs} сек")
        time_str = " ".join(parts) if parts else "0 сек"

        embed = discord.Embed(
            title="🎲 РОЛЛ!",
            description=(
                f"**Приз:** {prize}\n"
                f"**Призовых мест:** {places}\n"
                f"**Время регистрации:** {time_str}"
            ),
            color=discord.Color.gold(),
            timestamp=discord.utils.utcnow(),
        )
        if allowed_role_ids:
            roles_text = " ".join(f"<@&{rid}>" for rid in allowed_role_ids)
            embed.add_field(name="Разрешённые роли", value=roles_text, inline=False)
        embed.set_footer(text="Нажмите кнопку 🎲, чтобы участвовать!")

        view = RollTimeView(prize, places, allowed_role_ids, timeout=float(duration))
        await interaction.response.send_message(embed=embed, view=view)

        original_msg = await interaction.original_response()

        # Ждём завершения
        await view.wait()
        view.finished = True

        if not view.participants:
            await original_msg.edit(
                content="⏰ Время вышло! Никто не участвовал.", view=None, embed=None
            )
            return

        # Crypto-safe Fisher-Yates shuffle
        participants = list(view.participants)
        for i in range(len(participants) - 1, 0, -1):
            j = secrets.randbelow(i + 1)
            participants[i], participants[j] = participants[j], participants[i]

        winners = participants[: min(places, len(participants))]

        await Database.log_roll(
            guild_id,
            original_msg.channel.id,
            original_msg.id,
            interaction.user.id,
            places,
            winners,
        )

        winners_mentions = [f"<@{w}>" for w in winners]
        result = discord.Embed(
            title="🎲 Результаты ролла!",
            description=f"**Приз:** {prize}\n**Участников:** {len(view.participants)}",
            color=discord.Color.green(),
            timestamp=discord.utils.utcnow(),
        )
        for idx, mention in enumerate(winners_mentions, 1):
            medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(idx, "🏅")
            result.add_field(name=f"{medal} Место {idx}", value=mention, inline=True)

        await original_msg.edit(content=None, embed=result, view=None)

    # ═══════════════════════════════════════════════════════════
    #   /roll start — отложенный ролл по реакциям
    # ═══════════════════════════════════════════════════════════

    @group.command(
        name="start",
        description="Отложенный ролл — участники реагируют, ролл через N секунд",
    )
    @app_commands.describe(
        delay="Через сколько секунд произойдёт ролл (30-172800)",
        prize="Что разыгрывается",
        places="Количество призовых мест (1-10)",
    )
    @app_commands.checks.has_permissions(manage_messages=True)
    async def roll_start(
        self,
        interaction: discord.Interaction,
        delay: app_commands.Range[int, 30, 172800],
        prize: str,
        places: app_commands.Range[int, 1, 10] = 1,
    ) -> None:
        guild_id = interaction.guild_id  # type: ignore[assignment]
        allowed_role_ids = await Database.get_roll_allowed_roles(guild_id)

        # Форматируем время
        hours, remainder = divmod(delay, 3600)
        mins, secs = divmod(remainder, 60)
        parts = []
        if hours:
            parts.append(f"{hours} ч")
        if mins:
            parts.append(f"{mins} мин")
        if secs:
            parts.append(f"{secs} сек")
        time_str = " ".join(parts)

        embed = discord.Embed(
            title="🎲 Отложенный ролл!",
            description=(
                f"**Приз:** {prize}\n"
                f"**Призовых мест:** {places}\n"
                f"**Ролл через:** {time_str}"
            ),
            color=discord.Color.gold(),
            timestamp=discord.utils.utcnow(),
        )
        if allowed_role_ids:
            roles_text = " ".join(f"<@&{rid}>" for rid in allowed_role_ids)
            embed.add_field(name="Разрешённые роли", value=roles_text, inline=False)
        embed.set_footer(
            text="Ставьте реакцию 🎲 на это сообщение, чтобы участвовать!"
        )

        await interaction.response.send_message(embed=embed)
        msg = await interaction.original_response()

        # Добавляем эмодзи-реакцию для удобства
        try:
            await msg.add_reaction("🎲")
        except discord.HTTPException:
            pass

        # Ждём указанное время
        await asyncio.sleep(delay)

        # Собираем участников из реакций
        try:
            msg = await msg.channel.fetch_message(msg.id)
        except discord.NotFound:
            return

        candidates: set[int] = set()
        for reaction in msg.reactions:
            if str(reaction.emoji) != "🎲":
                continue
            async for user in reaction.users():
                if user.bot:
                    continue
                if not allowed_role_ids:
                    candidates.add(user.id)
                    continue
                member = interaction.guild.get_member(user.id)  # type: ignore[union-attr]
                if member and any(r.id in allowed_role_ids for r in member.roles):
                    candidates.add(user.id)

        if not candidates:
            await msg.edit(content="⏰ Время вышло! Никто не участвовал.", embed=None)
            return

        # Crypto-safe Fisher-Yates
        cands = list(candidates)
        for i in range(len(cands) - 1, 0, -1):
            j = secrets.randbelow(i + 1)
            cands[i], cands[j] = cands[j], cands[i]

        winners = cands[: min(places, len(cands))]
        await Database.log_roll(
            guild_id, msg.channel.id, msg.id, interaction.user.id, places, winners
        )

        winners_mentions = [f"<@{w}>" for w in winners]
        result = discord.Embed(
            title="🎲 Результаты ролла!",
            description=f"**Приз:** {prize}\n**Кандидатов:** {len(candidates)}",
            color=discord.Color.green(),
            timestamp=discord.utils.utcnow(),
        )
        for idx, mention in enumerate(winners_mentions, 1):
            medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(idx, "🏅")
            result.add_field(name=f"{medal} Место {idx}", value=mention, inline=True)

        await msg.edit(embed=result)

    # ═══════════════════════════════════════════════════════════
    #   /roll emergency — мгновенный ролл
    # ═══════════════════════════════════════════════════════════

    @group.command(
        name="emergency",
        description="Мгновенный ролл среди тех, кто поставил реакции на сообщение",
    )
    @app_commands.describe(
        message_id="ID сообщения с реакциями",
        prize="Что разыгрывается",
        places="Количество призовых мест (1-10)",
    )
    @app_commands.checks.has_permissions(manage_messages=True)
    async def roll_emergency(
        self,
        interaction: discord.Interaction,
        message_id: str,
        prize: str,
        places: app_commands.Range[int, 1, 10] = 1,
    ) -> None:
        await interaction.response.defer()

        try:
            msg = await interaction.channel.fetch_message(int(message_id))  # type: ignore[arg-type]
        except (discord.NotFound, ValueError):
            await interaction.followup.send(
                "❌ Сообщение не найдено.", ephemeral=True
            )
            return

        allowed_role_ids = await Database.get_roll_allowed_roles(interaction.guild_id)  # type: ignore[arg-type]
        candidates: set[int] = set()

        for reaction in msg.reactions:
            async for user in reaction.users():
                if user.bot:
                    continue
                if not allowed_role_ids:
                    candidates.add(user.id)
                    continue
                member = interaction.guild.get_member(user.id)  # type: ignore[union-attr]
                if member and any(r.id in allowed_role_ids for r in member.roles):
                    candidates.add(user.id)

        if not candidates:
            await interaction.followup.send(
                "❌ Нет подходящих участников с реакциями.", ephemeral=True
            )
            return

        cands = list(candidates)
        for i in range(len(cands) - 1, 0, -1):
            j = secrets.randbelow(i + 1)
            cands[i], cands[j] = cands[j], cands[i]

        winners = cands[: min(places, len(cands))]
        await Database.log_roll(
            interaction.guild_id,  # type: ignore[arg-type]
            interaction.channel_id,
            msg.id,
            interaction.user.id,
            places,
            winners,
        )

        winners_mentions = [f"<@{w}>" for w in winners]
        embed = discord.Embed(
            title="🎲 Мгновенный ролл!",
            description=f"**Приз:** {prize}\n**Кандидатов:** {len(candidates)}",
            color=discord.Color.green(),
            timestamp=discord.utils.utcnow(),
        )
        for idx, mention in enumerate(winners_mentions, 1):
            medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(idx, "🏅")
            embed.add_field(name=f"{medal} Место {idx}", value=mention, inline=True)

        await interaction.followup.send(embed=embed)

    # ═══════════════════════════════════════════════════════════
    #   /roll set — добавить/удалить роль для участия
    # ═══════════════════════════════════════════════════════════

    @group.command(name="set", description="Добавить или удалить роль для участия в ролле")
    @app_commands.describe(
        role="Роль, участники которой могут участвовать",
        action="Добавить или удалить роль",
    )
    @app_commands.choices(action=[
        app_commands.Choice(name="Добавить", value="add"),
        app_commands.Choice(name="Удалить", value="remove"),
    ])
    @app_commands.checks.has_permissions(administrator=True)
    async def roll_set(
        self,
        interaction: discord.Interaction,
        role: discord.Role,
        action: str = "add",
    ) -> None:
        guild_id = interaction.guild_id  # type: ignore[assignment]

        if action == "add":
            await Database.add_roll_allowed_role(guild_id, role.id)
            await interaction.response.send_message(
                f"✅ Роль {role.mention} добавлена.", ephemeral=True
            )
        elif action == "remove":
            await Database.remove_roll_allowed_role(guild_id, role.id)
            await interaction.response.send_message(
                f"🗑️ Роль {role.mention} удалена.", ephemeral=True
            )

        # Показываем текущий список ролей
        role_ids = await Database.get_roll_allowed_roles(guild_id)
        if role_ids:
            lines = []
            for rid in role_ids:
                r = interaction.guild.get_role(rid)  # type: ignore[union-attr]
                lines.append(f"• {r.mention}" if r else f"• ID:{rid} (не найдена)")
            embed = discord.Embed(
                title="Разрешённые роли для роллов",
                description="\n".join(lines),
                color=discord.Color.gold(),
            )
            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            await interaction.followup.send(
                "Разрешённые роли не настроены (ролл открыт для всех).",
                ephemeral=True,
            )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(RollCog(bot))
