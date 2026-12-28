"""Reference tables share the existing SQLAlchemy Base and buildings table."""

import time
import uuid

from sqlalchemy import (
    JSON,
    CheckConstraint,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


def uuid4():
    return str(uuid.uuid4())


class Entry:
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4)
    created_at: Mapped[float] = mapped_column(default=time.time)
    updated_at: Mapped[float] = mapped_column(default=time.time, onupdate=time.time)


class Linked(Entry):
    building_id: Mapped[str] = mapped_column(ForeignKey("buildings.id"), index=True)


class Source(Base):
    __tablename__ = "data_sources"
    id: Mapped[str] = mapped_column(String(88), primary_key=True)
    name: Mapped[str]
    kind: Mapped[str]
    url: Mapped[str | None]
    version: Mapped[str]
    license: Mapped[str]
    attribution: Mapped[str | None]
    limits: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[float] = mapped_column(default=time.time, onupdate=time.time)


class Permission(Entry, Base):
    __tablename__ = "source_permissions"
    source_id: Mapped[str] = mapped_column(ForeignKey("data_sources.id"), index=True)
    version: Mapped[int]
    # Unknown permissions stay null and are always treated as denied.
    store_metadata: Mapped[bool | None]
    external_links: Mapped[bool | None]
    store_image: Mapped[bool | None]
    derivatives: Mapped[bool | None]
    machine_learning: Mapped[bool | None]
    display: Mapped[bool | None]
    commercial: Mapped[bool | None]
    redistribute: Mapped[bool | None]
    evidence: Mapped[str]
    expires_at: Mapped[float | None]
    revoked_at: Mapped[float | None]
    __table_args__ = (UniqueConstraint("source_id", "version"),)


class Run(Entry, Base):
    __tablename__ = "ingestion_runs"
    kind: Mapped[str]
    fingerprint: Mapped[str] = mapped_column(index=True)
    status: Mapped[str]
    scope: Mapped[str | None]
    counts: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None]


class SourceRecord(Entry, Base):
    __tablename__ = "source_records"
    source_id: Mapped[str] = mapped_column(ForeignKey("data_sources.id"), index=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("ingestion_runs.id"), index=True)
    key: Mapped[str]
    digest: Mapped[str]
    url: Mapped[str | None]
    source_crs: Mapped[str | None]
    version: Mapped[str]
    building_id: Mapped[str | None] = mapped_column(
        ForeignKey("buildings.id"), index=True
    )
    __table_args__ = (
        UniqueConstraint("source_id", "key", "digest"),
        Index("ix_lineage", "source_id", "key"),
    )


class Neighborhood(Entry, Base):
    __tablename__ = "neighborhoods"
    scope: Mapped[str]
    code: Mapped[str]
    name: Mapped[str] = mapped_column(index=True)
    aliases: Mapped[list] = mapped_column(JSON)
    country: Mapped[str]
    state: Mapped[str]
    municipality: Mapped[str]
    __table_args__ = (UniqueConstraint("scope", "code"),)


class Boundary(Entry, Base):
    __tablename__ = "geographic_boundaries"
    neighborhood_id: Mapped[str | None] = mapped_column(ForeignKey("neighborhoods.id"))
    source_id: Mapped[str] = mapped_column(ForeignKey("data_sources.id"))
    version: Mapped[str]
    name: Mapped[str]
    kind: Mapped[str]
    geometry: Mapped[dict] = mapped_column(JSON)
    buffer_m: Mapped[int | None]
    source_crs: Mapped[str]
    active: Mapped[bool] = mapped_column(default=True)
    __table_args__ = (UniqueConstraint("source_id", "version", "name"),)


class Membership(Linked, Base):
    __tablename__ = "building_neighborhoods"
    label: Mapped[str] = mapped_column(index=True)
    kind: Mapped[str]
    zone: Mapped[str | None] = mapped_column(index=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("data_sources.id"))
    boundary_id: Mapped[str | None] = mapped_column(
        ForeignKey("geographic_boundaries.id")
    )
    distance_m: Mapped[float | None]
    uncertain: Mapped[bool] = mapped_column(default=False)
    __table_args__ = (
        UniqueConstraint("building_id", "kind", "label", "source_id"),
        Index("ix_membership_location", "kind", "label", "zone"),
    )


class Street(Entry, Base):
    __tablename__ = "streets"
    scope: Mapped[str]
    street: Mapped[str]
    key: Mapped[str] = mapped_column(index=True)
    segments: Mapped[list] = mapped_column(JSON)
    source_id: Mapped[str] = mapped_column(ForeignKey("data_sources.id"))
    __table_args__ = (UniqueConstraint("scope", "key"),)


class Development(Entry, Base):
    __tablename__ = "developments"
    name: Mapped[str]
    developer: Mapped[str | None]
    source_record_id: Mapped[str] = mapped_column(ForeignKey("source_records.id"))


class Condominium(Entry, Base):
    __tablename__ = "condominiums"
    name: Mapped[str | None]
    development_id: Mapped[str | None] = mapped_column(ForeignKey("developments.id"))
    source_record_id: Mapped[str] = mapped_column(ForeignKey("source_records.id"))


class CondominiumMember(Linked, Base):
    __tablename__ = "condominium_buildings"
    condominium_id: Mapped[str] = mapped_column(
        ForeignKey("condominiums.id"), index=True
    )
    __table_args__ = (UniqueConstraint("condominium_id", "building_id"),)


class Tower(Linked, Base):
    __tablename__ = "building_towers"
    name: Mapped[str]
    status: Mapped[str]
    source_record_id: Mapped[str] = mapped_column(ForeignKey("source_records.id"))
    __table_args__ = (UniqueConstraint("building_id", "name"),)


class Address(Linked, Base):
    __tablename__ = "building_addresses"
    original: Mapped[str]
    normalized: Mapped[str]
    key: Mapped[str] = mapped_column(index=True)
    street_key: Mapped[str] = mapped_column(index=True)
    street_type: Mapped[str | None]
    street_name: Mapped[str]
    number: Mapped[str]
    suffix: Mapped[str | None]
    complement: Mapped[str | None]
    postal_code: Mapped[str | None] = mapped_column(index=True)
    codlog: Mapped[str | None] = mapped_column(index=True)
    main: Mapped[bool]
    status: Mapped[str]
    source_record_id: Mapped[str] = mapped_column(ForeignKey("source_records.id"))
    __table_args__ = (UniqueConstraint("building_id", "key"),)


class Entrance(Linked, Base):
    __tablename__ = "building_entrances"
    address_id: Mapped[str] = mapped_column(
        ForeignKey("building_addresses.id"), index=True
    )
    tower_id: Mapped[str | None] = mapped_column(ForeignKey("building_towers.id"))
    kind: Mapped[str]
    latitude: Mapped[float | None]
    longitude: Mapped[float | None]
    status: Mapped[str]
    source_record_id: Mapped[str] = mapped_column(ForeignKey("source_records.id"))


class Alias(Linked, Base):
    __tablename__ = "building_aliases"
    name: Mapped[str]
    normalized: Mapped[str] = mapped_column(index=True)
    kind: Mapped[str]
    source_record_id: Mapped[str] = mapped_column(ForeignKey("source_records.id"))
    __table_args__ = (UniqueConstraint("building_id", "kind", "normalized"),)


class Cadastral(Linked, Base):
    __tablename__ = "cadastral_references"
    reference: Mapped[str] = mapped_column(index=True)
    kind: Mapped[str]
    record_count: Mapped[int | None]
    source_record_id: Mapped[str] = mapped_column(ForeignKey("source_records.id"))
    __table_args__ = (UniqueConstraint("building_id", "reference", "source_record_id"),)


class Geometry(Linked, Base):
    __tablename__ = "building_geometries"
    kind: Mapped[str]
    geojson: Mapped[dict] = mapped_column(JSON)
    source_crs: Mapped[str]
    source_record_id: Mapped[str] = mapped_column(ForeignKey("source_records.id"))
    __table_args__ = (Index("ix_building_geometry_kind", "building_id", "kind"),)


class Evidence(Linked, Base):
    """Append-only attribute observations. Current values live in the building projection."""

    __tablename__ = "attribute_evidence"
    field: Mapped[str]
    value: Mapped[object | None] = mapped_column(JSON(none_as_null=True))
    status: Mapped[str]
    method: Mapped[str | None]
    source_record_id: Mapped[str] = mapped_column(
        ForeignKey("source_records.id"), index=True
    )
    __table_args__ = (
        Index("ix_facts", "building_id", "field", "status"),
        UniqueConstraint("building_id", "field", "source_record_id"),
        CheckConstraint(
            "status IN ('verified','reported','inferred','conflicting','unknown')"
        ),
    )


class ExternalReference(Linked, Base):
    __tablename__ = "external_references"
    source_id: Mapped[str] = mapped_column(ForeignKey("data_sources.id"))
    url: Mapped[str]
    kind: Mapped[str]
    status: Mapped[str]
    panorama_id: Mapped[str | None]
    __table_args__ = (UniqueConstraint("building_id", "source_id", "url"),)


class History(Linked, Base):
    __tablename__ = "verification_history"
    action: Mapped[str]
    actor: Mapped[str]
    reason: Mapped[str]
    before: Mapped[dict | None] = mapped_column(JSON)
    after: Mapped[dict | None] = mapped_column(JSON)
    run_id: Mapped[str | None] = mapped_column(ForeignKey("ingestion_runs.id"))


class Merge(Entry, Base):
    __tablename__ = "building_merges"
    source: Mapped[str] = mapped_column(ForeignKey("buildings.id"), unique=True)
    target: Mapped[str] = mapped_column(ForeignKey("buildings.id"), index=True)
    previous_status: Mapped[str | None]
    __table_args__ = (CheckConstraint("source <> target"),)


class Review(Linked, Base):
    __tablename__ = "review_queue"
    kind: Mapped[str]
    status: Mapped[str] = mapped_column(default="open")
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    signature: Mapped[str] = mapped_column(unique=True)
    __table_args__ = (Index("ix_review_priority", "status", "kind", "created_at"),)


class Feedback(Linked, Base):
    __tablename__ = "identification_feedback"
    case_id: Mapped[str | None] = mapped_column(
        ForeignKey("investigations.id", ondelete="SET NULL"), index=True
    )
    status: Mapped[str]
    image_count: Mapped[int] = mapped_column(default=0)
    __table_args__ = (UniqueConstraint("case_id", "building_id"),)


class ImageFamily(Entry, Base):
    __tablename__ = "image_families"
    status: Mapped[str]
    reason: Mapped[str | None]


class ImageAsset(Entry, Base):
    __tablename__ = "image_assets"
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    phash: Mapped[str] = mapped_column(String(16), index=True)
    family_id: Mapped[str] = mapped_column(ForeignKey("image_families.id"), index=True)
    format: Mapped[str]
    width: Mapped[int]
    height: Mapped[int]
    size_bytes: Mapped[int]
    quality: Mapped[dict] = mapped_column(JSON)
    original: Mapped[str]
    thumbnail: Mapped[str]
    model_image: Mapped[str]
    mask_regions: Mapped[list] = mapped_column(JSON)
    embedding_status: Mapped[str]


class Image(Linked, Base):
    __tablename__ = "reference_images"
    tower_id: Mapped[str | None] = mapped_column(ForeignKey("building_towers.id"))
    asset_id: Mapped[str] = mapped_column(ForeignKey("image_assets.id"), index=True)
    record_id: Mapped[str] = mapped_column(ForeignKey("source_records.id"))
    source_id: Mapped[str] = mapped_column(ForeignKey("data_sources.id"), index=True)
    permission_id: Mapped[str] = mapped_column(ForeignKey("source_permissions.id"))
    original_url: Mapped[str | None]
    page_url: Mapped[str | None]
    captured_on: Mapped[str | None]
    license: Mapped[str]
    credit: Mapped[str | None]
    rights: Mapped[dict] = mapped_column(JSON)
    category: Mapped[str] = mapped_column(index=True)
    perspective: Mapped[str]
    status: Mapped[str] = mapped_column(index=True)
    latitude: Mapped[float | None]
    longitude: Mapped[float | None]
    heading: Mapped[float | None]
    visual_attributes: Mapped[dict | None] = mapped_column(JSON)
    media_group: Mapped[str | None] = mapped_column(index=True)
    __table_args__ = (UniqueConstraint("asset_id", "building_id", "record_id"),)


class ModelIndex(Base):
    __tablename__ = "embedding_models"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str]
    model_version: Mapped[str]
    weights: Mapped[str]
    dimensions: Mapped[int]
    preprocessing: Mapped[str]
    active: Mapped[bool] = mapped_column(default=False)
    __table_args__ = (
        Index(
            "uq_active_model",
            "active",
            unique=True,
            sqlite_where=text("active=1"),
            postgresql_where=text("active"),
        ),
    )
    created_at: Mapped[float] = mapped_column(default=time.time)


class Embedding(Entry, Base):
    __tablename__ = "image_embeddings"
    asset_id: Mapped[str] = mapped_column(ForeignKey("image_assets.id"))
    model_id: Mapped[str] = mapped_column(ForeignKey("embedding_models.id"))
    vector: Mapped[bytes] = mapped_column(LargeBinary)
    __table_args__ = (UniqueConstraint("model_id", "asset_id"),)


class StreetWay(Entry, Base):
    """An original OSM way. Unnamed access roads retain geometry without a fictitious name."""

    __tablename__ = "street_ways"
    street_id: Mapped[str | None] = mapped_column(ForeignKey("streets.id"), index=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("data_sources.id"))
    scope: Mapped[str]
    version: Mapped[str]
    source_key: Mapped[str]
    source_crs: Mapped[str]
    geojson: Mapped[dict] = mapped_column(JSON)
    attributes: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (UniqueConstraint("source_id", "scope", "version", "source_key"),)


class FacadeSite(Linked, Base):
    """Acquisition assignments only. Benchmark roles never enter this table."""

    __tablename__ = "facade_sites"
    scope: Mapped[str]
    area: Mapped[str]
    trial: Mapped[bool]
    fingerprint: Mapped[str]
    checked_by: Mapped[str | None]
    checked_at: Mapped[float | None]
    check_note: Mapped[str | None]
    active: Mapped[bool] = mapped_column(default=True)
    __table_args__ = (UniqueConstraint("building_id"),)


class FacadeContract(Entry, Base):
    __tablename__ = "facade_contracts"
    provider: Mapped[str]
    reference: Mapped[str]
    version: Mapped[int]
    source_id: Mapped[str] = mapped_column(ForeignKey("data_sources.id"))
    terms: Mapped[dict] = mapped_column(JSON)
    fingerprint: Mapped[str]
    approved_by: Mapped[str]
    revoked_at: Mapped[float | None]
    __table_args__ = (UniqueConstraint("provider", "reference", "version"),)


class FacadeBatch(Entry, Base):
    __tablename__ = "facade_batches"
    run_id: Mapped[str] = mapped_column(ForeignKey("ingestion_runs.id"), unique=True)
    contract_id: Mapped[str] = mapped_column(
        ForeignKey("facade_contracts.id"), index=True
    )
    permission_id: Mapped[str] = mapped_column(ForeignKey("source_permissions.id"))
    manifest_digest: Mapped[str] = mapped_column(unique=True)
    authorization_digest: Mapped[str]
    approved_by: Mapped[str]
    sealed: Mapped[bool] = mapped_column(default=True)
    reserved_cents: Mapped[int]
    __table_args__ = (CheckConstraint("reserved_cents >= 0"),)


class FacadeItem(Linked, Base):
    """One immutable supplier revision. Retain a tombstone even after asset cleanup."""

    __tablename__ = "facade_items"
    batch_id: Mapped[str] = mapped_column(ForeignKey("facade_batches.id"), index=True)
    site_id: Mapped[str] = mapped_column(ForeignKey("facade_sites.id"), index=True)
    provider: Mapped[str]
    external_id: Mapped[str]
    upstream_revision: Mapped[str]
    binding: Mapped[str]
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    image_id: Mapped[str | None] = mapped_column(
        ForeignKey("reference_images.id", ondelete="SET NULL"), unique=True
    )
    record_id: Mapped[str | None] = mapped_column(
        ForeignKey("source_records.id"), unique=True
    )
    provenance: Mapped[dict] = mapped_column(JSON)
    schedule: Mapped[dict] = mapped_column(JSON)
    checks: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(index=True)
    detail: Mapped[str | None]
    attempts: Mapped[int] = mapped_column(default=0)
    next_try: Mapped[float] = mapped_column(default=0)
    lease: Mapped[str | None]
    revision: Mapped[int] = mapped_column(default=1)
    __mapper_args__ = {"version_id_col": revision}
    __table_args__ = (UniqueConstraint("provider", "external_id", "upstream_revision"),)


class FacadeDecision(Entry, Base):
    __tablename__ = "facade_decisions"
    item_id: Mapped[str] = mapped_column(ForeignKey("facade_items.id"), index=True)
    revision: Mapped[int]
    action: Mapped[str]
    actor: Mapped[str]
    reason: Mapped[str]
    derivative: Mapped[str]
    __table_args__ = (UniqueConstraint("item_id", "revision"),)


class FacadeControl(Base):
    """Serialize budget reservations, resumable jobs and cross-process API pacing."""

    __tablename__ = "facade_controls"
    key: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[float] = mapped_column(default=0)


class ObjectCleanup(Entry, Base):
    __tablename__ = "reference_object_cleanup"
    key: Mapped[str] = mapped_column(unique=True)
    attempts: Mapped[int] = mapped_column(default=0)
