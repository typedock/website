#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TYPEDOCK_GO_DIR="${TYPEDOCK_GO_DIR:-${ROOT_DIR}/../typedock-go}"
RUNTIME_DIR="${ROOT_DIR}/.runtime"
PORT="${TYPEDOCK_PORT:-8080}"
APP_URL="${APP_URL:-http://127.0.0.1:${PORT}}"

mkdir -p "${RUNTIME_DIR}/storage/backups" \
         "${RUNTIME_DIR}/storage/cache" \
         "${RUNTIME_DIR}/storage/logs" \
         "${RUNTIME_DIR}/storage/sessions" \
         "${RUNTIME_DIR}/public/uploads" \
         "${RUNTIME_DIR}/themes"

if [[ ! -x "${RUNTIME_DIR}/typedock" ]]; then
  if [[ -d "${TYPEDOCK_GO_DIR}" ]]; then
    echo "Building TypeDock Go binary from ${TYPEDOCK_GO_DIR}..."
    (cd "${TYPEDOCK_GO_DIR}" && CGO_ENABLED=0 go build -trimpath -ldflags="-s -w -X github.com/typedock/typedock/internal/core.Version=v0.3.0" -o "${RUNTIME_DIR}/typedock" .)
  else
    echo "Error: ${RUNTIME_DIR}/typedock not found and TYPEDOCK_GO_DIR (${TYPEDOCK_GO_DIR}) does not exist." >&2
    echo "Download a release binary from https://github.com/typedock/typedock/releases into ${RUNTIME_DIR}/typedock or set TYPEDOCK_GO_DIR." >&2
    exit 1
  fi
fi

# Link core runtime assets (public/admin, themes/default, embeds, plugins)
if [[ -d "${TYPEDOCK_GO_DIR}" ]]; then
  ln -sfn "${TYPEDOCK_GO_DIR}/public/admin" "${RUNTIME_DIR}/public/admin"
  ln -sfn "${TYPEDOCK_GO_DIR}/themes/default" "${RUNTIME_DIR}/themes/default"
  if [[ -d "${TYPEDOCK_GO_DIR}/embeds" ]]; then
    ln -sfn "${TYPEDOCK_GO_DIR}/embeds" "${RUNTIME_DIR}/embeds"
  fi
  if [[ -d "${TYPEDOCK_GO_DIR}/plugins" ]]; then
    # Symlink the plugins directory itself (not individual plugin subdirs) because
    # Go's os.ReadDir checks DirEntry.IsDir(), which is false for symlinked subdirs.
    rm -rf "${RUNTIME_DIR}/plugins"
    ln -sfn "${TYPEDOCK_GO_DIR}/plugins" "${RUNTIME_DIR}/plugins"
  fi
else
  mkdir -p "${RUNTIME_DIR}/plugins"
fi

# Link our custom official theme directly so mtime hot-reload works seamlessly
ln -sfn "${ROOT_DIR}/themes/typedock-official" "${RUNTIME_DIR}/themes/typedock-official"

export APP_ENV="${APP_ENV:-development}"
export APP_URL="${APP_URL}"
export DB_DRIVER="${DB_DRIVER:-sqlite}"
export TYPEDOCK_HTTP_ADDR=":${PORT}"
export TYPEDOCK_SITE_NAME="${TYPEDOCK_SITE_NAME:-TypeDock}"
export TYPEDOCK_SITE_DESCRIPTION="${TYPEDOCK_SITE_DESCRIPTION:-Single-binary Go CMS for shared hosting and Docker — AI-made declarative themes, sandboxed plugins, and minimal-maintenance security.}"
export TYPEDOCK_SITE_LANGUAGE="en"
export TYPEDOCK_ADMIN_LOCALE="auto"
export TYPEDOCK_THEME="typedock-official"
export TYPEDOCK_POSTS_SLUG="blog"
export TYPEDOCK_POSTS_LABEL="Blog"
export TYPEDOCK_ADMIN_NAME="${TYPEDOCK_ADMIN_NAME:-TypeDock Team}"
export TYPEDOCK_ADMIN_EMAIL="${TYPEDOCK_ADMIN_EMAIL:-admin@typedock.com}"
export TYPEDOCK_ADMIN_PASSWORD="${TYPEDOCK_ADMIN_PASSWORD:-typedock-dev-admin}"
export TYPEDOCK_SEED_DEMO="false"

# Ensure DB schema + initial admin user exist via TypeDock's native CLI/bootstrap
if [[ ! -f "${RUNTIME_DIR}/storage/cms.db" ]]; then
  echo "Initializing SQLite database and admin user..."
  "${RUNTIME_DIR}/typedock" -root "${RUNTIME_DIR}" -cli migrate
  "${RUNTIME_DIR}/typedock" -root "${RUNTIME_DIR}" -cli seed -email "${TYPEDOCK_ADMIN_EMAIL}" -password "${TYPEDOCK_ADMIN_PASSWORD}" -demo=false
else
  "${RUNTIME_DIR}/typedock" -root "${RUNTIME_DIR}" -cli migrate
fi

# Seed typedock.com options, menus, External Source v2 (/docs via github-docs), and blog posts
python3 "${ROOT_DIR}/scripts/seed-site.py" --db "${RUNTIME_DIR}/storage/cms.db"

echo "Starting TypeDock website at ${APP_URL} ..."
exec "${RUNTIME_DIR}/typedock" -root "${RUNTIME_DIR}" -http ":${PORT}"
