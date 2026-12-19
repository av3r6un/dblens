# DBLens on a Linux server

Download **`compose.yml`** from the latest GitHub Release into a dedicated directory. This is the only file to download. CI generates it from [compose.production.yml](compose.production.yml) with the Docker Hub repository filled in. It defaults to `backend-latest` and `frontend-latest`. You manage MySQL separately.

## Choose a database server

On a 1 GiB server, reuse an existing MySQL 8.4 server when you can give DBLens a dedicated account, a metadata database and an exclusive prefix for snapshots. Each import creates a separate `dblenssnap_<stem>_<id>` database on that server. An account restricted to a single database cannot import snapshots.

Use a separate MySQL instance if your provider disallows the required grants, another installation uses the same prefix or you need stronger isolation. Budget for its memory separately. CI targets MySQL 8.4. MariaDB compatibility has not been verified. In particular, imported text uses the `utf8mb4_0900_bin` collation.

## Prepare MySQL once

Have the database administrator run the following on an existing private MySQL 8.4 server. Replace both placeholders. Select an account host matching the backend's connection source, and use a strong unique password. Keep the administrator credentials out of DBLens.

```sql
CREATE DATABASE `dblens` CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;
CREATE USER 'dblens'@'<client-host>' IDENTIFIED BY '<application-password>';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, REFERENCES
  ON `dblens`.* TO 'dblens'@'<client-host>';
GRANT CREATE, DROP, INDEX, INSERT, SELECT
  ON `dblenssnap\_%`.* TO 'dblens'@'<client-host>';
```

The last grant reserves the literal prefix `dblenssnap_` for this installation. DBLens needs DROP to clean up failed imports. Check [MySQL database privilege wildcards](https://dev.mysql.com/doc/refman/8.4/en/grant.html) with the administrator. This example requires `partial_revokes=OFF`. Avoid changing shared server policy or granting global CREATE or DROP. Back up any existing metadata and snapshots before changing their grants.

## Connect the backend

Supply the following values through Infisical, exported environment variables or a private `.env` beside `compose.yml`. Keep the file readable only by the deploy account. Generate a session secret with `openssl rand -hex 32`. URL-encode special characters in the database password.

```dotenv
DB_URL=mysql+pymysql://dblens:<encoded-password>@host.docker.internal:3306/dblens
SESSION_SECRET=<random-secret-at-least-32-bytes>
```

Choose the hostname to match your installation.

- **MySQL installed directly on the Docker host.** The example uses Docker's [host gateway](https://docs.docker.com/compose/how-tos/networking/#adding-custom-hosts). The database must accept connections from the backend's Docker network. A listener bound only to 127.0.0.1 is unreachable from a separate container. Restrict access to trusted private interfaces and clients.
- **MySQL already in another Docker stack.** Join its existing [user-defined network](https://docs.docker.com/compose/how-tos/networking/#use-an-existing-network) using the two additional settings below. Use its network alias and internal port. Only the backend joins this database network.
- **Private database server.** Use a reachable private DNS name or address and its database port. Use a protected network or encrypted tunnel for traffic across hosts. URL query options are rejected. Keep the MySQL port off the public internet.

For example, if the existing MySQL container has the alias `shared-mysql` on the network `shared-db`, use these values together with `SESSION_SECRET`.

```dotenv
DB_URL=mysql+pymysql://dblens:<encoded-password>@shared-mysql:3306/dblens
DB_NETWORK=shared-db
DB_NETWORK_EXTERNAL=true
```

The metadata database name and login can vary. Choose a dedicated, empty metadata database for a first deployment. The suffix `_test` and the snapshot prefixes are reserved. Keep secrets stable across upgrades. Avoid printing the resolved configuration to logs. When using Infisical, run Compose through `infisical run --env=prod --projectId="<project-id>" -- docker compose …` using an authenticated CLI.

### Local and public access

One Compose deployment on your local Linux server serves both `https://dblens.voidplex.local` over the LAN and `https://dblens.xho.st` through the public VPS over Tailscale. Both addresses share data. Sign in separately on each domain. See the [two-host Nginx setup](README.md#local-and-public-access-to-one-installation).

## First start

1. Use a Linux x86-64 host with Docker Engine and a current Docker Compose plugin. For private images, use `docker login -u <docker-hub-username>` with a read-only token on the machine running Compose.
2. Configure both HTTPS entry points. Preserve the original Host and Origin through every proxy, disable private caching and query logging, allow 65600 KiB request bodies and at least 300 seconds per transfer. The [Linux Nginx snippet](scripts/edge-nginx.conf) forwards both routes to the frontend on loopback.
3. Confirm MySQL is running and accessible. Run these commands in the directory containing the release file.

```sh
docker compose config --quiet
docker compose up -d --wait --wait-timeout 360
docker compose ps
docker compose exec backend python create_user.py viewer
curl -fsS http://127.0.0.1:8080/health
```

The backend runs Alembic migrations automatically. Create the first viewer account once at the hidden prompts. Sign in through the LAN address, import a small standalone SQLite backup and verify that the same account can open it through the public address. The health endpoint checks metadata access. The first successful import also verifies snapshot creation and publication.

## Resource budget

The target is a 1 vCPU, 1 GiB RAM, 60 GB SSD server with light private use. Allow 2 GiB swap for short peaks. Keep one backend replica.

| Service | RAM limit | Production settings |
| --- | ---: | --- |
| aiohttp | 288 MiB | Two worker threads, three pooled connections, 2 MiB catalog cache |
| Nginx and Vue | 32 MiB | One worker, streamed requests, loopback port 8080 |
| DBLens total | 320 MiB | MySQL, Linux, Docker, the TLS proxy and other services consume additional memory |

Uploads are capped at 64 MiB with 4 MiB per encoded row. One upload, one conversion and one password check can run concurrently. One additional job can wait. During a representative import check `docker stats --no-stream`, `free -h`, `vmstat 1 10` and `df -h`. Consider 2 GiB RAM if sustained swapping or memory-related restarts occur.

Monitor both the upload and database filesystems. The upload guard keeps 4 GiB free on the upload filesystem. Database growth, transaction logs and backups need their own headroom. DBLens container logs rotate at 5 MiB with three files per service.

## Backups and upgrades

If your old file hardcodes commit SHAs, replace it once with the new release file. Keep that file for image updates unless the release notes announce a Compose change. Both services use `pull_policy: always`. Compose checks for updates on `up`. Running containers stay on their current images until you apply the update.

1. Finish active imports, record the current release commit for rollback and run `docker compose stop frontend backend`. The external database server continues running.
2. Use the existing MySQL backup system to take a consistent backup of the metadata database and every `dblenssnap_` database belonging to this installation. Check the inventory against ready snapshots. Keep the original SQLite exports separately. Save encrypted backups off-host and test restoration on an isolated server.
3. Leave `IMAGE_TAG` unset to follow the latest published images. After the release finishes, run `docker compose up -d --wait --wait-timeout 360` in the same directory. Keep the same database URL, network and session secret. Verify health and a prior snapshot before resuming imports.

If an upgrade fails, inspect `docker compose ps -a` and local health. For compatible database schemas, set `IMAGE_TAG` in your server environment to the previous full commit SHA and run the same `up` command. Use the SHA alone, without a service prefix or Git version tag. Keep it set until you want to resume rolling updates. For incompatible migrations, stop writes, preserve the current databases and restore the pre-upgrade backup to an empty isolated MySQL instance. Reapply the scoped grants, check users, ready jobs and representative values, reconcile any later imports and rotate the session secret before switching traffic.

The optional checkout helper `scripts/deploy.sh` is separate from the release download. Its automated backup and deployment modes require the MySQL client tools and `DBLENS_BACKUP_CNF` pointing to a private MySQL client file for the same server with read access to all DBLens databases. This file stays on the operator's host.

## Publishing a release from GitHub

Create one Docker Hub repository named `dblens` under your Docker Hub login. The publish job uses that login for both authentication and the image path. For example, `av3rgun` publishes to `docker.io/av3rgun/dblens`. Each release publishes `backend-<full-commit-sha>` and `frontend-<full-commit-sha>` first, then points `backend-latest` and `frontend-latest` at those images. Allow updates to both rolling tags. Protect version tags and the GitHub `release` environment.

| GitHub setting | Value |
| --- | --- |
| `release` environment or repository variable `DOCKERHUB_USERNAME` | Lowercase Docker Hub login only, for example `av3rgun`. Set it in one place. |
| `release` environment secret `DOCKERHUB_TOKEN` | [Docker Hub token](https://docs.docker.com/security/access-tokens/) with read and write access to `dblens` |

Push a protected version tag such as `v0.1.0` on a reviewed commit. **Test and release** runs the SQLite, MySQL and browser tests and builds both images. It tests the Compose template with local image tags and disposable credentials, checks persistence after container recreation and verifies memory limits. Once approved, the publish job verifies both tag modes, publishes to Docker Hub and attaches only `compose.yml` to the GitHub Release. It needs GitHub contents write permission for the release. A rerun reuses existing SHA images and updates the rolling tags again, so rerunning an older release can move them back. The workflow never connects to your servers.
