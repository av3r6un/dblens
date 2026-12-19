# DBLens — SQLite snapshot viewer

Production origin: `https://dblens.xho.st`. Serve the PWA at the root and keep API calls same-origin. Use host-only session cookies.

An authenticated user uploads a consistent SQLite snapshot, follows conversion progress and browses the stored result later. Every successful import must preserve every user table, column, row and value, including duplicates. The product is a read-only archive with a Supabase Studio-inspired table browser. Supabase services are unnecessary.

## Deployment and persistence

| Environment | Source | Destination selected by DB_URL |
| --- | --- | --- |
| Development | Uploaded SQLite file | Separate persistent SQLite database |
| Production | Uploaded SQLite file | Persistent MySQL on the same Docker network |
| Integration tests | Generated SQLite fixtures | Disposable SQLite and real MySQL targets |

Use DB_URL for application metadata and derive a separate database per import. Store SQLite snapshots in the databases directory beside the application file. Use qualified MySQL schemas on the same server and share the application connection pool. Never take a connection string from the browser. In production require a MySQL URL using the Docker service hostname. Fail startup on invalid or missing configuration. Never fall back to SQLite in production.

Use a multi-stage Dockerfile with backend and Nginx/Vue targets. Expose only Nginx, serve SPA routes and proxy /api/ and /auth/ to aiohttp. Align upload limits across both layers. Keep MySQL private and its storage independent of container lifetimes. Inject runtime variables through Infisical, including DB_URL and session secrets.

## Import contract

1. Accept a standalone database produced by SQLite backup or an equivalent consistent export. Explain in the upload screen that copying a live main file alone may omit committed WAL changes. A missing sidecar cannot always be detected.
2. Stream to a private, randomly named temporary file with size and disk limits. Record owner, upload name, SHA-256, timestamps and job ID. Open read-only, disable extension loading and trusted schema, and check integrity under resource limits. Reject invalid or encrypted files with a useful message.
3. Inventory user tables and ordered columns, including generated values. Record original names, declared types, primary key order and foreign key relationships. Distinguish SQLite internals from user data. Preserve view, trigger and index definitions as inert metadata. Never replay source SQL. Reconstruct compatible non-unique lookup indexes from validated column metadata only. Fail explicitly if a virtual table or other object containing data cannot be read faithfully.
4. Allocate an isolated destination database using a sanitized stem and a unique job ID. Preserve original table and column names with dialect quoting and record any unavoidable fallback mapping in the catalog. Add a private row ordinal for stable paging and duplicate preservation. Keep it separate from source keys. Re-uploading creates an independent snapshot, even for identical filenames.
5. Copy in bounded batches. Inspect actual SQLite storage classes across the full table before choosing a mapping. Never infer from the first page. Use bound values and strict MySQL settings. Reject truncation and lossy casts.
6. Verify the table inventory, ordered columns, row counts and a per-table SHA-256 digest of all typed values. Hash a length-delimited representation in import order and independently recompute it from decoded destination rows ordered by private ordinal. Include null markers and type tags. Publish only after every check passes.
7. Persist progress through queued, validating, copying, verifying and ready. Any error before publication leads to failed. Publish through one transactional catalog update. MySQL DDL can commit independently, so track staging objects for cleanup. Recover interrupted jobs on restart, clean temporary files and orphaned staging objects, and leave all ready snapshots intact.

### Value fidelity

| SQLite value | MySQL representation and preview |
| --- | --- |
| NULL | SQL NULL with a distinct visual marker |
| INTEGER | Signed BIGINT, serialized as a decimal string with a type tag to avoid JavaScript rounding |
| REAL | DOUBLE when round-trip safe, otherwise preserve the binary value with a type tag |
| TEXT | utf8mb4 LONGTEXT for reversible text, preserve raw bytes when decoding would lose data |
| BLOB | LONGBLOB, show byte count and a bounded hex preview |
| Mixed storage classes | Per-cell type tag and reversible binary payload, with an explicit decoder |

Keep empty strings, zero-length blobs, whitespace, embedded NULs and numeric-looking text distinct. Preserve declared dates and booleans according to their stored values. Use a reversible row or cell storage fallback for tables exceeding native column or row limits. Explain any unsupported conversion in the job report. Never mark a partial import ready.

## Local identity and API

Provision local users through create_user.py. Hash passwords with Argon2id. Use opaque server-side sessions with expiration, rotation on login and revocation on logout. Set HttpOnly, SameSite and production Secure cookies. Rate-limit login attempts, return generic login errors and protect state-changing requests against CSRF. Default to private, owner-scoped snapshots.

| Method and path | Behavior |
| --- | --- |
| POST /auth/login, POST /auth/logout, GET /auth/me | Start, end or inspect the current session |
| POST /api/imports | Accept a multipart file and return 202 with a job ID |
| GET /api/imports/{id} | Return stage, progress, per-table verification and safe errors |
| GET /api/databases | List the caller's ready snapshots |
| GET /api/databases/{id}/tables | Return the authorized catalog and schema |
| GET /api/databases/{id}/tables/{tableId}/rows | Return a bounded page, typed cells and next cursor |

Use opaque IDs. Validate the entire owner, database, table and column chain. Allowlist sort directions and filter operators, bind values and resolve identifiers from catalog entries. Default to 50 rows, cap at 200 and use signed keyset pagination with ordinal as a tie-breaker. Bound the immutable catalog cache and recheck ownership and publication on hits. Disable unsupported comparisons for mixed or binary data. Keep sensitive filter values out of access logs.

## Viewer

- Offer login, database selection, upload, progress, failure details and a persistent list of verified imports.
- Use a dark-only interface with a compact table sidebar, schema details, sticky column headers, type labels, server-side filters and sorting, pagination and a read-only row inspector. Render imported content as plain text. No edit, delete, paste-to-write, schema controls or SQL editor.
- On phones, move navigation into a drawer and open row details full screen. Keep horizontal scrolling inside the grid. Support keyboard navigation, visible focus, loading, empty, offline and expired-session states.
- Ship an installable PWA with manifest, icons and a service worker. Cache only public static assets. Bypass /api/ and /auth/, send no-store on private responses and clear private state on logout or expiry. Offline mode shows the shell and a reconnect prompt.

## Delivery

GitHub Actions runs lint, tests, clean migrations, MySQL conversion and image builds on pull requests. On version tags, publish the tested images with immutable revision tags. Use a protected deployment workflow with runtime Infisical injection, a pre-migration backup, migration step, health checks and documented rollback. Keep deployment credentials unavailable to pull requests.
