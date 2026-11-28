# Repository Topology — myragdb

**File:** /Users/liborballaty/LocalProjects/GitHubProjectsDocuments/myragdb/docs/REPO-TOPOLOGY.md
**Description:** Declares canonical roots, stack, commands, ports, and coordination policy for myragdb.
**Author:** Libor Ballaty <libor@arionetworks.com>
**Created:** 2026-11-28

---

## Root model

```yaml
repo_root:           .
project_root:        .
code_root:           src/myragdb
mcp_root:            mcp_server
web_ui_root:         web-ui
tests_root:          tests
repo_docs_root:      docs
config_root:         config
scripts_root:        scripts
plans_root:          plans

stack:               python_fastapi_meilisearch_chromadb
language:            python_javascript_html_bash

commands:
  test:              ./venv/bin/pytest tests/ -q
  start:             ./start.sh
  stop:              ./stop.sh

ports:
  api_and_ui:        3003
  meilisearch:       7700
  mcp_middleware:    8104

coordination:
  enabled:           true
  scope:             shared_paths_only
  mechanism:         queuectl
  queue_file:        /Users/liborballaty/.ai-dev-dotfiles/.codex/memories/AGENT-WORK-QUEUE.md
```
