"""Anonymous daily counts of successful public HTML responses."""
from alembic import op
import sqlalchemy as sa

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("page_delivery_daily",
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("page", sa.String(16), primary_key=True),
        sa.Column("count", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("page IN ('map','overview','about','city')", name="ck_delivery_page"),
        sa.CheckConstraint("count >= 0", name="ck_delivery_count"))


def downgrade():
    op.drop_table("page_delivery_daily")
