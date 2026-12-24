"""Deduplicate completed rupture observations as well as active ones."""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("ruptures") as batch:
        batch.create_unique_constraint("uq_rupture_event", ["station_id", "carburant", "debut", "type"])


def downgrade():
    with op.batch_alter_table("ruptures") as batch:
        batch.drop_constraint("uq_rupture_event", type_="unique")
