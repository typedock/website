# typedock.com (`typedock/website`)

Official website for **[TypeDock](https://github.com/typedock/typedock)** (`v0.7.0`, pure Go single-binary CMS), dogfooded directly on Go TypeDock using the multilingual declarative Pongo2 theme [`themes/typedock-official/`](themes/typedock-official/).

## Architecture

- **Theme**: [`themes/typedock-official/`](themes/typedock-official/) — pure declarative Pongo2 layouts including the environment-guided [`page-download.html`](themes/typedock-official/layouts/page-download.html) (`/download` & `/ja/download`), native EN/JA theme dictionaries ([`locales/en.json`](themes/typedock-official/locales/en.json), [`locales/ja.json`](themes/typedock-official/locales/ja.json)), v0.7.0 Federated & Faceted [`search.html`](themes/typedock-official/layouts/search.html), External Source v2 [`source-github_docs-list.html`](themes/typedock-official/layouts/source-github_docs-list.html) & [`source-github_docs-detail.html`](themes/typedock-official/layouts/source-github_docs-detail.html), `theme.json` (`--td-*` CSS custom properties + `releases.latest_version`), partials, and static assets. Zero server-side code.
- **Content**:
  - Blog source: [`content/blog/`](content/blog/) (seeded into TypeDock as Tiptap 3 JSON AST + Markdown, automatically exposing `/blog/<slug>.md`).
  - Documentation: served **live** from [`github.com/typedock/typedock`](https://github.com/typedock/typedock/tree/main/docs) (`main` branch, `docs/`) via a single **External Source v2** (`slug: docs`, `provider: github_docs`, `mount_path: /docs`) powered by TypeDock's bundled `plugins/github-docs/` plugin — automatically providing `/docs`, `/docs/<section>`, `/docs/<section>/<slug>`, raw `/docs/<section>/<slug>.md`, prev/next pagination, 2-tier HTTP caching (`ETag`/`304`), `/sitemap-sources.xml`, and webhook revalidation (`POST /api/v1/sources/docs/revalidate?warm=1`).
- **Deployment**: Runs unmodified `ghcr.io/typedock/typedock:latest` (Docker) or the `typedock` / `typedock-fcgi` single static binary (Standalone HTTP, FastCGI, Standard CGI, or LiteSpeed).

## Quick Start (Local Development)

Requires Go (to build from sibling `../typedock-go`, or place a release binary at `.runtime/typedock`) and Python 3:

```bash
./scripts/dev.sh
```

This builds/links the Go TypeDock runtime under `.runtime/` (gitignored), runs migrations, creates the dev admin account, enables the bundled `github-docs` plugin, configures the `/docs` External Source v2, publishes the blog posts, and serves the site at `http://127.0.0.1:8080`.

- Site: `http://127.0.0.1:8080/` (English) and `http://127.0.0.1:8080/ja/` (Japanese)
- Download (Environment selector): `http://127.0.0.1:8080/download` and `http://127.0.0.1:8080/ja/download`
- Docs (Live External Source v2): `http://127.0.0.1:8080/docs` (and raw Markdown at `/docs/<section>/<slug>.md`)
- Search (Federated & Faceted): `http://127.0.0.1:8080/search` (searches blog, pages, and `/docs` together)
- Blog: `http://127.0.0.1:8080/blog` (and raw Markdown at `/blog/<slug>.md`)
- Admin UI: `http://127.0.0.1:8080/admin` (dev defaults: `admin@typedock.com` / `typedock-dev-admin`)

## Production VPS Deployment (`systemd` + Caddy + Cloudflare)

Reference templates are provided in [`deploy/`](deploy/):

1. **Firewall**: Allow SSH (`22/tcp`) from trusted admin IPs only, and allow HTTPS (`443/tcp`) from Cloudflare IP ranges only. Block all other inbound traffic.
2. **Install TypeDock binary & theme under `/opt/typedock`**:
   - Extract the latest `typedock_<version>_linux_amd64.tar.gz` release into `/opt/typedock` (owned by dedicated non-root user `typedock:typedock`, `chmod 700 /opt/typedock/storage`).
   - Copy or symlink `themes/typedock-official` into `/opt/typedock/themes/typedock-official`.
   - Copy `.env.example` to `/opt/typedock/.env` (`chmod 600`) and set `APP_URL=https://typedock.com` and strong credentials.
3. **Run via hardened `systemd` unit**:
   ```bash
   sudo cp deploy/typedock.service /etc/systemd/system/typedock.service
   sudo systemctl daemon-reload
   sudo systemctl enable --now typedock
   ```
4. **Reverse proxy with Caddy (Cloudflare Full Strict TLS)**:
   - Install your Cloudflare Origin Certificate under `/etc/caddy/certs/` and deploy [`deploy/Caddyfile`](deploy/Caddyfile) to `/etc/caddy/Caddyfile`.
   - Optionally protect `typedock.com/admin/*` with Cloudflare Zero Trust Access.
5. **Seed site config, `/docs` External Source v2, and blog articles**:
   ```bash
   sudo -u typedock python3 scripts/seed-site.py --db /opt/typedock/storage/cms.db
   sudo systemctl restart typedock
   ```

### Upgrading an Existing Production DB for the v0.7.0 Site Renewal

After upgrading TypeDock to `v0.7.0+` and pulling the latest `typedock/website` repository, run the non-destructive v0.7.0 renewal script (existing blog posts are never modified):

```bash
cd /opt/typedock-website && git pull
sudo -u typedock python3 /opt/typedock-website/scripts/upgrade-to-v0-7.py --db /opt/typedock/storage/cms.db
sudo systemctl restart typedock
```

This enables Japanese (`ja`) alongside English (`en`), configures opt-in untranslated fallback, pairs `/` ↔ `/ja/` and `/download` ↔ `/ja/download`, updates EN & JA navigation menus, syncs `theme.settings.typedock-official` (`releases.latest_version = "0.7.0"`), and marks `/docs` searchable in Federated Search.

### Migrating an Existing Production DB to External Source v2 (`/docs`)

If your VPS was previously running the `sync-docs.py` static-page `/docs` setup, upgrade TypeDock to `v0.3.0+`, run `-cli migrate`, then run the safe, non-destructive migration script:

```bash
sudo -u typedock python3 /opt/typedock-website/scripts/migrate-docs-to-external-source.py --db /opt/typedock/storage/cms.db
sudo systemctl restart typedock
```

This enables `github-docs`, replaces the legacy `docs-*` External Sources with a single `docs` source mounted at `/docs`, and removes the old synced `/docs*` static pages without touching menus, blog posts, users, or other site options.

To sync only new/updated blog posts from `content/blog/`:

```bash
sudo -u typedock python3 /opt/typedock-website/scripts/seed-site.py --db /opt/typedock/storage/cms.db --blog-only
```

### Upgrading TypeDock on VPS (CLI Updater)

Because `deploy/typedock.service` enforces `ProtectSystem=strict`, the web process cannot overwrite `/opt/typedock/typedock` at runtime. Upgrade safely over SSH using the built-in Ed25519 + ML-DSA-65 verified CLI updater:

```bash
sudo systemctl stop typedock
sudo -u typedock /opt/typedock/typedock -root /opt/typedock -cli update
sudo -u typedock /opt/typedock/typedock -root /opt/typedock -cli migrate
sudo systemctl start typedock
```

## Instant Docs Cache Refresh via Webhook

Because `/docs` is powered by External Source v2, you no longer need to run `sync-docs.py` when `typedock/typedock/docs/` changes. Set a **Revalidate Secret** on the `docs` External Source in Admin (or pass `--revalidate-secret` to `migrate-docs-to-external-source.py`), and trigger it from GitHub Actions on push:

```bash
curl -X POST "https://typedock.com/api/v1/sources/docs/revalidate?warm=1" \
  -H "X-Revalidate-Secret: $REVALIDATE_SECRET"
```

Adding a public-repo read-only GitHub Personal Access Token in **Admin -> External Sources -> Documentation -> Credentials** is also recommended to avoid GitHub's 60 req/h unauthenticated rate limit.

## Quick Start (Docker Compose)

1. Copy `.env.example` to `.env` and set `APP_URL` and a strong `TYPEDOCK_ADMIN_PASSWORD`:
   ```bash
   cp .env.example .env
   ```
2. Boot TypeDock with headless environment bootstrap:
   ```bash
   docker compose up -d
   ```
3. Seed menus, `/docs` External Source v2, and blog posts against the container's SQLite database (or configure via Admin UI):
   ```bash
   python3 scripts/seed-site.py --db /path/to/storage/cms.db
   ```

## SEO & Machine-Readable Endpoints

Verified out of the box:
- `/sitemap.xml`, `/sitemap-posts.xml`, `/sitemap-pages.xml`, `/sitemap-taxonomies.xml`, `/sitemap-sources.xml`
- `/robots.txt`
- `/feed` (RSS 2.0)
- `/blog/<slug>.md` and `/docs/<section>/<slug>.md` (clean Markdown output)
- OGP (`og:image`, Twitter `summary_large_image`) and SVG favicon (`themes/typedock-official/assets/img/`)

## License

Code, templates, and scripts are licensed under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for trademark and branding terms.
