"""Gmail consent state, account binding and bounded delivery work."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("email_connections", sa.Column("google_subject", sa.String(255), nullable=True))
    op.add_column("email_deliveries", sa.Column("started_at", sa.DateTime(timezone=True)))
    op.add_column("email_deliveries", sa.Column("finished_at", sa.DateTime(timezone=True)))
    op.create_index(
        "uq_email_deliveries_inflight_analysis",
        "email_deliveries",
        ["analysis_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('queued', 'sending')"),
    )
    op.create_table(
        "gmail_oauth_states",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("encrypted_code_verifier", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_gmail_oauth_states")),
        sa.ForeignKeyConstraint(
            ["customer_id"],
            ["customers.id"],
            name=op.f("fk_gmail_oauth_states_customer_id_customers"),
        ),
    )
    op.create_index("ix_gmail_oauth_states_customer_id", "gmail_oauth_states", ["customer_id"])
    op.create_index("ix_gmail_oauth_states_expires_at", "gmail_oauth_states", ["expires_at"])


def downgrade() -> None:
    op.drop_table("gmail_oauth_states")
    op.drop_index("uq_email_deliveries_inflight_analysis", table_name="email_deliveries")
    op.drop_column("email_deliveries", "finished_at")
    op.drop_column("email_deliveries", "started_at")
    op.drop_column("email_connections", "google_subject")
