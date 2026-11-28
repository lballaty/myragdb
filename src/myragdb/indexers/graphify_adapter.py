# File: /Users/liborballaty/LocalProjects/GitHubProjectsDocuments/myragdb/src/myragdb/indexers/graphify_adapter.py
# Description: Read-only adapter ingesting Graphify graphify-out/ summaries and AST node boundaries for MyRAGDB
# Author: Libor Ballaty <libor@arionetworks.com>
# Created: 2026-11-28

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable


@dataclass(frozen=True)
class GraphifyDocument:
    """Normalized document extracted read-only from a repository's graphify-out/ directory."""
    doc_id: str
    repository: str
    file_path: str
    title: str
    content: str
    kind: str
    metadata: dict[str, Any]


def _is_stale(graph_file: Path, max_age_days: int) -> bool:
    if max_age_days <= 0:
        return False
    age_seconds = time.time() - graph_file.stat().st_mtime
    return age_seconds > max_age_days * 86400


def collect_graphify_documents(
    repo_name: str,
    repo_path: Path,
    max_age_days: int = 30,
) -> list[GraphifyDocument]:
    """Read graphify-out/{GRAPH_REPORT.md,wiki/*.md,graph.json} strictly read-only.

    Never writes to graphify-out/. Skips missing or stale graphs.
    """
    out_dir = repo_path / "graphify-out"
    if not out_dir.is_dir():
        return []

    docs: list[GraphifyDocument] = []
    report_path = out_dir / "GRAPH_REPORT.md"
    if report_path.is_file() and not _is_stale(report_path, max_age_days):
        docs.append(
            GraphifyDocument(
                doc_id=f"{repo_name}::graphify::GRAPH_REPORT.md",
                repository=repo_name,
                file_path=str(report_path),
                title=f"{repo_name} Graphify Report",
                content=report_path.read_text(encoding="utf-8", errors="replace"),
                kind="graphify_report",
                metadata={"source": "graphify-out/GRAPH_REPORT.md"},
            )
        )

    wiki_dir = out_dir / "wiki"
    if wiki_dir.is_dir():
        for md_file in sorted(wiki_dir.glob("*.md")):
            if md_file.is_file() and not _is_stale(md_file, max_age_days):
                docs.append(
                    GraphifyDocument(
                        doc_id=f"{repo_name}::graphify::wiki/{md_file.name}",
                        repository=repo_name,
                        file_path=str(md_file),
                        title=f"{repo_name} Graphify Wiki: {md_file.stem}",
                        content=md_file.read_text(encoding="utf-8", errors="replace"),
                        kind="graphify_wiki",
                        metadata={"source": f"graphify-out/wiki/{md_file.name}"},
                    )
                )

    graph_json = out_dir / "graph.json"
    if graph_json.is_file() and not _is_stale(graph_json, max_age_days):
        try:
            payload = json.loads(graph_json.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            payload = {}
        nodes = payload.get("nodes", [])
        edges = payload.get("links", payload.get("edges", []))
        lines: list[str] = []
        for node in nodes:
            if not isinstance(node, dict):
                continue
            label = str(node.get("label") or node.get("id") or "").strip()
            src_file = str(node.get("source_file") or "").strip()
            src_loc = str(node.get("source_location") or "").strip()
            if label:
                loc = f"{src_file}:{src_loc}" if src_loc else src_file
                lines.append(f"{label} ({loc})" if loc else label)
        if lines:
            docs.append(
                GraphifyDocument(
                    doc_id=f"{repo_name}::graphify::graph.json",
                    repository=repo_name,
                    file_path=str(graph_json),
                    title=f"{repo_name} Graphify AST Symbol Index",
                    content="\n".join(lines),
                    kind="graphify_ast_nodes",
                    metadata={"node_count": len(nodes), "edge_count": len(edges)},
                )
            )

    return docs


def collect_all_enabled_repos(repositories: Iterable[dict[str, Any]], max_age_days: int = 30) -> list[GraphifyDocument]:
    """Collect read-only Graphify documents across enabled repositories."""
    collected: list[GraphifyDocument] = []
    for repo in repositories:
        if not repo.get("enabled", True):
            continue
        name = repo.get("name")
        path = repo.get("path")
        if not name or not path:
            continue
        collected.extend(collect_graphify_documents(name, Path(path), max_age_days=max_age_days))
    return collected
