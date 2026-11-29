"""Working memory persistence and promotion for Aura Memory Engine.

Working memory holds temporary task context. Promotion to persistent memory is
explicit and preserves history: the working_memory row is marked promoted rather
than deleted, and the referenced memory_units remain in place.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..db.base import DatabaseConnection


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _jsonb(value: dict | list) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


async def save_working_memory(
    conn: "DatabaseConnection",
    bank_id: str,
    session_id: str,
    unit_ids: list[str],
    *,
    goal: str | None = None,
    ttl_seconds: int = 3600,
    state: dict | None = None,
) -> None:
    """Upsert a working_memory row, appending new unit IDs to the existing list.

    Args:
        conn: Active database connection/transaction.
        bank_id: Target bank.
        session_id: Session identifier.
        unit_ids: Unit IDs to reference.
        goal: Optional session goal.
        ttl_seconds: Time-to-live in seconds.
        state: Optional extra state (merged with existing state).
    """
    if not unit_ids:
        return

    now = _now()
    merged_state = dict(state or {})
    merged_state.setdefault("promoted", False)
    merged_state.setdefault("created_at", now.isoformat())

    await conn.execute(
        """
        INSERT INTO working_memory (
            session_id, bank_id, goal, state, memory_unit_ids, ttl_seconds, updated_at
        ) VALUES ($1, $2, $3, $4::jsonb, $5::jsonb, $6, $7)
        ON CONFLICT (session_id, bank_id) DO UPDATE SET
            goal = COALESCE(EXCLUDED.goal, working_memory.goal),
            state = working_memory.state || EXCLUDED.state,
            memory_unit_ids = working_memory.memory_unit_ids || EXCLUDED.memory_unit_ids,
            ttl_seconds = EXCLUDED.ttl_seconds,
            updated_at = EXCLUDED.updated_at
        """,
        session_id,
        bank_id,
        goal,
        _jsonb(merged_state),
        _jsonb(list(unit_ids)),
        ttl_seconds,
        now,
    )


async def promote_working_memory(
    conn: "DatabaseConnection",
    bank_id: str,
    session_id: str,
) -> bool:
    """Mark a working_memory row as promoted.

    Returns True if the row existed and was promoted.
    """
    now = _now()
    result = await conn.execute(
        """
        UPDATE working_memory
        SET state = state || '{"promoted": true}'::jsonb,
            updated_at = $1
        WHERE session_id = $2 AND bank_id = $3
        """,
        now,
        session_id,
        bank_id,
    )
    # PG status string like "UPDATE 0" or "UPDATE 1"
    return result.startswith("UPDATE 1") or result.endswith(" 1")


async def expire_working_memory(
    conn: "DatabaseConnection",
    bank_id: str,
    *,
    before: datetime,
) -> int:
    """Delete non-promoted working_memory rows older than ``before``.

    Returns the number of rows deleted.
    """
    result = await conn.execute(
        """
        DELETE FROM working_memory
        WHERE bank_id = $1
          AND updated_at < $2
          AND (state->>'promoted')::boolean IS NOT TRUE
        """,
        bank_id,
        before,
    )
    # PG status string like "DELETE 3"
    parts = result.split()
    return int(parts[-1]) if parts and parts[-1].isdigit() else 0


async def get_working_memory(
    conn: "DatabaseConnection",
    bank_id: str,
    session_id: str,
) -> dict | None:
    """Fetch a working_memory row as a dict, or None if absent."""
    row = await conn.fetchrow(
        "SELECT * FROM working_memory WHERE session_id = $1 AND bank_id = $2",
        session_id,
        bank_id,
    )
    if row is None:
        return None
    return dict(row)
