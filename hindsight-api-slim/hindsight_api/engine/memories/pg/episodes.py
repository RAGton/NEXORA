"""Episode reads over `memory_units`: the Aura Memory Engine's episode link.

Reached only through :class:`~hindsight_api.engine.memories.postgres.PostgresMemories`
(``get_episode_ids_for_units`` / ``get_episode_units``). The `episodes` table
itself belongs to :mod:`hindsight_api.engine.aura.store`; what lives here is the
`memory_units` side of the link, because `memory_units` is store-owned.

Every query is bank-scoped. A unit id or episode id from another bank reads as
absent, never as another bank's row.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from ..base import EpisodeUnit

# The columns an episode event needs. Deliberately narrower than the recall arms'
# projection: an episode event carries the fact's text, its timing and its
# provenance metadata, not its embedding or its links.
_EPISODE_UNIT_COLUMNS = """
    id, episode_id, text, fact_type, context, document_id, chunk_id, tags, metadata,
    proof_count, event_date, occurred_start, occurred_end, mentioned_at
"""


def _as_json(value: Any) -> Any:
    """Coerce a JSONB column (str or already-decoded) to a Python object."""
    if value is None:
        return None
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (TypeError, ValueError):
            return None
    return value


def _as_tags(value: Any) -> list[str]:
    """Coerce a tags column to a list of strings."""
    if value is None:
        return []
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except (TypeError, ValueError):
            return []
        value = parsed
    if isinstance(value, list):
        return [str(tag) for tag in value]
    return []


def _as_datetime(value: Any) -> datetime | None:
    """Coerce a timestamp column to a datetime, tolerating a string form."""
    if value is None or isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None
    return None


def _as_uuids(unit_ids: list[Any]) -> list[uuid.UUID]:
    """Unit ids as UUIDs, dropping anything unparseable.

    A malformed id is treated the same way a deleted one is — simply absent from
    the result — rather than failing the whole read.
    """
    out: list[uuid.UUID] = []
    for unit_id in unit_ids or []:
        if isinstance(unit_id, uuid.UUID):
            out.append(unit_id)
            continue
        try:
            out.append(uuid.UUID(str(unit_id)))
        except (ValueError, AttributeError, TypeError):
            continue
    return out


async def get_episode_ids_for_units(
    conn,
    fq_table,
    bank_id: str,
    unit_ids: list[str],
) -> dict[str, str]:
    """Map unit id -> episode id for the units of one bank that belong to an episode.

    Units with no episode, and units that do not exist, are simply absent.
    """
    if not unit_ids:
        return {}

    ids = _as_uuids(unit_ids)
    if not ids:
        return {}

    table = fq_table("memory_units")
    rows = await conn.fetch(
        f"""
        SELECT id, episode_id
        FROM {table}
        WHERE bank_id = $1
          AND id = ANY($2::uuid[])
          AND episode_id IS NOT NULL
        """,
        bank_id,
        ids,
    )
    return {str(row["id"]): str(row["episode_id"]) for row in rows}


async def get_episode_units(
    conn,
    fq_table,
    bank_id: str,
    episode_ids: list[str],
) -> list[EpisodeUnit]:
    """Every unit belonging to the given episodes of one bank, in episode and time order.

    The order is chronological within an episode so the caller can render the
    sequence without sorting it again: earliest instant first, and a unit with no
    instant last (its position among the others is unknown, so it does not claim
    one). Episodes are ordered by id so the result is stable across calls.
    """
    if not episode_ids:
        return []

    table = fq_table("memory_units")
    rows = await conn.fetch(
        f"""
        SELECT {_EPISODE_UNIT_COLUMNS}
        FROM {table}
        WHERE bank_id = $1
          AND episode_id = ANY($2::text[])
        ORDER BY episode_id,
                 COALESCE(occurred_start, event_date, mentioned_at) ASC NULLS LAST,
                 created_at ASC
        """,
        bank_id,
        list(episode_ids),
    )

    units: list[EpisodeUnit] = []
    for row in rows:
        units.append(
            EpisodeUnit(
                episode_id=str(row["episode_id"]),
                unit_id=str(row["id"]),
                text=row["text"] or "",
                fact_type=row["fact_type"] or "experience",
                context=row["context"],
                event_date=_as_datetime(row["event_date"]),
                occurred_start=_as_datetime(row["occurred_start"]),
                occurred_end=_as_datetime(row["occurred_end"]),
                mentioned_at=_as_datetime(row["mentioned_at"]),
                document_id=row["document_id"],
                chunk_id=row["chunk_id"],
                tags=_as_tags(row["tags"]),
                metadata=_as_json(row["metadata"]),
                proof_count=int(row["proof_count"] or 1),
            )
        )
    return units
