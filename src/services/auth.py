import hmac
import re
import secrets
import time
from uuid import uuid4

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from sqlalchemy import delete, select

from src.exceptions import Problem
from src.models import sessions, users

hasher = PasswordHasher()
COOKIE = "dblens_session"


def provision(engine, name, password):
    if not re.fullmatch(r"[a-z0-9._-]{1,96}", name) or not 12 <= len(password) <= 256:
        raise Problem("Use a lowercase username and a password of 12 to 256 characters.")
    digest = hasher.hash(password)
    with engine.begin() as db:
        db.execute(users.insert().values(id=uuid4().hex, username=name, password=digest))


def key(cfg, token):
    return hmac.digest(cfg.secret, token.encode(), "sha256").hex()


def identify(engine, cfg, token):
    if token:
        with engine.connect() as db:
            user = db.execute(
                select(users.c.id, users.c.username)
                .join(sessions)
                .where(sessions.c.token == key(cfg, token), sessions.c.expires > int(time.time()))
            ).first()
            if user:
                return user
    raise Problem("Sign in to continue.", 401)


def login(engine, cfg, old, data, dummy):
    if not isinstance(data, dict) or not all(
        isinstance(data.get(k), str) and len(data[k]) <= 256 for k in ("username", "password")
    ):
        raise Problem("Invalid credentials.", 401)
    with engine.connect() as db:
        user = db.execute(select(users).where(users.c.username == data["username"].lower())).first()
    try:
        hasher.verify(user.password if user else dummy, data["password"])
    except VerificationError:
        raise Problem("Invalid credentials.", 401) from None
    if not user or user.username != data["username"].lower():
        raise Problem("Invalid credentials.", 401)
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    with engine.begin() as db:
        db.execute(
            delete(sessions).where(
                (sessions.c.token == key(cfg, old)) | (sessions.c.expires <= now)
            )
        )
        db.execute(
            sessions.insert().values(token=key(cfg, token), owner=user.id, expires=now + cfg.ttl)
        )
    return user.username, token


def revoke(engine, cfg, token):
    with engine.begin() as db:
        db.execute(delete(sessions).where(sessions.c.token == key(cfg, token)))
