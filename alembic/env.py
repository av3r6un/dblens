from alembic import context
from src.config import Settings
from src.models import metadata
from src.utils.engine import connect


def include_name(name, type_, parents):
    return type_ != "table" or name in metadata.tables


engine = connect(Settings.load().url)
with engine.connect() as conn:
    context.configure(connection=conn, target_metadata=metadata, include_name=include_name)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
