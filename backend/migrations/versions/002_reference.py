"""Extend building IDs with traceable reference facts, imagery and review history."""

import sqlalchemy as sa
from alembic import op

revision = "002"
down_revision = "001"


def upgrade():
    op.create_table(
        "data_sources",
        sa.Column("id", sa.String(length=88), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("url", sa.String(), nullable=True),
        sa.Column("version", sa.String(), nullable=False),
        sa.Column("license", sa.String(), nullable=False),
        sa.Column("attribution", sa.String(), nullable=True),
        sa.Column("limits", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "embedding_models",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("model_version", sa.String(), nullable=False),
        sa.Column("weights", sa.String(), nullable=False),
        sa.Column("dimensions", sa.Integer(), nullable=False),
        sa.Column("preprocessing", sa.String(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_active_model",
        "embedding_models",
        ["active"],
        unique=True,
        sqlite_where=sa.text("active=1"),
        postgresql_where=sa.text("active"),
    )
    op.create_table(
        "image_families",
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("reason", sa.String(), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "ingestion_runs",
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("fingerprint", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("scope", sa.String(), nullable=True),
        sa.Column("counts", sa.JSON(), nullable=False),
        sa.Column("error", sa.String(), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_ingestion_runs_fingerprint"),
        "ingestion_runs",
        ["fingerprint"],
        unique=False,
    )
    op.create_table(
        "neighborhoods",
        sa.Column("scope", sa.String(), nullable=False),
        sa.Column("code", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("aliases", sa.JSON(), nullable=False),
        sa.Column("country", sa.String(), nullable=False),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("municipality", sa.String(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("scope", "code"),
    )
    op.create_index(
        op.f("ix_neighborhoods_name"), "neighborhoods", ["name"], unique=False
    )
    op.create_table(
        "building_merges",
        sa.Column("source", sa.String(length=36), nullable=False),
        sa.Column("target", sa.String(length=36), nullable=False),
        sa.Column("previous_status", sa.String(), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.CheckConstraint("source <> target"),
        sa.ForeignKeyConstraint(
            ["source"],
            ["buildings.id"],
        ),
        sa.ForeignKeyConstraint(
            ["target"],
            ["buildings.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source"),
    )
    op.create_index(
        op.f("ix_building_merges_target"), "building_merges", ["target"], unique=False
    )
    op.create_table(
        "external_references",
        sa.Column("source_id", sa.String(length=88), nullable=False),
        sa.Column("url", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("panorama_id", sa.String(), nullable=True),
        sa.Column("building_id", sa.String(length=36), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["building_id"],
            ["buildings.id"],
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["data_sources.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("building_id", "source_id", "url"),
    )
    op.create_index(
        op.f("ix_external_references_building_id"),
        "external_references",
        ["building_id"],
        unique=False,
    )
    op.create_table(
        "geographic_boundaries",
        sa.Column("neighborhood_id", sa.String(length=36), nullable=True),
        sa.Column("source_id", sa.String(length=88), nullable=False),
        sa.Column("version", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("geometry", sa.JSON(), nullable=False),
        sa.Column("buffer_m", sa.Integer(), nullable=True),
        sa.Column("source_crs", sa.String(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["neighborhood_id"],
            ["neighborhoods.id"],
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["data_sources.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_id", "version", "name"),
    )
    op.create_table(
        "identification_feedback",
        sa.Column("case_id", sa.String(length=36), nullable=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("image_count", sa.Integer(), nullable=False),
        sa.Column("building_id", sa.String(length=36), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["building_id"],
            ["buildings.id"],
        ),
        sa.ForeignKeyConstraint(
            ["case_id"], ["investigations.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("case_id", "building_id"),
    )
    op.create_index(
        op.f("ix_identification_feedback_building_id"),
        "identification_feedback",
        ["building_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_identification_feedback_case_id"),
        "identification_feedback",
        ["case_id"],
        unique=False,
    )
    op.create_table(
        "image_assets",
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("phash", sa.String(length=16), nullable=False),
        sa.Column("family_id", sa.String(length=36), nullable=False),
        sa.Column("format", sa.String(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("quality", sa.JSON(), nullable=False),
        sa.Column("original", sa.String(), nullable=False),
        sa.Column("thumbnail", sa.String(), nullable=False),
        sa.Column("model_image", sa.String(), nullable=False),
        sa.Column("mask_regions", sa.JSON(), nullable=False),
        sa.Column("embedding_status", sa.String(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["family_id"],
            ["image_families.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("sha256"),
    )
    op.create_index(
        op.f("ix_image_assets_family_id"), "image_assets", ["family_id"], unique=False
    )
    op.create_index(
        op.f("ix_image_assets_phash"), "image_assets", ["phash"], unique=False
    )
    op.create_table(
        "review_queue",
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("signature", sa.String(), nullable=False),
        sa.Column("building_id", sa.String(length=36), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["building_id"],
            ["buildings.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("signature"),
    )
    op.create_index(
        "ix_review_priority",
        "review_queue",
        ["status", "kind", "created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_review_queue_building_id"),
        "review_queue",
        ["building_id"],
        unique=False,
    )
    op.create_table(
        "source_permissions",
        sa.Column("source_id", sa.String(length=88), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("store_metadata", sa.Boolean(), nullable=True),
        sa.Column("external_links", sa.Boolean(), nullable=True),
        sa.Column("store_image", sa.Boolean(), nullable=True),
        sa.Column("derivatives", sa.Boolean(), nullable=True),
        sa.Column("machine_learning", sa.Boolean(), nullable=True),
        sa.Column("display", sa.Boolean(), nullable=True),
        sa.Column("commercial", sa.Boolean(), nullable=True),
        sa.Column("redistribute", sa.Boolean(), nullable=True),
        sa.Column("evidence", sa.String(), nullable=False),
        sa.Column("expires_at", sa.Float(), nullable=True),
        sa.Column("revoked_at", sa.Float(), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["data_sources.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_id", "version"),
    )
    op.create_index(
        op.f("ix_source_permissions_source_id"),
        "source_permissions",
        ["source_id"],
        unique=False,
    )
    op.create_table(
        "source_records",
        sa.Column("source_id", sa.String(length=88), nullable=False),
        sa.Column("run_id", sa.String(length=36), nullable=False),
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("digest", sa.String(), nullable=False),
        sa.Column("url", sa.String(), nullable=True),
        sa.Column("source_crs", sa.String(), nullable=True),
        sa.Column("version", sa.String(), nullable=False),
        sa.Column("building_id", sa.String(length=36), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["building_id"],
            ["buildings.id"],
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["ingestion_runs.id"],
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["data_sources.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_id", "key", "digest"),
    )
    op.create_index("ix_lineage", "source_records", ["source_id", "key"], unique=False)
    op.create_index(
        op.f("ix_source_records_building_id"),
        "source_records",
        ["building_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_source_records_run_id"), "source_records", ["run_id"], unique=False
    )
    op.create_index(
        op.f("ix_source_records_source_id"),
        "source_records",
        ["source_id"],
        unique=False,
    )
    op.create_table(
        "streets",
        sa.Column("scope", sa.String(), nullable=False),
        sa.Column("street", sa.String(), nullable=False),
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("segments", sa.JSON(), nullable=False),
        sa.Column("source_id", sa.String(length=88), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["data_sources.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("scope", "key"),
    )
    op.create_index(op.f("ix_streets_key"), "streets", ["key"], unique=False)
    op.create_table(
        "verification_history",
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("actor", sa.String(), nullable=False),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column("before", sa.JSON(), nullable=True),
        sa.Column("after", sa.JSON(), nullable=True),
        sa.Column("run_id", sa.String(length=36), nullable=True),
        sa.Column("building_id", sa.String(length=36), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["building_id"],
            ["buildings.id"],
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["ingestion_runs.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_verification_history_building_id"),
        "verification_history",
        ["building_id"],
        unique=False,
    )
    op.create_table(
        "attribute_evidence",
        sa.Column("field", sa.String(), nullable=False),
        sa.Column("value", sa.JSON(none_as_null=True), nullable=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("method", sa.String(), nullable=True),
        sa.Column("source_record_id", sa.String(length=36), nullable=False),
        sa.Column("building_id", sa.String(length=36), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.CheckConstraint(
            "status IN ('verified','reported','inferred','conflicting','unknown')"
        ),
        sa.ForeignKeyConstraint(
            ["building_id"],
            ["buildings.id"],
        ),
        sa.ForeignKeyConstraint(
            ["source_record_id"],
            ["source_records.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("building_id", "field", "source_record_id"),
    )
    op.create_index(
        op.f("ix_attribute_evidence_building_id"),
        "attribute_evidence",
        ["building_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_attribute_evidence_source_record_id"),
        "attribute_evidence",
        ["source_record_id"],
        unique=False,
    )
    op.create_index(
        "ix_facts",
        "attribute_evidence",
        ["building_id", "field", "status"],
        unique=False,
    )
    op.create_table(
        "building_addresses",
        sa.Column("original", sa.String(), nullable=False),
        sa.Column("normalized", sa.String(), nullable=False),
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("street_key", sa.String(), nullable=False),
        sa.Column("street_type", sa.String(), nullable=True),
        sa.Column("street_name", sa.String(), nullable=False),
        sa.Column("number", sa.String(), nullable=False),
        sa.Column("suffix", sa.String(), nullable=True),
        sa.Column("complement", sa.String(), nullable=True),
        sa.Column("postal_code", sa.String(), nullable=True),
        sa.Column("codlog", sa.String(), nullable=True),
        sa.Column("main", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("source_record_id", sa.String(length=36), nullable=False),
        sa.Column("building_id", sa.String(length=36), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["building_id"],
            ["buildings.id"],
        ),
        sa.ForeignKeyConstraint(
            ["source_record_id"],
            ["source_records.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("building_id", "key"),
    )
    op.create_index(
        op.f("ix_building_addresses_building_id"),
        "building_addresses",
        ["building_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_building_addresses_codlog"),
        "building_addresses",
        ["codlog"],
        unique=False,
    )
    op.create_index(
        op.f("ix_building_addresses_key"), "building_addresses", ["key"], unique=False
    )
    op.create_index(
        op.f("ix_building_addresses_postal_code"),
        "building_addresses",
        ["postal_code"],
        unique=False,
    )
    op.create_index(
        op.f("ix_building_addresses_street_key"),
        "building_addresses",
        ["street_key"],
        unique=False,
    )
    op.create_table(
        "building_aliases",
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("normalized", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("source_record_id", sa.String(length=36), nullable=False),
        sa.Column("building_id", sa.String(length=36), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["building_id"],
            ["buildings.id"],
        ),
        sa.ForeignKeyConstraint(
            ["source_record_id"],
            ["source_records.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("building_id", "kind", "normalized"),
    )
    op.create_index(
        op.f("ix_building_aliases_building_id"),
        "building_aliases",
        ["building_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_building_aliases_normalized"),
        "building_aliases",
        ["normalized"],
        unique=False,
    )
    op.create_table(
        "building_geometries",
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("geojson", sa.JSON(), nullable=False),
        sa.Column("source_crs", sa.String(), nullable=False),
        sa.Column("source_record_id", sa.String(length=36), nullable=False),
        sa.Column("building_id", sa.String(length=36), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["building_id"],
            ["buildings.id"],
        ),
        sa.ForeignKeyConstraint(
            ["source_record_id"],
            ["source_records.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_building_geometries_building_id"),
        "building_geometries",
        ["building_id"],
        unique=False,
    )
    op.create_index(
        "ix_building_geometry_kind",
        "building_geometries",
        ["building_id", "kind"],
        unique=False,
    )
    op.create_table(
        "building_neighborhoods",
        sa.Column("label", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("zone", sa.String(), nullable=True),
        sa.Column("source_id", sa.String(length=88), nullable=False),
        sa.Column("boundary_id", sa.String(length=36), nullable=True),
        sa.Column("distance_m", sa.Float(), nullable=True),
        sa.Column("uncertain", sa.Boolean(), nullable=False),
        sa.Column("building_id", sa.String(length=36), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["boundary_id"],
            ["geographic_boundaries.id"],
        ),
        sa.ForeignKeyConstraint(
            ["building_id"],
            ["buildings.id"],
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["data_sources.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("building_id", "kind", "label", "source_id"),
    )
    op.create_index(
        op.f("ix_building_neighborhoods_building_id"),
        "building_neighborhoods",
        ["building_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_building_neighborhoods_label"),
        "building_neighborhoods",
        ["label"],
        unique=False,
    )
    op.create_index(
        op.f("ix_building_neighborhoods_zone"),
        "building_neighborhoods",
        ["zone"],
        unique=False,
    )
    op.create_index(
        "ix_membership_location",
        "building_neighborhoods",
        ["kind", "label", "zone"],
        unique=False,
    )
    op.create_table(
        "building_towers",
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("source_record_id", sa.String(length=36), nullable=False),
        sa.Column("building_id", sa.String(length=36), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["building_id"],
            ["buildings.id"],
        ),
        sa.ForeignKeyConstraint(
            ["source_record_id"],
            ["source_records.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("building_id", "name"),
    )
    op.create_index(
        op.f("ix_building_towers_building_id"),
        "building_towers",
        ["building_id"],
        unique=False,
    )
    op.create_table(
        "cadastral_references",
        sa.Column("reference", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("record_count", sa.Integer(), nullable=True),
        sa.Column("source_record_id", sa.String(length=36), nullable=False),
        sa.Column("building_id", sa.String(length=36), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["building_id"],
            ["buildings.id"],
        ),
        sa.ForeignKeyConstraint(
            ["source_record_id"],
            ["source_records.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("building_id", "reference", "source_record_id"),
    )
    op.create_index(
        op.f("ix_cadastral_references_building_id"),
        "cadastral_references",
        ["building_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_cadastral_references_reference"),
        "cadastral_references",
        ["reference"],
        unique=False,
    )
    op.create_table(
        "developments",
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("developer", sa.String(), nullable=True),
        sa.Column("source_record_id", sa.String(length=36), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["source_record_id"],
            ["source_records.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "image_embeddings",
        sa.Column("asset_id", sa.String(length=36), nullable=False),
        sa.Column("model_id", sa.String(length=64), nullable=False),
        sa.Column("vector", sa.LargeBinary(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["asset_id"],
            ["image_assets.id"],
        ),
        sa.ForeignKeyConstraint(
            ["model_id"],
            ["embedding_models.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("model_id", "asset_id"),
    )
    op.create_table(
        "building_entrances",
        sa.Column("address_id", sa.String(length=36), nullable=False),
        sa.Column("tower_id", sa.String(length=36), nullable=True),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("source_record_id", sa.String(length=36), nullable=False),
        sa.Column("building_id", sa.String(length=36), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["address_id"],
            ["building_addresses.id"],
        ),
        sa.ForeignKeyConstraint(
            ["building_id"],
            ["buildings.id"],
        ),
        sa.ForeignKeyConstraint(
            ["source_record_id"],
            ["source_records.id"],
        ),
        sa.ForeignKeyConstraint(
            ["tower_id"],
            ["building_towers.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_building_entrances_address_id"),
        "building_entrances",
        ["address_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_building_entrances_building_id"),
        "building_entrances",
        ["building_id"],
        unique=False,
    )
    op.create_table(
        "condominiums",
        sa.Column("name", sa.String(), nullable=True),
        sa.Column("development_id", sa.String(length=36), nullable=True),
        sa.Column("source_record_id", sa.String(length=36), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["development_id"],
            ["developments.id"],
        ),
        sa.ForeignKeyConstraint(
            ["source_record_id"],
            ["source_records.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "reference_images",
        sa.Column("tower_id", sa.String(length=36), nullable=True),
        sa.Column("asset_id", sa.String(length=36), nullable=False),
        sa.Column("record_id", sa.String(length=36), nullable=False),
        sa.Column("source_id", sa.String(length=88), nullable=False),
        sa.Column("permission_id", sa.String(length=36), nullable=False),
        sa.Column("original_url", sa.String(), nullable=True),
        sa.Column("page_url", sa.String(), nullable=True),
        sa.Column("captured_on", sa.String(), nullable=True),
        sa.Column("license", sa.String(), nullable=False),
        sa.Column("credit", sa.String(), nullable=True),
        sa.Column("rights", sa.JSON(), nullable=False),
        sa.Column("category", sa.String(), nullable=False),
        sa.Column("perspective", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column("heading", sa.Float(), nullable=True),
        sa.Column("visual_attributes", sa.JSON(), nullable=True),
        sa.Column("media_group", sa.String(), nullable=True),
        sa.Column("building_id", sa.String(length=36), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["asset_id"],
            ["image_assets.id"],
        ),
        sa.ForeignKeyConstraint(
            ["building_id"],
            ["buildings.id"],
        ),
        sa.ForeignKeyConstraint(
            ["permission_id"],
            ["source_permissions.id"],
        ),
        sa.ForeignKeyConstraint(
            ["record_id"],
            ["source_records.id"],
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["data_sources.id"],
        ),
        sa.ForeignKeyConstraint(
            ["tower_id"],
            ["building_towers.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("asset_id", "building_id", "record_id"),
    )
    op.create_index(
        op.f("ix_reference_images_asset_id"),
        "reference_images",
        ["asset_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_reference_images_building_id"),
        "reference_images",
        ["building_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_reference_images_category"),
        "reference_images",
        ["category"],
        unique=False,
    )
    op.create_index(
        op.f("ix_reference_images_media_group"),
        "reference_images",
        ["media_group"],
        unique=False,
    )
    op.create_index(
        op.f("ix_reference_images_source_id"),
        "reference_images",
        ["source_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_reference_images_status"), "reference_images", ["status"], unique=False
    )
    op.create_table(
        "condominium_buildings",
        sa.Column("condominium_id", sa.String(length=36), nullable=False),
        sa.Column("building_id", sa.String(length=36), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["building_id"],
            ["buildings.id"],
        ),
        sa.ForeignKeyConstraint(
            ["condominium_id"],
            ["condominiums.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("condominium_id", "building_id"),
    )
    op.create_index(
        op.f("ix_condominium_buildings_building_id"),
        "condominium_buildings",
        ["building_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_condominium_buildings_condominium_id"),
        "condominium_buildings",
        ["condominium_id"],
        unique=False,
    )
    op.add_column("buildings", sa.Column("status", sa.String(length=24), nullable=True))
    op.add_column(
        "buildings", sa.Column("address_status", sa.String(length=24), nullable=True)
    )
    op.add_column(
        "buildings", sa.Column("building_type", sa.String(length=32), nullable=True)
    )
    op.add_column(
        "buildings", sa.Column("name_key", sa.String(length=240), nullable=True)
    )
    op.add_column(
        "buildings", sa.Column("address_key", sa.String(length=380), nullable=True)
    )
    op.add_column("buildings", sa.Column("country", sa.String(length=2), nullable=True))
    op.add_column("buildings", sa.Column("state", sa.String(length=48), nullable=True))
    op.add_column(
        "buildings", sa.Column("municipality", sa.String(length=120), nullable=True)
    )
    op.add_column("buildings", sa.Column("latitude", sa.Float(), nullable=True))
    op.add_column("buildings", sa.Column("longitude", sa.Float(), nullable=True))
    op.add_column(
        "buildings", sa.Column("precision", sa.String(length=40), nullable=True)
    )
    op.add_column("buildings", sa.Column("decade", sa.Integer(), nullable=True))
    op.add_column(
        "buildings", sa.Column("quality", sa.String(length=32), nullable=True)
    )
    op.add_column("buildings", sa.Column("review_locks", sa.JSON(), nullable=True))
    op.add_column(
        "buildings",
        sa.Column("revision", sa.Integer(), server_default="1", nullable=False),
    )
    op.add_column("buildings", sa.Column("created_at", sa.Float(), nullable=True))
    op.add_column("buildings", sa.Column("updated_at", sa.Float(), nullable=True))
    op.create_index(
        "ix_building_jurisdiction",
        "buildings",
        ["country", "state", "municipality"],
        unique=False,
    )
    op.create_index(
        "ix_building_location", "buildings", ["latitude", "longitude"], unique=False
    )
    op.create_index(
        op.f("ix_buildings_address_key"), "buildings", ["address_key"], unique=False
    )
    op.create_index(
        op.f("ix_buildings_address_status"),
        "buildings",
        ["address_status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_buildings_building_type"), "buildings", ["building_type"], unique=False
    )
    op.create_index(op.f("ix_buildings_decade"), "buildings", ["decade"], unique=False)
    op.create_index(
        op.f("ix_buildings_name_key"), "buildings", ["name_key"], unique=False
    )
    op.create_index(
        op.f("ix_buildings_quality"), "buildings", ["quality"], unique=False
    )
    op.create_index(op.f("ix_buildings_status"), "buildings", ["status"], unique=False)

    bind = op.get_bind()
    if bind.dialect.name == "postgresql" and bind.scalar(
        sa.text("SELECT count(*) FROM pg_extension WHERE extname='postgis'")
    ):
        op.execute(
            "CREATE INDEX ix_building_wgs84 ON buildings USING gist ((ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)::geography)) WHERE latitude IS NOT NULL AND longitude IS NOT NULL"
        )
        op.execute(
            "CREATE INDEX ix_shapes_wgs84 ON building_geometries USING gist (ST_SetSRID(ST_GeomFromGeoJSON(geojson::text), 4326))"
        )


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP INDEX IF EXISTS ix_building_wgs84")
        op.execute("DROP INDEX IF EXISTS ix_shapes_wgs84")
    op.drop_index(op.f("ix_buildings_status"), table_name="buildings")
    op.drop_index(op.f("ix_buildings_quality"), table_name="buildings")
    op.drop_index(op.f("ix_buildings_name_key"), table_name="buildings")
    op.drop_index(op.f("ix_buildings_decade"), table_name="buildings")
    op.drop_index(op.f("ix_buildings_building_type"), table_name="buildings")
    op.drop_index(op.f("ix_buildings_address_status"), table_name="buildings")
    op.drop_index(op.f("ix_buildings_address_key"), table_name="buildings")
    op.drop_index("ix_building_location", table_name="buildings")
    op.drop_index("ix_building_jurisdiction", table_name="buildings")
    op.drop_column("buildings", "updated_at")
    op.drop_column("buildings", "created_at")
    op.drop_column("buildings", "revision")
    op.drop_column("buildings", "review_locks")
    op.drop_column("buildings", "quality")
    op.drop_column("buildings", "decade")
    op.drop_column("buildings", "precision")
    op.drop_column("buildings", "longitude")
    op.drop_column("buildings", "latitude")
    op.drop_column("buildings", "municipality")
    op.drop_column("buildings", "state")
    op.drop_column("buildings", "country")
    op.drop_column("buildings", "address_key")
    op.drop_column("buildings", "name_key")
    op.drop_column("buildings", "building_type")
    op.drop_column("buildings", "address_status")
    op.drop_column("buildings", "status")
    op.drop_index(
        op.f("ix_condominium_buildings_condominium_id"),
        table_name="condominium_buildings",
    )
    op.drop_index(
        op.f("ix_condominium_buildings_building_id"), table_name="condominium_buildings"
    )
    op.drop_table("condominium_buildings")
    op.drop_index(op.f("ix_reference_images_status"), table_name="reference_images")
    op.drop_index(op.f("ix_reference_images_source_id"), table_name="reference_images")
    op.drop_index(
        op.f("ix_reference_images_media_group"), table_name="reference_images"
    )
    op.drop_index(op.f("ix_reference_images_category"), table_name="reference_images")
    op.drop_index(
        op.f("ix_reference_images_building_id"), table_name="reference_images"
    )
    op.drop_index(op.f("ix_reference_images_asset_id"), table_name="reference_images")
    op.drop_table("reference_images")
    op.drop_table("condominiums")
    op.drop_index(
        op.f("ix_building_entrances_building_id"), table_name="building_entrances"
    )
    op.drop_index(
        op.f("ix_building_entrances_address_id"), table_name="building_entrances"
    )
    op.drop_table("building_entrances")
    op.drop_table("image_embeddings")
    op.drop_table("developments")
    op.drop_index(
        op.f("ix_cadastral_references_reference"), table_name="cadastral_references"
    )
    op.drop_index(
        op.f("ix_cadastral_references_building_id"), table_name="cadastral_references"
    )
    op.drop_table("cadastral_references")
    op.drop_index(op.f("ix_building_towers_building_id"), table_name="building_towers")
    op.drop_table("building_towers")
    op.drop_index("ix_membership_location", table_name="building_neighborhoods")
    op.drop_index(
        op.f("ix_building_neighborhoods_zone"), table_name="building_neighborhoods"
    )
    op.drop_index(
        op.f("ix_building_neighborhoods_label"), table_name="building_neighborhoods"
    )
    op.drop_index(
        op.f("ix_building_neighborhoods_building_id"),
        table_name="building_neighborhoods",
    )
    op.drop_table("building_neighborhoods")
    op.drop_index("ix_building_geometry_kind", table_name="building_geometries")
    op.drop_index(
        op.f("ix_building_geometries_building_id"), table_name="building_geometries"
    )
    op.drop_table("building_geometries")
    op.drop_index(op.f("ix_building_aliases_normalized"), table_name="building_aliases")
    op.drop_index(
        op.f("ix_building_aliases_building_id"), table_name="building_aliases"
    )
    op.drop_table("building_aliases")
    op.drop_index(
        op.f("ix_building_addresses_street_key"), table_name="building_addresses"
    )
    op.drop_index(
        op.f("ix_building_addresses_postal_code"), table_name="building_addresses"
    )
    op.drop_index(op.f("ix_building_addresses_key"), table_name="building_addresses")
    op.drop_index(op.f("ix_building_addresses_codlog"), table_name="building_addresses")
    op.drop_index(
        op.f("ix_building_addresses_building_id"), table_name="building_addresses"
    )
    op.drop_table("building_addresses")
    op.drop_index("ix_facts", table_name="attribute_evidence")
    op.drop_index(
        op.f("ix_attribute_evidence_source_record_id"), table_name="attribute_evidence"
    )
    op.drop_index(
        op.f("ix_attribute_evidence_building_id"), table_name="attribute_evidence"
    )
    op.drop_table("attribute_evidence")
    op.drop_index(
        op.f("ix_verification_history_building_id"), table_name="verification_history"
    )
    op.drop_table("verification_history")
    op.drop_index(op.f("ix_streets_key"), table_name="streets")
    op.drop_table("streets")
    op.drop_index(op.f("ix_source_records_source_id"), table_name="source_records")
    op.drop_index(op.f("ix_source_records_run_id"), table_name="source_records")
    op.drop_index(op.f("ix_source_records_building_id"), table_name="source_records")
    op.drop_index("ix_lineage", table_name="source_records")
    op.drop_table("source_records")
    op.drop_index(
        op.f("ix_source_permissions_source_id"), table_name="source_permissions"
    )
    op.drop_table("source_permissions")
    op.drop_index(op.f("ix_review_queue_building_id"), table_name="review_queue")
    op.drop_index("ix_review_priority", table_name="review_queue")
    op.drop_table("review_queue")
    op.drop_index(op.f("ix_image_assets_phash"), table_name="image_assets")
    op.drop_index(op.f("ix_image_assets_family_id"), table_name="image_assets")
    op.drop_table("image_assets")
    op.drop_index(
        op.f("ix_identification_feedback_case_id"), table_name="identification_feedback"
    )
    op.drop_index(
        op.f("ix_identification_feedback_building_id"),
        table_name="identification_feedback",
    )
    op.drop_table("identification_feedback")
    op.drop_table("geographic_boundaries")
    op.drop_index(
        op.f("ix_external_references_building_id"), table_name="external_references"
    )
    op.drop_table("external_references")
    op.drop_index(op.f("ix_building_merges_target"), table_name="building_merges")
    op.drop_table("building_merges")
    op.drop_index(op.f("ix_neighborhoods_name"), table_name="neighborhoods")
    op.drop_table("neighborhoods")
    op.drop_index(op.f("ix_ingestion_runs_fingerprint"), table_name="ingestion_runs")
    op.drop_table("ingestion_runs")
    op.drop_table("image_families")
    op.drop_index("uq_active_model", table_name="embedding_models")
    op.drop_table("embedding_models")
    op.drop_table("data_sources")
