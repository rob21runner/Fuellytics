"""Map-based community corrections with an auditable original location."""
from alembic import op
import sqlalchemy as sa

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

def upgrade():
    with op.batch_alter_table("station_report") as batch:
        for name in ("proposed_latitude", "proposed_longitude", "original_latitude", "original_longitude"):
            batch.add_column(sa.Column(name, sa.Float()))
        batch.add_column(sa.Column("original_location_source", sa.String()))
        batch.add_column(sa.Column("location_applied_at", sa.DateTime(timezone=True)))
        batch.create_check_constraint(
            "ck_station_report_location",
            "(proposed_latitude IS NULL AND proposed_longitude IS NULL) OR "
            "(kind = 'location' AND proposed_latitude IS NOT NULL AND proposed_longitude IS NOT NULL "
            "AND proposed_latitude BETWEEN -90 AND 90 AND proposed_longitude BETWEEN -180 AND 180)"
        )

def downgrade():
    with op.batch_alter_table("station_report") as batch:
        batch.drop_constraint("ck_station_report_location", type_="check")
        for name in ("location_applied_at", "original_location_source", "original_longitude",
                     "original_latitude", "proposed_longitude", "proposed_latitude"):
            batch.drop_column(name)
