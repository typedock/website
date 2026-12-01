#!/usr/bin/env python3
"""
Sync public documentation from github.com/typedock/typedock (main branch, docs/)
into TypeDock's hierarchical static pages (/docs and /docs/<section>/<slug>).

Supports fetching directly from GitHub Raw API with automatic fallback to a
local checkout (e.g. ../typedock-go/docs) for offline development.
"""

import argparse
import os
import re
import sqlite3
import sys
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

DOCS_MANIFEST = [
    {
        "rel_path": "getting-started/deployment.md",
        "slug": "docs/getting-started/deployment",
        "section": "Getting Started",
        "title": "Getting Started & Deployment",
        "excerpt": "Deploy TypeDock via zero-touch Docker, standalone HTTP binary, or Apache FastCGI on Linux and FreeBSD shared hosting.",
    },
    {
        "rel_path": "getting-started/configuration.md",
        "slug": "docs/getting-started/configuration",
        "section": "Getting Started",
        "title": "Configuration & Environment Variables",
        "excerpt": "Complete reference for config.json, environment variable precedence, headless bootstrap, and SQLite/MySQL/PostgreSQL/libSQL drivers.",
    },
    {
        "rel_path": "architecture/security.md",
        "slug": "docs/architecture/security",
        "section": "Architecture",
        "title": "Security Architecture",
        "excerpt": "How TypeDock minimizes attack surface in the AI era: static Go binary, declarative code-free themes, goja JS sandbox, and Tiptap 3 AST.",
    },
    {
        "rel_path": "themes/guide.md",
        "slug": "docs/themes/guide",
        "section": "Themes",
        "title": "Theme Development Guide",
        "excerpt": "Build declarative Pongo2 themes with theme.json settings, automatic --td-* CSS variables, menus, and composable slots.",
    },
    {
        "rel_path": "plugins/guide.md",
        "slug": "docs/plugins/guide",
        "section": "Plugins",
        "title": "Plugin Development Guide",
        "excerpt": "Understand TypeDock's two-tier plugin architecture: native Go core modules and drop-in goja sandboxed JS plugins.",
    },
    {
        "rel_path": "plugins/mail-provider.md",
        "slug": "docs/plugins/mail-provider",
        "section": "Plugins",
        "title": "Mail Provider Plugin Specification",
        "excerpt": "Implement provides: [\"mail\"] to route outbound email through Brevo, Resend, Postmark, SendGrid, or Mailjet without recompiling Go.",
    },
    {
        "rel_path": "ai/agent-guide.md",
        "slug": "docs/ai/agent-guide",
        "section": "AI Agent Guide",
        "title": "AI Agent Authoring Guide",
        "excerpt": "Explicit contract and hard rules for AI coding agents scaffolding custom TypeDock themes and sandboxed plugins.",
    },
]

DOCS_INDEX_BODY = """TypeDock ships with focused, repository-first documentation covering deployment, security architecture, declarative Pongo2 themes, sandboxed JavaScript plugins, and AI coding agent authoring contracts.

All guides below are synced directly from [`typedock/typedock`](https://github.com/typedock/typedock/tree/main/docs) (`main` branch, `docs/`). You can also inspect the live GitHub External Sources under `/sources/docs-getting-started`, `/sources/docs-architecture`, `/sources/docs-themes`, `/sources/docs-plugins`, and `/sources/docs-ai`."""


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def fetch_github_doc(repo: str, branch: str, rel_path: str, token: str = "") -> str:
    url = f"https://raw.githubusercontent.com/{repo}/{branch}/docs/{rel_path}"
    req = urllib.request.Request(url, headers={"User-Agent": "TypeDock-Website-Sync/1.0"})
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.read().decode("utf-8")


def load_doc_markdown(repo: str, branch: str, rel_path: str, local_docs: Path | None, prefer_local: bool, token: str) -> tuple[str, str]:
    local_file = (local_docs / rel_path) if local_docs else None
    if prefer_local and local_file and local_file.is_file():
        return local_file.read_text(encoding="utf-8"), f"local:{local_file}"

    try:
        return fetch_github_doc(repo, branch, rel_path, token), f"github:{repo}@{branch}/docs/{rel_path}"
    except Exception as exc:
        if local_file and local_file.is_file():
            print(f"  [fallback] GitHub fetch failed for {rel_path} ({exc}); using {local_file}", file=sys.stderr)
            return local_file.read_text(encoding="utf-8"), f"local:{local_file}"
        raise


def preprocess_doc_markdown(md: str, rel_path: str) -> tuple[str | None, str]:
    """Extract leading H1 (if present), remove it so page.html renders a single H1, and rewrite relative .md links."""
    lines = md.replace("\r\n", "\n").split("\n")
    extracted_title = None
    if lines and lines[0].startswith("# "):
        extracted_title = lines[0][2:].strip()
        lines = lines[1:]
        while lines and lines[0].strip() == "":
            lines = lines[1:]
    body = "\n".join(lines).strip()

    # Rewrite relative .md links inside the same docs section (e.g. mail-provider.md -> /docs/plugins/mail-provider)
    section_dir = str(Path(rel_path).parent)
    def rewrite_link(match: re.Match) -> str:
        label, target = match.group(1), match.group(2)
        if target.startswith(("http://", "https://", "/", "#")):
            return match.group(0)
        if target.endswith(".md"):
            resolved = os.path.normpath(os.path.join(section_dir, target))
            resolved_slug = resolved[:-3].replace("\\", "/")
            return f"[{label}](/docs/{resolved_slug})"
        return match.group(0)

    body = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", rewrite_link, body)
    return extracted_title, body


def upsert_page(conn: sqlite3.Connection, slug: str, title: str, body_markdown: str, excerpt: str, parent_id: str | None, author_id: str | None) -> str:
    ts = now_utc()
    row = conn.execute(
        "SELECT id FROM posts WHERE slug = ? AND post_type = 'page' LIMIT 1",
        (slug,),
    ).fetchone()
    if row:
        page_id = row[0]
        conn.execute(
            """
            UPDATE posts
            SET title = ?, body = '', body_markdown = ?, excerpt = ?, status = 'published',
                parent_id = ?, locale = 'en', updated_at = ?
            WHERE id = ?
            """,
            (title, body_markdown, excerpt, parent_id, ts, page_id),
        )
    else:
        page_id = str(uuid.uuid4())
        conn.execute(
            """
            INSERT INTO posts (id, slug, title, body, body_markdown, excerpt, post_type, status, author_id, parent_id, locale, published_at, created_at, updated_at)
            VALUES (?, ?, ?, '', ?, ?, 'page', 'published', ?, ?, 'en', ?, ?, ?)
            """,
            (page_id, slug, title, body_markdown, excerpt, author_id, parent_id, ts, ts, ts),
        )
    return page_id


def sync_docs(db_path: Path, repo: str = "typedock/typedock", branch: str = "main", local_docs: Path | None = None, prefer_local: bool = False) -> int:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    conn = sqlite3.connect(str(db_path))
    try:
        author_row = conn.execute("SELECT id FROM users ORDER BY created_at ASC LIMIT 1").fetchone()
        author_id = author_row[0] if author_row else None

        docs_root_id = upsert_page(
            conn,
            slug="docs",
            title="Documentation",
            body_markdown=DOCS_INDEX_BODY,
            excerpt="Official guides for deploying, securing, theming, and extending TypeDock (Go v0.2).",
            parent_id=None,
            author_id=author_id,
        )
        print(f"  [ok] /docs (hub page)")

        synced = 0
        for item in DOCS_MANIFEST:
            raw_md, origin = load_doc_markdown(repo, branch, item["rel_path"], local_docs, prefer_local, token)
            h1, body_md = preprocess_doc_markdown(raw_md, item["rel_path"])
            title = h1 or item["title"]
            upsert_page(
                conn,
                slug=item["slug"],
                title=title,
                body_markdown=body_md,
                excerpt=item["excerpt"],
                parent_id=docs_root_id,
                author_id=author_id,
            )
            print(f"  [ok] /{item['slug']} <- {origin}")
            synced += 1

        conn.commit()
        return synced
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync typedock/typedock docs/ into TypeDock SQLite pages.")
    parser.add_argument("--db", required=True, help="Path to TypeDock SQLite database (e.g. .runtime/storage/cms.db)")
    parser.add_argument("--repo", default="typedock/typedock", help="GitHub repository (owner/repo)")
    parser.add_argument("--branch", default="main", help="GitHub branch name")
    parser.add_argument("--local-docs", default="", help="Optional local fallback path to typedock/docs")
    parser.add_argument("--prefer-local", action="store_true", help="Read from --local-docs before GitHub")
    args = parser.parse_args()

    local_path = Path(args.local_docs) if args.local_docs else None
    count = sync_docs(Path(args.db), args.repo, args.branch, local_path, args.prefer_local)
    print(f"Synced {count} documentation pages + /docs index.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
