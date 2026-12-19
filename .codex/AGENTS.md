# DBLens — Codex instructions

Read [CONTEXT.md](CONTEXT.md) before implementation. Use [REVIEW.md](REVIEW.md) for self-review and pull requests. These documents describe a new application. Inspect the checkout before assuming any script or service exists.

## Repository layout

Follow [rzk.xho.st](https://github.com/av3r6un/rzk.xho.st) for directory conventions. Use dblens as the Vue package name and DBLens as the PWA name. The production origin is https://dblens.xho.st. Implement only the database viewer domain.

| Path | Responsibility |
| --- | --- |
| `main.py`, `src/__init__.py` | Python entry point, aiohttp app factory, middleware and resource lifecycle |
| `src/config/`, `src/exceptions/` | Typed environment validation and safe error mapping |
| `src/models/`, `alembic/`, `alembic.ini` | Application tables and versioned migrations |
| `src/routes/` | HTTP validation, authentication and response serialization |
| `src/services/` | Sessions, import orchestration, verification and authorized preview queries |
| `src/modules/`, `src/utils/` | SQLite reader, destination adapters and small shared helpers |
| `create_user.py` | Local account provisioning with a hidden password prompt |
| `dblens/public/`, `dblens/src/assets/` | PWA icons, manifest and styles |
| `dblens/src/main.js`, `App.vue`, `registerServiceWorker.js` | Vue bootstrap, shell and service worker registration, all under dblens/src |
| `dblens/src/components/`, `dblens/src/views/` | Reusable controls and route screens |
| `dblens/src/router/`, `dblens/src/services/`, `dblens/src/store/` | Navigation, HTTP client and in-memory UI state |
| `Dockerfile`, `docker-compose.yml`, `nginx.conf`, `.github/workflows/` | Build, networking, proxy and delivery |

## Implementation rules

- Use Python, aiohttp, uv and Ruff. Keep pyproject.toml and uv.lock synchronized. Use Vue 3, JavaScript, npm, package-lock.json and ESLint in dblens/.
- Keep handlers thin. Run blocking SQLite work outside the event loop with worker-owned connections. Bound concurrency and memory. Close pools and stop workers on shutdown.
- Separate privileged import operations from preview queries. Never expose a SQL console, generic CRUD handler or writable grid. Resolve ownership and publication state on the server for every resource.
- Read runtime settings from the environment injected by Infisical. Keep example.env placeholder-only. Never bake credentials into images, frontend bundles or logs.
- Use synthetic fixtures. Preserve user changes and existing snapshots. Keep migrations scoped to application-owned schema. Exclude generated snapshot tables from Alembic autogeneration.

## Build order and checks

1. Scaffold both applications, migrations, local account creation and session handling.
2. Prove a tiny SQLite upload reaches MySQL and survives a restart. Add failure and fidelity tests before expanding the UI.
3. Connect the responsive viewer, installable PWA and delivery workflows. Document startup, provisioning, snapshot preparation and recovery in README.md.

Provide these commands during scaffolding. Run relevant checks before handoff and the full suite in CI.

```sh
uv sync --locked
uv run ruff check .
uv run ruff format --check .
uv run pytest
(cd dblens && npm ci && npm run lint && npm run test:unit && npm run build)
docker compose config --quiet
docker compose build
```

Report changed behavior, commands run, results and any unverified paths. Distinguish SQLite-only coverage from a verified MySQL conversion.
