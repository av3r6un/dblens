import os
import secrets

import pytest
from alembic.config import Config
from sqlalchemy import select

from alembic import command
from src.config import Settings
from src.models import users
from src.services.auth import provision
from src.utils.engine import connect


@pytest.fixture(params=["sqlite"] + (["mysql"] if os.getenv("MYSQL_TEST_URL") else []))
def cfg(request, tmp_path, monkeypatch):
    url = (
        os.getenv("MYSQL_TEST_URL") if request.param == "mysql" else f"sqlite:///{tmp_path}/dest.db"
    )
    monkeypatch.setenv("DB_URL", url)
    monkeypatch.setenv("APP_ENV", "test" if request.param == "mysql" else "development")
    monkeypatch.delenv("APP_ORIGIN", raising=False)
    monkeypatch.setenv("SESSION_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    settings = Settings.load()
    if request.param == "mysql":
        assert (
            settings.url.database.endswith("_test") and settings.url.drivername == "mysql+pymysql"
        )
    command.upgrade(Config("alembic.ini"), "head")
    return settings


@pytest.fixture
def engine(cfg):
    db = connect(cfg.url)
    yield db
    db.dispose()


@pytest.fixture
def owner(engine):
    name = secrets.token_hex(8)
    provision(engine, name, secrets.token_hex(20))
    with engine.connect() as db:
        return db.scalar(select(users.c.id).where(users.c.username == name))
