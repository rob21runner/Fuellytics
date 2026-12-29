"""Daily browser estimates: aggregate only, no individual identifiers."""
from alembic import op
from sqlalchemy import text

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

def upgrade():
    with op.batch_alter_table("page_delivery_daily") as batch:
        batch.drop_constraint("ck_delivery_page", type_="check")
        batch.create_check_constraint("ck_delivery_page", "page IN ('map','overview','about','city','daily_browser')")

def downgrade():
    if op.get_bind().scalar(text("SELECT COUNT(*) FROM page_delivery_daily WHERE page='daily_browser'")):
        raise RuntimeError("Export daily audience aggregates before downgrading.")
    with op.batch_alter_table("page_delivery_daily") as batch:
        batch.drop_constraint("ck_delivery_page", type_="check")
        batch.create_check_constraint("ck_delivery_page", "page IN ('map','overview','about','city')")
