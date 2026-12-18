"""remove redundant campaign unique constraints"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Remove redundant unique constraints; retain unique indexes."""
    op.drop_constraint(
        "campaigns_code_key",
        "campaigns",
        type_="unique",
    )
    op.drop_constraint(
        "campaigns_slug_key",
        "campaigns",
        type_="unique",
    )


def downgrade() -> None:
    """Restore the constraints if this migration is reversed."""
    op.create_unique_constraint(
        "campaigns_code_key",
        "campaigns",
        ["code"],
    )
    op.create_unique_constraint(
        "campaigns_slug_key",
        "campaigns",
        ["slug"],
    )
