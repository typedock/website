#!/usr/bin/env python3
"""
Migrate typedock.com /docs from static synced pages (sync-docs.py) to a single
TypeDock v0.3.0 External Source v2 mounted at /docs via the bundled `github-docs`
plugin.

Safe & idempotent for production databases:
- Verifies ExternalSourcesV2 migration (mount_path column) has been applied
- Merges "github-docs" into site_options['plugins.enabled'] (preserves other plugins)
- Removes legacy v0.1 per-subdirectory External Sources (/sources/docs-*)
- Upserts the single `docs` External Source (mount_path='/docs', provider='github_docs')
- Removes legacy synced /docs and /docs/* static pages so External Source v2 serves /docs
- Does NOT touch users, menus, blog posts, or other site options
"""

import argparse
import json
import sqlite3
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

LEGACY_SOURCE_SLUGS = (
    "docs-getting-started",
    "docs-architecture",
    "docs-themes",
    "docs-plugins",
    "docs-ai",
)


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def ensure_plugin_enabled(conn: sqlite3.Connection, plugin_slug: str) -> list[str]:
    row = conn.execute(
        "SELECT value FROM site_options WHERE key_name = 'plugins.enabled' LIMIT 1"
    ).fetchone()
    enabled: list[str] = []
    if row and row[0]:
        try:
            parsed = json.loads(row[0])
            if isinstance(parsed, list):
                enabled = [str(x) for x in parsed if isinstance(x, str) and x]
        except Exception:
            enabled = []

    if plugin_slug not in enabled:
        enabled.append(plugin_slug)

    ts = now_utc()
    raw = json.dumps(enabled, ensure_ascii=False)
    conn.execute(
        """
        INSERT INTO site_options (key_name, value, group_name, updated_at)
        VALUES ('plugins.enabled', ?, 'plugins', ?)
        ON CONFLICT(key_name) DO UPDATE SET
            value = excluded.value,
            group_name = excluded.group_name,
            updated_at = excluded.updated_at
        """,
        (raw, ts),
    )
    return enabled


def migrate_docs_to_external_source(
    conn: sqlite3.Connection,
    repo: str = "typedock/typedock",
    branch: str = "main",
    docs_path: str = "docs",
    mount_path: str = "/docs",
    cache_ttl_seconds: int = 600,
    refresh_interval_minutes: int = 30,
    revalidate_secret: str | None = None,
    keep_pages: bool = False,
) -> None:
    cols = {
        row[1]
        for row in conn.execute("PRAGMA table_info(external_sources)").fetchall()
    }
    if "mount_path" not in cols:
        raise RuntimeError(
            "external_sources.mount_path column not found. "
            "Run `typedock -root <dir> -cli migrate` with TypeDock v0.3.0+ first."
        )

    ts = now_utc()

    # 1. Enable bundled github-docs plugin without disturbing other enabled plugins
    enabled = ensure_plugin_enabled(conn, "github-docs")
    print(f"  [ok] Enabled plugins: {enabled}")

    # 2. Remove legacy v0.1 per-subdirectory External Sources
    placeholders = ",".join("?" for _ in LEGACY_SOURCE_SLUGS)
    cur = conn.execute(
        f"DELETE FROM external_sources WHERE slug IN ({placeholders})",
        LEGACY_SOURCE_SLUGS,
    )
    if cur.rowcount:
        print(f"  [ok] Removed {cur.rowcount} legacy v0.1 External Source(s) (docs-*)")

    # 3. Upsert single External Source v2 mounted at /docs
    cfg_json = json.dumps(
        {"repo": repo, "branch": branch, "path": docs_path},
        ensure_ascii=False,
    )
    desc = "Official guides for deploying, securing, theming, and extending TypeDock — served live from GitHub."

    row = conn.execute(
        "SELECT id, revalidate_secret FROM external_sources WHERE slug = 'docs' LIMIT 1"
    ).fetchone()
    if row:
        src_id, existing_secret = row[0], row[1] or ""
        secret = revalidate_secret if revalidate_secret is not None else existing_secret
        conn.execute(
            """
            UPDATE external_sources
            SET name = ?, provider = 'github_docs', status = 'active', config = ?,
                field_mapping = '{}', detail_template = '', cache_ttl_seconds = ?,
                description = ?, expose_pages = 1, mount_path = ?,
                include_in_sitemap = 1, refresh_interval_minutes = ?,
                revalidate_secret = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                "Documentation",
                cfg_json,
                cache_ttl_seconds,
                desc,
                mount_path,
                refresh_interval_minutes,
                secret,
                ts,
                src_id,
            ),
        )
        print(f"  [ok] Updated External Source 'docs' (mount_path={mount_path}, provider=github_docs)")
    else:
        src_id = str(uuid.uuid4())
        secret = revalidate_secret or ""
        conn.execute(
            """
            INSERT INTO external_sources (
                id, slug, name, provider, status, config, field_mapping,
                detail_template, cache_ttl_seconds, description, expose_pages,
                mount_path, include_in_sitemap, refresh_interval_minutes,
                revalidate_secret, created_at, updated_at
            )
            VALUES (?, 'docs', ?, 'github_docs', 'active', ?, '{}', '', ?, ?, 1, ?, 1, ?, ?, ?, ?)
            """,
            (
                src_id,
                "Documentation",
                cfg_json,
                cache_ttl_seconds,
                desc,
                mount_path,
                refresh_interval_minutes,
                secret,
                ts,
                ts,
            ),
        )
        print(f"  [ok] Created External Source 'docs' (mount_path={mount_path}, provider=github_docs)")

    # 4. Remove legacy synced static /docs and /docs/* pages so exact-match static pages don't shadow /docs
    if keep_pages:
        print("  [skip] --keep-pages set; leaving existing /docs* static pages untouched")
    else:
        page_rows = conn.execute(
            "SELECT id, slug FROM posts WHERE post_type = 'page' AND (slug = 'docs' OR slug LIKE 'docs/%')"
        ).fetchall()
        if page_rows:
            page_ids = [r[0] for r in page_rows]
            id_ph = ",".join("?" for _ in page_ids)
            conn.execute(
                f"DELETE FROM seo_meta WHERE target_type = 'page' AND target_id IN ({id_ph})",
                page_ids,
            )
            conn.execute(
                f"DELETE FROM posts WHERE id IN ({id_ph})",
                page_ids,
            )
            print(f"  [ok] Removed {len(page_ids)} legacy synced /docs* static page(s)")
        else:
            print("  [ok] No legacy /docs* static pages to remove")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Migrate /docs from static pages to TypeDock v0.3.0 External Source v2 (github_docs)."
    )
    parser.add_argument("--db", required=True, help="Path to TypeDock SQLite database (e.g. /opt/typedock/storage/cms.db)")
    parser.add_argument("--repo", default="typedock/typedock", help="GitHub repository (owner/repo)")
    parser.add_argument("--branch", default="main", help="GitHub branch/ref")
    parser.add_argument("--path", default="docs", help="Subdirectory inside repository")
    parser.add_argument("--mount-path", default="/docs", help="Public mount_path (default: /docs)")
    parser.add_argument("--cache-ttl", type=int, default=600, help="Cache TTL in seconds (default: 600)")
    parser.add_argument("--refresh-interval", type=int, default=30, help="Background refresh interval in minutes (default: 30)")
    parser.add_argument("--revalidate-secret", default=None, help="Optional webhook revalidate secret")
    parser.add_argument("--keep-pages", action="store_true", help="Do not delete legacy /docs* static pages")
    args = parser.parse_args()

    db_path = Path(args.db)
    if not db_path.is_file():
        print(f"Error: database not found: {db_path}", file=sys.stderr)
        return 1

    print(f"Migrating /docs to External Source v2 in: {db_path}")
    conn = sqlite3.connect(str(db_path))
    try:
        migrate_docs_to_external_source(
            conn,
            repo=args.repo,
            branch=args.branch,
            docs_path=args.path,
            mount_path=args.mount_path,
            cache_ttl_seconds=args.cache_ttl,
            refresh_interval_minutes=args.refresh_interval,
            revalidate_secret=args.revalidate_secret,
            keep_pages=args.keep_pages,
        )
        conn.commit()
    finally:
        conn.close()
    print("Done. Restart TypeDock (systemctl restart typedock) so the github-docs plugin boots.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
