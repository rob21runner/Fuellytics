"""A private administrative override for first-party sponsored placements."""
from alembic import op
import sqlalchemy as sa

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ad_campaign",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("title", sa.String(100), nullable=False),
        sa.Column("body", sa.String(180), nullable=False),
        sa.Column("url", sa.String(2048), nullable=False),
        sa.Column("local_image", sa.String(512)),
        sa.Column("image_key", sa.String(36)),
        sa.Column("image_data", sa.LargeBinary()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("id = 1", name="ck_ad_campaign_singleton"),
        sa.CheckConstraint("(image_key IS NULL AND image_data IS NULL) OR (image_key IS NOT NULL AND image_data IS NOT NULL AND local_image IS NULL)", name="ck_ad_campaign_image"),
    )


def downgrade():
    op.drop_table("ad_campaign")
