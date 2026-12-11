"""initial schema

Revision ID: 0001
"""

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op
from app.core.config import get_settings

revision = "0001"
down_revision = None

UUID = sa.Uuid()
TS = sa.DateTime(timezone=True)


def _pk() -> sa.Column:  # type: ignore[type-arg]
    return sa.Column("id", UUID, primary_key=True)


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "documents",
        _pk(),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("source", sa.String(300), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False, unique=True),
        sa.Column("created_at", TS, nullable=False),
    )
    op.create_table(
        "chunks",
        _pk(),
        sa.Column(
            "document_id", UUID, sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("ord", sa.Integer, nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("embedding", Vector(get_settings().embed_dim), nullable=False),
        sa.Column("embed_model", sa.String(100), nullable=False),
        sa.Column("meta", JSONB, nullable=False),
    )
    op.create_index("ix_chunks_document_id", "chunks", ["document_id"])
    op.execute(
        "CREATE INDEX ix_chunks_embedding ON chunks USING hnsw (embedding vector_cosine_ops)"
    )
    op.create_table(
        "conversations",
        _pk(),
        sa.Column("customer_id", sa.String(100), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("summary", sa.Text, nullable=False),
        sa.Column("summarized_count", sa.Integer, nullable=False),
        sa.Column("tokens_used", sa.Integer, nullable=False),
        sa.Column("created_at", TS, nullable=False),
    )
    op.create_index("ix_conversations_customer_id", "conversations", ["customer_id"])
    conv_fk = lambda: sa.Column(  # noqa: E731
        "conversation_id",
        UUID,
        sa.ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
    )
    op.create_table(
        "messages",
        _pk(),
        conv_fk(),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("intent", sa.String(40)),
        sa.Column("trace_id", sa.String(64)),
        sa.Column("created_at", TS, nullable=False),
    )
    op.create_index("ix_messages_conversation_id", "messages", ["conversation_id"])
    op.create_table(
        "tool_calls",
        _pk(),
        conv_fk(),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("args", JSONB, nullable=False),
        sa.Column("result", JSONB),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("idempotency_key", sa.String(80), nullable=False, unique=True),
        sa.Column("latency_ms", sa.Integer),
        sa.Column("created_at", TS, nullable=False),
    )
    op.create_index("ix_tool_calls_conversation_id", "tool_calls", ["conversation_id"])
    op.create_table(
        "approvals",
        _pk(),
        sa.Column(
            "tool_call_id", UUID, sa.ForeignKey("tool_calls.id"), nullable=False, unique=True
        ),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("requested_at", TS, nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("decided_by", sa.String(100)),
        sa.Column("decided_at", TS),
        sa.Column("reason", sa.Text),
    )
    op.create_index("ix_approvals_status", "approvals", ["status"])
    op.create_table(
        "tickets",
        _pk(),
        conv_fk(),
        sa.Column("customer_id", sa.String(100), nullable=False),
        sa.Column("summary", sa.Text, nullable=False),
        sa.Column("priority", sa.String(10), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("created_at", TS, nullable=False),
    )
    op.create_index("ix_tickets_conversation_id", "tickets", ["conversation_id"])
    op.create_index("ix_tickets_customer_id", "tickets", ["customer_id"])
    op.create_table(
        "audit_log",
        _pk(),
        sa.Column("actor", sa.String(100), nullable=False),
        sa.Column("action", sa.String(60), nullable=False),
        sa.Column("entity", sa.String(60), nullable=False),
        sa.Column("entity_id", sa.String(100), nullable=False),
        sa.Column("payload", JSONB, nullable=False),
        sa.Column("at", TS, nullable=False),
    )


def downgrade() -> None:
    for table in (
        "audit_log",
        "tickets",
        "approvals",
        "tool_calls",
        "messages",
        "conversations",
        "chunks",
        "documents",
    ):
        op.drop_table(table)
