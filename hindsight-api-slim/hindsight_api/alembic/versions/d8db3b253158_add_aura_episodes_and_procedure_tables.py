"""Add Aura Memory Engine episodes, procedures, working memory and history tables.

Phase B/C/D/E schema foundation for the Aura Memory Engine.

All changes are additive and backward-compatible:
- New tables: episodes, procedures, procedure_history, working_memory,
  memory_unit_history.
- New nullable columns on memory_units: episode_id.
- New metadata keys (managed in code, JSONB/CLOB): memory_kind,
  provenance_confidence, valid_from, valid_until, superseded_by.

Revision ID: d8db3b253158
Revises: kbtok1a2b3c4
Create Date: 2026-11-28
"""

from collections.abc import Sequence

from alembic import context, op

from hindsight_api.alembic._dialect import run_for_dialect

revision: str = "d8db3b253158"
down_revision: str | Sequence[str] | None = "kbtok1a2b3c4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _pg_schema_prefix() -> str:
    schema = context.config.get_main_option("target_schema")
    return f'"{schema}".' if schema else ""


def _pg_upgrade() -> None:
    schema = _pg_schema_prefix()

    # Episodes group experience facts into coherent sequences.
    op.execute(f"""
        CREATE TABLE IF NOT EXISTS {schema}episodes (
            episode_id TEXT NOT NULL,
            bank_id TEXT NOT NULL,
            title TEXT,
            summary TEXT,
            goal TEXT,
            outcome TEXT,
            started_at TIMESTAMPTZ,
            ended_at TIMESTAMPTZ,
            status TEXT DEFAULT 'open' NOT NULL
                CONSTRAINT episodes_status_check CHECK (status IN ('open', 'closed')),
            metadata JSONB DEFAULT '{{}}'::jsonb NOT NULL,
            created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
            updated_at TIMESTAMPTZ DEFAULT now() NOT NULL,
            CONSTRAINT pk_episodes PRIMARY KEY (episode_id, bank_id),
            CONSTRAINT fk_episodes_bank FOREIGN KEY (bank_id)
                REFERENCES {schema}banks(bank_id) ON DELETE CASCADE
        )
    """)
    op.execute(f"CREATE INDEX IF NOT EXISTS idx_episodes_bank_id ON {schema}episodes (bank_id)")
    op.execute(f"CREATE INDEX IF NOT EXISTS idx_episodes_bank_status ON {schema}episodes (bank_id, status)")
    op.execute(f"CREATE INDEX IF NOT EXISTS idx_episodes_started_at ON {schema}episodes (started_at DESC)")

    # Procedures are validated operational knowledge extracted from episodes.
    op.execute(f"""
        CREATE TABLE IF NOT EXISTS {schema}procedures (
            procedure_id TEXT NOT NULL,
            bank_id TEXT NOT NULL,
            episode_id TEXT,
            objective TEXT NOT NULL,
            preconditions JSONB DEFAULT '[]'::jsonb NOT NULL,
            steps JSONB DEFAULT '[]'::jsonb NOT NULL,
            tools JSONB DEFAULT '[]'::jsonb NOT NULL,
            dependencies JSONB DEFAULT '[]'::jsonb NOT NULL,
            expected_result TEXT,
            observed_result TEXT,
            evidence_memory_ids JSONB DEFAULT '[]'::jsonb NOT NULL,
            applicable_contexts JSONB DEFAULT '{{}}'::jsonb NOT NULL,
            success_count INT DEFAULT 0 NOT NULL,
            failure_count INT DEFAULT 0 NOT NULL,
            status TEXT DEFAULT 'suggested' NOT NULL
                CONSTRAINT procedures_status_check CHECK (
                    status IN ('suggested', 'executed', 'validated', 'obsolete', 'known_failed')
                ),
            metadata JSONB DEFAULT '{{}}'::jsonb NOT NULL,
            created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
            updated_at TIMESTAMPTZ DEFAULT now() NOT NULL,
            CONSTRAINT pk_procedures PRIMARY KEY (procedure_id, bank_id),
            CONSTRAINT fk_procedures_bank FOREIGN KEY (bank_id)
                REFERENCES {schema}banks(bank_id) ON DELETE CASCADE,
            CONSTRAINT fk_procedures_episode FOREIGN KEY (episode_id, bank_id)
                REFERENCES {schema}episodes(episode_id, bank_id) ON DELETE SET NULL
        )
    """)
    op.execute(f"CREATE INDEX IF NOT EXISTS idx_procedures_bank_id ON {schema}procedures (bank_id)")
    op.execute(f"CREATE INDEX IF NOT EXISTS idx_procedures_bank_status ON {schema}procedures (bank_id, status)")

    # Procedure history keeps prior versions when a procedure is updated.
    op.execute(f"""
        CREATE TABLE IF NOT EXISTS {schema}procedure_history (
            history_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            procedure_id TEXT NOT NULL,
            bank_id TEXT NOT NULL,
            changed_fields JSONB NOT NULL,
            changed_at TIMESTAMPTZ DEFAULT now() NOT NULL,
            changed_by TEXT,
            CONSTRAINT fk_procedure_history_bank FOREIGN KEY (bank_id)
                REFERENCES {schema}banks(bank_id) ON DELETE CASCADE
        )
    """)
    op.execute(
        f"CREATE INDEX IF NOT EXISTS idx_procedure_history_procedure ON {schema}procedure_history (procedure_id, bank_id)"
    )

    # Working memory holds temporary task context per session.
    op.execute(f"""
        CREATE TABLE IF NOT EXISTS {schema}working_memory (
            session_id TEXT NOT NULL,
            bank_id TEXT NOT NULL,
            goal TEXT,
            state JSONB DEFAULT '{{}}'::jsonb NOT NULL,
            memory_unit_ids JSONB DEFAULT '[]'::jsonb NOT NULL,
            ttl_seconds INT DEFAULT 3600 NOT NULL,
            updated_at TIMESTAMPTZ DEFAULT now() NOT NULL,
            CONSTRAINT pk_working_memory PRIMARY KEY (session_id, bank_id),
            CONSTRAINT fk_working_memory_bank FOREIGN KEY (bank_id)
                REFERENCES {schema}banks(bank_id) ON DELETE CASCADE
        )
    """)
    op.execute(f"CREATE INDEX IF NOT EXISTS idx_working_memory_bank_id ON {schema}working_memory (bank_id)")

    # Fine-grained history for memory units.
    op.execute(f"""
        CREATE TABLE IF NOT EXISTS {schema}memory_unit_history (
            history_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            unit_id UUID NOT NULL,
            bank_id TEXT NOT NULL,
            changed_fields JSONB NOT NULL,
            changed_at TIMESTAMPTZ DEFAULT now() NOT NULL,
            changed_by TEXT,
            CONSTRAINT fk_memory_unit_history_unit FOREIGN KEY (unit_id)
                REFERENCES {schema}memory_units(id) ON DELETE CASCADE,
            CONSTRAINT fk_memory_unit_history_bank FOREIGN KEY (bank_id)
                REFERENCES {schema}banks(bank_id) ON DELETE CASCADE
        )
    """)
    op.execute(f"CREATE INDEX IF NOT EXISTS idx_memory_unit_history_unit ON {schema}memory_unit_history (unit_id)")
    op.execute(
        f"CREATE INDEX IF NOT EXISTS idx_memory_unit_history_bank ON {schema}memory_unit_history (bank_id, changed_at DESC)"
    )

    # Link memory_units to episodes. Also add the column to invalidated_memory_units
    # so the curation archive round-trip stays in lockstep with memory_units.
    op.execute(f"ALTER TABLE {schema}memory_units ADD COLUMN IF NOT EXISTS episode_id TEXT")
    op.execute(f"ALTER TABLE {schema}invalidated_memory_units ADD COLUMN IF NOT EXISTS episode_id TEXT")
    op.execute(
        f"CREATE INDEX IF NOT EXISTS idx_memory_units_episode_id ON {schema}memory_units (episode_id) WHERE episode_id IS NOT NULL"
    )
    op.execute(f"""
        ALTER TABLE {schema}memory_units
        ADD CONSTRAINT fk_memory_units_episode
        FOREIGN KEY (episode_id, bank_id)
        REFERENCES {schema}episodes(episode_id, bank_id)
        ON DELETE SET NULL
        NOT VALID
    """)


def _pg_downgrade() -> None:
    schema = _pg_schema_prefix()
    op.execute(f"ALTER TABLE {schema}memory_units DROP CONSTRAINT IF EXISTS fk_memory_units_episode")
    op.execute(f"DROP INDEX IF EXISTS {schema}idx_memory_units_episode_id")
    op.execute(f"ALTER TABLE {schema}memory_units DROP COLUMN IF EXISTS episode_id")
    op.execute(f"ALTER TABLE {schema}invalidated_memory_units DROP COLUMN IF EXISTS episode_id")
    op.execute(f"DROP TABLE IF EXISTS {schema}memory_unit_history")
    op.execute(f"DROP TABLE IF EXISTS {schema}working_memory")
    op.execute(f"DROP TABLE IF EXISTS {schema}procedure_history")
    op.execute(f"DROP TABLE IF EXISTS {schema}procedures")
    op.execute(f"DROP TABLE IF EXISTS {schema}episodes")


def _oracle_upgrade() -> None:
    bind = op.get_bind()
    bind.exec_driver_sql("ALTER SESSION SET DDL_LOCK_TIMEOUT = 30")

    schema = _pg_schema_prefix()
    prefix = schema.rstrip(".") if schema else ""
    prefix_dot = f"{prefix}." if prefix else ""

    def exec(sql: str) -> None:
        bind.exec_driver_sql(sql.format(schema=prefix_dot))

    # Episodes
    exec("""
        CREATE TABLE IF NOT EXISTS {schema}episodes (
            episode_id        VARCHAR2(256)  NOT NULL,
            bank_id           VARCHAR2(256)  NOT NULL,
            title             CLOB,
            summary           CLOB,
            goal              CLOB,
            outcome           CLOB,
            started_at        TIMESTAMP WITH TIME ZONE,
            ended_at          TIMESTAMP WITH TIME ZONE,
            status            VARCHAR2(32)   DEFAULT 'open' NOT NULL
                CONSTRAINT episodes_status_check CHECK (status IN ('open', 'closed')),
            metadata          CLOB           DEFAULT '{}' NOT NULL
                CONSTRAINT episodes_metadata_json CHECK (metadata IS JSON),
            created_at        TIMESTAMP WITH TIME ZONE DEFAULT SYSTIMESTAMP NOT NULL,
            updated_at        TIMESTAMP WITH TIME ZONE DEFAULT SYSTIMESTAMP NOT NULL,
            CONSTRAINT pk_episodes PRIMARY KEY (episode_id, bank_id),
            CONSTRAINT fk_episodes_bank FOREIGN KEY (bank_id)
                REFERENCES {schema}banks(bank_id) ON DELETE CASCADE
        )
    """)
    exec("CREATE INDEX IF NOT EXISTS idx_episodes_bank_id ON {schema}episodes(bank_id)")
    exec("CREATE INDEX IF NOT EXISTS idx_episodes_bank_status ON {schema}episodes(bank_id, status)")
    exec("CREATE INDEX IF NOT EXISTS idx_episodes_started_at ON {schema}episodes(started_at DESC)")

    # Procedures
    exec("""
        CREATE TABLE IF NOT EXISTS {schema}procedures (
            procedure_id      VARCHAR2(256)  NOT NULL,
            bank_id           VARCHAR2(256)  NOT NULL,
            episode_id        VARCHAR2(256),
            objective         CLOB           NOT NULL,
            preconditions     CLOB           DEFAULT '[]' NOT NULL
                CONSTRAINT procedures_preconditions_json CHECK (preconditions IS JSON),
            steps             CLOB           DEFAULT '[]' NOT NULL
                CONSTRAINT procedures_steps_json CHECK (steps IS JSON),
            tools             CLOB           DEFAULT '[]' NOT NULL
                CONSTRAINT procedures_tools_json CHECK (tools IS JSON),
            dependencies      CLOB           DEFAULT '[]' NOT NULL
                CONSTRAINT procedures_dependencies_json CHECK (dependencies IS JSON),
            expected_result   CLOB,
            observed_result   CLOB,
            evidence_memory_ids CLOB         DEFAULT '[]' NOT NULL
                CONSTRAINT procedures_evidence_json CHECK (evidence_memory_ids IS JSON),
            applicable_contexts CLOB         DEFAULT '{}' NOT NULL
                CONSTRAINT procedures_contexts_json CHECK (applicable_contexts IS JSON),
            success_count     NUMBER(10)     DEFAULT 0 NOT NULL,
            failure_count     NUMBER(10)     DEFAULT 0 NOT NULL,
            status            VARCHAR2(32)   DEFAULT 'suggested' NOT NULL
                CONSTRAINT procedures_status_check CHECK (
                    status IN ('suggested', 'executed', 'validated', 'obsolete', 'known_failed')
                ),
            metadata          CLOB           DEFAULT '{}' NOT NULL
                CONSTRAINT procedures_metadata_json CHECK (metadata IS JSON),
            created_at        TIMESTAMP WITH TIME ZONE DEFAULT SYSTIMESTAMP NOT NULL,
            updated_at        TIMESTAMP WITH TIME ZONE DEFAULT SYSTIMESTAMP NOT NULL,
            CONSTRAINT pk_procedures PRIMARY KEY (procedure_id, bank_id),
            CONSTRAINT fk_procedures_bank FOREIGN KEY (bank_id)
                REFERENCES {schema}banks(bank_id) ON DELETE CASCADE,
            CONSTRAINT fk_procedures_episode FOREIGN KEY (episode_id, bank_id)
                REFERENCES {schema}episodes(episode_id, bank_id) ON DELETE SET NULL
        )
    """)
    exec("CREATE INDEX IF NOT EXISTS idx_procedures_bank_id ON {schema}procedures(bank_id)")
    exec("CREATE INDEX IF NOT EXISTS idx_procedures_bank_status ON {schema}procedures(bank_id, status)")

    # Procedure history
    exec("""
        CREATE TABLE IF NOT EXISTS {schema}procedure_history (
            history_id        RAW(16)        DEFAULT SYS_GUID() NOT NULL,
            procedure_id      VARCHAR2(256)  NOT NULL,
            bank_id           VARCHAR2(256)  NOT NULL,
            changed_fields    CLOB           NOT NULL
                CONSTRAINT procedure_history_changed_json CHECK (changed_fields IS JSON),
            changed_at        TIMESTAMP WITH TIME ZONE DEFAULT SYSTIMESTAMP NOT NULL,
            changed_by        VARCHAR2(512),
            CONSTRAINT pk_procedure_history PRIMARY KEY (history_id),
            CONSTRAINT fk_procedure_history_bank FOREIGN KEY (bank_id)
                REFERENCES {schema}banks(bank_id) ON DELETE CASCADE
        )
    """)
    exec(
        "CREATE INDEX IF NOT EXISTS idx_procedure_history_procedure ON {schema}procedure_history(procedure_id, bank_id)"
    )

    # Working memory
    exec("""
        CREATE TABLE IF NOT EXISTS {schema}working_memory (
            session_id        VARCHAR2(512)  NOT NULL,
            bank_id           VARCHAR2(256)  NOT NULL,
            goal              CLOB,
            state             CLOB           DEFAULT '{}' NOT NULL
                CONSTRAINT working_memory_state_json CHECK (state IS JSON),
            memory_unit_ids   CLOB           DEFAULT '[]' NOT NULL
                CONSTRAINT working_memory_unit_ids_json CHECK (memory_unit_ids IS JSON),
            ttl_seconds       NUMBER(10)     DEFAULT 3600 NOT NULL,
            updated_at        TIMESTAMP WITH TIME ZONE DEFAULT SYSTIMESTAMP NOT NULL,
            CONSTRAINT pk_working_memory PRIMARY KEY (session_id, bank_id),
            CONSTRAINT fk_working_memory_bank FOREIGN KEY (bank_id)
                REFERENCES {schema}banks(bank_id) ON DELETE CASCADE
        )
    """)
    exec("CREATE INDEX IF NOT EXISTS idx_working_memory_bank_id ON {schema}working_memory(bank_id)")

    # Memory unit history
    exec("""
        CREATE TABLE IF NOT EXISTS {schema}memory_unit_history (
            history_id        RAW(16)        DEFAULT SYS_GUID() NOT NULL,
            unit_id           RAW(16)        NOT NULL,
            bank_id           VARCHAR2(256)  NOT NULL,
            changed_fields    CLOB           NOT NULL
                CONSTRAINT memory_unit_history_changed_json CHECK (changed_fields IS JSON),
            changed_at        TIMESTAMP WITH TIME ZONE DEFAULT SYSTIMESTAMP NOT NULL,
            changed_by        VARCHAR2(512),
            CONSTRAINT pk_memory_unit_history PRIMARY KEY (history_id),
            CONSTRAINT fk_memory_unit_history_unit FOREIGN KEY (unit_id)
                REFERENCES {schema}memory_units(id) ON DELETE CASCADE,
            CONSTRAINT fk_memory_unit_history_bank FOREIGN KEY (bank_id)
                REFERENCES {schema}banks(bank_id) ON DELETE CASCADE
        )
    """)
    exec("CREATE INDEX IF NOT EXISTS idx_memory_unit_history_unit ON {schema}memory_unit_history(unit_id)")
    exec(
        "CREATE INDEX IF NOT EXISTS idx_memory_unit_history_bank ON {schema}memory_unit_history(bank_id, changed_at DESC)"
    )

    # Link memory_units to episodes. Also add the column to invalidated_memory_units
    # so the curation archive round-trip stays in lockstep with memory_units.
    exec("ALTER TABLE {schema}memory_units ADD (episode_id VARCHAR2(256))")
    exec("ALTER TABLE {schema}invalidated_memory_units ADD (episode_id VARCHAR2(256))")
    exec("CREATE INDEX IF NOT EXISTS idx_memory_units_episode_id ON {schema}memory_units(episode_id)")
    exec("""
        ALTER TABLE {schema}memory_units
        ADD CONSTRAINT fk_memory_units_episode
        FOREIGN KEY (episode_id, bank_id)
        REFERENCES {schema}episodes(episode_id, bank_id)
        ON DELETE SET NULL
    """)


def _oracle_downgrade() -> None:
    schema = _pg_schema_prefix()
    prefix = schema.rstrip('"').rstrip(".") if schema else ""
    prefix_dot = f"{prefix}." if prefix else ""

    def exec(sql: str) -> None:
        op.get_bind().exec_driver_sql(sql.format(schema=prefix_dot))

    exec("ALTER TABLE {schema}memory_units DROP CONSTRAINT fk_memory_units_episode")
    exec("DROP INDEX idx_memory_units_episode_id")
    exec("ALTER TABLE {schema}memory_units DROP COLUMN episode_id")
    exec("ALTER TABLE {schema}invalidated_memory_units DROP COLUMN episode_id")
    exec("DROP TABLE {schema}memory_unit_history")
    exec("DROP TABLE {schema}working_memory")
    exec("DROP TABLE {schema}procedure_history")
    exec("DROP TABLE {schema}procedures")
    exec("DROP TABLE {schema}episodes")


def upgrade() -> None:
    run_for_dialect(pg=_pg_upgrade, oracle=_oracle_upgrade)


def downgrade() -> None:
    run_for_dialect(pg=_pg_downgrade, oracle=_oracle_downgrade)
