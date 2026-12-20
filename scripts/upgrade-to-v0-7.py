#!/usr/bin/env python3
"""
Safely and idempotently upgrade an existing typedock.com SQLite database to the
TypeDock v0.7.0 renewal layout:

1. Enables Japanese ('ja') alongside English ('en') in `locales` and sets
   `i18n.missing_translation_mode = "fallback"` so untranslated English blog
   posts stay readable under `/ja/` with a clean fallback banner.
2. Ensures EN & JA `home` pages exist and share a `translation_group_id` with
   updated v0.7.0 SEO metadata (preserving `site.home_mode = "page"`).
3. Creates/updates EN & JA `/download` pages (`template = "page-download"`)
   linked by a shared `translation_group_id` so the language switcher toggles
   between `/download` and `/ja/download`.
4. Updates EN & JA `header` and `footer` navigation menus (including the
   `guide-ja.typedock.site` bridge on Japanese pages).
5. Normalizes `theme.settings.typedock-official` (`releases.latest_version`,
   removing legacy `hero.status_label` overrides that stuck at v0.2/v0.3) and
   ensures the `docs` External Source has `searchable = 1`.

Existing blog posts (`post_type = 'post'`) are NEVER modified or deleted.

Usage (on VPS after upgrading TypeDock to v0.7.0+ and running `-cli migrate`):
    sudo -u typedock python3 /opt/typedock-website/scripts/upgrade-to-v0-7.py \
        --db /opt/typedock/storage/cms.db
"""

import argparse
import json
import sqlite3
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_VERSION = "0.7.0"
GITHUB_URL = "https://github.com/typedock/typedock"
RELEASES_URL = "https://github.com/typedock/typedock/releases"
JA_GUIDE_URL = "https://guide-ja.typedock.site"


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def has_column(conn: sqlite3.Connection, table: str, column: str) -> bool:
    cols = [r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()]
    return column in cols


def upsert_option(conn: sqlite3.Connection, key: str, value, group: str) -> None:
    ts = now_utc()
    raw = json.dumps(value, ensure_ascii=False)
    conn.execute(
        """
        INSERT INTO site_options (key_name, value, group_name, updated_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(key_name) DO UPDATE SET
            value = excluded.value,
            group_name = excluded.group_name,
            updated_at = excluded.updated_at
        """,
        (key, raw, group, ts),
    )


def upsert_seo_meta(
    conn: sqlite3.Connection,
    target_type: str,
    target_id: str,
    seo_title: str,
    meta_description: str,
) -> None:
    ts = now_utc()
    conn.execute(
        """
        INSERT INTO seo_meta (id, target_type, target_id, seo_title, meta_description, canonical_url, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, NULL, ?, ?)
        ON CONFLICT(target_type, target_id) DO UPDATE SET
            seo_title = excluded.seo_title,
            meta_description = excluded.meta_description,
            canonical_url = NULL,
            updated_at = excluded.updated_at
        """,
        (str(uuid.uuid4()), target_type, target_id, seo_title, meta_description, ts, ts),
    )


def upsert_menu(
    conn: sqlite3.Connection,
    name: str,
    location: str,
    locale: str,
    items: list[tuple[str, str]],
) -> None:
    ts = now_utc()
    row = conn.execute(
        "SELECT id FROM menus WHERE location = ? AND locale = ? LIMIT 1",
        (location, locale),
    ).fetchone()
    if row:
        menu_id = row[0]
        conn.execute(
            "UPDATE menus SET name = ?, updated_at = ? WHERE id = ?",
            (name, ts, menu_id),
        )
        conn.execute("DELETE FROM menu_items WHERE menu_id = ?", (menu_id,))
    else:
        menu_id = str(uuid.uuid4())
        conn.execute(
            "INSERT INTO menus (id, name, location, locale, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (menu_id, name, location, locale, ts, ts),
        )
    for idx, (label, url) in enumerate(items):
        conn.execute(
            """
            INSERT INTO menu_items (id, menu_id, label, url, target_type, sort_order, created_at)
            VALUES (?, ?, ?, ?, 'url', ?, ?)
            """,
            (str(uuid.uuid4()), menu_id, label, url, idx, ts),
        )


def has_table(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ? LIMIT 1",
        (table,),
    ).fetchone()
    return row is not None


def ensure_translation_group(conn: sqlite3.Connection, group_id: str, post_type: str) -> None:
    if has_table(conn, "translation_groups"):
        conn.execute(
            "INSERT OR IGNORE INTO translation_groups (id, post_type) VALUES (?, ?)",
            (group_id, post_type),
        )


def upsert_localized_page(
    conn: sqlite3.Connection,
    *,
    slug: str,
    locale: str,
    title: str,
    excerpt: str,
    template: str | None,
    translation_group_id: str,
    seo_title: str,
    meta_description: str,
    author_id: str | None,
) -> str:
    ts = now_utc()
    ensure_translation_group(conn, translation_group_id, "page")
    row = conn.execute(
        "SELECT id FROM posts WHERE slug = ? AND post_type = 'page' AND locale = ? LIMIT 1",
        (slug, locale),
    ).fetchone()
    if row:
        page_id = row[0]
        conn.execute(
            """
            UPDATE posts
            SET title = ?, excerpt = ?, template = ?, status = 'published',
                translation_group_id = ?, updated_at = ?
            WHERE id = ?
            """,
            (title, excerpt, template, translation_group_id, ts, page_id),
        )
    else:
        page_id = str(uuid.uuid4())
        conn.execute(
            """
            INSERT INTO posts (
                id, slug, title, body, body_markdown, excerpt,
                post_type, status, author_id, template, locale,
                translation_group_id, published_at, created_at, updated_at
            )
            VALUES (?, ?, ?, '', '', ?, 'page', 'published', ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                page_id,
                slug,
                title,
                excerpt,
                author_id,
                template,
                locale,
                translation_group_id,
                ts,
                ts,
                ts,
            ),
        )
    upsert_seo_meta(conn, "page", page_id, seo_title, meta_description)
    return page_id


def upgrade_to_v0_7(conn: sqlite3.Connection, version: str = DEFAULT_VERSION) -> None:
    if not has_column(conn, "posts", "translation_group_id") or not has_column(
        conn, "external_sources", "searchable"
    ):
        raise RuntimeError(
            "Database schema is older than TypeDock v0.7.0. "
            "Run `typedock -root /opt/typedock -cli migrate` first."
        )

    ts = now_utc()
    author_row = conn.execute(
        "SELECT id FROM users ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    author_id = author_row[0] if author_row else None

    # 1. Enable EN (default) + JA public locales & opt-in untranslated fallback
    conn.execute(
        """
        INSERT INTO locales (code, name, is_default, is_active, sort_order, created_at)
        VALUES ('en', 'English', 1, 1, 0, ?)
        ON CONFLICT(code) DO UPDATE SET name = 'English', is_default = 1, is_active = 1, sort_order = 0
        """,
        (ts,),
    )
    conn.execute(
        """
        INSERT INTO locales (code, name, is_default, is_active, sort_order, created_at)
        VALUES ('ja', '日本語', 0, 1, 10, ?)
        ON CONFLICT(code) DO UPDATE SET name = '日本語', is_default = 0, is_active = 1, sort_order = 10
        """,
        (ts,),
    )
    upsert_option(conn, "i18n.missing_translation_mode", "fallback", "general")
    print("  [ok] Enabled public locales: en (default), ja (active) with fallback mode")

    # 2. Pair EN & JA Home pages in a shared translation group
    en_home = conn.execute(
        "SELECT id, translation_group_id FROM posts WHERE slug = 'home' AND post_type = 'page' AND locale = 'en' LIMIT 1"
    ).fetchone()
    home_group_id = (
        en_home[1]
        if (en_home and en_home[1])
        else str(uuid.uuid4())
    )
    en_home_id = upsert_localized_page(
        conn,
        slug="home",
        locale="en",
        title="TypeDock",
        excerpt="TypeDock is an open-source single-binary Go CMS with declarative themes, sandboxed JS plugins, native multilingual, federated search, and AI-agent-ready operations.",
        template=None,
        translation_group_id=home_group_id,
        seo_title="Single-Binary Go CMS for Shared Hosting & AI-Built Themes — TypeDock",
        meta_description="TypeDock is an open-source single-binary Go CMS with declarative themes, sandboxed JS plugins, native multilingual, federated search, agent-ready CLI/OpenAPI, and hybrid post-quantum signed self-updates.",
        author_id=author_id,
    )
    upsert_localized_page(
        conn,
        slug="home",
        locale="ja",
        title="TypeDock",
        excerpt="TypeDockはレンタルサーバー（FastCGI/CGI）・VPS・Dockerで動くオープンソースのGo製単一バイナリCMS。宣言的テーマ、サンドボックスJSプラグイン、多言語対応、横断検索、AIエージェント向けCLI/OpenAPIを備えています。",
        template=None,
        translation_group_id=home_group_id,
        seo_title="共用サーバー＆AI時代のためのGo製単一バイナリCMS — TypeDock",
        meta_description="TypeDockはレンタルサーバー（FastCGI/CGI）・VPS・Dockerで動くオープンソースのGo製単一バイナリCMS。宣言的テーマ、サンドボックスJSプラグイン、多言語対応、横断検索、AIエージェント向けCLI/OpenAPIを備えています。",
        author_id=author_id,
    )
    upsert_option(conn, "site.home_mode", "page", "general")
    upsert_option(conn, "site.home_page_id", en_home_id, "general")
    print(f"  [ok] Paired EN '/' & JA '/ja/' home pages (group={home_group_id[:8]}...)")

    # 3. Pair EN & JA /download pages (`template = "page-download"`)
    en_dl = conn.execute(
        "SELECT id, translation_group_id FROM posts WHERE slug = 'download' AND post_type = 'page' AND locale = 'en' LIMIT 1"
    ).fetchone()
    dl_group_id = (
        en_dl[1]
        if (en_dl and en_dl[1])
        else str(uuid.uuid4())
    )
    upsert_localized_page(
        conn,
        slug="download",
        locale="en",
        title=f"Download TypeDock v{version}",
        excerpt="Pick the right TypeDock archive for shared hosting (FastCGI/CGI zip), Linux/FreeBSD VPS, Docker, or macOS/Windows local trials.",
        template="page-download",
        translation_group_id=dl_group_id,
        seo_title=f"Download TypeDock v{version} — Shared Hosting, VPS, Docker & Local",
        meta_description=f"Download TypeDock v{version} for shared hosting (FastCGI/CGI zip), Linux/FreeBSD VPS, Docker, or macOS/Windows local trials — with quick install steps and signature verification.",
        author_id=author_id,
    )
    upsert_localized_page(
        conn,
        slug="download",
        locale="ja",
        title=f"TypeDock v{version} をダウンロード",
        excerpt="共用サーバー（FastCGI/CGI版 zip）・VPS・Docker・手元PC（macOS/Windows）の環境別に最適なパッケージと導入手順を案内します。",
        template="page-download",
        translation_group_id=dl_group_id,
        seo_title=f"TypeDock v{version} ダウンロード — 共用サーバー・VPS・Docker・ローカル",
        meta_description=f"TypeDock v{version} の環境別ダウンロード。共用サーバー向けFastCGI版zip（エックスサーバー等）、Linux/FreeBSD VPS、Docker、macOS/Windowsローカル試用まで手順つきで案内します。",
        author_id=author_id,
    )
    print(f"  [ok] Paired EN '/download' & JA '/ja/download' pages (template=page-download)")

    # 4. Update EN & JA header/footer menus
    upsert_menu(
        conn,
        "Header Navigation",
        "header",
        "en",
        [
            ("Docs", "/docs"),
            ("Blog", "/blog"),
            ("Search", "/search"),
            ("GitHub", GITHUB_URL),
        ],
    )
    upsert_menu(
        conn,
        "Footer Navigation",
        "footer",
        "en",
        [
            ("Download", "/download"),
            ("Docs", "/docs"),
            ("Blog", "/blog"),
            ("Search", "/search"),
            ("GitHub", GITHUB_URL),
            ("Releases", RELEASES_URL),
            ("日本語ガイド", JA_GUIDE_URL),
            ("RSS", "/feed"),
        ],
    )
    upsert_menu(
        conn,
        "ヘッダーナビゲーション",
        "header",
        "ja",
        [
            ("ドキュメント", "/docs"),
            ("日本語活用ガイド", JA_GUIDE_URL),
            ("ブログ", "/blog"),
            ("検索", "/search"),
            ("GitHub", GITHUB_URL),
        ],
    )
    upsert_menu(
        conn,
        "フッターナビゲーション",
        "footer",
        "ja",
        [
            ("ダウンロード", "/download"),
            ("ドキュメント", "/docs"),
            ("日本語活用ガイド", JA_GUIDE_URL),
            ("ブログ", "/blog"),
            ("検索", "/search"),
            ("GitHub", GITHUB_URL),
            ("リリース一覧", RELEASES_URL),
            ("RSS", "/feed"),
        ],
    )
    print("  [ok] Updated EN & JA header/footer navigation menus")

    # 5. Clean up stale theme settings (e.g. legacy v0.2/v0.3 hero.status_label) & pin latest_version
    ts_row = conn.execute(
        "SELECT value FROM site_options WHERE key_name = 'theme.settings.typedock-official' LIMIT 1"
    ).fetchone()
    theme_settings: dict = {}
    if ts_row and ts_row[0]:
        try:
            loaded = json.loads(ts_row[0])
            if isinstance(loaded, dict):
                theme_settings = loaded
        except json.JSONDecodeError:
            theme_settings = {}

    releases_cfg = theme_settings.get("releases")
    if not isinstance(releases_cfg, dict):
        releases_cfg = {}
    releases_cfg["latest_version"] = version
    theme_settings["releases"] = releases_cfg

    links_cfg = theme_settings.get("links")
    if not isinstance(links_cfg, dict):
        links_cfg = {}
    links_cfg["download_url"] = "/download"
    links_cfg["docs_url"] = "/docs"
    links_cfg["github_url"] = GITHUB_URL
    links_cfg["releases_url"] = RELEASES_URL
    links_cfg["ja_guide_url"] = JA_GUIDE_URL
    theme_settings["links"] = links_cfg

    hero_cfg = theme_settings.get("hero")
    if isinstance(hero_cfg, dict) and "status_label" in hero_cfg:
        hero_cfg.pop("status_label", None)

    upsert_option(conn, "theme.settings.typedock-official", theme_settings, "theme")
    print(f"  [ok] Synced theme.settings.typedock-official (latest_version={version})")

    # 6. Ensure mounted docs External Source is searchable in v0.7.0 Federated Search
    cur = conn.execute(
        "UPDATE external_sources SET searchable = 1, updated_at = ? WHERE slug = 'docs' AND COALESCE(mount_path, '') <> ''",
        (ts,),
    )
    if cur.rowcount:
        print("  [ok] Enabled federated search on External Source 'docs'")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Idempotently upgrade typedock.com SQLite DB for v0.7.0 renewal (EN/JA locales, /download, menus, federated search)."
    )
    parser.add_argument("--db", required=True, help="Path to TypeDock SQLite database")
    parser.add_argument(
        "--version",
        default=DEFAULT_VERSION,
        help=f"Latest TypeDock version without leading v (default: {DEFAULT_VERSION})",
    )
    args = parser.parse_args()

    db_path = Path(args.db)
    if not db_path.exists():
        print(f"Error: database not found: {db_path}", file=sys.stderr)
        return 1

    print(f"Upgrading typedock.com database for v{args.version}: {db_path}")
    conn = sqlite3.connect(str(db_path))
    try:
        upgrade_to_v0_7(conn, version=args.version.lstrip("v"))
        conn.commit()
    finally:
        conn.close()
    print("Done. Restart TypeDock (systemctl restart typedock) to flush site/menu caches.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
