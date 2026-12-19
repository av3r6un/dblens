import asyncio
import secrets
import sqlite3
from dataclasses import replace

import pytest
from aiohttp import FormData
from sqlalchemy import select, update

from src import create_app
from src.config import Settings
from src.models import sessions, users
from src.services.auth import COOKIE, key, provision


def account(engine):
    info = {"username": secrets.token_hex(6), "password": secrets.token_hex(12)}
    provision(engine, *info.values())
    return info


async def sign_in(client, data):
    r = await client.post(
        "/auth/login", headers={"Origin": str(client.make_url("/").origin())}, json=data
    )
    assert r.status == 200
    cookie = r.cookies[COOKIE]
    assert cookie["httponly"] and cookie["samesite"] == "Strict" and not cookie["domain"]
    return cookie.value


def upload(data):
    form = FormData()
    form.add_field("file", data, filename="sample.db")
    return form


async def test_http(cfg, engine, aiohttp_client, tmp_path):
    app = create_app(replace(cfg, limit=1024**2))
    client = await aiohttp_client(app)
    creds = account(engine)
    headers = {"Origin": str(client.make_url("/").origin())}
    assert (await client.get("/api/databases")).status == 401
    assert (await client.post("/auth/login", json=creds)).status == 403
    old = await sign_in(client, creds)
    current = await sign_in(client, creds)
    assert old != current
    with engine.connect() as db:
        assert not db.scalar(select(sessions.c.owner).where(sessions.c.token == key(cfg, old)))
        assert db.scalar(
            select(users.c.password).where(users.c.username == creds["username"])
        ).startswith("$argon2id$")
    path = tmp_path / "source"
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE sample(i integer, t text)")
    db.executemany(
        "INSERT INTO sample VALUES (?,?)", [(n % 3, "<script>" if n else "") for n in range(310)]
    )
    db.commit()
    db.close()

    async def send():
        result = await client.post("/api/imports", headers=headers, data=upload(path.read_bytes()))
        assert result.status == 202, await result.text()
        return (await result.json())["id"]

    first, second = await asyncio.gather(send(), send())
    assert first != second
    for job in (first, second):
        for _ in range(300):
            report = await (await client.get("/api/imports/" + job)).json()
            if report["stage"] == "ready":
                break
            assert report["stage"] != "failed", report
            await asyncio.sleep(0.02)
        assert report["report"][0]["count"] == 310
    dbpath = "/api/databases/" + first + "/tables"
    table = (await (await client.get(dbpath)).json())["tables"][0]
    rows = dbpath + "/" + table["id"] + "/rows"
    assert (await client.get(rows.replace(first, second))).status == 404
    before = await (await client.get(rows)).json()
    for method in ("POST", "PATCH", "DELETE", "PUT"):
        assert (await client.request(method, rows, headers=headers)).status == 405
    assert await (await client.get(rows)).json() == before
    literal = await (
        await client.get(rows, params={"filter": "c1", "op": "eq", "value": "' OR 1=1 --"})
    ).json()
    assert literal["total"] == 0
    assert (await client.get(rows + "?sort=c0&dir=drop")).status == 400
    assert (await client.get(rows + "?filter=c0&op=eq&value=bad")).status == 400
    params = {"sort": "c0", "dir": "desc"}
    ids = []
    while True:
        response = await client.get(rows, params=params)
        assert response.status == 200 and "no-store" in response.headers["Cache-Control"]
        page = await response.json()
        ids.extend(r["ordinal"] for r in page["rows"])
        if not page["next"]:
            break
        params["cursor"] = page["next"]
    assert ids == sorted(range(1, 311), key=lambda n: -((n - 1) % 3))
    assert (await client.get(rows, params={**params, "dir": "asc"})).status == 400
    assert (await (await client.get(rows + "?filter=c1&op=eq&value=")).json())["total"] == 1
    assert (
        await client.post("/api/imports", headers=headers, data=upload(bytes(1024**2 + 1)))
    ).status == 413
    assert not list(cfg.directory.iterdir())
    assert (await client.post("/auth/logout", headers=headers)).status == 200
    assert (await client.get(rows, headers={"Cookie": COOKIE + "=" + current})).status == 401
    token = await sign_in(client, account(engine))
    for url in (dbpath, rows, "/api/imports/" + first):
        assert (await client.get(url)).status == 404
    assert (await client.get(rows, params=params)).status == 404
    assert await (await client.get("/api/databases")).json() == []
    with engine.begin() as db:
        db.execute(update(sessions).where(sessions.c.token == key(cfg, token)).values(expires=0))
    assert (await client.get("/auth/me")).status == 401


async def test_rate(cfg, aiohttp_client):
    client = await aiohttp_client(create_app(cfg))
    for n in range(11):
        r = await client.post(
            "/auth/login", json={}, headers={"Origin": str(client.make_url("/").origin())}
        )
        assert r.status == (401 if n < 10 else 429)


def test_prod(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SESSION_SECRET", secrets.token_hex(24))
    monkeypatch.delenv("DB_URL", raising=False)
    with pytest.raises(SystemExit):
        Settings.load()
    for url in ("sqlite:///dev.db", "", "mysql://u:p@localhost/db"):
        monkeypatch.setenv("DB_URL", url)
        with pytest.raises(SystemExit):
            Settings.load()


async def test_storage_and_progress(cfg, engine, aiohttp_client, tmp_path, monkeypatch):
    import resource
    import shutil
    import sys
    import time

    client = await aiohttp_client(create_app(cfg))
    creds = account(engine)
    await sign_in(client, creds)
    headers = {"Origin": str(client.make_url("/").origin())}
    with monkeypatch.context() as m:
        actual = shutil.disk_usage(tmp_path)
        m.setattr(shutil, "disk_usage", lambda path: actual._replace(free=0))
        result = await client.post("/api/imports", headers=headers, data=upload(b"x" * 1024))
        assert result.status == 507 and not list(cfg.directory.iterdir())
    path = tmp_path / "large.db"
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE sample(i integer, t text)")
    db.executemany("INSERT INTO sample VALUES (?,?)", ((n, "a" * 250) for n in range(25000)))
    db.commit()
    db.close()
    result = await client.post("/api/imports", headers=headers, data=upload(path.read_bytes()))
    job = (await result.json())["id"]
    timings = []
    async with asyncio.timeout(90):
        while True:
            report = await (await client.get("/api/imports/" + job)).json()
            if report["stage"] == "ready":
                break
            assert report["stage"] != "failed"
            start = time.monotonic()
            assert (await client.get("/health")).status == 200
            timings.append(time.monotonic() - start)
            await asyncio.sleep(0.035)
    assert timings and max(timings) < 5
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    mib = rss / (1024**2 if sys.platform == "darwin" else 1024)
    print(
        f"Source {path.stat().st_size} bytes, peak process RSS {mib:.1f} MiB, {len(timings)} health probes, max {max(timings):.3f}s"
    )


def test_development(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("SESSION_SECRET", secrets.token_hex(24))
    monkeypatch.setenv("DB_URL", "mysql://user@localhost/name")
    with pytest.raises(SystemExit):
        Settings.load()


async def test_production_hosts_share_one_server(cfg, engine, aiohttp_client):
    client = await aiohttp_client(create_app(replace(cfg, production=True)))
    creds = account(engine)
    local, public = "dblens.voidplex.local", "dblens.xho.st"
    sessions = {}
    for host in (local, public):
        headers = {"Host": host, "Origin": f"https://{host}"}
        response = await client.post("/auth/login", headers=headers, json=creds)
        assert response.status == 200
        cookie = response.cookies[COOKIE]
        assert cookie["secure"] and cookie["httponly"] and not cookie["domain"]
        assert cookie["samesite"] == "Strict" and cookie["path"] == "/"
        sessions[host] = {**headers, "Cookie": f"{COOKIE}={cookie.value}"}

    db = sqlite3.connect(":memory:")
    try:
        db.execute("CREATE TABLE sample(i INTEGER)")
        data = db.serialize()
    finally:
        db.close()
    response = await client.post("/api/imports", headers=sessions[local], data=upload(data))
    assert response.status == 202, await response.text()
    job = (await response.json())["id"]
    async with asyncio.timeout(30):
        while True:
            response = await client.get(f"/api/imports/{job}", headers=sessions[public])
            report = await response.json()
            if report["stage"] == "ready":
                break
            assert report["stage"] != "failed", report
            await asyncio.sleep(0.02)
    tables = await client.get(f"/api/databases/{job}/tables", headers=sessions[public])
    assert (await tables.json())["tables"][0]["name"] == "sample"

    # Loopback tests send Secure cookies explicitly, one per browser host.
    for host, headers in sessions.items():
        me = await client.get("/auth/me", headers=headers)
        assert (await me.json())["username"] == creds["username"]
        other = public if host == local else local
        for origin in (f"https://{other}", f"http://{host}", f"https://{host}:8443", "null"):
            forged = {**headers, "Origin": origin, "X-Forwarded-Host": other}
            assert (await client.post("/auth/logout", headers=forged)).status == 403
        assert (await client.post("/auth/logout", headers=headers)).status == 200
