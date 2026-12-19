"""Loopback-only Playwright test service with an isolated development database."""

import os
import secrets
from tempfile import TemporaryDirectory

from aiohttp import web
from alembic.config import Config

from alembic import command
from src import create_app
from src.config import Settings
from src.services.auth import provision
from src.utils.engine import connect

with TemporaryDirectory() as work:
    os.environ.update(
        APP_ENV="development",
        APP_ORIGIN="http://127.0.0.1:15173",
        DB_URL=f"sqlite:///{work}/test.db",
        SESSION_SECRET=secrets.token_hex(32),
        UPLOAD_DIR=work + "/uploads",
    )
    command.upgrade(Config("alembic.ini"), "head")
    engine = connect(Settings.load().url)
    provision(engine, "viewer", os.environ["TEST_PASSWORD"])
    engine.dispose()
    web.run_app(create_app(), host="127.0.0.1", port=18090, access_log=None)
