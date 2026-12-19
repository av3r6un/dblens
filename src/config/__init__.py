import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy.engine import URL, make_url

from src.config.production import production_database


@dataclass(frozen=True)
class Settings:
    url: URL
    secret: bytes
    directory: Path
    origin: str
    production: bool
    bind: str = "127.0.0.1"
    limit: int = 256 * 1024**2
    ttl: int = 8 * 3600

    @classmethod
    def load(cls):
        try:
            mode = os.environ.get("APP_ENV", "development")
            if mode not in ("development", "production", "test"):
                raise ValueError
            production = mode == "production"
            url = make_url(os.environ["DB_URL"])
            if url.drivername in ("mysql", "mysql+pymysql"):
                if mode == "development" or not (url.username and url.database and url.host):
                    raise ValueError
                if mode == "test" and not url.database.endswith("_test"):
                    raise ValueError
                url = url.set(drivername="mysql+pymysql")
                if production and (
                    production_database(os.environ) != url.database or not url.password or url.query
                ):
                    raise ValueError
            elif (
                production
                or url.drivername != "sqlite"
                or url.database in (None, "", ":memory:")
                or url.query
            ):
                raise ValueError
            secret = os.environ["SESSION_SECRET"].encode()
            origin = os.environ.get(
                "APP_ORIGIN", "https://dblens.xho.st" if production else "http://localhost:5173"
            )
            parsed = urlsplit(origin)
            if (
                len(secret) < 32
                or secret.startswith(b"<")
                or not parsed.hostname
                or parsed.scheme not in ("http", "https")
                or parsed.path
                or parsed.username
                or parsed.query
                or parsed.fragment
                or (production and origin != "https://dblens.xho.st")
            ):
                raise ValueError
            return cls(
                url,
                secret,
                Path(os.getenv("UPLOAD_DIR", "data/uploads")),
                origin,
                production,
                os.getenv("BIND_HOST", "127.0.0.1"),
                limit=(64 if production else 256) * 1024**2,
            )
        except Exception:
            raise SystemExit(
                "Invalid environment. Check APP_ENV, DB_URL, SESSION_SECRET and APP_ORIGIN."
            ) from None
