"""Smoke-test disposable production containers through loopback Nginx in CI."""

import asyncio
import secrets
import sqlite3
import subprocess

from aiohttp import ClientSession, DummyCookieJar, FormData

STACK = [
    "docker",
    "compose",
    "-p",
    "dblens-smoke",
    "-f",
    "release/compose.yml",
]


def compose(*args, **kwargs):
    subprocess.run([*STACK, *args], check=True, **kwargs)


async def main():
    credentials = {"username": "smoke", "password": secrets.token_hex(24)}
    compose(
        "exec",
        "-T",
        "backend",
        "python",
        "-c",
        "import sys; from src.config import Settings; from src.services.auth import provision; "
        "from src.utils.engine import connect; "
        "provision(connect(Settings.load().url), 'smoke', sys.stdin.read())",
        input=credentials["password"].encode(),
    )
    async with ClientSession(
        "http://127.0.0.1:8080",
        cookie_jar=DummyCookieJar(),
        raise_for_status=True,
    ) as client:
        # Both entry points must work against this same deployment.
        clients = {}
        for host in ("dblens.voidplex.local", "dblens.xho.st"):
            headers = {"Host": host, "Origin": f"https://{host}"}
            async with client.post("/auth/login", headers=headers, json=credentials) as response:
                cookie = response.cookies["dblens_session"]
                assert cookie["secure"] and cookie["httponly"] and not cookie["domain"]
                assert (await response.json())["uploadLimit"] == 64 * 1024**2
                # The loopback fixture has no TLS edge to send Secure cookies.
                clients[host] = {**headers, "Cookie": f"dblens_session={cookie.value}"}
        client.headers.update(clients["dblens.voidplex.local"])
        db = sqlite3.connect(":memory:")
        db.execute('CREATE TABLE "order"("select" TEXT, content BLOB)')
        db.executemany('INSERT INTO "order" VALUES (?, zeroblob(524288))', [("sample",)] * 16)
        data = FormData()
        data.add_field("file", db.serialize(), filename="smoke.sqlite")
        db.close()
        async with client.post("/api/imports", data=data) as response:
            assert response.status == 202
            job = (await response.json())["id"]
        async with asyncio.timeout(120):
            while True:
                async with client.get(f"/api/imports/{job}") as response:
                    report = await response.json()
                if report["stage"] == "ready":
                    break
                assert report["stage"] != "failed", report.get("error")
                await asyncio.sleep(0.5)
        assert report["storage"] == f"dblenssnap_smoke_{job}"
        assert report["report"][0]["count"] == 16
        compose("down")
        compose("up", "--no-build", "--pull", "never", "--wait", "--wait-timeout", "240")
        client.headers.update(clients["dblens.xho.st"])
        path = f"/api/databases/{job}/tables"
        async with client.get(path) as response:
            table = (await response.json())["tables"][0]
            assert table["name"] == "order" and table["columns"][0]["name"] == "select"
        async with client.get(f"{path}/{table['id']}/rows") as response:
            page = await response.json()
            assert len(page["rows"]) == 16
            assert page["rows"][0]["cells"][1]["bytes"] == 524288
    for service, mib in {"backend": 288, "frontend": 32}.items():
        container = subprocess.check_output([*STACK, "ps", "-q", service], text=True).strip()
        stats = subprocess.check_output(
            [
                "docker",
                "inspect",
                "--format",
                "{{.HostConfig.Memory}} {{.RestartCount}}",
                container,
            ],
            text=True,
        )
        assert stats.strip() == f"{mib * 1024**2} 0", (service, stats)


if __name__ == "__main__":
    asyncio.run(main())
