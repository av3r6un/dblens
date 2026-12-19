import asyncio
import hashlib
import shutil
import tempfile
import time
from pathlib import Path

from aiohttp import BodyPartReader, web
from sqlalchemy import text

from src.exceptions import Problem
from src.services import auth, imports, preview
from src.services.runtime import identity, runtime

routes = web.RouteTableDef()


@routes.get("/health")
async def health(request):
    rt = request.app[runtime]

    def check():
        with rt.engine.connect() as db:
            db.execute(text("SELECT 1 FROM users LIMIT 1"))

    await rt.call(check)
    return web.json_response({"ok": True})


@routes.post("/auth/login")
async def login(request):
    rt = request.app[runtime]
    now = time.monotonic()
    ip = request.headers.get("X-Real-IP") if rt.cfg.production else request.remote
    rt.attempts = {k: v for k, v in rt.attempts.items() if v[0] > now - 60}
    attempts = rt.attempts.setdefault(ip, [now, 0])
    if attempts[1] >= 10 or len(rt.attempts) > 5000:
        raise Problem("Too many attempts. Try again in a minute.", 429)
    attempts[1] += 1
    if request.content_type != "application/json" or not 0 < (request.content_length or 0) <= 4096:
        raise Problem("Expected a small JSON request.")
    data = await request.json()
    async with rt.logins:
        user, token = await rt.call(
            auth.login, rt.engine, rt.cfg, request.cookies.get(auth.COOKIE, ""), data, rt.dummy
        )
    response = web.json_response(dict(username=user, uploadLimit=rt.cfg.limit))
    response.set_cookie(
        auth.COOKIE,
        token,
        max_age=rt.cfg.ttl,
        secure=rt.cfg.production,
        httponly=True,
        samesite="Strict",
        path="/",
    )
    return response


@routes.post("/auth/logout")
async def logout(request):
    rt = request.app[runtime]
    await rt.call(auth.revoke, rt.engine, rt.cfg, request.cookies[auth.COOKIE])
    response = web.json_response({})
    response.del_cookie(auth.COOKIE)
    return response


@routes.get("/auth/me")
async def me(request):
    return web.json_response(
        dict(username=request[identity].username, uploadLimit=request.app[runtime].cfg.limit)
    )


def write_chunk(file, chunk, reserve):
    if shutil.disk_usage(Path(file.name).parent).free < reserve + len(chunk):
        raise Problem("Upload storage is full.", 507)
    file.write(chunk)


@routes.post("/api/imports")
async def upload(request):
    rt = request.app[runtime]
    if rt.uploads.locked() or rt.queue.qsize() >= rt.upload_limit:
        raise Problem("Import queue full. Retry shortly.", 503)
    if request.content_type != "multipart/form-data" or request.headers.get("Content-Encoding"):
        raise Problem("Choose a SQLite backup.")
    if not request.content_length or request.content_length > rt.cfg.limit + 65536:
        raise Problem("Upload exceeds the allowed size or has no length.", 413)
    async with rt.uploads, asyncio.timeout(300):
        part = await (await request.multipart()).next()
        if not isinstance(part, BodyPartReader) or part.name != "file" or not part.filename:
            raise Problem("Expected a file field.")
        name = part.filename.replace("\\", "/").split("/")[-1]
        if not 1 <= len(name) <= 255 or not name.isprintable():
            raise Problem("Choose a shorter, printable filename.")
        digest = hashlib.sha256()
        size = 0
        with tempfile.NamedTemporaryFile(
            dir=rt.cfg.directory, prefix="upload-", suffix=".part", delete=False
        ) as file:
            path = Path(file.name)
            try:
                while chunk := await part.read_chunk(65536):
                    size += len(chunk)
                    if size > rt.cfg.limit:
                        raise Problem("File exceeds upload limit.", 413)
                    digest.update(chunk)
                    await rt.call(write_chunk, file, chunk, rt.disk_reserve)
                file.close()
                job = await rt.call(
                    imports.enqueue, rt.engine, request[identity].id, name, digest.hexdigest()
                )
                rt.queue.put_nowait((path, job))
            except BaseException:
                path.unlink(missing_ok=True)
                raise
    return web.json_response(dict(id=job), status=202)


async def read(request, fn, *args):
    rt = request.app[runtime]
    data = await rt.call(fn, rt.engine, request[identity].id, *args)
    return web.json_response(data)


@routes.get("/api/databases")
@routes.get("/api/imports")
async def listing(request):
    return await read(request, preview.listing, request.path.endswith("databases"))


@routes.get("/api/imports/{job}")
@routes.get("/api/databases/{job}/tables")
async def catalog(request):
    return await read(
        request, preview.lookup, request.match_info["job"], request.path.endswith("/tables")
    )


@routes.get("/api/databases/{job}/tables/{table}/rows")
async def rows(request):
    rt = request.app[runtime]
    if len(request.query) != len(set(request.query)):
        raise Problem("Duplicate parameters.")
    data = await rt.call(
        preview.rows,
        rt.engine,
        rt.cfg,
        request[identity].id,
        request.match_info["job"],
        request.match_info["table"],
        dict(request.query),
        rt.catalogs,
    )
    return web.json_response(data)
