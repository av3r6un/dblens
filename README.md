# DBLens

DBLens imports a standalone SQLite backup into a private, read-only archive. Each upload gets its own snapshot and verification report. The aiohttp backend uses persistent SQLite in development and MySQL in production. Vue serves a same-origin viewer with no SQL console or write endpoints.

## Local development

Use uv, Python 3.14 and Node 22.21 or later in the Node 22 series. Run from the repository root. No database server or Docker installation is needed.

```sh
uv sync --locked
export APP_ENV=development
export DB_URL=sqlite:///dblens.sqlite
export APP_ORIGIN=http://localhost:5173
export SESSION_SECRET="$(openssl rand -hex 32)"
uv run alembic upgrade head
uv run python create_user.py viewer
uv run python main.py
```

Choose a 12–256 character password at the hidden prompts. Usernames can contain lowercase ASCII letters, digits, periods, underscores and hyphens. To keep sessions across restarts, retain the same environment and secret. Changing the secret invalidates sessions and cursors. The backend reads the environment directly. The placeholder in `example.env` must be replaced. Keep secrets outside Git.

In a second terminal, start the UI.

```sh
cd dblens
npm ci
npm run dev
```

Open [localhost:5173](http://localhost:5173) and sign in. Use this exact origin for the CSRF check. Vite proxies requests to 127.0.0.1 port 8090. The backend defaults to loopback. Keep the same working directory when restarting so the relative database path resolves to the same file. Provision additional accounts from the first shell with the same environment.

For a local container build, set `SESSION_SECRET` as above, run `docker compose up --build --wait` and then `docker compose exec backend python create_user.py viewer`. This configuration uses a separate SQLite volume and [localhost:8080](http://localhost:8080). Preserve the volumes when stopping Compose.

## Storage layout

`DB_URL` selects the application database, which holds users, sessions, import jobs and the snapshot catalog. Every import gets its own database. The verification report shows the stored name. Repeating an upload produces a different ID even if the filename and contents are identical.

| Environment | Application data | Example snapshot |
| --- | --- | --- |
| Local SQLite | `dblens.sqlite` | `databases/customers_<job-id>.sqlite` |
| Compose development | `/data/dblens.sqlite` | `/data/databases/customers_<job-id>.sqlite` |
| MySQL production | `dblens` | `dblenssnap_customers_<job-id>` on the same server |

The SQLite directory is always a sibling of the application file. DBLens derives names from a short sanitized filename stem and the full random job ID. Each file opens read-only for previews. MySQL uses one connection pool, schema-qualified tables and read-only preview transactions. The application authorizes each lookup before accessing the destination. Never edit a stored snapshot externally. Use a copy for experiments.

The catalog format changed without a change to the application tables. There is no migration of old shared-table imports. On an installation with old data, retain a backup and reimport original standalone exports. Restart the backend before uploading after the upgrade.

## Prepare and inspect a snapshot

1. Use SQLite's backup API or run the following command against the live source. Keep a separate copy of the original backup. Copying a live main file alone may omit committed WAL transactions and missing sidecars cannot always be detected.
   ```sh
   sqlite3 source.db ".backup 'snapshot.sqlite'"
   sqlite3 snapshot.sqlite 'PRAGMA integrity_check'
   ```
2. Choose **Import database**, select the backup and start the import. Reopen **Import history** to see recent jobs. An active job reopens after reload. The database selector lists all verified snapshots, including independent copies of the same filename.
3. Review the file hash and expand individual table checksums. Choose **Browse database**. The first column is a private ordinal. Select a row or press Enter on its number for details. Use **Schema** for keys and inert SQLite definitions. Headers cycle through ascending, descending and original order.
4. To install the built PWA, run `npm run build` and `npm exec vite -- preview` in `dblens/` with the dev server stopped. Use the browser install command on localhost or production HTTPS. The service worker caches only the public shell and build assets. Reconnect to load any private data.

### Fidelity and limits

- Each upload streams to a private random file in `UPLOAD_DIR` (default `data/uploads`). Development allows four simultaneous uploads up to 256 MiB each with a 128 MiB free-space reserve. Production accepts one upload at a time up to 64 MiB with a 4 GiB reserve and one waiting job. Both allow 64 KiB multipart overhead and five minutes per transfer. The viewer reads the limit at sign-in and on session restore. A bounded queue feeds one import worker. Run one backend process per destination and upload directory.
- The worker opens the immutable SQLite file read-only with trusted schema and extensions disabled. It runs integrity checks and examines every row before mapping columns. Unsupported virtual tables, non-UTF-8 database encodings, encrypted files, unreadable objects and over-budget imports fail. Limits include 512 user tables, 20,000 total columns, 4 MiB catalog, 4 MiB encoded rows on MySQL or 16 MiB on SQLite and a 30-minute SQLite progress deadline. Use a consistent UTF-8 export and materialize virtual tables before retrying.
- Native columns store signed integers, doubles, text, binary values and SQL nulls. SQLite keeps ordinary mixed values in native storage classes. MySQL mixed values, invalid UTF-8 text bytes and exceptional floating-point values use a reversible tag, eight-byte big-endian length and payload. Tables over 1,999 SQLite columns or 256 MySQL columns pack their cells into a single binary row. Transfers flush after 128 rows or 1 MiB, allowing one final large row. The viewer shows up to 4,096 text characters or 64 bytes of hex and reports truncation. Integers travel as decimal strings.
- DBLens quotes original table and column names and adds a private `__dblens_ordinal` column, choosing a free suffix if necessary. Where an engine cannot represent a name, such as a MySQL identifier longer than 64 characters, **Schema** displays the original and the fallback. See the [MySQL identifier rules](https://dev.mysql.com/doc/refman/8.4/en/identifiers.html). DBLens compares source inventory and order, physical columns, counts and per-table SHA-256 over typed values decoded in ordinal order. Only one final catalog transaction publishes the snapshot. Source SQL stays inert. Generated values are materialized. DBLens rebuilds up to 16 non-unique indexes per table on compatible primary keys and simple binary-collated source column lists of up to eight columns. The ordinal breaks ties. MySQL uses bounded prefixes for long text indexes. Expressions and partial indexes are skipped. Alembic manages only the application tables.
- The API uses signed keyset cursors bound to owner, snapshot, table, ordering, page size and filter. The server looks up the last row’s sort value by ordinal. It checks access even on a catalog cache hit. The cache holds up to 64 catalogs with a serialized budget of 2 MiB in production and 8 MiB in development. Pages default to 50 rows and stop at 200 or the preview budget. Filters support one comparable column. Binary, mixed, packed and null-only columns do not support comparisons. On MySQL, text over 1,024 UTF-8 bytes disables sorting for that column to avoid partial sort keys. Unindexed searches and the first filtered count can be slow.
- Passwords use Argon2id. Opaque sessions last eight hours, rotate on login and are revoked on logout. Login permits ten attempts per minute per observed client address. The edge proxy must suppress query strings in logs. The supplied Nginx configuration disables access logs. Behind a shared upstream proxy the login limit may cover multiple users.

### Recovery

Startup marks interrupted jobs failed and removes only their recorded staging databases and temporary upload files. After a storage outage restore connectivity or space, restart the single backend and upload again. A failure during cleanup is retried at startup. Keep the upload directory dedicated to DBLens. Before a development backup, let jobs finish and stop the backend. Back up `dblens.sqlite` with the SQLite backup command and copy the entire adjacent `databases/` directory. Restore both together in a fresh location and verify the snapshot filenames and checksums before restarting with the restored `DB_URL`.

## Verification

```sh
uv sync --locked
uv run ruff check .
uv run ruff format --check .
uv run pytest
(cd dblens && npm ci && npm run lint && npm run test:unit && npm run build)
(cd dblens && npx playwright install chromium --only-shell && npm run test:e2e)
docker compose config --quiet
docker compose build
```

Browser tests start isolated servers on ports 18090 and 15173. Tests use synthetic fixtures and a disposable SQLite database. CI additionally sets `MYSQL_TEST_URL` for the same integration tests against an isolated MySQL 8.4 database ending in `_test`. Keep that variable unset on developer machines. See [verification evidence](VERIFICATION.md) for what has actually run.

## Production delivery

Download **`compose.yml`** from the chosen GitHub Release. It starts the backend and frontend and connects to an existing MySQL 8.4 server. Supply `DB_URL` and `SESSION_SECRET` on the VPS. Each import still gets its own database on that server. Follow the [deployment guide](DEPLOYMENT.md) for the account grants, networking, HTTPS, backups and upgrades.

GitHub Actions tests the stack and publishes the images and Compose file on version tag pushes. The VPS needs no checkout, build tools or GitHub runner. Deployment is manual.

### Host Nginx reverse proxy

Use the VPS's shared Nginx to terminate HTTPS for `dblens.xho.st`. It forwards every path to the frontend on `127.0.0.1:8080`. The [container Nginx](nginx.conf) serves Vue and routes `/api/`, `/auth/` and `/health` to aiohttp. Keep port 8080 bound to loopback and port 8090 inside Docker.

Point DNS for `dblens.xho.st` to the VPS and allow inbound HTTP and HTTPS. On a host that includes `/etc/nginx/conf.d/*.conf` inside the `http` block, save the following as `/etc/nginx/conf.d/dblens.xho.st.conf`. Other sites keep their own server blocks and upstream ports.

**If you need a certificate**, start with just the first `server` block. Follow the Certbot steps below before adding the HTTPS block. If you already have a certificate, use both blocks and adjust the certificate paths as needed.

```nginx
server {
    listen 80;
    listen [::]:80;
    server_name dblens.xho.st;
    access_log off;

    location / {
        return 301 https://dblens.xho.st$request_uri;
    }
}

server {
    listen 443 ssl;
    listen [::]:443 ssl;
    server_name dblens.xho.st;

    ssl_certificate     /etc/letsencrypt/live/dblens.xho.st/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/dblens.xho.st/privkey.pem;

    # Allow a 64 MiB snapshot plus 64 KiB of multipart overhead.
    client_max_body_size 65600k;
    client_body_timeout 300s;
    access_log off;
    error_log /var/log/nginx/dblens.error.log crit;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Connection "";

        proxy_request_buffering off;
        proxy_buffering off;
        proxy_cache off;
        proxy_connect_timeout 10s;
        proxy_send_timeout 310s;
        proxy_read_timeout 310s;
    }
}
```

For a new certificate, enable the HTTP block and run [Certbot with the Nginx plugin](https://certbot.eff.org/instructions?ws=nginx&os=snap). These commands assume a systemd host with Nginx already running.

```sh
sudo nginx -t && sudo systemctl reload nginx
sudo certbot certonly --nginx -d dblens.xho.st --deploy-hook "systemctl reload nginx"
```

Once the HTTPS block and certificate are in place, test and reload Nginx. With DBLens running, both health checks should return `{"ok": true}`.

```sh
sudo nginx -t && sudo systemctl reload nginx
curl -fsS http://127.0.0.1:8080/health
curl -fsS https://dblens.xho.st/health
```

If only the public check fails, check DNS, the certificate and the host Nginx configuration. If the loopback check also fails, run `docker compose ps` in the release directory and check the backend's MySQL connection.
