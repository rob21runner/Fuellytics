"""Manual Google AdSense settings, disabled until explicitly enabled."""
from alembic import op
import sqlalchemy as sa
revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("adsense_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("publisher", sa.String(23), nullable=False),
        sa.Column("station_slot", sa.String(20), nullable=False),
        sa.Column("city_slot", sa.String(20), nullable=False),
        sa.Column("approved", sa.Boolean(), nullable=False),
        sa.Column("cmp_ready", sa.Boolean(), nullable=False),
        sa.Column("manual_only", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("id = 1", name="ck_adsense_singleton"))

def downgrade():
    op.drop_table("adsense_settings")
