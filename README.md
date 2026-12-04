# typedock.com (`typedock/website`)

Official website for **[TypeDock](https://github.com/typedock/typedock)** (`v0.2.4`, pure Go single-binary CMS), dogfooded directly on Go TypeDock using the declarative Pongo2 theme [`themes/typedock-official/`](themes/typedock-official/).

## Architecture

- **Theme**: [`themes/typedock-official/`](themes/typedock-official/) — pure declarative Pongo2 layouts (including 3-column Knowledge Base [`page-docs.html`](themes/typedock-official/layouts/page-docs.html) with custom template inheritance), `theme.json` (`--td-*` CSS custom properties + `"templates"`), partials, and static assets. Zero server-side code.
- **Content**:
  - Blog source: [`content/blog/`](content/blog/) (seeded into TypeDock as Tiptap 3 JSON AST + Markdown, automatically exposing `/blog/<slug>.md`).
  - Documentation: synced from [`github.com/typedock/typedock`](https://github.com/typedock/typedock/tree/main/docs) (`main` branch, `docs/`, 7 files across 5 sections) into a hierarchical Knowledge Base (`/docs`, `/docs/<section>`, `/docs/<section>/<slug>`) powered by `page-docs.html`, `page_tree`, `child_pages`, `toc`, and static page `/search?type=page` — **plus** live `github_docs` External Sources under `/sources/docs-*`.
- **Deployment**: Runs unmodified `ghcr.io/typedock/typedock:latest` (Docker) or the `typedock` / `typedock-fcgi` single static binary (Standalone HTTP, FastCGI, Standard CGI, or LiteSpeed).

## Quick Start (Local Development)

Requires Go (to build from sibling `../typedock-go`, or place a release binary at `.runtime/typedock`) and Python 3:

```bash
./scripts/dev.sh
```

This builds/links the Go TypeDock runtime under `.runtime/` (gitignored), runs migrations, creates the dev admin account, configures options/menus/External Sources, syncs all 7 docs + 5 section hubs from `typedock/typedock`, publishes the blog posts, and serves the site at `http://127.0.0.1:8080`.

- Site: `http://127.0.0.1:8080/`
- Docs (Knowledge Base): `http://127.0.0.1:8080/docs`
- Search (Docs & Blog): `http://127.0.0.1:8080/search`
- Blog: `http://127.0.0.1:8080/blog` (and raw Markdown at `/blog/<slug>.md`)
- External Sources (live GitHub Docs): `/sources/docs-getting-started`, `/sources/docs-architecture`, `/sources/docs-themes`, `/sources/docs-plugins`, `/sources/docs-ai`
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
5. **Seed site config, docs, and blog articles**:
   ```bash
   sudo -u typedock python3 scripts/seed-site.py --db /opt/typedock/storage/cms.db
   ```

### Upgrading TypeDock on VPS (`v0.2.3+`)

Because `deploy/typedock.service` enforces `ProtectSystem=strict`, the web process cannot overwrite `/opt/typedock/typedock` at runtime. From `v0.2.3` onward, upgrade safely over SSH using the built-in SHA-256 verified CLI updater:

```bash
sudo systemctl stop typedock
sudo -u typedock /opt/typedock/typedock -root /opt/typedock -cli update
sudo -u typedock /opt/typedock/typedock -root /opt/typedock -cli migrate
sudo systemctl start typedock
```

## Quick Start (Docker Compose)

1. Copy `.env.example` to `.env` and set `APP_URL` and a strong `TYPEDOCK_ADMIN_PASSWORD`:
   ```bash
   cp .env.example .env
   ```
2. Boot TypeDock with headless environment bootstrap:
   ```bash
   docker compose up -d
   ```
3. Seed menus, External Sources, documentation pages, and blog posts against the container's SQLite database (or configure via Admin UI):
   ```bash
   python3 scripts/seed-site.py --db /path/to/storage/cms.db
   ```

## Syncing Documentation & Blog Posts

Whenever docs change on `typedock/typedock` (`main` branch):

```bash
sudo -u typedock python3 scripts/sync-docs.py --db /opt/typedock/storage/cms.db
```

To sync only new/updated blog posts from `content/blog/` without overwriting Admin UI options or menus:

```bash
sudo -u typedock python3 scripts/seed-site.py --db /opt/typedock/storage/cms.db --blog-only
```

Set `GITHUB_TOKEN` in your environment to avoid GitHub's unauthenticated rate limits.

> **Note on `/docs` vs `/sources/docs-*`**: `/docs` uses TypeDock's native Knowledge Base (`page-docs.html` custom template, `page_tree`, `child_pages`, `toc`, and `/search?type=page`) populated from `typedock/typedock/docs/` via `sync-docs.py`. Live `github_docs` External Sources are also mounted per subdirectory under `/sources/docs-*`.

## SEO & Machine-Readable Endpoints

Verified out of the box:
- `/sitemap.xml`, `/sitemap-posts.xml`, `/sitemap-pages.xml`, `/sitemap-taxonomies.xml`
- `/robots.txt`
- `/feed` (RSS 2.0)
- `/blog/<slug>.md` (clean YAML frontmatter + Markdown output)
- OGP (`og:image`, Twitter `summary_large_image`) and SVG favicon (`themes/typedock-official/assets/img/`)

## License

Code, templates, and scripts are licensed under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for trademark and branding terms.
