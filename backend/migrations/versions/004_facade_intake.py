"""Bind reviewed acquisition schedules to the existing image catalog."""

import sqlalchemy as sa
from alembic import op

revision = "004"
down_revision = "003"


def upgrade():
    op.create_table(
        "facade_controls",
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("key"),
    )
    op.create_table(
        "reference_object_cleanup",
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("key"),
    )
    op.create_table(
        "facade_contracts",
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("reference", sa.String(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("source_id", sa.String(length=88), nullable=False),
        sa.Column("terms", sa.JSON(), nullable=False),
        sa.Column("fingerprint", sa.String(), nullable=False),
        sa.Column("approved_by", sa.String(), nullable=False),
        sa.Column("revoked_at", sa.Float(), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["data_sources.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("provider", "reference", "version"),
    )
    op.create_table(
        "facade_sites",
        sa.Column("scope", sa.String(), nullable=False),
        sa.Column("area", sa.String(), nullable=False),
        sa.Column("trial", sa.Boolean(), nullable=False),
        sa.Column("fingerprint", sa.String(), nullable=False),
        sa.Column("checked_by", sa.String(), nullable=True),
        sa.Column("checked_at", sa.Float(), nullable=True),
        sa.Column("check_note", sa.String(), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("building_id", sa.String(length=36), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["building_id"],
            ["buildings.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("building_id"),
    )
    op.create_index(
        op.f("ix_facade_sites_building_id"),
        "facade_sites",
        ["building_id"],
        unique=False,
    )
    op.create_table(
        "facade_batches",
        sa.Column("run_id", sa.String(length=36), nullable=False),
        sa.Column("contract_id", sa.String(length=36), nullable=False),
        sa.Column("permission_id", sa.String(length=36), nullable=False),
        sa.Column("manifest_digest", sa.String(), nullable=False),
        sa.Column("authorization_digest", sa.String(), nullable=False),
        sa.Column("approved_by", sa.String(), nullable=False),
        sa.Column("sealed", sa.Boolean(), nullable=False),
        sa.Column("reserved_cents", sa.Integer(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.CheckConstraint("reserved_cents >= 0"),
        sa.ForeignKeyConstraint(
            ["contract_id"],
            ["facade_contracts.id"],
        ),
        sa.ForeignKeyConstraint(
            ["permission_id"],
            ["source_permissions.id"],
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["ingestion_runs.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("manifest_digest"),
        sa.UniqueConstraint("run_id"),
    )
    op.create_index(
        op.f("ix_facade_batches_contract_id"),
        "facade_batches",
        ["contract_id"],
        unique=False,
    )
    op.create_table(
        "facade_items",
        sa.Column("batch_id", sa.String(length=36), nullable=False),
        sa.Column("site_id", sa.String(length=36), nullable=False),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("external_id", sa.String(), nullable=False),
        sa.Column("upstream_revision", sa.String(), nullable=False),
        sa.Column("binding", sa.String(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("image_id", sa.String(length=36), nullable=True),
        sa.Column("record_id", sa.String(length=36), nullable=True),
        sa.Column("provenance", sa.JSON(), nullable=False),
        sa.Column("schedule", sa.JSON(), nullable=False),
        sa.Column("checks", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("detail", sa.String(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("next_try", sa.Float(), nullable=False),
        sa.Column("lease", sa.String(), nullable=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("building_id", sa.String(length=36), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["batch_id"],
            ["facade_batches.id"],
        ),
        sa.ForeignKeyConstraint(
            ["building_id"],
            ["buildings.id"],
        ),
        sa.ForeignKeyConstraint(
            ["image_id"], ["reference_images.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["record_id"],
            ["source_records.id"],
        ),
        sa.ForeignKeyConstraint(
            ["site_id"],
            ["facade_sites.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("image_id"),
        sa.UniqueConstraint("provider", "external_id", "upstream_revision"),
        sa.UniqueConstraint("record_id"),
    )
    op.create_index(
        op.f("ix_facade_items_batch_id"), "facade_items", ["batch_id"], unique=False
    )
    op.create_index(
        op.f("ix_facade_items_building_id"),
        "facade_items",
        ["building_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_facade_items_sha256"), "facade_items", ["sha256"], unique=False
    )
    op.create_index(
        op.f("ix_facade_items_site_id"), "facade_items", ["site_id"], unique=False
    )
    op.create_index(
        op.f("ix_facade_items_status"), "facade_items", ["status"], unique=False
    )
    op.create_table(
        "facade_decisions",
        sa.Column("item_id", sa.String(length=36), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("actor", sa.String(), nullable=False),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column("derivative", sa.String(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["item_id"],
            ["facade_items.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("item_id", "revision"),
    )
    op.create_index(
        op.f("ix_facade_decisions_item_id"),
        "facade_decisions",
        ["item_id"],
        unique=False,
    )


def downgrade():
    # A 003 server has no contract or quarantine checks. Never expose protected files on rollback.
    if op.get_bind().scalar(
        sa.text("SELECT count(*) FROM facade_items WHERE image_id IS NOT NULL")
    ):
        raise RuntimeError(
            "Withdraw and purge managed claims or restore the pre-intake snapshot before downgrading"
        )
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM reference_object_cleanup")):
        raise RuntimeError("Drain the object deletion queue before downgrade")
    op.drop_index(op.f("ix_facade_decisions_item_id"), table_name="facade_decisions")
    op.drop_table("facade_decisions")
    op.drop_index(op.f("ix_facade_items_status"), table_name="facade_items")
    op.drop_index(op.f("ix_facade_items_site_id"), table_name="facade_items")
    op.drop_index(op.f("ix_facade_items_sha256"), table_name="facade_items")
    op.drop_index(op.f("ix_facade_items_building_id"), table_name="facade_items")
    op.drop_index(op.f("ix_facade_items_batch_id"), table_name="facade_items")
    op.drop_table("facade_items")
    op.drop_index(op.f("ix_facade_batches_contract_id"), table_name="facade_batches")
    op.drop_table("facade_batches")
    op.drop_index(op.f("ix_facade_sites_building_id"), table_name="facade_sites")
    op.drop_table("facade_sites")
    op.drop_table("facade_contracts")
    op.drop_table("reference_object_cleanup")
    op.drop_table("facade_controls")
