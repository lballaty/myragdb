# myragdb — Repo Operating Facts

**File:** /Users/liborballaty/LocalProjects/GitHubProjectsDocuments/myragdb/docs/REPO-OPERATING-FACTS.md
**Description:** Fast-facts surface for agents working in myragdb.
**Author:** Libor Ballaty <libor@arionetworks.com>
**Created:** 2026-11-28

---

## Key facts
- **Virtual environment:** `./venv` (Python `3.13.7`). Always run pytest via `./venv/bin/pytest` so repo-local `pytest.ini` and dependencies are used.
- **Hermetic testing:** `tests/conftest.py` redirects `FileMetadataDatabase` and `ObservabilityDatabase` to `tmp_path` and sets test `MEILISEARCH_MASTER_KEY` / `MYRAGDB_API_TOKEN` before `app` is imported. Live `data/` must never be modified by tests.
- **Required environment variables:** `MEILISEARCH_MASTER_KEY` (Meilisearch auth) and `MYRAGDB_API_TOKEN` (admin/mutating API Bearer auth). Both fail closed/loudly when unset.
- **Meilisearch key source:** on macOS, `./start.sh` and `scripts/start_meilisearch.sh` read the generic password named `com.arionetworks.myragdb.meilisearch.master-key` for the current user from the default Keychain (the login Keychain on this host). The item must exist before startup; launch scripts pass its value to Meilisearch through `MEILI_MASTER_KEY` and to the API through `MEILISEARCH_MASTER_KEY`, never as a process argument.
- **Search backend (2026-12-17, D69):** `.env` (gitignored) sets `MYRAGDB_SEARCH_BACKEND=meilisearch_native`, so search and `/search/keyword` read the native hybrid index `files_hybrid_v2` (embedder `local-minilm`). Rollback: set it to `legacy` and restart the API. The legacy `files` index and Chroma remain only as the rollback path; deleting them is an operator decision.
- **Scan scope:** `config/repositories.yaml` lists the operator's own git projects on this Mac (148 as of 2026-12-17). Excluded: worktrees, third-party clones, test repos, temp dirs, duplicate copies (newest by GitHub remote kept), online-only cloud copies, `mylearningrepo/references`. Hidden folders are never indexed.
- **Full rebuild:** run `scripts/reindex_meilisearch_hybrid.py --index <new>` from an empty temp directory (it reads the extra-folder list from a relative `data/file_metadata.db`), check with `scripts/compare_relevance.py`, then swap indexes. MCP middleware binds `127.0.0.1:8104` only.
- **Versioning:** CalVer `YYYY.MM.DD.N` in `VERSION` (mirrored via `.versionbump.yaml` into `setup.py`, `mcp_server/__init__.py`, and `src/myragdb/version.py`). Bump with `python3 ~/.ai-dev-dotfiles/tools/version-bump.py`.
- **Security owner:** `SECURITY-REQUIREMENTS.md` (`SEC-2026-09-08`).
