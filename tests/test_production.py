import os
import secrets
import shutil
from dataclasses import replace
from hashlib import sha256

import pytest

from scripts import preflight
from src import create_app
from src.config import Settings
from src.config.production import production_database
from src.exceptions import Problem
from src.modules.destination import encode
from src.services.runtime import runtime
from src.utils.engine import connect
from tests.test_api import account, upload


def test_production_settings(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("APP_ORIGIN", raising=False)
    monkeypatch.setenv("SESSION_SECRET", secrets.token_hex(32))
    monkeypatch.delenv("MYSQL_PASSWORD", raising=False)
    monkeypatch.delenv("MYSQL_ROOT_PASSWORD", raising=False)
    for endpoint in (
        "mysql:3306/dblens",
        "shared-db:3307/db_lens",
        "db.example.internal/archive",
        "10.0.0.15:3306/metadata",
        "host.docker.internal:3306/dblens",
    ):
        url = f"mysql+pymysql://archive_user:sample%40password@{endpoint}"
        monkeypatch.setenv("DB_URL", url)
        cfg = Settings.load()
        assert cfg.production and cfg.limit == 64 * 1024**2
        assert cfg.url.password == "sample@password"
        assert cfg.url.database == production_database(os.environ)
        engine = connect(cfg.url)  # Lazy pool, no MySQL connection.
        assert engine.pool.size() == 3
        engine.dispose()


def test_invalid_production_url(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("APP_ORIGIN", raising=False)
    monkeypatch.setenv("SESSION_SECRET", secrets.token_hex(32))
    for endpoint in (
        "root:sample@mysql/dblens",
        "user@mysql/dblens",
        "user:sample@127.0.0.1/dblens",
        "user:sample@[::1]/dblens",
        "user:sample@mysql:65536/dblens",
        "user:sample@mysql:0/dblens",
        "user:sample@mysql/mysql",
        "user:sample@mysql/app_test",
        "user:sample@mysql/dblenssnap_private",
        "user:sample@mysql/dblens?local_infile=1",
        "user:sample@mysql/",
    ):
        monkeypatch.setenv("DB_URL", f"mysql+pymysql://{endpoint}")
        with pytest.raises(SystemExit) as exc:
            production_database(os.environ)
        assert "sample" not in str(exc.value)
        with pytest.raises(SystemExit):
            Settings.load()


def test_host_preflight(tmp_path, monkeypatch, capsys):
    backups = tmp_path / "backups"
    backups.mkdir(mode=0o700)
    monkeypatch.setattr(preflight.platform, "system", lambda: "Linux")
    monkeypatch.setattr(preflight.platform, "machine", lambda: "x86_64")
    memory = "MemTotal: 1000000 kB\nMemAvailable: 600000 kB\nSwapTotal: 0 kB\n"
    monkeypatch.setattr(preflight.Path, "read_text", lambda self: memory)
    actual = shutil.disk_usage(tmp_path)
    space = {tmp_path: 10, backups: 6}
    monkeypatch.setattr(
        shutil, "disk_usage", lambda path: actual._replace(free=space[path] * 1024**3)
    )
    preflight.check_host(tmp_path, backups)
    assert "swap is recommended" in capsys.readouterr().err
    for path in space:
        with monkeypatch.context() as m:
            m.setitem(space, path, 3)
            with pytest.raises(SystemExit, match="GiB free"):
                preflight.check_host(tmp_path, backups)
    backups.chmod(0o755)
    with pytest.raises(SystemExit, match="0700"):
        preflight.check_host(tmp_path, backups)


async def test_production_limits(cfg, engine, aiohttp_client, monkeypatch):
    app = create_app(replace(cfg, production=True, limit=64 * 1024**2))
    rt = app[runtime]
    client = await aiohttp_client(app)
    creds = account(engine)
    headers = {"Origin": cfg.origin}
    login = await client.post("/auth/login", headers=headers, json=creds)
    identity = {"username": creds["username"], "uploadLimit": 64 * 1024**2}
    assert await login.json() == identity
    headers["Cookie"] = login.cookies["dblens_session"].OutputString().split(";")[0]
    assert await (await client.get("/auth/me", headers=headers)).json() == identity
    assert rt.catalogs.budget == 2 * 1024**2
    assert rt.queue.maxsize == 1
    async with rt.logins, rt.uploads:
        assert rt.logins.locked() and rt.uploads.locked()
        result = await client.post("/api/imports", headers=headers, data=upload(b"x"))
        assert result.status == 503
    space = shutil.disk_usage(cfg.directory)._replace(free=3 * 1024**3)
    monkeypatch.setattr(shutil, "disk_usage", lambda path: space)
    result = await client.post("/api/imports", headers=headers, data=upload(b"x"))
    assert result.status == 507
    assert not list(cfg.directory.iterdir())


def test_mysql_row_budget():
    table = {"packed": True, "columns": [{}]}
    with pytest.raises(Problem, match="4 MiB"):
        encode(table, [bytes(4 * 1024**2)], 1, sha256(), 4 * 1024**2)
