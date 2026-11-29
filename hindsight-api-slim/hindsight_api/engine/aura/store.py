"""Database persistence for Aura Memory Engine structures.

This module owns SQL writes to the Aura-specific tables that are not part of
the core memories store: ``episodes``, ``procedures``, ``working_memory``, and
``memory_unit_history``. Updates to ``memory_units.episode_id`` are handled by
the Postgres memories store because ``memory_units`` is store-owned.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from ..schema import fq_table
from .models import AuraEpisode, StoredEpisode

if TYPE_CHECKING:
    from ..db.base import DatabaseConnection


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _metadata_json(metadata: dict) -> str:
    return json.dumps(metadata, ensure_ascii=False, default=str)


def _metadata_dict(value: object) -> dict:
    """Coerce a metadata column (JSON text or already-decoded) to a dict."""
    if value is None:
        return {}
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
        except (TypeError, ValueError):
            return {}
        return decoded if isinstance(decoded, dict) else {}
    return value if isinstance(value, dict) else {}


async def insert_episodes(
    conn: "DatabaseConnection",
    bank_id: str,
    episodes: list[AuraEpisode],
) -> dict[str, str]:
    """Persist episode rows and return mapping episode_id -> episode_id.

    Args:
        conn: Active database connection/transaction.
        bank_id: Target bank.
        episodes: Episode candidates to persist.

    Returns:
        Dict mapping input episode_id to persisted episode_id (same value).
    """
    if not episodes:
        return {}

    table = fq_table("episodes")
    now = _now()
    for ep in episodes:
        await conn.execute(
            f"""
            INSERT INTO {table} (
                episode_id, bank_id, title, summary, goal, outcome,
                started_at, ended_at, status, metadata, created_at, updated_at
            ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12)
            ON CONFLICT (episode_id, bank_id) DO UPDATE SET
                title = EXCLUDED.title,
                summary = EXCLUDED.summary,
                goal = EXCLUDED.goal,
                outcome = EXCLUDED.outcome,
                started_at = EXCLUDED.started_at,
                ended_at = EXCLUDED.ended_at,
                status = EXCLUDED.status,
                metadata = EXCLUDED.metadata,
                updated_at = EXCLUDED.updated_at
            """,
            ep.episode_id,
            bank_id,
            ep.title,
            ep.summary,
            ep.goal,
            ep.outcome,
            ep.started_at,
            ep.ended_at,
            ep.status,
            _metadata_json(ep.metadata),
            now,
            now,
        )
    return {ep.episode_id: ep.episode_id for ep in episodes}


async def fetch_episodes(
    conn: "DatabaseConnection",
    bank_id: str,
    episode_ids: list[str],
) -> list[StoredEpisode]:
    """Read episode rows for one bank.

    Bank-scoped: an episode id belonging to another bank reads as absent rather
    than as that bank's row. Episodes that do not exist are absent too, and the
    result carries no row for them.

    Args:
        conn: Active database connection.
        bank_id: Target bank.
        episode_ids: Episode ids to read.

    Returns:
        The episodes that exist for this bank, in id order.
    """
    if not episode_ids:
        return []

    table = fq_table("episodes")
    rows = await conn.fetch(
        f"""
        SELECT episode_id, bank_id, title, summary, goal, outcome,
               started_at, ended_at, status, metadata, created_at, updated_at
        FROM {table}
        WHERE bank_id = $1
          AND episode_id = ANY($2::text[])
        ORDER BY episode_id
        """,
        bank_id,
        list(episode_ids),
    )
    return [
        StoredEpisode(
            episode_id=str(row["episode_id"]),
            bank_id=str(row["bank_id"]),
            title=row["title"],
            summary=row["summary"],
            goal=row["goal"],
            outcome=row["outcome"],
            started_at=row["started_at"],
            ended_at=row["ended_at"],
            status=row["status"] or "open",
            metadata=_metadata_dict(row["metadata"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )
        for row in rows
    ]
