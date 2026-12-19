import asyncio
import logging
import secrets
from concurrent.futures import ThreadPoolExecutor
from threading import Event

from aiohttp import web

from src.services import auth, imports
from src.services.preview import CatalogCache
from src.utils.engine import connect


class Runtime:
    def __init__(self, cfg):
        self.cfg = cfg
        self.catalogs = CatalogCache(budget=(2 if cfg.production else 8) * 1024**2)
        self.engine = connect(cfg.url)
        # Leave one worker for requests during a production conversion.
        workers = 2 if cfg.production else 4
        self.pool = ThreadPoolExecutor(workers)
        self.slots = asyncio.Semaphore(workers)
        self.logins = asyncio.Semaphore(1 if cfg.production else 2)
        self.upload_limit = 1 if cfg.production else 4
        self.uploads = asyncio.Semaphore(self.upload_limit)
        self.disk_reserve = (4096 if cfg.production else 128) * 1024**2
        self.attempts = {}
        # All active uploads can finish before the next queued job starts.
        self.queue = asyncio.Queue(2 * self.upload_limit - 1)
        self.stop = Event()

    async def call(self, fn, *args):
        async with self.slots:
            return await asyncio.get_running_loop().run_in_executor(self.pool, fn, *args)

    async def work(self):
        while True:
            task = await self.queue.get()
            if task is None:
                return
            path, job = task
            try:
                if self.stop.is_set():
                    await self.call(
                        imports.fail, self.engine, job, "Service stopped. Retry upload."
                    )
                    path.unlink(missing_ok=True)
                else:
                    await self.call(imports.convert, self.engine, path, job, self.stop)
            except Exception:
                logging.error("Import recovery required on restart for job %s", job)

    async def lifecycle(self, app):
        try:
            await self.call(imports.recover, self.engine, self.cfg.directory)
            self.dummy = await self.call(auth.hasher.hash, secrets.token_hex())
            worker = asyncio.create_task(self.work())
            try:
                yield
            finally:
                self.stop.set()
                await self.queue.put(None)
                await worker
        finally:
            self.pool.shutdown()
            self.engine.dispose()


runtime = web.AppKey("runtime", Runtime)
identity = web.RequestKey("user")
