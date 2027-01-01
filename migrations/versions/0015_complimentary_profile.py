"""Optional browser support profile and complimentary ad-free grants."""
from alembic import op
import sqlalchemy as sa
revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("complimentary_profile",
        sa.Column("id",sa.String(36),primary_key=True),
        sa.Column("token_hash",sa.String(64),nullable=False,unique=True),
        sa.Column("created_at",sa.DateTime(timezone=True),nullable=False),
        sa.Column("expires_at",sa.DateTime(timezone=True),nullable=False),
        sa.Column("granted_at",sa.DateTime(timezone=True)),
        sa.Column("revoked_at",sa.DateTime(timezone=True)),
        sa.Column("updated_by",sa.String(128)))
    op.create_index("ix_complimentary_profile_expiry","complimentary_profile",["expires_at"])

def downgrade():
    op.drop_index("ix_complimentary_profile_expiry",table_name="complimentary_profile")
    op.drop_table("complimentary_profile")
