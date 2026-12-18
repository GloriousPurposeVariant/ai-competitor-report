from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func, text

from app.db import Base


class Analysis(Base):
    __tablename__ = "analyses"
    __table_args__ = (
        CheckConstraint("status IN ('queued', 'running', 'completed', 'failed')", name="status"),
        UniqueConstraint("id", "customer_id", "recipient_email"),
        Index("ix_analyses_status_started", "status", "started_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    customer_id: Mapped[UUID] = mapped_column(ForeignKey("customers.id"), index=True)
    input: Mapped[dict[str, Any]] = mapped_column(JSONB)
    recipient_email: Mapped[str] = mapped_column(String(320))
    status: Mapped[str] = mapped_column(String(16), default="queued", server_default="queued")
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    n8n_execution_id: Mapped[str | None] = mapped_column(String(128))
    report_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    report_markdown: Mapped[str | None] = mapped_column(Text)
    report_html: Mapped[str | None] = mapped_column(Text)
    sources: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EmailDelivery(Base):
    __tablename__ = "email_deliveries"
    __table_args__ = (
        ForeignKeyConstraint(
            ["analysis_id", "customer_id", "recipient_email"],
            ["analyses.id", "analyses.customer_id", "analyses.recipient_email"],
        ),
        ForeignKeyConstraint(
            ["connection_id", "customer_id"],
            ["email_connections.id", "email_connections.customer_id"],
        ),
        CheckConstraint("status IN ('queued', 'sending', 'sent', 'failed')", name="status"),
        CheckConstraint("lower(sender_email) <> lower(recipient_email)", name="separate_recipient"),
        CheckConstraint(
            "status <> 'sent' OR (provider_message_id IS NOT NULL AND sent_at IS NOT NULL)",
            name="sent_evidence",
        ),
        Index("ix_deliveries_owner_analysis_created", "customer_id", "analysis_id", "created_at"),
        Index(
            "uq_email_deliveries_inflight_analysis",
            "analysis_id",
            unique=True,
            postgresql_where=text("status IN ('queued', 'sending')"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    analysis_id: Mapped[UUID] = mapped_column()
    customer_id: Mapped[UUID] = mapped_column(ForeignKey("customers.id"))
    connection_id: Mapped[UUID] = mapped_column()
    sender_email: Mapped[str] = mapped_column(String(320))
    recipient_email: Mapped[str] = mapped_column(String(320))
    status: Mapped[str] = mapped_column(String(16), default="queued", server_default="queued")
    provider_message_id: Mapped[str | None] = mapped_column(String(256))
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
