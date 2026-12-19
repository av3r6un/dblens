from aiohttp import web

from src.config import Settings
from src.exceptions import Problem
from src.routes import routes
from src.services import auth
from src.services.runtime import Runtime, identity, runtime


@web.middleware
async def guard(request, handler):
    rt = request.app[runtime]
    try:
        if request.method not in ("GET", "HEAD"):
            # TLS terminates at the host proxy. Preserve the browser's Host
            # (including a non-default port) through every hop.
            host = request.headers.get("Host", "").lower()
            scheme = "https" if rt.cfg.production else request.scheme
            if not host or request.headers.getall("Origin", []) != [f"{scheme}://{host}"]:
                raise Problem("Untrusted request origin.", 403)
        if request.path not in ("/auth/login", "/health"):
            request[identity] = await rt.call(
                auth.identify, rt.engine, rt.cfg, request.cookies.get(auth.COOKIE)
            )
        response = await handler(request)
    except Problem as error:
        response = web.json_response({"error": str(error)}, status=error.status)
    except web.HTTPException as error:
        response = web.json_response({"error": error.reason}, status=error.status)
    except (ValueError, AssertionError):
        response = web.json_response({"error": "Malformed request."}, status=400)
    except Exception:
        response = web.json_response({"error": "Service unavailable. Retry shortly."}, status=503)
    response.headers["Cache-Control"] = "private, no-store"
    return response


def create_app(cfg=None):
    cfg = cfg or Settings.load()
    app = web.Application(middlewares=[guard], client_max_size=cfg.limit + 65536)
    app[runtime] = Runtime(cfg)
    app.cleanup_ctx.append(app[runtime].lifecycle)
    app.add_routes(routes)
    return app
