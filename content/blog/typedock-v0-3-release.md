---
title: "TypeDock v0.3.0: Cross-Origin Embeds, External Source v2 & Live GitHub Docs on typedock.com"
slug: "typedock-v0-3-release"
date: "2026-12-06T00:00:00Z"
author: "TypeDock Team"
category: "Release"
tags: ["TypeDock", "Go", "Release", "External Source", "Embeds"]
excerpt: "TypeDock v0.3.0 introduces theme-independent cross-origin embeds, External Source v2 with flexible mount_path routing and plugin-based providers, plus v0.2.5–v0.2.6 security, performance, and SEO upgrades — and typedock.com/docs now runs live on External Source v2."
---

**TypeDock v0.3.0** is out today — bringing two major platform capabilities (**Cross-Origin Embeds** and **External Source v2**) on top of the security, SEO, and performance hardening shipped in `v0.2.5` and `v0.2.6`.

Even better: **our own [Documentation Hub](/docs) on `typedock.com` has migrated directly onto External Source v2** using the new bundled `github-docs` plugin.

## External Source v2: Flexible `mount_path` Routing & Plugin Providers

Previously, External Sources were fixed under `/sources/{slug}` and limited to flat single-directory fetches. In `v0.3.0`, External Sources become a first-class publishing layer:

- **Arbitrary `mount_path` routing**: Mount any External Source directly at `/docs`, `/changelog`, `/videos`, or any clean path — with longest-prefix matching and exact-match static page precedence when you want a custom landing page.
- **Plugin-based Source Providers**: Drop-in `goja` JS plugins (and native Go modules) can register custom providers via `ctx.registerSourceProvider(key, spec)` with `api.fetch`, `api.renderMarkdown`, `api.publicURL`, and schema-driven Admin UI forms.
- **Bundled `github-docs` plugin**: Recursively loads nested Markdown hierarchies in a single GitHub Trees API request, rewrites relative `.md` links relative to `mount_path`, exposes raw `.md` endpoints (`/docs/<section>/<slug>.md`), and populates `/sitemap-sources.xml`.
- **Scale modes & instant webhook revalidation**: Supports both `collection` (small/medium catalogs with auto-grouped archives and prev/next navigation) and `query` (large paginated APIs) modes, periodic background warming, and `POST /api/v1/sources/{slug}/revalidate?warm=1` for instant GitHub Actions cache refreshes.

Starting today, `typedock.com/docs` no longer needs a database sync script — it renders `typedock/typedock/docs/` live from GitHub through a single External Source mounted at `/docs`, complete with grouped navigation, previous/next links, raw `.md` output, and right-hand table of contents.

## Cross-Origin Embeds (Phase 1)

Agencies often manage one central CMS (news, announcements, or product updates) and need to embed feeds into external static sites, SaaS marketing pages, or partner portals without building custom API clients.

`v0.3.0` ships built-in **Cross-Origin Embeds** under **Admin -> Embeds**:

- **Theme-independent templates**: Bundled `embeds/text-list/` and `embeds/card-grid/` templates keep embedded widgets styled cleanly regardless of your active site theme.
- **One-click snippet & dynamic CSP**: Drop `<script src=".../embeds/typedock-embed.js">` onto an allowed origin; TypeDock serves an auto-sizing iframe with strict `CSP: frame-ancestors` enforcement, 4-layer CSS cascade with sanitized custom CSS, and L1+L2 `ETag`/`304` caching that automatically purges when content changes.

## What Also Landed in v0.2.5 & v0.2.6

- **FAQPage JSON-LD & inline tag picker (`v0.2.5`)**: `faq_item` blocks automatically emit merged `FAQPage` structured data with a per-block toggle, and the post editor gained an inline tag creation combobox plus improved code-block conversion.
- **Bundled plugin auto-sync (`v0.2.5`)**: The self-updater now installs missing official plugins and atomically upgrades version-newer bundled plugins with rollback support.
- **Security & performance hardening (`v0.2.6`)**: Added pooled Gzip compression, immutable caching for versioned static assets, 10 composite DB performance indexes, option/theme in-memory caches, DB-backed 2FA brute-force lockout, lexical SQL validation for plugin `ScopedDB`, and Admin favicon management.

## Upgrading to v0.3.0

Because `v0.3.0` adds the new `embeds/` directory (self-updater syncing for `embeds/` is scheduled for `v0.3.1+`), extract the `v0.3.0` release archive from [GitHub Releases](https://github.com/typedock/typedock/releases), run `typedock -cli migrate`, and enable `github-docs` under **Admin -> Plugins** if you use GitHub Docs External Sources.
