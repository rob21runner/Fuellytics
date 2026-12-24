"""Moderation queue for station reports."""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "station_report",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("station_id", sa.BigInteger(), sa.ForeignKey("stations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("fuel_type", sa.String(8)),
        sa.Column("reported_price_mills", sa.Integer()),
        sa.Column("details", sa.String(280), nullable=False),
        sa.Column("state", sa.String(12), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("reviewed_by", sa.String(128)),
        sa.CheckConstraint("kind IN ('price', 'rupture', 'brand', 'location')", name="ck_station_report_kind"),
        sa.CheckConstraint("state IN ('pending', 'verified', 'dismissed')", name="ck_station_report_state"),
        sa.CheckConstraint(
            "(kind = 'price' AND reported_price_mills BETWEEN 1 AND 9999 AND reported_price_mills IS NOT NULL) "
            "OR (kind <> 'price' AND reported_price_mills IS NULL)", name="ck_station_report_price"
        ),
        sa.CheckConstraint(
            "(kind IN ('price', 'rupture') AND fuel_type IS NOT NULL) OR "
            "(kind IN ('brand', 'location') AND fuel_type IS NULL)", name="ck_station_report_fuel"
        ),
    )
    op.create_index("ix_station_report_queue", "station_report", ["state", "created_at", "id"])
    op.create_index("ix_station_report_station", "station_report", ["station_id"])


def downgrade():
    op.drop_table("station_report")
