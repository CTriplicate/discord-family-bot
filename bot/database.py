"""Асинхронная обёртка над SQLite через aiosqlite.

Используем SQLite как embedded-БД — нулевая зависимость от внешних серверов,
идеально для бесплатного хостинга. Все запросы параметризованы — SQL-инъекции исключены.
"""

from __future__ import annotations

import aiosqlite
from bot.config import CONFIG

# Путь к БД — можно переопределить через .env
_DB_PATH = CONFIG.db_path

# Схема — создаётся при первом запуске
_SCHEMA = """
-- Настройки штрафных ролей для гильдии
CREATE TABLE IF NOT EXISTS warning_config (
    guild_id        INTEGER NOT NULL,
    penalty_role_id INTEGER NOT NULL,
    PRIMARY KEY (guild_id, penalty_role_id)
);

-- Настройки таргет-ролей (кому можно выдавать штраф)
CREATE TABLE IF NOT EXISTS warning_target_roles (
    guild_id        INTEGER NOT NULL,
    target_role_id  INTEGER NOT NULL,
    PRIMARY KEY (guild_id, target_role_id)
);

-- Логи выданных штрафов
CREATE TABLE IF NOT EXISTS warning_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id        INTEGER NOT NULL,
    moderator_id    INTEGER NOT NULL,
    user_id         INTEGER NOT NULL,
    penalty_role_id INTEGER NOT NULL,
    reason          TEXT,
    created_at      TEXT DEFAULT (datetime('now'))
);

-- Конфигурация роллов
CREATE TABLE IF NOT EXISTS roll_config (
    guild_id        INTEGER NOT NULL,
    allowed_role_id INTEGER NOT NULL,
    PRIMARY KEY (guild_id, allowed_role_id)
);

-- Логи роллов
CREATE TABLE IF NOT EXISTS roll_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id        INTEGER NOT NULL,
    channel_id      INTEGER NOT NULL,
    message_id      INTEGER NOT NULL,
    initiator_id    INTEGER NOT NULL,
    prize_places    INTEGER NOT NULL DEFAULT 1,
    winners         TEXT NOT NULL,
    created_at      TEXT DEFAULT (datetime('now'))
);

-- Турниры
CREATE TABLE IF NOT EXISTS tournament (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id        INTEGER NOT NULL,
    channel_id      INTEGER NOT NULL,
    mode            TEXT NOT NULL CHECK(mode IN ('1v1','2v2','3v3')),
    status          TEXT NOT NULL DEFAULT 'registration' CHECK(status IN ('registration','active','completed','cancelled')),
    created_by      INTEGER NOT NULL,
    created_at      TEXT DEFAULT (datetime('now'))
);

-- Условия турнира (задаёт админ)
CREATE TABLE IF NOT EXISTS tournament_condition (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    tournament_id   INTEGER NOT NULL REFERENCES tournament(id) ON DELETE CASCADE,
    description     TEXT NOT NULL,
    requires_media  INTEGER NOT NULL DEFAULT 0
);

-- Участники турнира
CREATE TABLE IF NOT EXISTS tournament_participant (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    tournament_id   INTEGER NOT NULL REFERENCES tournament(id) ON DELETE CASCADE,
    user_id         INTEGER NOT NULL,
    team_name       TEXT,
    joined_at       TEXT DEFAULT (datetime('now')),
    UNIQUE(tournament_id, user_id)
);

-- Ответы участников на условия турнира
CREATE TABLE IF NOT EXISTS tournament_response (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    participant_id  INTEGER NOT NULL REFERENCES tournament_participant(id) ON DELETE CASCADE,
    condition_id    INTEGER NOT NULL REFERENCES tournament_condition(id) ON DELETE CASCADE,
    answer_text     TEXT,
    media_url       TEXT,
    UNIQUE(participant_id, condition_id)
);

-- Матчи турнирной сетки
CREATE TABLE IF NOT EXISTS tournament_match (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    tournament_id   INTEGER NOT NULL REFERENCES tournament(id) ON DELETE CASCADE,
    round           INTEGER NOT NULL,
    match_number    INTEGER NOT NULL,
    player1_id      INTEGER,
    player2_id      INTEGER,
    winner_id       INTEGER,
    next_match_id   INTEGER,
    UNIQUE(tournament_id, round, match_number)
);

-- Индексы для частых запросов
CREATE INDEX IF NOT EXISTS idx_warning_log_guild ON warning_log(guild_id);
CREATE INDEX IF NOT EXISTS idx_roll_log_guild    ON roll_log(guild_id);
CREATE INDEX IF NOT EXISTS idx_tournament_guild  ON tournament(guild_id);
CREATE INDEX IF NOT EXISTS idx_participant_tourn ON tournament_participant(tournament_id);
CREATE INDEX IF NOT EXISTS idx_match_tourn       ON tournament_match(tournament_id);
"""


async def get_connection() -> aiosqlite.Connection:
    """Возвращает подключение к БД с включённым WAL-режимом и foreign keys."""
    db = await aiosqlite.connect(_DB_PATH)
    db.row_factory = aiosqlite.Row
    await db.execute("PRAGMA journal_mode=WAL")
    await db.execute("PRAGMA foreign_keys=ON")
    return db


async def init_db() -> None:
    """Создаёт таблицы и индексы при первом запуске."""
    import os
    os.makedirs(os.path.dirname(_DB_PATH) or ".", exist_ok=True)

    db = await get_connection()
    try:
        await db.executescript(_SCHEMA)
        await db.commit()
    finally:
        await db.close()


class Database:
    """Фасад для работы с БД. Все методы — async."""

    # ─────────────── CONNECTION ───────────────

    @staticmethod
    async def get_connection() -> aiosqlite.Connection:
        """Публичный доступ к подключению (для tournament bracket)."""
        return await get_connection()

    # ─────────────── WARNING ───────────────

    @staticmethod
    async def add_penalty_role(guild_id: int, role_id: int) -> None:
        async with await get_connection() as db:
            await db.execute(
                "INSERT OR IGNORE INTO warning_config (guild_id, penalty_role_id) VALUES (?, ?)",
                (guild_id, role_id),
            )
            await db.commit()

    @staticmethod
    async def remove_penalty_role(guild_id: int, role_id: int) -> None:
        async with await get_connection() as db:
            await db.execute(
                "DELETE FROM warning_config WHERE guild_id = ? AND penalty_role_id = ?",
                (guild_id, role_id),
            )
            await db.commit()

    @staticmethod
    async def get_penalty_roles(guild_id: int) -> list[int]:
        async with await get_connection() as db:
            cursor = await db.execute(
                "SELECT penalty_role_id FROM warning_config WHERE guild_id = ?",
                (guild_id,),
            )
            rows = await cursor.fetchall()
            return [row["penalty_role_id"] for row in rows]

    @staticmethod
    async def add_target_role(guild_id: int, role_id: int) -> None:
        async with await get_connection() as db:
            await db.execute(
                "INSERT OR IGNORE INTO warning_target_roles (guild_id, target_role_id) VALUES (?, ?)",
                (guild_id, role_id),
            )
            await db.commit()

    @staticmethod
    async def remove_target_role(guild_id: int, role_id: int) -> None:
        async with await get_connection() as db:
            await db.execute(
                "DELETE FROM warning_target_roles WHERE guild_id = ? AND target_role_id = ?",
                (guild_id, role_id),
            )
            await db.commit()

    @staticmethod
    async def get_target_roles(guild_id: int) -> list[int]:
        async with await get_connection() as db:
            cursor = await db.execute(
                "SELECT target_role_id FROM warning_target_roles WHERE guild_id = ?",
                (guild_id,),
            )
            rows = await cursor.fetchall()
            return [row["target_role_id"] for row in rows]

    @staticmethod
    async def log_warning(
        guild_id: int,
        moderator_id: int,
        user_id: int,
        penalty_role_id: int,
        reason: str | None = None,
    ) -> int:
        async with await get_connection() as db:
            cursor = await db.execute(
                """INSERT INTO warning_log (guild_id, moderator_id, user_id, penalty_role_id, reason)
                   VALUES (?, ?, ?, ?, ?)""",
                (guild_id, moderator_id, user_id, penalty_role_id, reason),
            )
            await db.commit()
            return cursor.lastrowid  # type: ignore[return-value]

    @staticmethod
    async def get_warning_history(
        guild_id: int, user_id: int | None = None
    ) -> list[dict]:
        query = "SELECT * FROM warning_log WHERE guild_id = ?"
        params: list = [guild_id]
        if user_id is not None:
            query += " AND user_id = ?"
            params.append(user_id)
        query += " ORDER BY created_at DESC LIMIT 50"

        async with await get_connection() as db:
            cursor = await db.execute(query, params)
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

    # ─────────────── ROLL ───────────────

    @staticmethod
    async def add_roll_allowed_role(guild_id: int, role_id: int) -> None:
        async with await get_connection() as db:
            await db.execute(
                "INSERT OR IGNORE INTO roll_config (guild_id, allowed_role_id) VALUES (?, ?)",
                (guild_id, role_id),
            )
            await db.commit()

    @staticmethod
    async def remove_roll_allowed_role(guild_id: int, role_id: int) -> None:
        async with await get_connection() as db:
            await db.execute(
                "DELETE FROM roll_config WHERE guild_id = ? AND allowed_role_id = ?",
                (guild_id, role_id),
            )
            await db.commit()

    @staticmethod
    async def get_roll_allowed_roles(guild_id: int) -> list[int]:
        async with await get_connection() as db:
            cursor = await db.execute(
                "SELECT allowed_role_id FROM roll_config WHERE guild_id = ?",
                (guild_id,),
            )
            rows = await cursor.fetchall()
            return [row["allowed_role_id"] for row in rows]

    @staticmethod
    async def log_roll(
        guild_id: int,
        channel_id: int,
        message_id: int,
        initiator_id: int,
        prize_places: int,
        winners: list[int],
    ) -> int:
        import json
        async with await get_connection() as db:
            cursor = await db.execute(
                """INSERT INTO roll_log (guild_id, channel_id, message_id, initiator_id, prize_places, winners)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (guild_id, channel_id, message_id, initiator_id, prize_places, json.dumps(winners)),
            )
            await db.commit()
            return cursor.lastrowid  # type: ignore[return-value]

    # ─────────────── TOURNAMENT ───────────────

    @staticmethod
    async def create_tournament(
        guild_id: int, channel_id: int, mode: str, created_by: int
    ) -> int:
        async with await get_connection() as db:
            cursor = await db.execute(
                """INSERT INTO tournament (guild_id, channel_id, mode, created_by)
                   VALUES (?, ?, ?, ?)""",
                (guild_id, channel_id, mode, created_by),
            )
            await db.commit()
            return cursor.lastrowid  # type: ignore[return-value]

    @staticmethod
    async def add_tournament_condition(
        tournament_id: int, description: str, requires_media: bool = False
    ) -> int:
        async with await get_connection() as db:
            cursor = await db.execute(
                """INSERT INTO tournament_condition (tournament_id, description, requires_media)
                   VALUES (?, ?, ?)""",
                (tournament_id, description, 1 if requires_media else 0),
            )
            await db.commit()
            return cursor.lastrowid  # type: ignore[return-value]

    @staticmethod
    async def get_tournament_conditions(tournament_id: int) -> list[dict]:
        async with await get_connection() as db:
            cursor = await db.execute(
                "SELECT * FROM tournament_condition WHERE tournament_id = ?",
                (tournament_id,),
            )
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

    @staticmethod
    async def add_participant(
        tournament_id: int, user_id: int, team_name: str | None = None
    ) -> int:
        async with await get_connection() as db:
            cursor = await db.execute(
                """INSERT INTO tournament_participant (tournament_id, user_id, team_name)
                   VALUES (?, ?, ?)""",
                (tournament_id, user_id, team_name),
            )
            await db.commit()
            return cursor.lastrowid  # type: ignore[return-value]

    @staticmethod
    async def get_participants(tournament_id: int) -> list[dict]:
        async with await get_connection() as db:
            cursor = await db.execute(
                "SELECT * FROM tournament_participant WHERE tournament_id = ?",
                (tournament_id,),
            )
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

    @staticmethod
    async def add_response(
        participant_id: int,
        condition_id: int,
        answer_text: str | None,
        media_url: str | None,
    ) -> None:
        async with await get_connection() as db:
            await db.execute(
                """INSERT OR REPLACE INTO tournament_response (participant_id, condition_id, answer_text, media_url)
                   VALUES (?, ?, ?, ?)""",
                (participant_id, condition_id, answer_text, media_url),
            )
            await db.commit()

    @staticmethod
    async def get_tournament(tournament_id: int) -> dict | None:
        async with await get_connection() as db:
            cursor = await db.execute(
                "SELECT * FROM tournament WHERE id = ?", (tournament_id,)
            )
            row = await cursor.fetchone()
            return dict(row) if row else None

    @staticmethod
    async def update_tournament_status(
        tournament_id: int, status: str
    ) -> None:
        async with await get_connection() as db:
            await db.execute(
                "UPDATE tournament SET status = ? WHERE id = ?",
                (status, tournament_id),
            )
            await db.commit()

    @staticmethod
    async def get_active_tournaments(guild_id: int) -> list[dict]:
        async with await get_connection() as db:
            cursor = await db.execute(
                "SELECT * FROM tournament WHERE guild_id = ? AND status != 'completed' AND status != 'cancelled'",
                (guild_id,),
            )
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

    # ─────────────── TOURNAMENT MATCHES ───────────────

    @staticmethod
    async def create_match(
        tournament_id: int,
        round_num: int,
        match_number: int,
        player1_id: int | None,
        player2_id: int | None,
        next_match_id: int | None = None,
    ) -> int:
        async with await get_connection() as db:
            cursor = await db.execute(
                """INSERT INTO tournament_match (tournament_id, round, match_number, player1_id, player2_id, next_match_id)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (tournament_id, round_num, match_number, player1_id, player2_id, next_match_id),
            )
            await db.commit()
            return cursor.lastrowid  # type: ignore[return-value]

    @staticmethod
    async def get_matches(tournament_id: int) -> list[dict]:
        async with await get_connection() as db:
            cursor = await db.execute(
                "SELECT * FROM tournament_match WHERE tournament_id = ? ORDER BY round, match_number",
                (tournament_id,),
            )
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

    @staticmethod
    async def get_match(match_id: int) -> dict | None:
        async with await get_connection() as db:
            cursor = await db.execute(
                "SELECT * FROM tournament_match WHERE id = ?", (match_id,)
            )
            row = await cursor.fetchone()
            return dict(row) if row else None

    @staticmethod
    async def set_match_winner(match_id: int, winner_id: int) -> None:
        async with await get_connection() as db:
            await db.execute(
                "UPDATE tournament_match SET winner_id = ? WHERE id = ?",
                (winner_id, match_id),
            )
            await db.commit()

    @staticmethod
    async def update_match_player(
        match_id: int, slot: str, player_id: int
    ) -> None:
        """Обновляет player1_id или player2_id в матче."""
        if slot not in ("player1_id", "player2_id"):
            return
        async with await get_connection() as db:
            await db.execute(
                f"UPDATE tournament_match SET {slot} = ? WHERE id = ?",
                (player_id, match_id),
            )
            await db.commit()

    @staticmethod
    async def remove_participant(
        tournament_id: int, user_id: int
    ) -> None:
        async with await get_connection() as db:
            await db.execute(
                "DELETE FROM tournament_participant WHERE tournament_id = ? AND user_id = ?",
                (tournament_id, user_id),
            )
            await db.commit()
