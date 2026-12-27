"""Retain the original road geometries and navigation attributes by source version."""

import sqlalchemy as sa
from alembic import op

revision = "003"
down_revision = "002"


def upgrade():
    op.create_table(
        "street_ways",
        sa.Column("street_id", sa.String(36), sa.ForeignKey("streets.id")),
        sa.Column(
            "source_id", sa.String(88), sa.ForeignKey("data_sources.id"), nullable=False
        ),
        sa.Column("scope", sa.String(), nullable=False),
        sa.Column("version", sa.String(), nullable=False),
        sa.Column("source_key", sa.String(), nullable=False),
        sa.Column("source_crs", sa.String(), nullable=False),
        sa.Column("geojson", sa.JSON(), nullable=False),
        sa.Column("attributes", sa.JSON(), nullable=False),
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.UniqueConstraint("source_id", "scope", "version", "source_key"),
    )
    op.create_index("ix_street_ways_street_id", "street_ways", ["street_id"])
    bind = op.get_bind()
    if bind.dialect.name == "postgresql" and bind.scalar(
        sa.text("SELECT count(*) FROM pg_extension WHERE extname='postgis'")
    ):
        op.execute(
            "CREATE INDEX ix_streets_wgs84 ON street_ways USING gist (ST_SetSRID(ST_GeomFromGeoJSON(geojson::text), 4326))"
        )


def downgrade():
    op.drop_table("street_ways")
