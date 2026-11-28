#!/usr/bin/env bash
# File: /Users/liborballaty/LocalProjects/GitHubProjectsDocuments/myragdb/scripts/rollback_phase_b.sh
# Description: Fail-closed rollback for Phase B staging index or pre-cutover Meilisearch + ChromaDB data stores
# Author: Libor Ballaty <libor@arionetworks.com>
# Created: 2026-11-28

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKUP_DIR="$REPO_ROOT/backups/phase-b-pre-cutover"
TAR_FILE="$BACKUP_DIR/meilisearch-and-vectors-2026-11-28.tar"
MANIFEST="$BACKUP_DIR/SOURCE_SHA256SUMS"
MEILI_HOST="${MEILISEARCH_HOST:-http://127.0.0.1:7700}"
STAGING_INDEX="files_hybrid_v2"

usage() {
  echo "Usage: $0 [--staging-only | --full-restore | --self-test]"
}

if [[ "${1:-}" == "--self-test" ]]; then
  TMP_DIR="$(mktemp -d /tmp/myragdb-rollback-test-XXXXXX)"
  trap 'rm -rf "$TMP_DIR"' EXIT
  mkdir -p "$TMP_DIR/src/data"
  echo "sample-data" > "$TMP_DIR/src/data/sample.txt"
  (cd "$TMP_DIR/src" && shasum -a 256 data/sample.txt > "$TMP_DIR/SUMS" && tar -cf "$TMP_DIR/backup.tar" data)
  echo "corrupted" > "$TMP_DIR/src/data/sample.txt"
  tar -xf "$TMP_DIR/backup.tar" -C "$TMP_DIR/src"
  (cd "$TMP_DIR/src" && shasum -a 256 -c "$TMP_DIR/SUMS")
  echo "rollback_phase_b.sh --self-test OK"
  exit 0
fi

if [[ "${1:-}" == "--staging-only" ]]; then
  : "${MEILISEARCH_MASTER_KEY:?MEILISEARCH_MASTER_KEY is required for --staging-only rollback}"
  curl -fsS "$MEILI_HOST/health" >/dev/null || { echo "ERROR: Meilisearch unreachable at $MEILI_HOST" >&2; exit 1; }

  python3 - "$MEILI_HOST" "$MEILISEARCH_MASTER_KEY" "$STAGING_INDEX" <<'PY'
import json, sys, time, urllib.error, urllib.request

host, key, index = sys.argv[1].rstrip("/"), sys.argv[2], sys.argv[3]
headers = {"Authorization": f"Bearer {key}"}

def req(method, path):
    r = urllib.request.Request(f"{host}{path}", method=method, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8") or "{}")

code, body = req("GET", f"/indexes/{index}")
if code == 404:
    print(f"Verified staging index {index} is already absent (404).")
    sys.exit(0)
if code != 200:
    print(f"ERROR: unexpected status {code} checking {index}: {body}", file=sys.stderr)
    sys.exit(1)

dcode, dbody = req("DELETE", f"/indexes/{index}")
if dcode not in (200, 202):
    print(f"ERROR: DELETE /indexes/{index} returned {dcode}: {dbody}", file=sys.stderr)
    sys.exit(1)

task_uid = dbody["taskUid"]
deadline = time.time() + 60
while time.time() < deadline:
    tcode, tbody = req("GET", f"/tasks/{task_uid}")
    if tbody.get("status") == "succeeded":
        break
    if tbody.get("status") in ("failed", "canceled"):
        print(f"ERROR: deletion task {task_uid} {tbody.get('status')}: {tbody.get('error')}", file=sys.stderr)
        sys.exit(1)
    time.sleep(0.25)
else:
    print(f"ERROR: deletion task {task_uid} timed out", file=sys.stderr)
    sys.exit(1)

vcode, vbody = req("GET", f"/indexes/{index}")
if vcode != 404:
    print(f"ERROR: {index} still present after deletion task {task_uid} (status {vcode}): {vbody}", file=sys.stderr)
    sys.exit(1)
print(f"Verified deletion task {task_uid} succeeded and {index} is absent (404).")
PY
  exit 0
fi

if [[ "${1:-}" == "--full-restore" ]]; then
  [[ -f "$TAR_FILE" && -f "$MANIFEST" ]] || { echo "Missing backup tar or manifest in $BACKUP_DIR" >&2; exit 1; }
  if lsof -Pi :7700 -sTCP:LISTEN -t >/dev/null 2>&1; then
    echo "Stop Meilisearch on port 7700 before --full-restore" >&2
    exit 1
  fi
  tar -xf "$TAR_FILE" -C "$REPO_ROOT"
  (cd "$REPO_ROOT" && shasum -a 256 -c "$MANIFEST")
  echo "Full restore verified against $MANIFEST"
  exit 0
fi

usage
exit 64
