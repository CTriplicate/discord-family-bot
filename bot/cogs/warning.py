"""Cog: Система штрафов (/warning).

Команды (ровно 5):
  /warning set <role> [action]   — добавить/удалить штрафную роль
  /warning roles <role> [action] — добавить/удалить таргет-роль
  /warning add                   — выдать штраф (интерактив: выбор → причина в модалке)
  /warning remove <user>         — снять штраф (без причины)
  /warning list                  — список текущих штрафников
"""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from bot.database import Database


# ─────────── Модальное окно для причины штрафа ───────────

class WarningReasonModal(discord.ui.Modal, title="Причина штрафа"):
    reason = discord.ui.TextInput(
        label="Причина штрафа",
        style=discord.TextStyle.paragraph,
        placeholder="Опишите причину...",
        required=False,
        max_length=1000,
    )

    def __init__(
        self,
        member: discord.Member,
        role: discord.Role,
        guild_id: int,
        moderator: discord.User,
    ) -> None:
        super().__init__()
        self.member = member
        self.role = role
        self.guild_id = guild_id
        self.moderator = moderator

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            await self.member.add_roles(
                self.role,
                reason=f"Штраф от {self.moderator}: {self.reason.value or 'без причины'}",
            )
        except discord.Forbidden:
            await interaction.response.send_message(
                "❌ Недостаточно прав для выдачи роли.", ephemeral=True
            )
            return

        await Database.log_warning(
            self.guild_id,
            self.moderator.id,
            self.member.id,
            self.role.id,
            self.reason.value or None,
        )

        embed = discord.Embed(
            title="⚠️ Штраф выдан",
            color=discord.Color.red(),
            timestamp=discord.utils.utcnow(),
        )
        embed.add_field(name="Участник", value=self.member.mention, inline=True)
        embed.add_field(name="Штрафная роль", value=self.role.mention, inline=True)
        embed.add_field(name="Модератор", value=self.moderator.mention, inline=True)
        if self.reason.value:
            embed.add_field(name="Причина", value=self.reason.value, inline=False)

        await interaction.response.edit_message(content=None, embed=embed, view=None)


# ─────────── Cog ───────────

class WarningCog(commands.Cog, name="Warnings"):
    """Штрафная система с настраиваемыми ролями."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    group = app_commands.Group(
        name="warning",
        description="Система штрафов",
    )

    # ═══════════════════════════════════════════════════════════
    #   /warning set — добавить/удалить штрафную роль
    # ═══════════════════════════════════════════════════════════

    @group.command(name="set", description="Добавить или удалить штрафную роль")
    @app_commands.describe(
        role="Роль, которая будет выдаваться при штрафе",
        action="Добавить или удалить роль",
    )
    @app_commands.choices(action=[
        app_commands.Choice(name="Добавить", value="add"),
        app_commands.Choice(name="Удалить", value="remove"),
    ])
    @app_commands.checks.has_permissions(administrator=True)
    async def warning_set(
        self,
        interaction: discord.Interaction,
        role: discord.Role,
        action: str = "add",
    ) -> None:
        guild_id = interaction.guild_id  # type: ignore[assignment]

        if action == "add":
            await Database.add_penalty_role(guild_id, role.id)
            await interaction.response.send_message(
                f"✅ Штрафная роль {role.mention} добавлена.", ephemeral=True
            )
        elif action == "remove":
            await Database.remove_penalty_role(guild_id, role.id)
            await interaction.response.send_message(
                f"🗑️ Штрафная роль {role.mention} удалена.", ephemeral=True
            )

        # Показываем текущий список штрафных ролей
        role_ids = await Database.get_penalty_roles(guild_id)
        if role_ids:
            lines = []
            for rid in role_ids:
                r = interaction.guild.get_role(rid)  # type: ignore[union-attr]
                lines.append(f"• {r.mention}" if r else f"• ID:{rid} (не найдена)")
            embed = discord.Embed(
                title="Текущие штрафные роли",
                description="\n".join(lines),
                color=discord.Color.red(),
            )
            await interaction.followup.send(embed=embed, ephemeral=True)

    # ═══════════════════════════════════════════════════════════
    #   /warning roles — добавить/удалить таргет-роль
    # ═══════════════════════════════════════════════════════════

    @group.command(name="roles", description="Добавить или удалить таргет-роль (кому можно штраф)")
    @app_commands.describe(
        role="Роль, чьи участники могут получить штраф",
        action="Добавить или удалить роль",
    )
    @app_commands.choices(action=[
        app_commands.Choice(name="Добавить", value="add"),
        app_commands.Choice(name="Удалить", value="remove"),
    ])
    @app_commands.checks.has_permissions(administrator=True)
    async def warning_roles(
        self,
        interaction: discord.Interaction,
        role: discord.Role,
        action: str = "add",
    ) -> None:
        guild_id = interaction.guild_id  # type: ignore[assignment]

        if action == "add":
            await Database.add_target_role(guild_id, role.id)
            await interaction.response.send_message(
                f"✅ Таргет-роль {role.mention} добавлена.", ephemeral=True
            )
        elif action == "remove":
            await Database.remove_target_role(guild_id, role.id)
            await interaction.response.send_message(
                f"🗑️ Таргет-роль {role.mention} удалена.", ephemeral=True
            )

        # Показываем текущий список таргет-ролей
        role_ids = await Database.get_target_roles(guild_id)
        if role_ids:
            lines = []
            for rid in role_ids:
                r = interaction.guild.get_role(rid)  # type: ignore[union-attr]
                lines.append(f"• {r.mention}" if r else f"• ID:{rid} (не найдена)")
            embed = discord.Embed(
                title="Текущие таргет-роли",
                description="\n".join(lines),
                color=discord.Color.orange(),
            )
            await interaction.followup.send(embed=embed, ephemeral=True)

    # ═══════════════════════════════════════════════════════════
    #   /warning add — выдать штраф
    # ═══════════════════════════════════════════════════════════

    @group.command(name="add", description="Выдать штраф участнику")
    async def warning_add(self, interaction: discord.Interaction) -> None:
        guild_id = interaction.guild_id  # type: ignore[assignment]
        if interaction.guild is None:
            return

        # Проверяем таргет-роли
        target_role_ids = await Database.get_target_roles(guild_id)
        if not target_role_ids:
            await interaction.response.send_message(
                "❌ Таргет-роли не настроены. Используйте `/warning roles`.",
                ephemeral=True,
            )
            return

        # Фильтруем участников по таргет-ролям
        target_members = [
            m for m in interaction.guild.members
            if not m.bot and any(r.id in target_role_ids for r in m.roles)
        ]
        if not target_members:
            await interaction.response.send_message(
                "❌ Нет участников с таргет-ролями.", ephemeral=True
            )
            return

        # Шаг 1: Select Menu — выбор участника
        options = [
            discord.SelectOption(
                label=m.display_name[:100],
                value=str(m.id),
                description=f"ID: {m.id}",
            )
            for m in target_members[:25]
        ]
        user_select = discord.ui.Select(
            placeholder="Выберите участника...",
            options=options,
        )
        view = discord.ui.View(timeout=120)
        view.add_item(user_select)

        async def on_user_selected(sel_interaction: discord.Interaction) -> None:
            if sel_interaction.user != interaction.user:
                await sel_interaction.response.send_message(
                    "Не вы вызвали команду.", ephemeral=True
                )
                return

            selected_user_id = int(sel_interaction.data["values"][0])  # type: ignore[index]
            member = interaction.guild.get_member(selected_user_id)  # type: ignore[union-attr]
            if member is None:
                await sel_interaction.response.send_message(
                    "Участник не найден.", ephemeral=True
                )
                return

            # Шаг 2: Select Menu — выбор штрафной роли
            penalty_role_ids = await Database.get_penalty_roles(guild_id)
            if not penalty_role_ids:
                await sel_interaction.response.send_message(
                    "❌ Штрафные роли не настроены. Используйте `/warning set`.",
                    ephemeral=True,
                )
                return

            role_options = []
            for rid in penalty_role_ids:
                role = interaction.guild.get_role(rid)  # type: ignore[union-attr]
                if role:
                    role_options.append(
                        discord.SelectOption(label=role.name[:100], value=str(role.id))
                    )

            if not role_options:
                await sel_interaction.response.send_message(
                    "❌ Штрафные роли не найдены на сервере.", ephemeral=True
                )
                return

            role_select = discord.ui.Select(
                placeholder="Выберите штрафную роль...",
                options=role_options,
            )
            role_view = discord.ui.View(timeout=120)
            role_view.add_item(role_select)

            async def on_role_selected(
                role_interaction: discord.Interaction,
            ) -> None:
                if role_interaction.user != interaction.user:
                    await role_interaction.response.send_message(
                        "Не вы вызвали команду.", ephemeral=True
                    )
                    return

                selected_role_id = int(role_interaction.data["values"][0])  # type: ignore[index]
                role = interaction.guild.get_role(selected_role_id)  # type: ignore[union-attr]
                if role is None:
                    await role_interaction.response.send_message(
                        "Роль не найдена.", ephemeral=True
                    )
                    return

                # Шаг 3: Модальное окно для причины
                modal = WarningReasonModal(member, role, guild_id, interaction.user)
                await role_interaction.response.send_modal(modal)

            role_select.callback = on_role_selected
            await sel_interaction.response.edit_message(
                content=f"Выберите штрафную роль для **{member.display_name}**:",
                view=role_view,
            )

        user_select.callback = on_user_selected
        await interaction.response.send_message(
            "📋 Выберите участника для штрафа:", view=view, ephemeral=True
        )

    # ═══════════════════════════════════════════════════════════
    #   /warning remove — снять штраф (без причины)
    # ═══════════════════════════════════════════════════════════

    @group.command(name="remove", description="Снять штрафную роль с участника")
    @app_commands.describe(user="Участник, с которого снимаем штраф")
    @app_commands.checks.has_permissions(manage_roles=True)
    async def warning_remove(
        self, interaction: discord.Interaction, user: discord.Member
    ) -> None:
        if interaction.guild is None:
            return

        penalty_role_ids = await Database.get_penalty_roles(interaction.guild_id)  # type: ignore[arg-type]
        member_penalty_roles = [r for r in user.roles if r.id in penalty_role_ids]

        if not member_penalty_roles:
            await interaction.response.send_message(
                f"❌ У {user.mention} нет штрафных ролей.", ephemeral=True
            )
            return

        # Снимаем все штрафные роли сразу (без запроса причины)
        try:
            await user.remove_roles(
                *member_penalty_roles,
                reason=f"Снятие штрафа: {interaction.user}",
            )
        except discord.Forbidden:
            await interaction.response.send_message(
                "❌ Недостаточно прав для снятия роли.", ephemeral=True
            )
            return

        roles_text = ", ".join(r.mention for r in member_penalty_roles)
        embed = discord.Embed(
            title="✅ Штраф снят",
            color=discord.Color.green(),
            timestamp=discord.utils.utcnow(),
        )
        embed.add_field(name="Участник", value=user.mention, inline=True)
        embed.add_field(name="Сняты роли", value=roles_text, inline=True)
        embed.add_field(name="Модератор", value=interaction.user.mention, inline=True)

        await interaction.response.send_message(embed=embed)

    # ═══════════════════════════════════════════════════════════
    #   /warning list — список штрафников
    # ═══════════════════════════════════════════════════════════

    @group.command(name="list", description="Показать всех текущих штрафников")
    async def warning_list(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return

        penalty_role_ids = await Database.get_penalty_roles(interaction.guild_id)  # type: ignore[arg-type]
        if not penalty_role_ids:
            await interaction.response.send_message(
                "❌ Штрафные роли не настроены. Используйте `/warning set`.",
                ephemeral=True,
            )
            return

        # Собираем штрафников с группировкой по ролям
        role_to_members: dict[int, list[discord.Member]] = {}
        for member in interaction.guild.members:
            if member.bot:
                continue
            for role in member.roles:
                if role.id in penalty_role_ids:
                    role_to_members.setdefault(role.id, []).append(member)

        if not role_to_members:
            await interaction.response.send_message(
                "✅ Никто не имеет штрафных ролей!", ephemeral=True
            )
            return

        embed = discord.Embed(
            title="⚠️ Текущие штрафники",
            color=discord.Color.red(),
            timestamp=discord.utils.utcnow(),
        )

        total = 0
        for role_id, members in role_to_members.items():
            role = interaction.guild.get_role(role_id)
            role_name = role.name if role else f"ID:{role_id}"
            total += len(members)

            lines = [f"• {m.mention}" for m in members]
            value = "\n".join(lines[:20])
            if len(lines) > 20:
                value += f"\n... и ещё {len(lines) - 20}"

            embed.add_field(
                name=f"📛 {role_name} — {len(members)} чел.",
                value=value,
                inline=False,
            )

        embed.set_footer(text=f"Всего штрафников: {total}")
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(WarningCog(bot))
