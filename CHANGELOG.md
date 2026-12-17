# Changelog

**File:** `CHANGELOG.md`
**Description:** Release changelog for MyRAGDB. Entries grouped by CalVer `YYYY.MM.DD.N`.
**Author:** Libor Ballaty <libor@arionetworks.com>
**Created:** 2026-07-15
**Last Updated:** 2026-07-15
**Last Updated By:** claude-opus-4-8 (versioning-rollout plan)

Versioning follows CalVer `YYYY.MM.DD.N` per the normative Versioning spec
(`~/.ai-dev-dotfiles/repo-specs/release-engineering/CLAUDE.md` §1). The `VERSION`
file is the sole source of truth; embedded literals are declared in
`.versionbump.yaml` and patched by `version-bump.py`.

---

## 2026.12.17.2

- **Hidden folders are never indexed:** both file scanners (repository and directory) now skip directories whose name starts with `.`, matching the native reindex script. Before this, watcher-triggered reindexing could copy tool state and credentials (e.g. `.codex/auth.json`, `.claude/settings.local.json`) into the search index. The legacy `files` index still holds 97,780 hidden-folder entries from earlier runs and is kept only for rollback.
- **Keyword search uses the native index in native mode:** `/search/keyword` read the legacy `files` index even after the D69 switch, which exposed those stale and hidden-folder entries.
- **MCP middleware binds 127.0.0.1 by default** (was `0.0.0.0`). It has unauthenticated search, `/reindex` and `/repositories/add` routes.
- Tests: `tests/test_scanner_hidden_dirs.py`, `tests/test_keyword_search_native_index.py`.

## 2026.12.17.1

- **Web UI no longer starves search:** `/llm/models` checks model ports with a short TCP connect instead of one `lsof` per model (about 8 s under load → about 2 ms). `/repositories` (a full file count of every repo, about 18 s) is now a sync handler, so it runs in the threadpool instead of blocking the event loop. Desktop searches had hung behind the page's polling. Regression tests are in `tests/test_llm_port_check.py`.
- **Repository config:** removed the stale `TestRepo` entry (renamed to `LiveLong`, which keeps its own entry). The missing path made config validation fail, which turned every API search into HTTP 500.

## 2026.11.30.1

- **Meilisearch key handling:** retrieve the master key from the macOS Keychain and pass it to Meilisearch through its environment, never as a command-line argument. Cover shell and API start paths.

## 2026.11.30.2

- **Keychain provisioning safety:** remove an unverified automated Keychain item creator after its hidden prompt failed to complete on this host. The launcher now fails closed until the named Keychain item is created.

## 2026.11.29.23

- **Browser health fixture matching:** match the LLM-specific health endpoint before the general health endpoint so the UI receives the complete fixture and reports a clean browser run.

## 2026.11.29.22

- **Browser search verification:** preflight the marker against the staged API and render that verified response in the browser, avoiding Chrome's denied loopback browser requests while still checking the real desktop and mobile UI flow.

## 2026.11.29.21

- **Browser route execution:** use Playwright's async browser and route APIs so routed browser requests reach the temporary staging API without synchronous callback timeouts.

## 2026.11.29.20

- **Browser smoke diagnostics:** include page-visible results and bounded network/route errors when the staged marker does not render, so a failed browser check reports its cause instead of timing out without useful context.

## 2026.11.29.19

- **Meilisearch process ownership:** use `exec` for the temporary Meilisearch command so harness cleanup terminates the actual server process and cannot leave an orphan on its allocated port.

## 2026.11.29.18

- **Browser stats polling:** verify `/stats` directly against the staging API, then fulfill the UI's two-second stats poll from a fixture during browser smoke to prevent overlapping browser route fetches from resetting the connection. Search requests still reach the staging API.

## 2026.11.29.17

- **Browser request routing:** rewrite the UI origin directly to the temporary API with the browser route continuation, avoiding a second Playwright `Route.fetch` connection for polling requests.

## 2026.11.29.16

- **Browser smoke diagnostics:** capture temporary route-handler exceptions in the smoke result and abort failed requests cleanly instead of emitting repeated unhandled Playwright listener traces.

## 2026.11.29.15

- **API process ownership:** use `exec` for the temporary API command so the harness tracks and signals the actual server PID during backend restarts.

## 2026.11.29.14

- **Staging API restart:** wait for the prior temporary API listener to release its port before starting the rollback backend, and fail with a specific timeout if it remains bound.

## 2026.11.29.13

- **Temporary path comparison:** compare canonical filesystem paths in correct-result probes so slash normalization and symlinked macOS temporary directories do not make the same indexed marker appear missing.

## 2026.11.29.12

- **Rollback marker probe:** include a unique, hyphenated marker in the temporary file name so legacy search can match it as a high-priority filename term; report returned paths when a marker probe times out.

## 2026.11.29.11

- **Isolated rehearsal config:** build a temporary API repository config that omits enabled repository paths absent on this machine, so stale local entries cannot block the staging search probes.

## 2026.11.29.10

- **Rehearsal API diagnostics:** include the response body when a staging search returns HTTP failure so the switch probe reports the underlying API error rather than only the status code.

## 2026.11.29.9

- **Rehearsal baselines:** compare both the freshly captured temporary corpus and the retained pre-cutover 15-query baseline, keeping the established 23,863-document gate comparable while reporting current corpus growth separately.

## 2026.11.29.8

- **Meilisearch task compatibility:** read pending tasks from the SDK's `TaskResults` object and wait for both legacy and native dual-write tasks by their returned IDs.

## 2026.11.29.7

- **Harness query paths:** resolve a caller-relative benchmark file to an absolute path before entering the temporary working directory.

## 2026.11.29.6

- **Harness port revalidation:** verify both registry assignment and live listeners immediately before binding each disposable service port.

## 2026.11.29.5

- **Harness port and browser isolation:** ensure each disposable service uses a distinct unassigned port from the declared pool, validate the pool before starting services, and load the browser page through the intercepted UI origin so no request reaches the production API.

## 2026.11.29.4

- **Native hybrid rehearsal harness:** add a disposable Meilisearch/Chroma/API lifecycle with live-store path guards, registry-unassigned port selection, API relevance scoring, dual-written rollback marker measurement, and headless desktop/mobile Web UI verification.

## 2026.11.29.3

- **Native hybrid filter and rollback parity:** populate filterable metadata for repository and managed-directory documents, dual-write the existing Meilisearch indexer into `files_hybrid_v2`, and keep candidate deletion IDs aligned with the staged corpus. Isolate the dependency health probe in the existing failure test.

## 2026.11.29.2

- **Native hybrid search foundation:** add a legacy-default `MYRAGDB_SEARCH_BACKEND` switch and route native mode through `files_hybrid_v2` with `local-minilm`; preserve the existing result shape and report unavailable component scores as null.

## 2026.11.29.1

- **Meilisearch startup secret handling:** print only that the key is configured, and add a regression test that checks the startup output contains no master key.

## 2026.11.28.2

- **Phase B pre-cutover work (agent retirement, Graphify adapter, staging/gate tooling):**
  - Retired `src/myragdb/agent/`, `src/myragdb/api/agent_routes.py`, `src/myragdb/cli/`, `tests/test_agent_platform.py`, and `web-ui/static/js/agent-panel.js` into `archive/phase-b-retired/` while keeping `src/myragdb/llm/auth/` and `myragdb.cli:cli`.
  - Added read-only `src/myragdb/indexers/graphify_adapter.py` and `tests/test_graphify_adapter.py`.
  - Added `scripts/capture_baseline.py`, `scripts/reindex_meilisearch_hybrid.py`, `scripts/compare_relevance.py` (with adaptive per-query `semanticRatio`), and fail-closed `scripts/rollback_phase_b.sh`.
  - Hardened `tests/conftest.py` to isolate `MEILISEARCH_HOST` (`127.0.0.1:17700`).

## 2026.11.28.1

- **Phase A hardening, hermetic testing, and governance docs:**
  - Added repo-local `pytest.ini` and hermetic `tests/conftest.py` isolating SQLite DBs and env vars from live `data/`.
  - Fixed `/api/v1/directories` route paths in `tests/test_directory_endpoints.py` and `/health` mocks in `tests/test_llm_endpoints.py`.
  - Removed hardcoded `myragdb_dev_key_2026` from `config/ports.json`, `src/myragdb/config.py`, `src/myragdb/api/server.py`, `src/myragdb/api/routes/meilisearch.py`, `scripts/start_meilisearch.sh`, `start.sh`, and docs; unified on `MEILISEARCH_MASTER_KEY` (fails loudly when unset).
  - Restricted CORS to `http://localhost:3003` and `http://127.0.0.1:3003`, enforced `MYRAGDB_API_TOKEN` bearer auth on admin/mutating routes (with `web-ui/static/js/admin.js` updated), and added `timeout=30.0` to all 13 `httpx.AsyncClient` calls in `cli_auth.py` and `oauth_auth.py`.
  - Vendored `chart.js@4.4.1` and `marked@11.1.1` locally into `web-ui/static/js/vendor/` with `SHA256SUMS` verification and zero external CDN tags in `web-ui/index.html`.
  - Updated `Dockerfile` (port `3003`, `/health`, `libmagic1`, `web-ui/`) and `docker-compose.yml` (Meilisearch `v1.31.0`, pinned `chroma:0.4.24`, removed unused `postgres`).
  - Added `AGENTS.md`, `docs/REPO-TOPOLOGY.md`, and `docs/REPO-OPERATING-FACTS.md`.

## 2026.07.15.1

- **Standardized versioning to the 4-part house style `YYYY.MM.DD.N`.** Retired the
  previous bespoke 6-part scheme (`YYYY.MM.DD.MAJOR.MINOR.PATCH`) in
  `src/myragdb/version.py`. The repo-root `VERSION` file is now the sole source of
  truth: `version.py` reads it in source checkouts and falls back to a synced literal
  when installed. Added `.versionbump.yaml` (declares `setup.py`, `mcp_server/__init__.py`,
  and the `version.py` fallback literals) and this changelog; aligned `setup.py` and
  `mcp_server` versions (were `0.1.0`) to the `VERSION` source of truth. Part of the
  global versioning rollout (TODO #122 §1).
