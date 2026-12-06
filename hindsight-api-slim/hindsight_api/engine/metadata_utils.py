"""Canonical handling of user-supplied memory metadata (issue #3209).

Metadata is accepted as arbitrary JSON at ingest (file retain, the MCP tools and
direct engine calls all take ``dict[str, Any]``) but is stored in a JSONB column
and read back through models that declare ``dict[str, str]``. A JSON ``null``
value therefore sailed through the write path and then failed validation on
every read that returned the affected rows.

Both ends normalize through the helpers here so the rule lives in one place:

* ``drop_null_values`` — the write contract. Null-valued keys are dropped;
  every other value is stored as given (the read contract stringifies).
* ``as_string_metadata`` — the read contract. Null-valued keys are dropped and
  the rest are coerced to strings, so rows written before this normalization
  existed stay readable without a data migration.
* ``public_metadata`` — the visibility contract. A row's metadata column
  carries two things: the stamp the caller attached to the document, and the
  keys an engine wrote for itself (the Aura Memory Engine's ``aura_*``
  decisions). Only the first is the memory's metadata as far as a reader is
  concerned.
"""

from collections.abc import Mapping
from typing import Any

#: Prefix of the metadata keys the Aura Memory Engine writes for itself. They are
#: the engine's own bookkeeping — what it worked out about a fact while
#: retaining it — and they ride in the same column as the caller's stamp,
#: because a memory row has no other column for them.
AURA_METADATA_PREFIX = "aura_"


def drop_null_values(metadata: Mapping[str, Any] | None) -> dict[str, Any]:
    """Return ``metadata`` without its null-valued keys (empty dict for no metadata)."""
    if not metadata:
        return {}
    return {k: v for k, v in metadata.items() if v is not None}


def as_string_metadata(metadata: Mapping[str, Any] | None) -> dict[str, str]:
    """Coerce a stored metadata bag to the ``dict[str, str]`` read contract.

    Drops null-valued keys and stringifies the rest (JSONB round-trips integers
    as integers, e.g. ``{"original_id": 348}``).
    """
    return {str(k): str(v) for k, v in drop_null_values(metadata).items()}


def public_metadata(metadata: Mapping[str, Any] | None) -> dict[str, Any]:
    """Return the metadata a caller owns — everything outside the engine's namespace.

    The Aura Memory Engine stamps its decisions onto a fact so a later read can
    tell what it worked out about it. Those keys are the engine's bookkeeping,
    not the caller's metadata: surfacing them as the memory's metadata both
    misreports what the caller stored and breaks the comparison that decides
    whether a fact changed — a re-send of an unchanged document would look
    edited, and every unit would be rewritten.
    """
    return {k: v for k, v in drop_null_values(metadata).items() if not k.startswith(AURA_METADATA_PREFIX)}
