# Deploying Yetkaz to a server

One server runs everything with `docker-compose.prod.yml` (compose project `yetkaz-prod`). It does not touch the dev stack (`docker-compose.yml`, project `yetkaz`).

| Service | What it is |
|---|---|
| `proxy` | Caddy. The only service with open ports (80, 443). Gets and renews the TLS certificate, serves the web app, forwards `/api/*` to `py:8042` and `/telegram/webhook` to `bot:8043`. |
| `py` | API. Runs database migrations, then one uvicorn process. |
| `worker` | Background jobs (notifications, voice, delivery polling). |
| `bot` | Telegram bot in webhook mode on port 8043 (inside the network only). |
| `db` | PostgreSQL 17 with pgvector. No published port. |
| `backup` | Database dump and files archive into `./backups`, on start and then every 24 hours. |

## What you need

- A VPS with 2 vCPU, 4 GB RAM, 40 GB disk, Ubuntu 22.04 or 24.04.
- Docker Engine with the compose plugin (`docker compose version` prints 2.x).
- A domain (for example `shop.example.com`) with an A record pointing at the server. Do not add an AAAA (IPv6) record unless IPv6 is enabled for Docker on the server: without it every IPv6 visitor looks like one address and they share the per-IP limits.
- Ports 80 and 443 open to the internet (both are needed to issue the certificate). Port 443/udp is optional (HTTP/3).
- The repository cloned on the server, for example in `/opt/yetkaz`.

## Environment reference

All values live in one file, `.env`, next to `docker-compose.prod.yml`. Start from `.env.example`. Never commit `.env`.

Generate secrets with `openssl rand -hex 32`. `POSTGRES_PASSWORD` must be hex (letters a-f and digits only) because it is placed inside a database URL.

### Set by you in `.env`

| Variable | Required | Example or default | What it does |
|---|---|---|---|
| `SITE_ADDRESS` | yes | `shop.example.com` | The domain, without `https://` and without a path. Caddy issues a Let's Encrypt certificate for it. The API also receives it, so that a certificate for this host is always allowed (see Several shops on one domain). `localhost` uses Caddy's own local certificate (for a test run only). The bot webhook address is built from it. |
| `ACME_EMAIL` | no | `admin@example.com` | E-mail for the Let's Encrypt account (expiry warnings). Empty works. |
| `HTTP_PORT` | no | `80` | Host port for HTTP. Change only for a local test run. |
| `HTTPS_PORT` | no | `443` | Host port for HTTPS. Change only for a local test run. |
| `POSTGRES_PASSWORD` | yes | `openssl rand -hex 24` | Database password. Hex only. Set once before the first start; changing it later needs `ALTER USER` in the database as well. |
| `SECRET_KEY` | yes | `openssl rand -hex 32` | Signs sessions and derives the Telegram webhook secret. At least 32 characters; the API refuses to start in prod without it. Changing it signs everyone out. |
| `OWNER_USERNAME` | no | `owner` | Sign-in name of the owner account created on first start. |
| `OWNER_PASSWORD` | yes | 12+ characters | Password of the owner account. Used only when the owner does not exist yet; change it later in the app. The example value `change-me-12-chars` is refused in production: the owner is not created and the `py` log says why. |
| `SEED_ON_STARTUP` | no | `true` | On API start, create the store and the owner account if they are missing. It creates nothing else and never overwrites an existing owner. Keep `true` for the first start. |
| `DEMO_STAFF_PASSWORD` | no | empty | Only used by the demo seed command (`python -m app.seed`), which is not run in production. Leave empty. |
| `BACKUP_KEEP_DAYS` | no | `14` | Backups older than this many days are deleted from `./backups`. |
| `TELEGRAM_BOT_TOKEN` | no | from @BotFather | Bot token. Without it the bot idles, notifications are not sent and the `bot` container shows `unhealthy`. |
| `TELEGRAM_BOT_USERNAME` | no | `yetkaz_shop_bot` | Bot username without `@`, used for links to the bot. |
| `ELEVENLABS_API_KEY` | no | empty | Speech-to-text provider key (voice orders). |
| `AISHA_API_KEY` | no | empty | Speech-to-text provider key (voice orders). |
| `ANTHROPIC_API_KEY` | no | empty | LLM key for voice order matching. |
| `YANDEX_DELIVERY_TOKEN` | no | empty | Yandex Delivery API token. |
| `CLICK_SERVICE_ID` | no | empty | Click merchant service id. |
| `CLICK_MERCHANT_ID` | no | empty | Click merchant id. |
| `CLICK_MERCHANT_USER_ID` | no | empty | Click merchant user id. |
| `CLICK_SECRET_KEY` | no | empty | Click secret used to verify callbacks. |
| `PAYME_MERCHANT_ID` | no | empty | Payme merchant (cashbox) id. |
| `PAYME_LOGIN` | no | `Paycom` | Login Payme uses in Basic auth when calling us. |
| `PAYME_SECRET_KEY` | no | empty | Payme cashbox key (test key first, then live). |

Every optional service works without its key: the feature stays off or uses the built-in stand-in until the key is set.

### Set by the compose file (do not put these in `.env`)

| Variable | Value | What it does |
|---|---|---|
| `APP_ENV` | `prod` | Secure cookies, strict secret check, dev tools off. |
| `DATABASE_URL` | built from `POSTGRES_PASSWORD` | Connection to the `db` service. |
| `TEST_DATABASE_URL` | not set | Only used by the test suite in development. |
| `FILE_STORAGE` | `local` | Product photos and voice files are kept on disk. |
| `FILES_DIR` | `/data` | Where those files live: the `files` volume, shared by `py`, `worker` and `bot`. |
| `REPO_DIR` | `/repo` | Development page reads the repository from here; it does not exist in production, the page shows empty lists. |
| `TELEGRAM_WEBHOOK_URL` | `https://<SITE_ADDRESS>/telegram/webhook` | Turns on webhook mode in the bot. |
| `TELEGRAM_WEBHOOK_PORT` | `8043` | Port the bot listens on inside the network. |
| `TRUSTED_PROXY_IPS` | `172.30.42.10` | Fixed address of the `proxy` container. Only requests from it may state the customer's real IP (used by per-IP limits). |
| `PLATFORM_BASE_DOMAIN` | empty | Each shop is also served on `<slug>.<this domain>`; empty means only hosts listed in `store_domains` and the fallback shop are served. |
| `TENANT_FALLBACK_SLUG` | `main` | Shop served on any host that matches no shop; empty means unknown hosts get 404. |
| `PLATFORM_HOST` | empty | Host that serves the platform admin API (`/api/platform/*`), for example `platform.example.com`; empty means any host (development only). |
| `PLATFORM_ADMIN_USERNAME` | empty | Sign-in name of the platform admin created on start when it does not exist yet; empty means none is created. |
| `PLATFORM_ADMIN_PASSWORD` | empty | Password of that platform admin, 12+ characters. Used only when the admin does not exist yet; an existing password is never overwritten. |
| `BACKUP_INTERVAL_SECONDS` | `86400` | Time between backups. |
| `BACKUP_DIR` | `/backups` | Backup folder inside the backup container (`./backups` on the server). |
| `PGHOST`, `PGUSER`, `PGDATABASE`, `PGPASSWORD` | `db`, `yetkaz`, `yetkaz`, from `POSTGRES_PASSWORD` | Connection used by the backup container. |
| `POSTGRES_USER`, `POSTGRES_DB` | `yetkaz`, `yetkaz` | Database user and database name created on the first start of `db`. |

## First deploy checklist

Run everything from the repository folder on the server.

1. Check DNS: `dig +short shop.example.com` prints the server's IP.
2. Check the firewall: `sudo ufw allow 80,443/tcp` (and `sudo ufw allow 443/udp` if you want HTTP/3).
3. Create the environment file: `cp .env.example .env && chmod 600 .env`.
4. Fill `.env`: `SITE_ADDRESS`, `POSTGRES_PASSWORD`, `SECRET_KEY`, `OWNER_PASSWORD` at least, then the keys you have. Use `openssl rand -hex 32` for the secrets.
5. Check the file is complete: `docker compose -f docker-compose.prod.yml config -q` prints nothing. A missing required value is named in the error.
6. Build the images (a few minutes): `docker compose -f docker-compose.prod.yml build`.
7. Start: `docker compose -f docker-compose.prod.yml up -d`.
8. Wait until `py` is healthy: `docker compose -f docker-compose.prod.yml ps`. Migrations run automatically before the API starts; if they fail, `py` keeps restarting and `docker compose -f docker-compose.prod.yml logs py` shows why.
9. Check the site and the certificate: `curl -sS https://shop.example.com/api/health` prints `"status":"ok"`. The first certificate takes up to a minute; `docker compose -f docker-compose.prod.yml logs proxy` shows progress.
10. Open `https://shop.example.com/admin` and sign in with `OWNER_USERNAME` and `OWNER_PASSWORD`. Change the owner password.
11. In admin settings set `telegram.webapp_url` to `https://shop.example.com`.
12. Open the admin development page and confirm the Telegram token is shown as usable and the adapters you gave keys for are shown as real.
13. Confirm the webhook: `curl -sS "https://api.telegram.org/bot<TOKEN>/getWebhookInfo"` shows `"url":"https://shop.example.com/telegram/webhook"` and no `last_error_message`. Run it on your own machine, not in a shared terminal log. Then send `/start` to the bot and get the greeting.
14. Confirm the first backup: `ls -lh backups/` shows a `db-*.dump` and a `files-*.tar.gz`; `docker compose -f docker-compose.prod.yml logs backup` ends with `ok:`.
15. Set up the off-site copy (see Backup and restore).
16. In Click and Payme merchant cabinets set the callback addresses (see Operations notes).
17. Run the rows of `docs/LIVE_CHECKS.md` for the keys you set (F-409 first, then Telegram, voice, Yandex, Click, Payme).

## Update checklist

1. Take a backup first: `docker compose -f docker-compose.prod.yml exec backup sh /usr/local/bin/backup.sh once`, then note the commit you are on: `git rev-parse HEAD`.
2. Get the code: `git pull`.
3. Check new variables: compare `.env.example` with `.env`, then `docker compose -f docker-compose.prod.yml config -q`.
4. Build: `docker compose -f docker-compose.prod.yml build`.
5. Restart on the new images: `docker compose -f docker-compose.prod.yml up -d`. Migrations run automatically when `py` starts.
6. Check health: `docker compose -f docker-compose.prod.yml ps` (all `Up`, `py` and `bot` healthy) and `curl -sS https://shop.example.com/api/health`.
7. Check logs for errors: `docker compose -f docker-compose.prod.yml logs --since 10m py worker bot proxy`.
8. Open the site, sign in, open one order.

### Rollback

1. Go back to the noted commit: `git checkout <commit>`. (Before the next update return to the branch: `git checkout <branch>`.)
2. Rebuild and restart: `docker compose -f docker-compose.prod.yml build && docker compose -f docker-compose.prod.yml up -d`.
3. If the update ran a migration and the old code does not start on the new database, restore the backup taken in step 1 of the update (next section). Orders placed after that backup are lost, so decide quickly.

## Backup and restore

The `backup` service writes two files into `./backups` on start and then every 24 hours:

- `db-YYYYMMDD-HHMMSS.dump`: the database (`pg_dump -Fc`).
- `files-YYYYMMDD-HHMMSS.tar.gz`: product photos and voice files.

Files older than `BACKUP_KEEP_DAYS` are deleted. A failed backup logs a line starting `backup ... FAILED:` and the container restarts and tries again; check `docker compose -f docker-compose.prod.yml logs backup` weekly.

Run a backup now: `docker compose -f docker-compose.prod.yml exec backup sh /usr/local/bin/backup.sh once`.

### Off-site copy

A backup on the same disk does not survive losing the server. The backup files are readable by root only (they hold customer data), so copy `./backups` elsewhere every night with a root cron job (`sudo crontab -e`), for example:

```
30 3 * * * rsync -a /opt/yetkaz/backups/ backup@other-host:/srv/yetkaz-backups/
```

or with rclone to object storage:

```
30 3 * * * rclone copy /opt/yetkaz/backups remote:yetkaz-backups
```

Use `copy`, not a mirroring sync with delete, so a wiped server does not wipe the copies. Keep `.env` in a password manager; it is not in the backups.

### Restore

Restoring replaces the current database and files. Stop the services that write first.

1. `docker compose -f docker-compose.prod.yml stop py worker bot`
2. Restore the database into an empty database (the file name is relative to `./backups`). This drops the current database first, so tables added by a newer version do not survive a rollback:
   `docker compose -f docker-compose.prod.yml exec backup sh -c 'dropdb --force yetkaz && createdb yetkaz && pg_restore --no-owner --exit-on-error -d yetkaz /backups/db-YYYYMMDD-HHMMSS.dump'`
3. Restore the files:
   `docker compose -f docker-compose.prod.yml run --rm --no-deps --user root --entrypoint sh -v "$PWD/backups:/backups:ro" py -c "find /data -mindepth 1 -delete && tar -xzf /backups/files-YYYYMMDD-HHMMSS.tar.gz -C /data && chown -R yetkaz:yetkaz /data"`
4. `docker compose -f docker-compose.prod.yml up -d`
5. Check `curl -sS https://shop.example.com/api/health`, sign in, open a product with a photo.

On a new server: do steps 1 to 7 of the first deploy with the saved `.env`, copy the backup files into `./backups`, then run the restore steps.

### Restore drill

Once after the first deploy and then every few months, prove a backup can be read without touching the live database:

```
docker compose -f docker-compose.prod.yml exec backup sh -c 'dropdb --if-exists drill && createdb drill && pg_restore --no-owner --exit-on-error -d drill /backups/db-YYYYMMDD-HHMMSS.dump && psql -d drill -c "select count(*) from orders"; dropdb --if-exists drill'
docker compose -f docker-compose.prod.yml exec backup sh -c 'tar -tzf /backups/files-YYYYMMDD-HHMMSS.tar.gz | head'
```

The first command prints a row count and the second lists files.

## Operations notes

- Logs: `docker compose -f docker-compose.prod.yml logs -f --tail=200 py` (or `worker`, `bot`, `proxy`, `backup`, `db`). The Telegram token is masked in the application logs.
- One API process on purpose: sign-in and request limits are counted in memory. Do not add `--workers` or a second `py` container.
- Client IPs: the proxy adds the real customer IP and the API believes it only from `172.30.42.10`. Do not publish the `py` or `bot` ports and do not put another proxy in front without adding its address to `TRUSTED_PROXY_IPS` in the compose file.
- TLS: certificates live in the `yetkaz-prod_caddy_data` volume. Renewal is automatic; nothing to schedule. Do not delete that volume without need (Let's Encrypt limits how often a certificate can be issued again).
- Data: the database is in `yetkaz-prod_pgdata`, files in `yetkaz-prod_files`. `docker compose -f docker-compose.prod.yml down` keeps them; `down -v` deletes them.
- Use a separate bot for development. A dev stack started with the production `TELEGRAM_BOT_TOKEN` runs in polling mode, which removes the production webhook; the shop bot then stays silent until `docker compose -f docker-compose.prod.yml up -d --force-recreate bot` on the server.
- Logs are capped at 5 files of 10 MB per service.
- Telegram: only `https://<domain>/telegram/webhook` reaches the bot, and the bot refuses calls without the secret header it registered with Telegram. After changing `SECRET_KEY`, `SITE_ADDRESS` or the token: `docker compose -f docker-compose.prod.yml up -d bot`.
- Click callbacks: Prepare `https://<domain>/api/click/prepare`, Complete `https://<domain>/api/click/complete`.
- Payme cashbox endpoint: `https://<domain>/api/payme`.
- Android app shell: build it with `YETKAZ_APP_URL=https://<domain>` (see `docs/ANDROID.md`).
- Uploads: the proxy accepts request bodies up to 25 MB on `/api`; the API applies its own smaller limits per upload type.
- Restart after a server reboot is automatic (`restart: unless-stopped`), provided Docker itself starts on boot: `sudo systemctl enable docker`.

## Several shops on one domain

One deployment serves many shops. With the domain `savatchi.com`: the first shop (`main`) stays on `savatchi.com` and `www.savatchi.com`, every other shop gets `<slug>.savatchi.com`, the platform area is `admin.savatchi.com`. The address in `SITE_ADDRESS` keeps working unchanged. Certificates for every host other than `SITE_ADDRESS` are issued on the first visit; before issuing, the proxy asks the API (`/api/internal/tls-check`, reachable only inside the Docker network) and gets a yes only for `SITE_ADDRESS`, the base domain and its `www`, `PLATFORM_HOST`, `<slug>.<base domain>` of an active shop and the custom domains of active shops.

1. DNS at the registrar of `savatchi.com`. Delete the old records that point elsewhere, then add three A records, all to the server IP:

   | Type | Name | Value |
   |---|---|---|
   | A | `@` | server IP |
   | A | `www` | server IP |
   | A | `*` | server IP |

2. Add these lines to `.env` on the server (you edit this file by hand; nothing else writes to it):

   ```
   PLATFORM_BASE_DOMAIN=savatchi.com
   PLATFORM_HOST=admin.savatchi.com
   PLATFORM_ADMIN_USERNAME=<your sign-in name>
   PLATFORM_ADMIN_PASSWORD=<at least 12 characters>
   ```

   Leave `SITE_ADDRESS` and `TENANT_FALLBACK_SLUG` as they are.
3. Update: `git pull && docker compose -f docker-compose.prod.yml build && docker compose -f docker-compose.prod.yml up -d` (take a backup first, see Update checklist).
4. Check:
   - `https://savatchi.com` and `https://www.savatchi.com` show the first shop.
   - `https://admin.savatchi.com/platform` shows the platform sign-in.
   - Create a shop with the slug `demo` in the platform area; `https://demo.savatchi.com` then works. Its certificate is issued on the first visit, so the first load takes a few seconds.
   - `https://nobody.savatchi.com` does not open (no certificate is issued for a name that is not a shop).
   - Plain `http://` addresses redirect to `https://`.
5. Custom domain for a shop: the shop owner adds an A record for their domain to the server IP; the platform owner adds that domain to the shop in the platform area. The certificate is issued on the first visit.

Limits worth knowing:

- Let's Encrypt issues about 50 new certificates per registered domain per week. More than about 50 new shops a week on `*.savatchi.com` needs one wildcard certificate obtained through a DNS challenge instead. That is not set up.
- A subdomain of the base domain that is not an active shop gets no certificate and no shop; it never falls back to the first shop.
- The platform host is never a shop: shop pages do not work on `admin.savatchi.com`, only `/platform`.
- A deactivated shop keeps the certificate it already has until it expires, but the API answers 404 on its hosts.
