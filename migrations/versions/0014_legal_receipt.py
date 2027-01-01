"""Immutable accepted terms and durable order confirmation."""
from alembic import op
import sqlalchemy as sa
revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("purchase",sa.Column("legal_terms_version",sa.String(32)))
    op.add_column("purchase",sa.Column("legal_terms_html",sa.Text()))
    op.add_column("purchase",sa.Column("legal_receipt_sent_at",sa.DateTime(timezone=True)))

def downgrade():
    op.drop_column("purchase","legal_receipt_sent_at")
    op.drop_column("purchase","legal_terms_html")
    op.drop_column("purchase","legal_terms_version")
