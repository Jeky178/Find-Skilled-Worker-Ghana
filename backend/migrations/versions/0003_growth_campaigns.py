"""public artisan slugs, profile views and configurable growth campaigns"""

import re
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels = None
depends_on = None


def _slug(value: str, artisan_id: int) -> str:
    base = (
        re.sub(r"[^a-z0-9]+", "-", (value or "artisan").lower()).strip("-")[:145]
        or "artisan"
    )
    return f"{base}-{artisan_id}"


def upgrade() -> None:
    op.add_column("artisan_profiles", sa.Column("slug", sa.String(180), nullable=True))
    op.create_index(
        "ix_artisan_profiles_slug", "artisan_profiles", ["slug"], unique=True
    )
    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            "SELECT ap.id, u.full_name FROM artisan_profiles ap JOIN users u ON u.id=ap.user_id ORDER BY ap.id"
        )
    ).all()
    for artisan_id, name in rows:
        bind.execute(
            sa.text("UPDATE artisan_profiles SET slug=:slug WHERE id=:id"),
            {"slug": _slug(name, artisan_id), "id": artisan_id},
        )

    op.create_table(
        "artisan_profile_views",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "artisan_id",
            sa.Integer(),
            sa.ForeignKey("artisan_profiles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source", sa.String(40)),
        sa.Column(
            "viewed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_artisan_profile_views_artisan_id", "artisan_profile_views", ["artisan_id"]
    )
    op.create_index(
        "ix_artisan_profile_views_viewed_at", "artisan_profile_views", ["viewed_at"]
    )

    op.create_table(
        "campaigns",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(140), nullable=False),
        sa.Column("slug", sa.String(160), nullable=False, unique=True),
        sa.Column("code", sa.String(20), nullable=False, unique=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "campaign_type", sa.String(40), nullable=False, server_default="giveaway"
        ),
        sa.Column("status", sa.String(30), nullable=False, server_default="draft"),
        sa.Column("prize_description", sa.String(300), nullable=False),
        sa.Column("budget_ghs", sa.Numeric(10, 2)),
        sa.Column("winner_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("starts_at", sa.DateTime(timezone=True)),
        sa.Column("ends_at", sa.DateTime(timezone=True)),
        sa.Column(
            "eligibility_rules",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
        sa.Column(
            "scoring_template",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
        sa.Column("terms", sa.Text()),
        sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("winner_count >= 1", name="ck_campaign_winner_count"),
        sa.CheckConstraint(
            "budget_ghs IS NULL OR budget_ghs >= 0", name="ck_campaign_budget"
        ),
    )
    op.create_index("ix_campaigns_slug", "campaigns", ["slug"], unique=True)
    op.create_index("ix_campaigns_code", "campaigns", ["code"], unique=True)
    op.create_index("ix_campaigns_status", "campaigns", ["status"])

    op.create_table(
        "campaign_entries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "campaign_id",
            sa.Integer(),
            sa.ForeignKey("campaigns.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "artisan_id",
            sa.Integer(),
            sa.ForeignKey("artisan_profiles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("attribution_source", sa.String(40)),
        sa.Column("referral_code", sa.String(20)),
        sa.Column("status", sa.String(30), nullable=False, server_default="registered"),
        sa.Column("score", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "score_breakdown", sa.JSON(), nullable=False, server_default=sa.text("'{}'")
        ),
        sa.Column("score_note", sa.String(1000)),
        sa.Column("is_winner", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("winner_tier", sa.String(80)),
        sa.Column("reviewed_by_id", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "campaign_id", "artisan_id", name="uq_campaign_artisan_entry"
        ),
    )
    op.create_index(
        "ix_campaign_entries_campaign_id", "campaign_entries", ["campaign_id"]
    )
    op.create_index(
        "ix_campaign_entries_artisan_id", "campaign_entries", ["artisan_id"]
    )
    op.create_index("ix_campaign_entries_status", "campaign_entries", ["status"])


def downgrade() -> None:
    op.drop_index("ix_campaign_entries_status", table_name="campaign_entries")
    op.drop_index("ix_campaign_entries_artisan_id", table_name="campaign_entries")
    op.drop_index("ix_campaign_entries_campaign_id", table_name="campaign_entries")
    op.drop_table("campaign_entries")
    op.drop_index("ix_campaigns_status", table_name="campaigns")
    op.drop_index("ix_campaigns_code", table_name="campaigns")
    op.drop_index("ix_campaigns_slug", table_name="campaigns")
    op.drop_table("campaigns")
    op.drop_index(
        "ix_artisan_profile_views_viewed_at", table_name="artisan_profile_views"
    )
    op.drop_index(
        "ix_artisan_profile_views_artisan_id", table_name="artisan_profile_views"
    )
    op.drop_table("artisan_profile_views")
    op.drop_index("ix_artisan_profiles_slug", table_name="artisan_profiles")
    op.drop_column("artisan_profiles", "slug")
