"""Migrate application tables without trying to manage PostGIS extensions."""

from alembic import context
from app.db import Base, engine
from app.reference import schema  # noqa: F401

# These expression indexes are conditional DDL in 002 and 003. They cannot
# appear in the portable metadata used by SQLite and PostgreSQL without GIS.
SPATIAL_INDEXES = {
    ("buildings", "ix_building_wgs84"),
    ("building_geometries", "ix_shapes_wgs84"),
    ("street_ways", "ix_streets_wgs84"),
}


def reflected_names(connection):
    extension_tables = set()
    if connection.dialect.name == "postgresql":
        extension_tables.update(
            connection.exec_driver_sql(
                """
                SELECT c.relname FROM pg_catalog.pg_class AS c
                JOIN pg_catalog.pg_depend AS d ON c.oid = d.objid
                WHERE d.classid = 'pg_catalog.pg_class'::regclass
                  AND d.refclassid = 'pg_catalog.pg_extension'::regclass
                  AND d.deptype = 'e' AND c.relkind IN ('r','p')
                  AND pg_catalog.pg_table_is_visible(c.oid)
                """
            ).scalars()
        )

    def include_name(name, type_, parent_names):
        if type_ == "table":
            return name not in extension_tables
        if type_ == "index" and connection.dialect.name == "postgresql":
            return (parent_names.get("table_name"), name) not in SPATIAL_INDEXES
        return True

    return include_name


with engine.begin() as connection:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        include_name=reflected_names(connection),
    )
    context.run_migrations()
