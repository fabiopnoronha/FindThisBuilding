from alembic import context
from app.db import Base, engine
from app.reference import schema  # noqa: F401

with engine.begin() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    context.run_migrations()
