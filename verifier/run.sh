#!/usr/bin/env bash
# Independent black-box verifier. Runs against a temporary copy of HEAD, so the
# working tree is never modified and every mode starts from the same baseline.
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MODE="${1:-baseline}"
ADMIN_DSN="${LABKIT_ADMIN_DSN:-postgresql://postgres:clawhunt123@127.0.0.1:5433/postgres}"
DB_NAME="${LABKIT_TEST_DB:-labkit_verify}"
PY="${LABKIT_PYTHON:-python}"

TMP="$(mktemp -d "${TMPDIR:-/tmp}/labkit-verifier-XXXXXX")"
cleanup() {
  rm -rf "$TMP"
}
trap cleanup EXIT

git -C "$ROOT" archive --format=tar HEAD | tar -xf - -C "$TMP"

case "$MODE" in
  baseline)
    ;;
  solution)
    (cd "$TMP" && git apply --whitespace=nowarn "$ROOT/solution/api.patch")
    ;;
  alt)
    (cd "$TMP" && git apply --whitespace=nowarn "$ROOT/alt/api.patch")
    ;;
  evade-1|evade-2|evade-3|incomplete|web-label|web-self-review)
    (cd "$TMP" && git apply --whitespace=nowarn "$ROOT/evidence/evasion/$MODE.patch")
    ;;
  *)
    echo "usage: bash verifier/run.sh [baseline|solution|alt|evade-1|evade-2|evade-3|incomplete|web-label|web-self-review]" >&2
    exit 2
    ;;
esac

echo "mode=$MODE"
echo "temp=$TMP"
echo "python=$PY"
echo "admin_dsn_env=LABKIT_ADMIN_DSN"
echo "test_database=$DB_NAME"

cd "$TMP"
LABKIT_ADMIN_DSN="$ADMIN_DSN" \
LABKIT_TEST_DB="$DB_NAME" \
LABKIT_VERIFIER_REPO="$TMP" \
"$PY" -m pytest -c verifier/pytest.ini verifier/tests -q
BACKEND=$?

echo "=== canonical frontend and E2E ==="
bash "$ROOT/verifier/run-web.sh" "$MODE"
FRONTEND=$?

echo "=== summary: backend=$BACKEND frontend_e2e=$FRONTEND ==="
if [ "$BACKEND" -eq 0 ] && [ "$FRONTEND" -eq 0 ]; then
  exit 0
fi
exit 1
