# Deployment

MyCoach runs as a Docker Compose project on a home server: the `mycoach` app, the `mycoach-logger` static PWA, `mycoach-db` (Postgres) and `mycoach-db-backup`. `.github/workflows/deploy.yml` deploys it, and every variable it needs is listed in `.env.example`.

Related runbooks: [postgres-cutover.md](postgres-cutover.md) (SQLite → Postgres) and [db-backup.md](db-backup.md) (scheduled `pg_dump`, restore).

## HTTPS for the logger PWA

The `/logger` offline gym logger needs HTTPS to install and work offline — service workers (and
the "Install app" prompt) only register in a secure context, and plain `http://<server-ip>:8000`
doesn't qualify.

HTTPS is provided by a separate, shared reverse proxy — the **`homelab-edge`** repo — not by
this one. It runs one Caddy container and one wildcard certificate (via Cloudflare DNS-01, so no
inbound port ever opens to the internet — this only ever needs to be valid on your LAN) in front
of every app on the home server. MyCoach itself has nothing HTTPS-related to configure.

### What this repo needs

`docker-compose.yml` puts the `mycoach` API on a private `mycoach-internal` Docker network shared
only with `homelab-edge`'s Caddy, and deliberately **not** on the shared `edge` network, so no
sibling container can reach it directly. `mycoach-logger` joins `edge`. Both are external networks
created by `homelab-edge`'s own deploy — they must already exist, or `docker compose up` here
fails. Nothing else is published on the LAN. `127.0.0.1:8000` stays bound to localhost only, purely so you can
`curl localhost:8000` when SSH'd into the box — the LAN and the PWA both reach the app through
`homelab-edge`'s Caddy, not this port.

See `homelab-edge`'s own README for the DNS/Cloudflare/cert setup, and for adding a route so it
proxies to this app.

### Install on Android

On your phone, on home Wi-Fi, open `https://mycoach.yourdomain.com/logger` in Chrome → menu →
**Install app**. Then open Settings in the logger and hit
**Sync now** once to confirm it can reach the server.

To verify the offline flow end-to-end: put the phone in airplane mode, open the installed app,
log a session, finish it, then re-enable Wi-Fi at home and confirm it auto-syncs and shows up
in `/history`.

### Note on changing the front-end origin

The logger's IndexedDB and installed PWA state are scoped to whatever origin (scheme + host) it
was installed from. If that ever changes, finish and sync any in-progress sessions on the old
origin first — an unsynced session (or one still missing an end time, which never syncs) has no
way to move to a new origin automatically.

### Splitting the logger onto its own origin

`/logger` can run as a separate deployable, `mycoach-logger` in `docker-compose.yml` — a static
Caddy file server, not another Python app — fronted by its own `homelab-edge` route (e.g.
`logger.yourdomain.com`) instead of living under this app's origin. The split is dormant by
default: set both `MYCOACH_LOGGER_ORIGIN` (this app's CORS allowlist, and what turns `GET
/logger` into a redirect) and `MYCOACH_API_ORIGIN` (passed only to `mycoach-logger`, so its
requests carry the right absolute origin) to activate it — see `.env.example`. Leaving both blank
keeps the legacy same-origin mount exactly as it is today.

This is the risky half of the split: per the note above, IndexedDB is origin-scoped, so any
device mid-cutover needs every session finished and synced *before* switching. Verify on the actual phone,
not just in a browser tab.
