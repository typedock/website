#!/usr/bin/env python3
"""
Idempotently configure TypeDock's SQLite database for typedock.com:
- Site options (English, typedock-official theme, /blog archive, favicon, default OGP image)
- Primary header and footer navigation menus
- Home page slot placement (latest_posts)
- Bundled `github-docs` plugin + single External Source v2 mounted at /docs (via migrate-docs-to-external-source.py)
- Release blog posts from content/blog/*.md
"""

import argparse
import json
import re
import sqlite3
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))

import importlib.util


def load_migrate_docs():
    spec = importlib.util.spec_from_file_location(
        "migrate_docs_to_external_source",
        SCRIPT_DIR / "migrate-docs-to-external-source.py",
    )
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod.migrate_docs_to_external_source


def load_upgrade_v0_7():
    spec = importlib.util.spec_from_file_location(
        "upgrade_to_v0_7",
        SCRIPT_DIR / "upgrade-to-v0-7.py",
    )
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod.upgrade_to_v0_7


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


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


def upsert_menu(conn: sqlite3.Connection, name: str, location: str, items: list[tuple[str, str]]) -> None:
    ts = now_utc()
    row = conn.execute("SELECT id FROM menus WHERE location = ? LIMIT 1", (location,)).fetchone()
    if row:
        menu_id = row[0]
        conn.execute("UPDATE menus SET name = ?, updated_at = ? WHERE id = ?", (name, ts, menu_id))
        conn.execute("DELETE FROM menu_items WHERE menu_id = ?", (menu_id,))
    else:
        menu_id = str(uuid.uuid4())
        conn.execute(
            "INSERT INTO menus (id, name, location, locale, created_at, updated_at) VALUES (?, ?, ?, 'en', ?, ?)",
            (menu_id, name, location, ts, ts),
        )
    for idx, (label, url) in enumerate(items):
        conn.execute(
            """
            INSERT INTO menu_items (id, menu_id, label, url, target_type, sort_order, created_at)
            VALUES (?, ?, ?, ?, 'url', ?, ?)
            """,
            (str(uuid.uuid4()), menu_id, label, url, idx, ts),
        )


def upsert_external_sources(conn: sqlite3.Connection) -> None:
    """Configure bundled github-docs plugin and single External Source v2 mounted at /docs."""
    migrate_fn = load_migrate_docs()
    migrate_fn(conn)


def parse_frontmatter(md_text: str) -> tuple[dict, str]:
    text = md_text.replace("\r\n", "\n")
    meta: dict = {}
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end != -1:
            fm_block = text[4:end]
            body = text[end + 5 :].strip()
            for line in fm_block.split("\n"):
                if ":" not in line:
                    continue
                k, v = line.split(":", 1)
                k = k.strip()
                v = v.strip()
                if v.startswith("[") and v.endswith("]"):
                    meta[k] = [x.strip().strip('"').strip("'") for x in v[1:-1].split(",") if x.strip()]
                else:
                    meta[k] = v.strip('"').strip("'")
            return meta, body
    return meta, text.strip()


def markdown_to_tiptap(md: str) -> str:
    """Convert clean Markdown (headings, paragraphs, bullet lists, fenced code blocks, inline marks) into Tiptap 3 JSON AST."""
    lines = md.split("\n")
    content = []
    i = 0

    def parse_inline(text: str) -> list[dict]:
        nodes: list[dict] = []
        pattern = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))")
        pos = 0
        for m in pattern.finditer(text):
            if m.start() > pos:
                nodes.append({"type": "text", "text": text[pos : m.start()]})
            tok = m.group(0)
            if tok.startswith("**") and tok.endswith("**"):
                nodes.append({"type": "text", "marks": [{"type": "bold"}], "text": tok[2:-2]})
            elif tok.startswith("`") and tok.endswith("`"):
                nodes.append({"type": "text", "marks": [{"type": "code"}], "text": tok[1:-1]})
            elif tok.startswith("["):
                lm = re.match(r"\[([^\]]+)\]\(([^)]+)\)", tok)
                if lm:
                    nodes.append({
                        "type": "text",
                        "marks": [{"type": "link", "attrs": {"href": lm.group(2)}}],
                        "text": lm.group(1),
                    })
            pos = m.end()
        if pos < len(text):
            nodes.append({"type": "text", "text": text[pos:]})
        return nodes or [{"type": "text", "text": text}]

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue

        # Fenced code block
        if stripped.startswith("```"):
            lang = stripped[3:].strip()
            code_lines = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1
            content.append({
                "type": "codeBlock",
                "attrs": {"language": lang} if lang else {},
                "content": [{"type": "text", "text": "\n".join(code_lines)}],
            })
            continue

        # Heading
        hm = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if hm:
            content.append({
                "type": "heading",
                "attrs": {"level": len(hm.group(1))},
                "content": parse_inline(hm.group(2).strip()),
            })
            i += 1
            continue

        # Bullet list
        if stripped.startswith("- "):
            list_items = []
            while i < len(lines) and lines[i].strip().startswith("- "):
                item_text = lines[i].strip()[2:].strip()
                list_items.append({
                    "type": "listItem",
                    "content": [{"type": "paragraph", "content": parse_inline(item_text)}],
                })
                i += 1
            content.append({"type": "bulletList", "content": list_items})
            continue

        # Paragraph (collect consecutive non-empty plain lines)
        para_lines = [stripped]
        i += 1
        while i < len(lines):
            nxt = lines[i].strip()
            if not nxt or nxt.startswith(("#", "- ", "```")):
                break
            para_lines.append(nxt)
            i += 1
        content.append({"type": "paragraph", "content": parse_inline(" ".join(para_lines))})

    return json.dumps({"type": "doc", "content": content}, ensure_ascii=False)


def upsert_blog_post(conn: sqlite3.Connection, md_path: Path, author_id: str | None) -> None:
    meta, body_md = parse_frontmatter(md_path.read_text(encoding="utf-8"))
    slug = meta.get("slug") or md_path.stem
    title = meta.get("title") or slug
    excerpt = meta.get("excerpt") or ""
    pub_date = meta.get("date") or now_utc()
    if "T" in pub_date:
        pub_date = pub_date.replace("T", " ").replace("Z", "")
    cat_name = meta.get("category") or "Release"
    tags = meta.get("tags") or []
    tiptap_json = markdown_to_tiptap(body_md)
    ts = now_utc()

    # Upsert category
    cat_slug = re.sub(r"[^a-z0-9]+", "-", cat_name.lower()).strip("-") or "release"
    cat_row = conn.execute("SELECT id FROM categories WHERE slug = ? AND locale = 'en' LIMIT 1", (cat_slug,)).fetchone()
    if cat_row:
        cat_id = cat_row[0]
    else:
        cat_id = str(uuid.uuid4())
        conn.execute(
            "INSERT INTO categories (id, slug, name, description, locale, sort_order, created_at) VALUES (?, ?, ?, ?, 'en', 0, ?)",
            (cat_id, cat_slug, cat_name, "Release announcements and architecture notes", ts),
        )

    # Upsert post
    row = conn.execute("SELECT id FROM posts WHERE slug = ? AND post_type = 'post' LIMIT 1", (slug,)).fetchone()
    if row:
        post_id = row[0]
        conn.execute(
            """
            UPDATE posts
            SET title = ?, body = ?, body_markdown = ?, excerpt = ?, status = 'published',
                published_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (title, tiptap_json, body_md, excerpt, pub_date, ts, post_id),
        )
    else:
        post_id = str(uuid.uuid4())
        has_tg = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'translation_groups' LIMIT 1"
        ).fetchone() is not None
        if has_tg:
            tg_id = str(uuid.uuid4())
            conn.execute("INSERT OR IGNORE INTO translation_groups (id, post_type) VALUES (?, 'post')", (tg_id,))
            conn.execute(
                """
                INSERT INTO posts (id, slug, title, body, body_markdown, excerpt, post_type, status, author_id, locale, translation_group_id, published_at, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, 'post', 'published', ?, 'en', ?, ?, ?, ?)
                """,
                (post_id, slug, title, tiptap_json, body_md, excerpt, author_id, tg_id, pub_date, ts, ts),
            )
        else:
            conn.execute(
                """
                INSERT INTO posts (id, slug, title, body, body_markdown, excerpt, post_type, status, author_id, locale, published_at, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, 'post', 'published', ?, 'en', ?, ?, ?)
                """,
                (post_id, slug, title, tiptap_json, body_md, excerpt, author_id, pub_date, ts, ts),
            )

    conn.execute("INSERT OR IGNORE INTO post_categories (post_id, category_id) VALUES (?, ?)", (post_id, cat_id))

    for tag_name in tags:
        tag_slug = re.sub(r"[^a-z0-9]+", "-", tag_name.lower()).strip("-")
        if not tag_slug:
            continue
        t_row = conn.execute("SELECT id FROM tags WHERE slug = ? AND locale = 'en' LIMIT 1", (tag_slug,)).fetchone()
        if t_row:
            tag_id = t_row[0]
        else:
            tag_id = str(uuid.uuid4())
            conn.execute(
                "INSERT INTO tags (id, slug, name, locale, created_at) VALUES (?, ?, ?, 'en', ?)",
                (tag_id, tag_slug, tag_name, ts),
            )
        conn.execute("INSERT OR IGNORE INTO post_tags (post_id, tag_id) VALUES (?, ?)", (post_id, tag_id))

    print(f"  [ok] /blog/{slug} (Tiptap JSON + .md)")


def seed_blog_only(db_path: Path) -> None:
    conn = sqlite3.connect(str(db_path))
    try:
        author_row = conn.execute("SELECT id FROM users ORDER BY created_at ASC LIMIT 1").fetchone()
        author_id = author_row[0] if author_row else None
        blog_dir = REPO_ROOT / "content" / "blog"
        for md_file in sorted(blog_dir.glob("*.md")):
            upsert_blog_post(conn, md_file, author_id)
        conn.commit()
    finally:
        conn.close()


def seed_site(db_path: Path, local_docs: Path | None, prefer_local: bool) -> None:
    conn = sqlite3.connect(str(db_path))
    try:
        # 1. Site & SEO options
        upsert_option(conn, "site.name", "TypeDock", "general")
        upsert_option(
            conn,
            "site.description",
            "Single-binary Go CMS for shared hosting and Docker — AI-made declarative themes, sandboxed plugins, and minimal-maintenance security.",
            "general",
        )
        upsert_option(conn, "site.language", "en", "general")
        upsert_option(conn, "site.admin_locale", "auto", "general")
        upsert_option(conn, "site.timezone", "UTC", "general")
        upsert_option(conn, "theme.active", "typedock-official", "theme")
        # Create dedicated Home page so SEO/OGP titles on "/" are exact (not "Blog — TypeDock")
        home_row = conn.execute("SELECT id FROM posts WHERE slug = 'home' AND post_type = 'page' LIMIT 1").fetchone()
        ts_home = now_utc()
        if home_row:
            home_id = home_row[0]
            conn.execute(
                "UPDATE posts SET title = 'TypeDock', excerpt = ?, status = 'published', updated_at = ? WHERE id = ?",
                ("TypeDock is an open-source single-binary Go CMS for shared hosting and Docker — declarative themes, sandboxed JS plugins, and minimal-maintenance security.", ts_home, home_id),
            )
        else:
            home_id = str(uuid.uuid4())
            has_tg = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'translation_groups' LIMIT 1"
            ).fetchone() is not None
            if has_tg:
                tg_id = str(uuid.uuid4())
                conn.execute("INSERT OR IGNORE INTO translation_groups (id, post_type) VALUES (?, 'page')", (tg_id,))
                conn.execute(
                    """
                    INSERT INTO posts (id, slug, title, body, body_markdown, excerpt, post_type, status, locale, translation_group_id, published_at, created_at, updated_at)
                    VALUES (?, 'home', 'TypeDock', '', '', ?, 'page', 'published', 'en', ?, ?, ?, ?)
                    """,
                    (home_id, "TypeDock is an open-source single-binary Go CMS for shared hosting and Docker — declarative themes, sandboxed JS plugins, and minimal-maintenance security.", tg_id, ts_home, ts_home, ts_home),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO posts (id, slug, title, body, body_markdown, excerpt, post_type, status, locale, published_at, created_at, updated_at)
                    VALUES (?, 'home', 'TypeDock', '', '', ?, 'page', 'published', 'en', ?, ?, ?)
                    """,
                    (home_id, "TypeDock is an open-source single-binary Go CMS for shared hosting and Docker — declarative themes, sandboxed JS plugins, and minimal-maintenance security.", ts_home, ts_home, ts_home),
                )
        conn.execute(
            """
            INSERT INTO seo_meta (id, target_type, target_id, seo_title, meta_description, canonical_url, created_at, updated_at)
            VALUES (?, 'page', ?, ?, ?, '/', ?, ?)
            ON CONFLICT(target_type, target_id) DO UPDATE SET
                seo_title = excluded.seo_title,
                meta_description = excluded.meta_description,
                canonical_url = excluded.canonical_url,
                updated_at = excluded.updated_at
            """,
            (
                str(uuid.uuid4()),
                home_id,
                "Single-Binary Go CMS for Shared Hosting & AI-Built Themes — TypeDock",
                "TypeDock is an open-source single-binary Go CMS for shared hosting and Docker — declarative themes with zero code execution, sandboxed JS plugins, and minimal-maintenance security.",
                ts_home,
                ts_home,
            ),
        )
        upsert_option(conn, "site.home_mode", "page", "general")
        upsert_option(conn, "site.home_page_id", home_id, "general")
        upsert_option(conn, "site.posts_archive_slug", "blog", "general")
        upsert_option(conn, "site.posts_archive_label", "Blog", "general")
        upsert_option(conn, "site.posts_per_page", 9, "general")
        upsert_option(conn, "site.favicon_url", "/themes/typedock-official/assets/img/favicon.svg", "general")
        upsert_option(conn, "seo.default_og_image", "/themes/typedock-official/assets/img/og-image.png", "seo")
        upsert_option(conn, "seo.default_robots", "index, follow", "seo")

        # 2. Navigation menus
        upsert_menu(
            conn,
            "Header Navigation",
            "header",
            [
                ("Docs", "/docs"),
                ("Blog", "/blog"),
                ("Releases", "https://github.com/typedock/typedock/releases"),
            ],
        )
        upsert_menu(
            conn,
            "Footer Navigation",
            "footer",
            [
                ("Docs", "/docs"),
                ("Blog", "/blog"),
                ("Search", "/search"),
                ("GitHub", "https://github.com/typedock/typedock"),
                ("Releases", "https://github.com/typedock/typedock/releases"),
                ("RSS", "/feed"),
            ],
        )

        # 3. Home slot placement (used if home_mode is switched to static page)
        slot_exists = conn.execute("SELECT COUNT(*) FROM slot_placements WHERE slot_name = 'home_latest'").fetchone()[0]
        if slot_exists == 0:
            conn.execute(
                """
                INSERT INTO slot_placements (id, slot_name, component_type, params, sort_order, created_at)
                VALUES (?, 'home_latest', 'latest_posts', '{"count":3,"title":""}', 0, ?)
                """,
                (str(uuid.uuid4()), now_utc()),
            )

        # 4. External Sources (GitHub Docs)
        upsert_external_sources(conn)

        # 4a. v0.7.0 multilingual locales, paired home/download pages, EN/JA menus, and searchable docs
        upgrade_fn = load_upgrade_v0_7()
        upgrade_fn(conn)

        # 4b. Set author display name cleanly for TypeDock Team
        conn.execute("UPDATE users SET display_name = 'TypeDock Team', name = 'TypeDock Team' WHERE display_name = 'Admin' OR name = 'Admin'")

        # 5. Launch blog post (and remove default demo post if present)
        conn.execute("DELETE FROM posts WHERE slug = 'welcome-to-typedock' AND post_type = 'post'")
        author_row = conn.execute("SELECT id FROM users ORDER BY created_at ASC LIMIT 1").fetchone()
        author_id = author_row[0] if author_row else None
        blog_dir = REPO_ROOT / "content" / "blog"
        for md_file in sorted(blog_dir.glob("*.md")):
            upsert_blog_post(conn, md_file, author_id)

        conn.commit()
    finally:
        conn.close()




def main() -> int:
    parser = argparse.ArgumentParser(description="Seed typedock.com site configuration, docs, external sources, and blog posts.")
    parser.add_argument("--db", required=True, help="Path to TypeDock SQLite database")
    parser.add_argument("--local-docs", default="", help="Optional local fallback path to typedock/docs")
    parser.add_argument("--prefer-local", action="store_true", help="Prefer --local-docs over GitHub Raw API")
    parser.add_argument("--blog-only", action="store_true", help="Sync only content/blog/*.md without touching site options or menus")
    args = parser.parse_args()

    if args.blog_only:
        print(f"Syncing blog posts into TypeDock database: {args.db}")
        seed_blog_only(Path(args.db))
        print("Done.")
        return 0

    local_docs = Path(args.local_docs) if args.local_docs else None
    print(f"Seeding TypeDock website database: {args.db}")
    seed_site(Path(args.db), local_docs, args.prefer_local)
    print("Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
