from sqlalchemy import BigInteger, Column, ForeignKey, MetaData, String, Table, Text
from sqlalchemy.dialects.mysql import LONGTEXT

from alembic import op

metadata = MetaData()
payload = Text().with_variant(LONGTEXT(), "mysql")
users = Table(
    "users",
    metadata,
    Column("id", String(32), primary_key=True),
    Column("username", String(96), unique=True, nullable=False),
    Column("password", String(255), nullable=False),
)
sessions = Table(
    "sessions",
    metadata,
    Column("token", String(64), primary_key=True),
    Column("owner", ForeignKey("users.id"), nullable=False),
    Column("expires", BigInteger, nullable=False),
)
jobs = Table(
    "imports",
    metadata,
    Column("id", String(32), primary_key=True),
    Column("owner", ForeignKey("users.id"), nullable=False, index=True),
    Column("name", String(255), nullable=False),
    Column("sha256", String(64), nullable=False),
    Column("created", BigInteger, nullable=False),
    Column("updated", BigInteger, nullable=False),
    Column("stage", String(16), nullable=False),
    Column("progress", BigInteger, nullable=False),
    Column("error", String(512)),
    Column("catalog", payload),
)

revision = "001"
down_revision = None


def upgrade():
    metadata.create_all(op.get_bind(), checkfirst=False)


def downgrade():
    raise RuntimeError("Restore a consistent backup to roll back the initial schema.")
