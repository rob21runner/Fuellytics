"""OSM brand/location enrichment audit, separate from fuel sync."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    op.create_table("enrichment_run",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("source_url", sa.String()),
        sa.Column("source_sha256", sa.String(), nullable=False),
        sa.Column("source_count", sa.Integer()), sa.Column("excluded_count", sa.Integer()),
        sa.Column("station_count", sa.Integer()), sa.Column("applied_count", sa.Integer()),
        sa.Column("decisions", json_type), sa.Column("error_summary", sa.String()))
    op.create_table("enrichment_match",
        sa.Column("run_id", sa.Integer(), sa.ForeignKey("enrichment_run.id"), primary_key=True),
        sa.Column("station_id", sa.BigInteger(), sa.ForeignKey("stations.id"), primary_key=True),
        sa.Column("osm_object_id", sa.String()), sa.Column("candidate_brand", sa.String()),
        sa.Column("latitude", sa.Float()), sa.Column("longitude", sa.Float()),
        sa.Column("confidence", sa.Float()), sa.Column("distance_m", sa.Float()),
        sa.Column("signals", json_type), sa.Column("decision", sa.String(), nullable=False))
    op.create_index("ix_enrichment_match_station", "enrichment_match", ["station_id", "run_id"])


def downgrade():
    op.drop_index("ix_enrichment_match_station", table_name="enrichment_match")
    op.drop_table("enrichment_match")
    op.drop_table("enrichment_run")
