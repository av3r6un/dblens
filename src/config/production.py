"""Validate production settings without requiring application packages on the VPS."""

import os
import re
from ipaddress import ip_address
from urllib.parse import unquote, urlsplit


def production_database(env):
    secret = env.get("SESSION_SECRET", "")
    if len(secret.encode()) < 32 or secret.startswith("<"):
        raise SystemExit("Set a random SESSION_SECRET of at least 32 bytes.")
    try:
        url = urlsplit(env["DB_URL"])
        database = url.path.removeprefix("/")
        if (
            url.scheme not in ("mysql", "mysql+pymysql")
            or not url.username
            or unquote(url.username).lower() == "root"
            or not url.password
            or not url.hostname
            or "@" in url.password
            or url.port == 0
            or not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_-]{0,63}", database)
            or database.lower() in {"mysql", "information_schema", "performance_schema", "sys"}
            or database.lower().endswith("_test")
            or database.lower().startswith(("dblenssnap_", "dblenstest_"))
            or url.query
            or url.fragment
        ):
            raise ValueError
        host = url.hostname.rstrip(".")
        if (
            not host
            or host == "localhost"
            or host.endswith(".localhost")
            or any(c.isspace() for c in host)
        ):
            raise ValueError
        try:
            address = ip_address(host)
        except ValueError:
            return database  # DNS name or Docker network alias.
        if address.is_loopback or address.is_unspecified:
            raise ValueError
        return database
    except (KeyError, ValueError):
        raise SystemExit(
            "Set DB_URL to an existing MySQL database with a dedicated login."
        ) from None


if __name__ == "__main__":
    # The optional checkout backup helper only needs the metadata database name.
    print(production_database(os.environ))
