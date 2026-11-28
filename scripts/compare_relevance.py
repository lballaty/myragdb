#!/usr/bin/env python3
# File: /Users/liborballaty/LocalProjects/GitHubProjectsDocuments/myragdb/scripts/compare_relevance.py
# Description: Compare staging Meilisearch hybrid index against like-for-like baseline with per-query semanticRatio
# Author: Libor Ballaty <libor@arionetworks.com>
# Created: 2026-11-28

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import httpx

_IDENTIFIER_RE = re.compile(r"([A-Z][a-z]+[A-Z]|[a-z]+_[a-z]+|[A-Z0-9_]{4,}|::|/)")


def choose_semantic_ratio(query: str, kind: str, code_ratio: float, semantic_ratio: float) -> float:
    """Use keyword-weighted ratio for identifier/code queries and balanced ratio for natural language/docs."""
    if kind == "code" or _IDENTIFIER_RE.search(query):
        return code_ratio
    return semantic_ratio


def search_candidate(
    host: str,
    index: str,
    key: str,
    query: str,
    embedder: str,
    semantic_ratio: float,
    limit: int = 5,
) -> list[str]:
    url = f"{host.rstrip('/')}/indexes/{index}/search"
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    payload: dict[str, Any] = {
        "q": query,
        "limit": limit,
        "hybrid": {"embedder": embedder, "semanticRatio": semantic_ratio},
    }
    resp = httpx.post(url, json=payload, headers=headers, timeout=15.0)
    resp.raise_for_status()
    return [
        str(h.get("file_path") or h.get("path") or h.get("id"))
        for h in resp.json().get("hits", [])
    ]


def compute_metrics(baseline_paths: list[str], candidate_paths: list[str]) -> tuple[float, float]:
    """Return (top5_overlap, mrr) where MRR is reciprocal rank of first baseline top-3 hit in candidate top-5."""
    if not baseline_paths:
        return 1.0, 1.0
    base_set = set(baseline_paths[:5])
    cand_set = set(candidate_paths[:5])
    overlap = len(base_set & cand_set) / len(base_set)

    top3 = set(baseline_paths[:3])
    mrr = 0.0
    for rank, path in enumerate(candidate_paths[:5], start=1):
        if path in top3:
            mrr = 1.0 / rank
            break
    return overlap, mrr


def main() -> int:
    parser = argparse.ArgumentParser(description="Relevance gate for Phase B Meilisearch hybrid index.")
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--candidate-index", default="files_hybrid_v2")
    parser.add_argument("--embedder", default="local-minilm")
    parser.add_argument("--code-ratio", type=float, default=0.15)
    parser.add_argument("--semantic-ratio", type=float, default=0.50)
    parser.add_argument("--min-overlap", type=float, default=0.85)
    parser.add_argument("--min-mrr", type=float, default=0.90)
    parser.add_argument("--report", default="/Users/liborballaty/LocalProjects/GitHubProjectsDocuments/myragdb/backups/phase-b-pre-cutover/relevance-report.json")
    args = parser.parse_args()

    key = os.getenv("MEILISEARCH_MASTER_KEY")
    if not key:
        print("ERROR: MEILISEARCH_MASTER_KEY is required", file=sys.stderr)
        return 1
    host = os.getenv("MEILISEARCH_HOST", "http://127.0.0.1:7700")

    baseline = json.loads(Path(args.baseline).read_text())
    per_query = []
    for row in baseline["results"]:
        ratio = choose_semantic_ratio(row["query"], row.get("kind", "unknown"), args.code_ratio, args.semantic_ratio)
        base_paths = [str(h["file_path"]) for h in row["hits"] if h.get("file_path")]
        cand_paths = search_candidate(host, args.candidate_index, key, row["query"], args.embedder, ratio)
        overlap, mrr = compute_metrics(base_paths, cand_paths)
        per_query.append({
            "id": row["id"],
            "query": row["query"],
            "kind": row.get("kind", "unknown"),
            "semantic_ratio": ratio,
            "overlap": round(overlap, 4),
            "mrr": round(mrr, 4),
            "baseline_top5": base_paths,
            "candidate_top5": cand_paths,
        })

    avg_overlap = sum(q["overlap"] for q in per_query) / max(len(per_query), 1)
    avg_mrr = sum(q["mrr"] for q in per_query) / max(len(per_query), 1)
    passed = avg_overlap >= args.min_overlap and avg_mrr >= args.min_mrr

    report = {
        "baseline_mode": baseline.get("baseline_mode", "unknown"),
        "corpus_size": baseline.get("corpus_size"),
        "candidate_index": args.candidate_index,
        "code_ratio": args.code_ratio,
        "semantic_ratio": args.semantic_ratio,
        "avg_overlap": round(avg_overlap, 4),
        "avg_mrr": round(avg_mrr, 4),
        "min_overlap": args.min_overlap,
        "min_mrr": args.min_mrr,
        "passed": passed,
        "queries": per_query,
    }
    Path(args.report).write_text(json.dumps(report, indent=2) + "\n")
    print(
        f"Relevance gate (corpus={baseline.get('corpus_size')}): "
        f"overlap={avg_overlap:.3f} (min {args.min_overlap}), mrr={avg_mrr:.3f} (min {args.min_mrr}), passed={passed}"
    )
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
