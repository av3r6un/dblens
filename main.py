from aiohttp import web

from src import create_app
from src.config import Settings

if __name__ == "__main__":
    cfg = Settings.load()
    web.run_app(create_app(cfg), host=cfg.bind, port=8090, access_log=None)
