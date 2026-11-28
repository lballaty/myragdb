# AGENTS.md — myragdb operating agreement

**File:** /Users/liborballaty/LocalProjects/GitHubProjectsDocuments/myragdb/AGENTS.md
**Description:** Standard operating agreement for AI agents working in the myragdb repository.
**Author:** Libor Ballaty <libor@arionetworks.com>
**Created:** 2026-11-28

---

## What this repo is
MyRAGDB is a local-first hybrid search service (Meilisearch keyword + vector semantic search), FastAPI server (port `3003`), MCP server/middleware (port `8104`), and Web UI for cross-repository code and documentation discovery. Re-anchor first on `docs/REPO-OPERATING-FACTS.md`, then `docs/REPO-TOPOLOGY.md`.

## Security & runtime rules
- Never commit hardcoded secrets or fallback keys (`MEILISEARCH_MASTER_KEY`, `MYRAGDB_API_TOKEN`); fail loudly if unset.
- Tests must be hermetic (using `tests/conftest.py` temp DBs) and never mutate live `data/`.
- Keep `chromadb` pinned to `0.4.x` while `data/indexes/vectors/chroma.sqlite3` exists; never upgrade shared host Homebrew binaries (`meilisearch`, `python`) without backing up `data/`.

## Write-coordination & Git hygiene
- Reserve shared/canonical files before editing via `queuectl reserve --agent "$QUEUECTL_AGENT" --working-on "<what>" --files <abs>`.
- Use path-form commits (`git commit <path>... -m "..."`), no `Co-Authored-By` trailers, and bump `VERSION` via `~/.ai-dev-dotfiles/tools/version-bump.py` with a `CHANGELOG.md` entry before committing source changes.
