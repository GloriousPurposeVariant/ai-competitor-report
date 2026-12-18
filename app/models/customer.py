from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, synonym
from sqlalchemy.sql import func, text

from app.db import Base


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(200))
    api_key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EmailConnection(Base):
    __tablename__ = "email_connections"
    __table_args__ = (
        CheckConstraint("provider IN ('gmail', 'brevo')", name="provider"),
        CheckConstraint("status IN ('active', 'revoked', 'error')", name="status"),
        UniqueConstraint("id", "customer_id"),
        Index(
            "uq_email_connections_active_owner",
            "customer_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    customer_id: Mapped[UUID] = mapped_column(ForeignKey("customers.id"), index=True)
    provider: Mapped[str] = mapped_column(String(20), default="gmail", server_default="gmail")
    sender_email: Mapped[str] = mapped_column(String(320))
    provider_identity: Mapped[str | None] = mapped_column(String(255))
    encrypted_credential: Mapped[str] = mapped_column(Text)
    # Compatibility for existing Gmail code while adapters share neutral storage.
    google_subject = synonym("provider_identity")
    encrypted_refresh_token = synonym("encrypted_credential")
    status: Mapped[str] = mapped_column(String(16), default="active", server_default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class GmailOAuthState(Base):
    __tablename__ = "gmail_oauth_states"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    customer_id: Mapped[UUID] = mapped_column(ForeignKey("customers.id"), index=True)
    encrypted_code_verifier: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
