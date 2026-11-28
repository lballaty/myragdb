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
- **Versioning:** CalVer `YYYY.MM.DD.N` in `VERSION` (mirrored via `.versionbump.yaml` into `setup.py`, `mcp_server/__init__.py`, and `src/myragdb/version.py`). Bump with `python3 ~/.ai-dev-dotfiles/tools/version-bump.py`.
- **Security owner:** `SECURITY-REQUIREMENTS.md` (`SEC-2026-09-08`).
