"""Provider-neutral credential storage with one selected connection per customer."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("email_connections", "google_subject", new_column_name="provider_identity")
    op.alter_column(
        "email_connections", "encrypted_refresh_token", new_column_name="encrypted_credential"
    )
    op.drop_constraint(op.f("ck_email_connections_provider"), "email_connections", type_="check")
    op.create_check_constraint(
        op.f("ck_email_connections_provider"), "email_connections", "provider IN ('gmail', 'brevo')"
    )
    op.drop_index("uq_email_connections_active_owner_provider", table_name="email_connections")
    op.create_index(
        "uq_email_connections_active_owner",
        "email_connections",
        ["customer_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )


def downgrade() -> None:
    if op.get_bind().scalar(
        sa.text("SELECT count(*) FROM email_connections WHERE provider <> 'gmail'")
    ):
        raise RuntimeError(
            "Cannot downgrade while non-Gmail connections exist; preserve their data first"
        )
    op.drop_index("uq_email_connections_active_owner", table_name="email_connections")
    op.create_index(
        "uq_email_connections_active_owner_provider",
        "email_connections",
        ["customer_id", "provider"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )
    op.drop_constraint(op.f("ck_email_connections_provider"), "email_connections", type_="check")
    op.create_check_constraint(
        op.f("ck_email_connections_provider"), "email_connections", "provider = 'gmail'"
    )
    op.alter_column("email_connections", "provider_identity", new_column_name="google_subject")
    op.alter_column(
        "email_connections", "encrypted_credential", new_column_name="encrypted_refresh_token"
    )
