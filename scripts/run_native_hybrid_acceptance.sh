#!/usr/bin/env bash
# Run a native-hybrid acceptance rehearsal using disposable local stores.
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd -P)"
REGISTRY="$HOME/.ai-dev-dotfiles/registry/port-registry.json"
PYTHON="$REPO_ROOT/venv/bin/python"
MODE="${1:-}"

if [[ "$MODE" == "--self-test" ]]; then
    "$PYTHON" "$SCRIPT_DIR/measure_search_backend_switch.py" self-test
    PORT_POOL="$(jq -er '.portRanges.devTestServers.available // empty' "$REGISTRY")" || {
        echo "Port registry is missing portRanges.devTestServers.available" >&2
        exit 1
    }
    [[ "$PORT_POOL" == *"7001-7199"* ]] || {
        echo "Port registry no longer declares the harness candidate pool 7001-7199" >&2
        exit 1
    }
    echo "acceptance harness self-test passed"
    exit 0
fi
if [[ "$MODE" != "--run-and-measure" ]]; then
    echo "Usage: $0 --self-test | --run-and-measure --queries FILE --min-overlap N --min-mrr N --report FILE" >&2
    exit 2
fi
shift

QUERIES=""
MIN_OVERLAP="0.85"
MIN_MRR="0.90"
REPORT=""
while (($#)); do
    case "$1" in
        --queries) QUERIES="$2"; shift 2 ;;
        --min-overlap) MIN_OVERLAP="$2"; shift 2 ;;
        --min-mrr) MIN_MRR="$2"; shift 2 ;;
        --report) REPORT="$2"; shift 2 ;;
        *) echo "Unknown argument: $1" >&2; exit 2 ;;
    esac
done
if [[ -z "$QUERIES" || -z "$REPORT" ]]; then
    echo "--queries and --report are required" >&2
    exit 2
fi
if [[ ! -f "$QUERIES" ]]; then
    echo "Queries file does not exist relative to the caller: $QUERIES" >&2
    exit 2
fi
QUERIES="$(cd "$(dirname "$QUERIES")" && pwd -P)/$(basename "$QUERIES")"
if [[ ! -x "$PYTHON" || "$(meilisearch --version)" != "meilisearch 1.31.0" ]]; then
    echo "Repository venv and Meilisearch 1.31.0 are required" >&2
    exit 2
fi
PORT_POOL="$(jq -er '.portRanges.devTestServers.available // empty' "$REGISTRY")" || {
    echo "Port registry is missing portRanges.devTestServers.available" >&2
    exit 1
}
[[ "$PORT_POOL" == *"7001-7199"* ]] || {
    echo "Port registry no longer declares the harness candidate pool 7001-7199" >&2
    exit 1
}

select_port() {
    local candidate excluded="${1:-}"
    for candidate in $(seq 7001 7199); do
        [[ "$candidate" == "$excluded" ]] && continue
        jq -e --argjson candidate "$candidate" '[.environments[].services[]?.port] | index($candidate) == null' "$REGISTRY" >/dev/null || continue
        lsof -nP -iTCP:"$candidate" -sTCP:LISTEN >/dev/null 2>&1 && continue
        echo "$candidate"
        return 0
    done
    echo "No registry-unassigned, live-free port in the declared devTestServers pool" >&2
    return 1
}

verify_port_ready() {
    local candidate="$1"
    if ! jq -e --argjson candidate "$candidate" '[.environments[].services[]?.port] | index($candidate) == null' "$REGISTRY" >/dev/null; then
        echo "Refusing port $candidate because the registry now assigns it" >&2
        return 1
    fi
    if lsof -nP -iTCP:"$candidate" -sTCP:LISTEN >/dev/null 2>&1; then
        echo "Refusing port $candidate because it has a live listener" >&2
        return 1
    fi
}

MEILI_PORT="$(select_port)"
API_PORT="$(select_port "$MEILI_PORT")"
TEMP_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/myragdb-native-hybrid.XXXXXX")"
MASTER_KEY="$(openssl rand -hex 32)"
MARKER="rehearsal-marker-$(date +%s)"
MARKER_PATH="$TEMP_ROOT/marker/$MARKER.md"
MEILI_HOST="http://127.0.0.1:$MEILI_PORT"
API_URL="http://127.0.0.1:$API_PORT"
PRE_CUTOVER_BASELINE="$REPO_ROOT/backups/phase-b-pre-cutover/baseline-results.json"
MEILI_PID=""
API_PID=""

cleanup() {
    local result=$?
    trap - EXIT INT TERM
    if [[ -n "$API_PID" ]] && kill -0 "$API_PID" 2>/dev/null; then kill "$API_PID" 2>/dev/null || true; wait "$API_PID" 2>/dev/null || true; fi
    if [[ -n "$MEILI_PID" ]] && kill -0 "$MEILI_PID" 2>/dev/null; then kill "$MEILI_PID" 2>/dev/null || true; wait "$MEILI_PID" 2>/dev/null || true; fi
    if ((result != 0)); then
        echo "Disposable rehearsal failed; relevant temporary service logs (master key redacted):" >&2
        for log in "$TEMP_ROOT"/*.log; do
            [[ -f "$log" ]] && sed "s/$MASTER_KEY/[redacted]/g" "$log" | tail -30 >&2
        done
    fi
    if [[ -n "$TEMP_ROOT" && "$TEMP_ROOT" == "${TMPDIR:-/tmp}/myragdb-native-hybrid."* ]]; then rm -rf -- "$TEMP_ROOT"; fi
    exit "$result"
}
trap cleanup EXIT INT TERM

# Resolve and reject every storage path before creating or opening any store.
"$PYTHON" "$SCRIPT_DIR/measure_search_backend_switch.py" self-test
"$PYTHON" - "$REPO_ROOT" "$TEMP_ROOT" <<'PY'
import sys
from pathlib import Path
repo, root = (Path(value).resolve() for value in sys.argv[1:])
live = ((repo / "data/meilisearch").resolve(), (repo / "data/indexes/vectors").resolve())
for candidate in (root / "meilisearch", root / "chroma", root / "api-data", root / "api-indexes", root / "data"):
    path = candidate.resolve()
    if any(path == protected or path in protected.parents or protected in path.parents for protected in live):
        raise SystemExit(f"Refusing storage path overlapping protected live store: {path}")
PY
mkdir -p "$TEMP_ROOT"/{meilisearch,chroma,api-data,api-indexes,data,config}
ln -s "$REPO_ROOT/config/ports.json" "$TEMP_ROOT/config/ports.json"
"$PYTHON" "$SCRIPT_DIR/measure_search_backend_switch.py" write-api-config \
    --source "$REPO_ROOT/config/repositories.yaml" \
    --destination "$TEMP_ROOT/config/repositories.yaml"
export MEILISEARCH_MASTER_KEY="$MASTER_KEY"
export MEILISEARCH_HOST="$MEILI_HOST"

# The key is inherited by Meilisearch as an environment variable, never placed in argv.
verify_port_ready "$MEILI_PORT"
(cd "$TEMP_ROOT" && exec env MEILI_DB_PATH="$TEMP_ROOT/meilisearch" MEILI_MASTER_KEY="$MASTER_KEY" MEILI_HTTP_ADDR="127.0.0.1:$MEILI_PORT" MEILI_ENV=production MEILI_NO_ANALYTICS=true meilisearch >"$TEMP_ROOT/meilisearch.log" 2>&1) &
MEILI_PID=$!
for _ in $(seq 1 120); do
    curl --silent --fail --max-time 1 "$MEILI_HOST/health" >/dev/null && break
    kill -0 "$MEILI_PID" 2>/dev/null || { echo "Temporary Meilisearch exited during startup" >&2; exit 1; }
    sleep 0.5
done
curl --silent --fail --max-time 2 "$MEILI_HOST/health" >/dev/null || { echo "Temporary Meilisearch did not become healthy" >&2; exit 1; }

# All Meilisearch indexes and SQLite files are confined to TEMP_ROOT.
(cd "$TEMP_ROOT" && "$PYTHON" "$SCRIPT_DIR/capture_baseline.py" --queries "$QUERIES" --output "$TEMP_ROOT/baseline-current.json" --index files)
(cd "$TEMP_ROOT" && "$PYTHON" "$SCRIPT_DIR/reindex_meilisearch_hybrid.py" --index files_hybrid_v2 --staging --repos-config "$REPO_ROOT/config/repositories.yaml")
# Keep the fresh corpus comparison and the operator's pre-cutover comparison side by side.
(cd "$TEMP_ROOT" && "$PYTHON" "$SCRIPT_DIR/compare_relevance.py" --baseline "$TEMP_ROOT/baseline-current.json" --candidate-index files_hybrid_v2 --code-ratio 0.15 --semantic-ratio 0.50 --min-overlap "$MIN_OVERLAP" --min-mrr "$MIN_MRR" --report "$TEMP_ROOT/fresh-meili-gate.json")
(cd "$TEMP_ROOT" && "$PYTHON" "$SCRIPT_DIR/compare_relevance.py" --baseline "$PRE_CUTOVER_BASELINE" --candidate-index files_hybrid_v2 --code-ratio 0.15 --semantic-ratio 0.50 --min-overlap "$MIN_OVERLAP" --min-mrr "$MIN_MRR" --report "$TEMP_ROOT/meili-gate.json")
"$PYTHON" "$SCRIPT_DIR/measure_search_backend_switch.py" write-marker --path "$MARKER_PATH" --marker "$MARKER"

start_api() {
    local backend="$1"
    verify_port_ready "$API_PORT"
    (cd "$TEMP_ROOT" && exec env MYRAGDB_HOST=127.0.0.1 MYRAGDB_PORT="$API_PORT" MYRAGDB_WORKERS=1 MYRAGDB_SEARCH_BACKEND="$backend" MYRAGDB_DATA_DIR="$TEMP_ROOT/api-data" MYRAGDB_INDEX_DIR="$TEMP_ROOT/api-indexes" MYRAGDB_METADATA_DB="$TEMP_ROOT/api-data/metadata.sqlite" MYRAGDB_API_TOKEN=temporary-rehearsal-token MEILISEARCH_INDEX=files MEILISEARCH_HOST="$MEILI_HOST" MEILISEARCH_MASTER_KEY="$MASTER_KEY" "$PYTHON" -m myragdb.api.server >"$TEMP_ROOT/api-$backend.log" 2>&1) &
    API_PID=$!
}
stop_api() {
    if [[ -n "$API_PID" ]] && kill -0 "$API_PID" 2>/dev/null; then kill "$API_PID" 2>/dev/null || true; wait "$API_PID" 2>/dev/null || true; fi
    API_PID=""
    for _ in $(seq 1 100); do
        if ! lsof -nP -iTCP:"$API_PORT" -sTCP:LISTEN >/dev/null 2>&1; then return 0; fi
        sleep 0.1
    done
    echo "Staging API listener on port $API_PORT did not close after stopping its process" >&2
    return 1
}
wait_api() {
    local backend="$1"
    for _ in $(seq 1 120); do
        curl --silent --fail --max-time 1 "$API_URL/version" >/dev/null && return 0
        if [[ -n "$API_PID" ]] && ! kill -0 "$API_PID" 2>/dev/null; then echo "Staging API ($backend) exited; see temporary log" >&2; return 1; fi
        sleep 0.5
    done
    echo "Staging API ($backend) did not become ready" >&2
    return 1
}

# Start legacy, time the native switch through the first correct result, then exercise the full API gate.
start_api legacy
wait_api legacy
"$PYTHON" "$SCRIPT_DIR/measure_search_backend_switch.py" probe --api-url "$API_URL" --query "$MARKER" --expected-path "$MARKER_PATH" --timeout 60 >/dev/null
NATIVE_T0="$("$PYTHON" "$SCRIPT_DIR/measure_search_backend_switch.py" now)"
stop_api
start_api meilisearch_native
wait_api meilisearch_native
NATIVE_PROBE="$("$PYTHON" "$SCRIPT_DIR/measure_search_backend_switch.py" probe --api-url "$API_URL" --query "$MARKER" --expected-path "$MARKER_PATH" --timeout 180 --started-at "$NATIVE_T0")"
NATIVE_SECONDS="$(printf '%s' "$NATIVE_PROBE" | jq -r '.seconds')"
"$PYTHON" "$SCRIPT_DIR/measure_search_backend_switch.py" api-gate --api-url "$API_URL" --baseline "$PRE_CUTOVER_BASELINE" --output "$TEMP_ROOT/api-gate.json" --min-overlap "$MIN_OVERLAP" --min-mrr "$MIN_MRR"
# Verify the staging stats endpoint directly; browser smoke fixtures only its 2s polling request.
curl --silent --show-error --fail --max-time 20 "$API_URL/stats" | jq -e '.keyword_documents >= 0 and .vector_chunks >= 0' >/dev/null
python3 "$SCRIPT_DIR/measure_search_backend_switch.py" browser-smoke --api-url "$API_URL" --query "$MARKER" --expected-path "$MARKER_PATH" >"$TEMP_ROOT/browser-native.json"

# Roll back by restarting only the staging API and verify the dual-written marker through the legacy path.
ROLLBACK_T0="$("$PYTHON" "$SCRIPT_DIR/measure_search_backend_switch.py" now)"
stop_api
start_api legacy
wait_api legacy
ROLLBACK_PROBE="$("$PYTHON" "$SCRIPT_DIR/measure_search_backend_switch.py" probe --api-url "$API_URL" --query "$MARKER" --expected-path "$MARKER_PATH" --timeout 180 --started-at "$ROLLBACK_T0")"
ROLLBACK_SECONDS="$(printf '%s' "$ROLLBACK_PROBE" | jq -r '.seconds')"
python3 "$SCRIPT_DIR/measure_search_backend_switch.py" browser-smoke --api-url "$API_URL" --query "$MARKER" --expected-path "$MARKER_PATH" >"$TEMP_ROOT/browser-rollback.json"

# Write the full secret-free report before the EXIT trap removes all disposable data.
mkdir -p "$(dirname "$REPORT")"
jq -n \
  --slurpfile meili "$TEMP_ROOT/meili-gate.json" \
  --slurpfile fresh_meili "$TEMP_ROOT/fresh-meili-gate.json" \
  --slurpfile api "$TEMP_ROOT/api-gate.json" \
  --slurpfile browser_native "$TEMP_ROOT/browser-native.json" \
  --slurpfile browser_rollback "$TEMP_ROOT/browser-rollback.json" \
  --argjson native_switch_seconds "$NATIVE_SECONDS" \
  --argjson rollback_seconds "$ROLLBACK_SECONDS" \
  --arg marker "$MARKER" \
  '{gate: {passed: ($meili[0].passed and $fresh_meili[0].passed and $api[0].passed), corpus_size: $api[0].corpus_size, query_count: $api[0].query_count, avg_overlap: $api[0].avg_overlap, avg_mrr: $api[0].avg_mrr, missing_results: $api[0].missing_results, pre_cutover_meilisearch_gate: $meili[0], fresh_corpus_gate: $fresh_meili[0], api_queries: $api[0].queries}, native_switch_seconds: $native_switch_seconds, rollback_seconds: $rollback_seconds, native_first_correct_result: true, rollback_first_correct_result: true, rollback_marker_searchable: true, marker: $marker, browser_native: $browser_native[0], browser_rollback: $browser_rollback[0]}' \
  > "$REPORT"
echo "Rehearsal report written: $REPORT"
