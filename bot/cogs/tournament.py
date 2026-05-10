"""Cog: Система турниров с сеткой (/1vs1, /2vs2, /3vs3).

Быстрые команды:
  /1vs1 <description>                — создать турнир 1v1
  /2vs2 <description>                — создать турнир 2v2
  /3vs3 <description>                — создать турнир 3v3

Управление турниром:
  /tournament condition <id>         — добавить условие (модальное окно)
  /tournament begin <id>             — сгенерировать сетку и начать
  /tournament win <match_id> @winner — отметить победителя матча
  /tournament bracket <id>           — показать текущую сетку
  /tournament cancel <id>            — отменить турнир
"""

from __future__ import annotations

import secrets

import discord
from discord import app_commands
from discord.ext import commands

from bot.database import Database


# ─────────── Модальные формы ───────────

class ConditionModal(discord.ui.Modal, title="Условие турнира"):
    description = discord.ui.TextInput(
        label="Описание условия",
        style=discord.TextStyle.paragraph,
        placeholder="Опишите, что должен предоставить участник...",
        max_length=1000,
    )
    requires_media = discord.ui.TextInput(
        label="Нужен скрин/видео? (да/нет)",
        style=discord.TextStyle.short,
        placeholder="да или нет",
        max_length=3,
        default="нет",
    )

    def __init__(self, tournament_id: int) -> None:
        super().__init__()
        self.tournament_id = tournament_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        needs_media = self.requires_media.value.strip().lower() in (
            "да",
            "yes",
            "1",
            "true",
        )
        condition_id = await Database.add_tournament_condition(
            self.tournament_id, self.description.value, needs_media
        )
        media_label = (
            "Скрин/видео обязательно" if needs_media else "Только текст"
        )
        await interaction.response.send_message(
            f"✅ Условие #{condition_id} добавлено: {media_label}\n"
            f"> {self.description.value[:200]}",
            ephemeral=True,
        )


class ParticipantResponseModal(discord.ui.Modal, title="Заполнение условия"):
    answer = discord.ui.TextInput(
        label="Ваш ответ",
        style=discord.TextStyle.paragraph,
        placeholder="Введите текст ответа...",
        max_length=1500,
    )
    media_url = discord.ui.TextInput(
        label="Ссылка на скрин/видео (если требуется)",
        style=discord.TextStyle.short,
        placeholder="https://...",
        required=False,
        max_length=500,
    )

    def __init__(
        self, participant_id: int, condition_id: int, condition_desc: str
    ) -> None:
        super().__init__()
        self.participant_id = participant_id
        self.condition_id = condition_id
        self.answer.label = condition_desc[:45]  # type: ignore[assignment]

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await Database.add_response(
            self.participant_id,
            self.condition_id,
            self.answer.value,
            self.media_url.value or None,
        )
        await interaction.response.send_message(
            "✅ Ответ сохранён!", ephemeral=True
        )


# ─────────── View: запись на турнир + заполнение условий ───────────

class TournamentJoinView(discord.ui.View):
    """Кнопки для записи и заполнения условий."""

    def __init__(self, tournament_id: int, mode: str) -> None:
        super().__init__(timeout=None)
        self.tournament_id = tournament_id
        self.mode = mode

    @discord.ui.button(
        label="⚔️ Записаться",
        style=discord.ButtonStyle.green,
        custom_id="tourn_join",
    )
    async def join_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        tournament = await Database.get_tournament(self.tournament_id)
        if tournament is None or tournament["status"] != "registration":
            await interaction.response.send_message(
                "❌ Запись закрыта.", ephemeral=True
            )
            return

        participants = await Database.get_participants(self.tournament_id)
        if any(p["user_id"] == interaction.user.id for p in participants):
            await interaction.response.send_message(
                "⚠️ Вы уже записаны!", ephemeral=True
            )
            return

        await Database.add_participant(self.tournament_id, interaction.user.id)
        conditions = await Database.get_tournament_conditions(self.tournament_id)

        if conditions:
            await interaction.response.send_message(
                f"✅ Вы записаны! Заполните условия турнира ({len(conditions)} шт.) — "
                "нажмите **📝 Заполнить условия** ниже.",
                ephemeral=True,
                view=ConditionFillView(self.tournament_id, interaction.user.id),
            )
        else:
            await interaction.response.send_message(
                "✅ Вы записаны на турнир!", ephemeral=True
            )

    @discord.ui.button(
        label="📋 Участники",
        style=discord.ButtonStyle.secondary,
        custom_id="tourn_list",
    )
    async def list_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        participants = await Database.get_participants(self.tournament_id)
        if not participants:
            await interaction.response.send_message(
                "Пока никого нет.", ephemeral=True
            )
            return

        lines = [
            f"{idx}. <@{p['user_id']}>" for idx, p in enumerate(participants, 1)
        ]
        embed = discord.Embed(
            title=f"Участники турнира #{self.tournament_id}",
            description="\n".join(lines),
            color=discord.Color.blue(),
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @discord.ui.button(
        label="❌ Отписаться",
        style=discord.ButtonStyle.red,
        custom_id="tourn_leave",
    )
    async def leave_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        tournament = await Database.get_tournament(self.tournament_id)
        if tournament is None or tournament["status"] != "registration":
            await interaction.response.send_message(
                "❌ Турнир уже начат, нельзя отписаться.", ephemeral=True
            )
            return

        participants = await Database.get_participants(self.tournament_id)
        if not any(p["user_id"] == interaction.user.id for p in participants):
            await interaction.response.send_message(
                "⚠️ Вы не записаны.", ephemeral=True
            )
            return

        await Database.remove_participant(self.tournament_id, interaction.user.id)
        await interaction.response.send_message(
            "✅ Вы отписались от турнира.", ephemeral=True
        )


class ConditionFillView(discord.ui.View):
    """View для заполнения условий турнира."""

    def __init__(self, tournament_id: int, user_id: int) -> None:
        super().__init__(timeout=300)
        self.tournament_id = tournament_id
        self.user_id = user_id

    @discord.ui.button(
        label="📝 Заполнить условия",
        style=discord.ButtonStyle.primary,
        custom_id="tourn_fill",
    )
    async def fill_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(
                "Это не ваша кнопка.", ephemeral=True
            )
            return

        conditions = await Database.get_tournament_conditions(self.tournament_id)
        if not conditions:
            await interaction.response.send_message(
                "Условий нет — вы готовы!", ephemeral=True
            )
            return

        participants = await Database.get_participants(self.tournament_id)
        participant = next(
            (p for p in participants if p["user_id"] == self.user_id), None
        )
        if participant is None:
            await interaction.response.send_message(
                "Вы не записаны на турнир.", ephemeral=True
            )
            return

        options = [
            discord.SelectOption(
                label=c["description"][:100],
                value=str(c["id"]),
                description=(
                    "Нужен скрин/видео" if c["requires_media"] else "Текст"
                ),
            )
            for c in conditions[:25]
        ]

        select = discord.ui.Select(placeholder="Выберите условие...", options=options)
        view = discord.ui.View(timeout=300)
        view.add_item(select)

        async def on_selected(sel_interaction: discord.Interaction) -> None:
            condition_id = int(sel_interaction.data["values"][0])  # type: ignore[index]
            condition = next(c for c in conditions if c["id"] == condition_id)
            modal = ParticipantResponseModal(
                participant["id"], condition_id, condition["description"]
            )
            await sel_interaction.response.send_modal(modal)

        select.callback = on_selected
        await interaction.response.send_message(
            "Выберите условие:", view=view, ephemeral=True
        )


# ─────────── Генерация турнирной сетки ───────────

async def generate_bracket(
    tournament_id: int, participant_ids: list[int]
) -> None:
    """Создаёт single-elimination сетку в БД.

    Алгоритм:
    1. Перемешиваем участников (crypto-safe).
    2. Добиваем до степени двойки bye-слотами (0).
    3. Создаём матчи первого раунда.
    4. Создаём пустые матчи для последующих раундов.
    5. Связываем матчи через next_match_id.
    """
    # Crypto-safe shuffle
    shuffled = participant_ids[:]
    for i in range(len(shuffled) - 1, 0, -1):
        j = secrets.randbelow(i + 1)
        shuffled[i], shuffled[j] = shuffled[j], shuffled[i]

    n = len(shuffled)
    # Размер сетки — ближайшая степень двойки
    bracket_size = 1
    while bracket_size < n:
        bracket_size *= 2

    # Добиваем bye-слотами
    while len(shuffled) < bracket_size:
        shuffled.append(0)

    # Количество раундов
    total_rounds = 0
    temp = bracket_size
    while temp > 1:
        temp //= 2
        total_rounds += 1

    # Создаём все матчи от раунда 1 до финала
    match_ids: dict[tuple[int, int], int] = {}  # (round, match_number) -> id

    for round_num in range(1, total_rounds + 1):
        matches_in_round = bracket_size // (2**round_num)
        for match_num in range(1, matches_in_round + 1):
            if round_num == 1:
                # Первый раунд — реальные участники
                p1 = shuffled[(match_num - 1) * 2]
                p2 = shuffled[(match_num - 1) * 2 + 1]
            else:
                p1 = None  # TBD
                p2 = None  # TBD

            match_id = await Database.create_match(
                tournament_id, round_num, match_num, p1, p2
            )
            match_ids[(round_num, match_num)] = match_id

    # Устанавливаем next_match_id для связи раундов
    for round_num in range(1, total_rounds):
        matches_in_round = bracket_size // (2**round_num)
        for match_num in range(1, matches_in_round + 1):
            next_round = round_num + 1
            next_match = (match_num + 1) // 2
            next_match_id = match_ids.get((next_round, next_match))

            if next_match_id is not None:
                current_match_id = match_ids[(round_num, match_num)]
                db = await Database.get_connection()
                try:
                    await db.execute(
                        "UPDATE tournament_match SET next_match_id = ? WHERE id = ?",
                        (next_match_id, current_match_id),
                    )
                    await db.commit()
                finally:
                    await db.close()

    # Обрабатываем bye-матчи (где один из игроков = 0)
    # Автоматически продвигаем реального игрока в следующий раунд
    matches = await Database.get_matches(tournament_id)
    for match in matches:
        if match["round"] != 1:
            continue
        p1 = match["player1_id"]
        p2 = match["player2_id"]

        # Bye: один игрок = 0
        if p1 == 0 and p2 != 0:
            winner = p2
        elif p2 == 0 and p1 != 0:
            winner = p1
        elif p1 == 0 and p2 == 0:
            continue
        else:
            continue  # Реальный матч — не трогаем

        await Database.set_match_winner(match["id"], winner)

        # Продвигаем победителя в следующий раунд
        if match["next_match_id"] is not None:
            next_match = await Database.get_match(match["next_match_id"])
            if next_match:
                if next_match["player1_id"] is None:
                    await Database.update_match_player(
                        next_match["id"], "player1_id", winner
                    )
                else:
                    await Database.update_match_player(
                        next_match["id"], "player2_id", winner
                    )


# ─────────── Cog ───────────

class TournamentCog(commands.Cog, name="Tournaments"):
    """Система турниров с турнирной сеткой."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    group = app_commands.Group(
        name="tournament",
        description="Управление турнирами",
    )

    # ═══════════════════════════════════════════════════════════
    #   Быстрые команды: /1vs1 /2vs2 /3vs3
    # ═══════════════════════════════════════════════════════════

    @app_commands.command(name="1vs1", description="Создать турнир 1v1")
    @app_commands.describe(description="Описание турнира")
    @app_commands.checks.has_permissions(administrator=True)
    async def one_vs_one(
        self, interaction: discord.Interaction, description: str
    ) -> None:
        await self._create_tournament(interaction, "1v1", description)

    @app_commands.command(name="2vs2", description="Создать турнир 2v2")
    @app_commands.describe(description="Описание турнира")
    @app_commands.checks.has_permissions(administrator=True)
    async def two_vs_two(
        self, interaction: discord.Interaction, description: str
    ) -> None:
        await self._create_tournament(interaction, "2v2", description)

    @app_commands.command(name="3vs3", description="Создать турнир 3v3")
    @app_commands.describe(description="Описание турнира")
    @app_commands.checks.has_permissions(administrator=True)
    async def three_vs_three(
        self, interaction: discord.Interaction, description: str
    ) -> None:
        await self._create_tournament(interaction, "3v3", description)

    async def _create_tournament(
        self, interaction: discord.Interaction, mode: str, description: str
    ) -> None:
        guild_id = interaction.guild_id  # type: ignore[assignment]
        tournament_id = await Database.create_tournament(
            guild_id,
            interaction.channel_id,  # type: ignore[arg-type]
            mode,
            interaction.user.id,
        )

        embed = discord.Embed(
            title=f"⚔️ Турнир #{tournament_id} — {mode}",
            description=description,
            color=discord.Color.purple(),
            timestamp=discord.utils.utcnow(),
        )
        embed.add_field(name="Статус", value="🟢 Запись открыта", inline=True)
        embed.add_field(name="Режим", value=mode, inline=True)
        embed.set_footer(
            text="Нажмите ⚔️ Записаться, чтобы участвовать!"
        )

        view = TournamentJoinView(tournament_id, mode)
        await interaction.response.send_message(embed=embed, view=view)

    # ═══════════════════════════════════════════════════════════
    #   /tournament condition — добавить условие
    # ═══════════════════════════════════════════════════════════

    @group.command(name="condition", description="Добавить условие для турнира")
    @app_commands.describe(tournament_id="ID турнира")
    @app_commands.checks.has_permissions(administrator=True)
    async def add_condition(
        self, interaction: discord.Interaction, tournament_id: int
    ) -> None:
        tournament = await Database.get_tournament(tournament_id)
        if tournament is None:
            await interaction.response.send_message(
                "❌ Турнир не найден.", ephemeral=True
            )
            return

        modal = ConditionModal(tournament_id)
        await interaction.response.send_modal(modal)

    # ═══════════════════════════════════════════════════════════
    #   /tournament begin — начать турнир (сгенерировать сетку)
    # ═══════════════════════════════════════════════════════════

    @group.command(name="begin", description="Начать турнир — сгенерировать сетку")
    @app_commands.describe(tournament_id="ID турнира")
    @app_commands.checks.has_permissions(administrator=True)
    async def begin_tournament(
        self, interaction: discord.Interaction, tournament_id: int
    ) -> None:
        tournament = await Database.get_tournament(tournament_id)
        if tournament is None:
            await interaction.response.send_message(
                "❌ Турнир не найден.", ephemeral=True
            )
            return

        if tournament["status"] != "registration":
            await interaction.response.send_message(
                "❌ Турнир уже начат или завершён.", ephemeral=True
            )
            return

        participants = await Database.get_participants(tournament_id)
        if len(participants) < 2:
            await interaction.response.send_message(
                "❌ Нужно минимум 2 участника.", ephemeral=True
            )
            return

        participant_ids = [p["user_id"] for p in participants]

        # Генерируем сетку
        await generate_bracket(tournament_id, participant_ids)

        # Обновляем статус
        await Database.update_tournament_status(tournament_id, "active")

        # Показываем сетку
        embed = await self._build_bracket_embed(interaction, tournament_id)
        await interaction.response.send_message(
            "⚔️ Турнир начат! Сетка сгенерирована.", embed=embed
        )

    # ═══════════════════════════════════════════════════════════
    #   /tournament win — отметить победителя матча
    # ═══════════════════════════════════════════════════════════

    @group.command(name="win", description="Отметить победителя матча")
    @app_commands.describe(
        match_id="ID матча",
        winner="Победитель матча",
    )
    @app_commands.checks.has_permissions(administrator=True)
    async def report_win(
        self,
        interaction: discord.Interaction,
        match_id: int,
        winner: discord.Member,
    ) -> None:
        match = await Database.get_match(match_id)
        if match is None:
            await interaction.response.send_message(
                "❌ Матч не найден.", ephemeral=True
            )
            return

        if match["winner_id"] is not None:
            await interaction.response.send_message(
                "❌ Победитель уже определён.", ephemeral=True
            )
            return

        # Проверяем, что winner — один из игроков матча
        p1, p2 = match["player1_id"], match["player2_id"]
        if winner.id not in (p1, p2):
            await interaction.response.send_message(
                f"❌ <@{winner.id}> не участвует в этом матче.",
                ephemeral=True,
            )
            return

        # Устанавливаем победителя
        await Database.set_match_winner(match_id, winner.id)

        # Продвигаем победителя в следующий раунд
        if match["next_match_id"] is not None:
            next_match = await Database.get_match(match["next_match_id"])
            if next_match:
                if next_match["player1_id"] is None:
                    await Database.update_match_player(
                        next_match["id"], "player1_id", winner.id
                    )
                else:
                    await Database.update_match_player(
                        next_match["id"], "player2_id", winner.id
                    )

                # Проверяем bye в следующем матче
                next_match = await Database.get_match(next_match["id"])
                if (
                    next_match
                    and next_match["player1_id"] is not None
                    and next_match["player2_id"] == 0
                ):
                    # Bye — автоматический проход
                    await Database.set_match_winner(
                        next_match["id"], next_match["player1_id"]
                    )
                    # Продвигаем дальше
                    if next_match["next_match_id"] is not None:
                        nn_match = await Database.get_match(
                            next_match["next_match_id"]
                        )
                        if nn_match:
                            slot = (
                                "player1_id"
                                if nn_match["player1_id"] is None
                                else "player2_id"
                            )
                            await Database.update_match_player(
                                nn_match["id"],
                                slot,
                                next_match["player1_id"],
                            )

        # Проверяем, завершён ли турнир
        tournament_id = match["tournament_id"]
        tournament = await Database.get_tournament(tournament_id)
        all_matches = await Database.get_matches(tournament_id)

        # Финальный матч сыгран?
        final_match = [
            m for m in all_matches if m["next_match_id"] is None
        ]
        if final_match and final_match[0]["winner_id"] is not None:
            await Database.update_tournament_status(tournament_id, "completed")
            embed = discord.Embed(
                title=f"🏆 ТУРНИР #{tournament_id} ЗАВЕРШЁН!",
                description=(
                    f"**Чемпион:** <@{final_match[0]['winner_id']}>\n"
                    f"**Режим:** {tournament['mode'] if tournament else 'N/A'}"
                ),
                color=discord.Color.gold(),
            )
            await interaction.response.send_message(embed=embed)
            return

        # Показываем обновлённую сетку
        embed = await self._build_bracket_embed(interaction, tournament_id)
        await interaction.response.send_message(
            f"✅ <@{winner.id}> побеждает в матче #{match_id}!", embed=embed
        )

    # ═══════════════════════════════════════════════════════════
    #   /tournament bracket — показать сетку
    # ═══════════════════════════════════════════════════════════

    @group.command(name="bracket", description="Показать турнирную сетку")
    @app_commands.describe(tournament_id="ID турнира")
    async def show_bracket(
        self, interaction: discord.Interaction, tournament_id: int
    ) -> None:
        tournament = await Database.get_tournament(tournament_id)
        if tournament is None:
            await interaction.response.send_message(
                "❌ Турнир не найден.", ephemeral=True
            )
            return

        if tournament["status"] == "registration":
            participants = await Database.get_participants(tournament_id)
            embed = discord.Embed(
                title=f"⚔️ Турнир #{tournament_id} — {tournament['mode']}",
                description=f"Статус: 🟢 Запись открыта\nУчастников: {len(participants)}",
                color=discord.Color.purple(),
            )
            await interaction.response.send_message(embed=embed)
            return

        embed = await self._build_bracket_embed(interaction, tournament_id)
        await interaction.response.send_message(embed=embed)

    # ═══════════════════════════════════════════════════════════
    #   /tournament cancel — отменить
    # ═══════════════════════════════════════════════════════════

    @group.command(name="cancel", description="Отменить турнир")
    @app_commands.describe(tournament_id="ID турнира")
    @app_commands.checks.has_permissions(administrator=True)
    async def cancel_tournament(
        self, interaction: discord.Interaction, tournament_id: int
    ) -> None:
        tournament = await Database.get_tournament(tournament_id)
        if tournament is None:
            await interaction.response.send_message(
                "❌ Турнир не найден.", ephemeral=True
            )
            return

        await Database.update_tournament_status(tournament_id, "cancelled")
        await interaction.response.send_message(
            f"❌ Турнир #{tournament_id} отменён."
        )

    # ═══════════════════════════════════════════════════════════
    #   Хелпер: построение embed-сетки
    # ═══════════════════════════════════════════════════════════

    async def _build_bracket_embed(
        self, interaction: discord.Interaction, tournament_id: int
    ) -> discord.Embed:
        """Строит embed с визуализацией турнирной сетки."""
        matches = await Database.get_matches(tournament_id)
        tournament = await Database.get_tournament(tournament_id)

        mode = tournament["mode"] if tournament else "N/A"
        embed = discord.Embed(
            title=f"🏆 Сетка турнира #{tournament_id} — {mode}",
            color=discord.Color.purple(),
            timestamp=discord.utils.utcnow(),
        )

        if not matches:
            embed.description = "Сетка ещё не сгенерирована."
            return embed

        # Группируем по раундам
        rounds: dict[int, list[dict]] = {}
        for m in matches:
            rounds.setdefault(m["round"], []).append(m)

        round_names: dict[int, str] = {1: "🥊 Раунд 1"}
        total_rounds = max(rounds.keys()) if rounds else 1

        if total_rounds >= 2:
            round_names[total_rounds] = "🏆 Финал"
        if total_rounds >= 3:
            round_names[total_rounds - 1] = "🥈 Полуфинал"
        if total_rounds >= 4:
            round_names[total_rounds - 2] = "🥉 Четвертьфинал"

        for round_num in range(1, total_rounds + 1):
            round_matches = rounds.get(round_num, [])
            round_name = round_names.get(round_num, f"📋 Раунд {round_num}")

            lines = []
            for m in round_matches:
                p1 = (
                    f"<@{m['player1_id']}>"
                    if m["player1_id"]
                    else "⏳ TBD"
                )
                if m["player2_id"] == 0:
                    p2 = "⏭️ Bye"
                elif m["player2_id"]:
                    p2 = f"<@{m['player2_id']}>"
                else:
                    p2 = "⏳ TBD"

                if m["winner_id"]:
                    status = f"✅ <@{m['winner_id']}>"
                else:
                    status = "⏳ Ожидание"

                lines.append(
                    f"**Матч #{m['id']}** | {p1} vs {p2} → {status}"
                )

            value = "\n".join(lines) if lines else "Нет матчей"
            if len(value) > 1024:
                value = value[:1020] + "..."

            embed.add_field(name=round_name, value=value, inline=False)

        return embed


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(TournamentCog(bot))
