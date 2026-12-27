import time

from sqlalchemy import JSON, Float, Index, Integer, String, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from .config import DATABASE


class Base(DeclarativeBase):
    pass


class Case(Base):
    __tablename__ = "investigations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner: Mapped[str] = mapped_column(String(64), index=True)
    updated: Mapped[float] = mapped_column(Float, default=time.time)
    payload: Mapped[dict] = mapped_column(JSON)


class Building(Base):
    __tablename__ = "buildings"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    payload: Mapped[dict] = mapped_column(JSON)
    # Existing IDs remain authoritative, even after a reviewer changes an address.
    status: Mapped[str | None] = mapped_column(String(24), index=True)
    address_status: Mapped[str | None] = mapped_column(String(24), index=True)
    building_type: Mapped[str | None] = mapped_column(String(32), index=True)
    name_key: Mapped[str | None] = mapped_column(String(240), index=True)
    address_key: Mapped[str | None] = mapped_column(String(380), index=True)
    country: Mapped[str | None] = mapped_column(String(2))
    state: Mapped[str | None] = mapped_column(String(48))
    municipality: Mapped[str | None] = mapped_column(String(120))
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    precision: Mapped[str | None] = mapped_column(String(40))
    decade: Mapped[int | None] = mapped_column(Integer, index=True)
    quality: Mapped[str | None] = mapped_column(String(32), index=True)
    review_locks: Mapped[list | None] = mapped_column(JSON)
    revision: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    created_at: Mapped[float | None] = mapped_column(Float, default=time.time)
    updated_at: Mapped[float | None] = mapped_column(
        Float, default=time.time, onupdate=time.time
    )
    __table_args__ = (
        Index("ix_building_location", "latitude", "longitude"),
        Index("ix_building_jurisdiction", "country", "state", "municipality"),
    )
    __mapper_args__ = {"version_id_col": revision}


engine = create_engine(DATABASE, pool_pre_ping=True)
if engine.dialect.name == "sqlite":

    @event.listens_for(engine, "connect")
    def protect_relations(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=10000")


Session = sessionmaker(engine, expire_on_commit=False)
