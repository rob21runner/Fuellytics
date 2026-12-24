"""Device subscriptions and saved price thresholds for Web Push."""
from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "push_device",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column("endpoint", sa.String(2048), nullable=False, unique=True),
        sa.Column("p256dh", sa.String(88), nullable=False),
        sa.Column("auth", sa.String(24), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "push_threshold",
        sa.Column("device_hash", sa.String(64), sa.ForeignKey("push_device.token_hash", ondelete="CASCADE"), primary_key=True),
        sa.Column("station_id", sa.BigInteger(), sa.ForeignKey("stations.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("fuel_type", sa.String(8), primary_key=True),
        sa.Column("threshold", sa.Integer(), nullable=False),
        sa.Column("latched", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.CheckConstraint("threshold BETWEEN 1 AND 9999", name="ck_push_threshold_range"),
    )
    op.create_index("ix_push_threshold_fuel", "push_threshold", ["station_id", "fuel_type"])


def downgrade():
    op.drop_table("push_threshold")
    op.drop_table("push_device")
