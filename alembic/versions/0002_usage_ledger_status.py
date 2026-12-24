"""Record the outcome of each request and whether its token counts are estimates."""

import sqlalchemy as sa

from alembic import op

revision = "0002_usage_ledger_status"
down_revision = "0001_initial_governance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "usage_ledger",
        sa.Column("status", sa.String(length=16), nullable=False, server_default="completed"),
    )
    op.add_column(
        "usage_ledger",
        sa.Column("estimated", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index(
        "ix_usage_ledger_tenant_id_created_at", "usage_ledger", ["tenant_id", "created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_usage_ledger_tenant_id_created_at", table_name="usage_ledger")
    op.drop_column("usage_ledger", "estimated")
    op.drop_column("usage_ledger", "status")
