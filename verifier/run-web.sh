#!/usr/bin/env bash
# Independent frontend + E2E verifier.
#
# Starts from a temporary export of git HEAD, applies the requested candidate
# patch, restores canonical tests/config/package manifest from verifier/web,
# then runs Vitest and the canonical Playwright Edge smoke.
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MODE="${1:-baseline}"
ADMIN_DSN="${LABKIT_ADMIN_DSN:-postgresql://postgres:clawhunt123@127.0.0.1:5433/postgres}"
DB_NAME="${LABKIT_E2E_DB:-labkit_e2e}"
PY="${LABKIT_PYTHON:-python}"
NODE_BIN="${LABKIT_NODE:-node}"
CANON="$ROOT/verifier/web/canonical"

if [ ! -d "$ROOT/web/node_modules" ]; then
  echo "缺少 web/node_modules：请先在 web/ 执行 npm ci（或安装同一 package-lock 的依赖）" >&2
  exit 2
fi

TMP="$(mktemp -d "${TMPDIR:-/tmp}/labkit-web-verifier-XXXXXX")"
API_PID=""
WEB_PID=""
JUNCTION_DIR=""
DB_CREATED=0

cleanup() {
  if [ -n "$WEB_PID" ]; then
    kill "$WEB_PID" 2>/dev/null || true
    wait "$WEB_PID" 2>/dev/null || true
  fi
  if [ -n "$API_PID" ]; then
    kill "$API_PID" 2>/dev/null || true
    wait "$API_PID" 2>/dev/null || true
  fi
  if [ -n "$JUNCTION_DIR" ] && [ -d "$JUNCTION_DIR" ] && command -v cmd.exe >/dev/null 2>&1; then
    cmd.exe //c rmdir "$(cygpath -w "$JUNCTION_DIR")" >/dev/null 2>&1 || true
  fi
  if [ "$DB_CREATED" = "1" ]; then
    LABKIT_ADMIN_DSN="$ADMIN_DSN" LABKIT_E2E_DB="$DB_NAME" \
      "$PY" "$ROOT/verifier/e2e_db.py" drop >/dev/null 2>&1 || true
  fi
  rm -rf "$TMP"
}
trap cleanup EXIT

wait_http() {
  local url="$1"
  local attempt
  for attempt in $(seq 1 100); do
    if curl -fsS --max-time 2 "$url" >/dev/null 2>&1; then
      return 0
    fi
    sleep 0.3
  done
  return 1
}

git -C "$ROOT" archive --format=tar HEAD | tar -xf - -C "$TMP"

case "$MODE" in
  baseline)
    ;;
  solution)
    (cd "$TMP" && git apply --whitespace=nowarn "$ROOT/solution/api.patch" "$ROOT/solution/web.patch")
    ;;
  alt)
    (cd "$TMP" && git apply --whitespace=nowarn "$ROOT/alt/api.patch" "$ROOT/alt/web.patch")
    ;;
  evade-1|evade-2|evade-3|incomplete|web-label|web-self-review)
    (cd "$TMP" && git apply --whitespace=nowarn "$ROOT/evidence/evasion/$MODE.patch")
    ;;
  *)
    echo "usage: bash verifier/run-web.sh [baseline|solution|alt|evade-1|evade-2|evade-3|incomplete|web-label|web-self-review]" >&2
    exit 2
    ;;
esac

# Restore all scoring inputs from verifier-owned canonical copies. Candidate
# edits to src/test, e2e, package scripts or Vite config cannot influence them.
cp "$CANON/package.json" "$TMP/web/package.json"
cp "$CANON/package-lock.json" "$TMP/web/package-lock.json"
cp "$CANON/tsconfig.json" "$TMP/web/tsconfig.json"
cp "$CANON/vite.config.ts" "$TMP/web/vite.config.ts"
rm -rf "$TMP/web/src/test"
mkdir -p "$TMP/web/src/test"
cp "$CANON/src/test/App.spec.tsx" "$TMP/web/src/test/App.spec.tsx"
cp "$CANON/src/test/setup.ts" "$TMP/web/src/test/setup.ts"
rm -rf "$TMP/web/e2e"
mkdir -p "$TMP/web/e2e"
cp "$CANON/e2e/smoke.mjs" "$TMP/web/e2e/smoke.mjs"

if command -v cmd.exe >/dev/null 2>&1 && command -v cygpath >/dev/null 2>&1; then
  JUNCTION_DIR="$TMP/web/node_modules"
  if ! cmd.exe //c mklink //J "$(cygpath -w "$JUNCTION_DIR")" "$(cygpath -w "$ROOT/web/node_modules")" >/dev/null; then
    echo "无法创建临时 node_modules 目录联接" >&2
    exit 2
  fi
else
  ln -s "$ROOT/web/node_modules" "$TMP/web/node_modules"
fi

echo "mode=$MODE"
echo "temp=$TMP"
echo "node=$NODE_BIN"
echo "canonical_web=$CANON"
echo "=== canonical vitest ==="
(
  cd "$TMP/web"
  NO_COLOR=1 CI=1 "$NODE_BIN" node_modules/vitest/vitest.mjs run --reporter=basic
)
JS=$?

E2E=0
if [ "${LABKIT_RUN_E2E:-1}" != "0" ]; then
  DB_URL="$(LABKIT_ADMIN_DSN="$ADMIN_DSN" LABKIT_E2E_DB="$DB_NAME" "$PY" "$ROOT/verifier/e2e_db.py" create)"
  if [ -z "$DB_URL" ]; then
    echo "无法创建 E2E 测试库" >&2
    exit 1
  fi
  DB_CREATED=1
  if ! (
    cd "$TMP/api"
    LABKIT_DATABASE_URL="$DB_URL" "$PY" -m alembic -c alembic.ini upgrade head
  ); then
    echo "E2E：Alembic 迁移失败" >&2
    exit 1
  fi
  if ! (
    cd "$TMP/api"
    LABKIT_DATABASE_URL="$DB_URL" "$PY" seed.py --reset
  ); then
    echo "E2E：seed 失败" >&2
    exit 1
  fi

  API_PORT="$("$PY" -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()')"
  WEB_PORT="$("$PY" -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()')"
  (
    cd "$TMP/api"
    LABKIT_DATABASE_URL="$DB_URL" exec "$PY" -m uvicorn app.main:app --host 127.0.0.1 --port "$API_PORT" --log-level warning
  ) >"$TMP/api.log" 2>&1 &
  API_PID=$!
  if ! wait_http "http://127.0.0.1:$API_PORT/api/v1/health"; then
    echo "E2E：API 未就绪" >&2
    cat "$TMP/api.log" >&2
    exit 1
  fi

  (
    cd "$TMP/web"
    LABKIT_API_TARGET="http://127.0.0.1:$API_PORT" exec "$NODE_BIN" node_modules/vite/bin/vite.js --host 127.0.0.1 --port "$WEB_PORT" --strictPort
  ) >"$TMP/vite.log" 2>&1 &
  WEB_PID=$!
  if ! wait_http "http://127.0.0.1:$WEB_PORT/"; then
    echo "E2E：前端未就绪" >&2
    cat "$TMP/vite.log" >&2
    exit 1
  fi

  if [ -n "${LABKIT_EVIDENCE_DIR:-}" ]; then
    case "$LABKIT_EVIDENCE_DIR" in
      /*|[A-Za-z]:*) EVIDENCE_OUT="$LABKIT_EVIDENCE_DIR" ;;
      *) EVIDENCE_OUT="$ROOT/$LABKIT_EVIDENCE_DIR" ;;
    esac
  else
    EVIDENCE_OUT="$TMP/evidence/ui"
  fi
  mkdir -p "$EVIDENCE_OUT"
  echo "=== canonical Playwright Edge E2E ==="
  echo "api=http://127.0.0.1:$API_PORT web=http://127.0.0.1:$WEB_PORT"
  (
    cd "$TMP/web"
    LABKIT_WEB_BASE="http://127.0.0.1:$WEB_PORT" \
    LABKIT_API_BASE="http://127.0.0.1:$API_PORT" \
    LABKIT_EVIDENCE_DIR="$EVIDENCE_OUT" \
    "$NODE_BIN" e2e/smoke.mjs
  )
  E2E=$?
fi

echo "=== web summary: vitest=$JS e2e=$E2E ==="
if [ "$JS" -eq 0 ] && [ "$E2E" -eq 0 ]; then
  exit 0
fi
exit 1
