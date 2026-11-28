# File: /Users/liborballaty/LocalProjects/GitHubProjectsDocuments/myragdb/tests/test_graphify_adapter.py
# Description: Unit tests for read-only Graphify ingestion adapter
# Author: Libor Ballaty <libor@arionetworks.com>
# Created: 2026-11-28

import json
import os
import time
from myragdb.indexers.graphify_adapter import collect_graphify_documents


def test_collect_graphify_documents_reads_only_and_parses_nodes(tmp_path):
    repo = tmp_path / "sample-repo"
    out = repo / "graphify-out"
    wiki = out / "wiki"
    wiki.mkdir(parents=True)

    report = out / "GRAPH_REPORT.md"
    report.write_text("# Sample Architecture\nGod nodes: Server\n", encoding="utf-8")
    wiki_file = wiki / "index.md"
    wiki_file.write_text("# Wiki Index\n", encoding="utf-8")
    graph_json = out / "graph.json"
    graph_json.write_text(
        json.dumps({
            "nodes": [
                {"id": "n1", "label": "HybridSearchEngine", "source_file": "src/search.py", "source_location": "L12"}
            ],
            "links": [{"source": "n1", "target": "n2", "relation": "calls"}],
        }),
        encoding="utf-8",
    )

    before = {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in [report, wiki_file, graph_json]}
    docs = collect_graphify_documents("sample-repo", repo)
    after = {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in [report, wiki_file, graph_json]}

    assert before == after, "graphify-out/ must never be mutated"
    assert len(docs) == 3
    ast_doc = [d for d in docs if d.kind == "graphify_ast_nodes"][0]
    assert "HybridSearchEngine (src/search.py:L12)" in ast_doc.content
    assert ast_doc.metadata["node_count"] == 1
    assert ast_doc.metadata["edge_count"] == 1


def test_stale_graphify_files_are_skipped(tmp_path):
    repo = tmp_path / "stale-repo"
    out = repo / "graphify-out"
    out.mkdir(parents=True)
    report = out / "GRAPH_REPORT.md"
    report.write_text("# Old Report", encoding="utf-8")
    old = time.time() - (60 * 86400)
    os.utime(report, (old, old))

    assert collect_graphify_documents("stale-repo", repo, max_age_days=30) == []
