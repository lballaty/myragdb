#!/usr/bin/env python3
# File: /Users/liborballaty/LocalProjects/GitHubProjectsDocuments/myragdb/scripts/capture_baseline.py
# Description: Build clean keyword-only baseline index from the canonical corpus and capture top-5 baseline results
# Author: Libor Ballaty <libor@arionetworks.com>
# Created: 2026-11-28

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

import httpx
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
from reindex_meilisearch_hybrid import iter_repo_documents, wait_task, _headers  # noqa: E402


def build_clean_baseline_index(
    host: str,
    key: str,
    index: str,
    repos_config: Path,
    batch_size: int = 500,
) -> int:
    """Populate a keyword-only Meilisearch index from the exact canonical corpus used by staging."""
    cfg = yaml.safe_load(repos_config.read_text(encoding="utf-8"))
    docs = iter_repo_documents(cfg.get("repositories", []))
    with httpx.Client(timeout=60.0) as client:
        check = client.get(f"{host}/indexes/{index}", headers=_headers(key))
        if check.status_code == 200:
            dr = client.delete(f"{host}/indexes/{index}", headers=_headers(key))
            dr.raise_for_status()
            wait_task(client, host, key, dr.json()["taskUid"], timeout=120.0)
        cr = client.post(f"{host}/indexes", json={"uid": index, "primaryKey": "id"}, headers=_headers(key))
        cr.raise_for_status()
        wait_task(client, host, key, cr.json()["taskUid"], timeout=120.0)
        sr = client.patch(
            f"{host}/indexes/{index}/settings",
            json={
                "searchableAttributes": ["title", "file_path", "repository", "content"],
                "filterableAttributes": ["repository", "kind"],
            },
            headers=_headers(key),
        )
        sr.raise_for_status()
        wait_task(client, host, key, sr.json()["taskUid"], timeout=120.0)
        for i in range(0, len(docs), batch_size):
            batch = docs[i : i + batch_size]
            ar = client.post(f"{host}/indexes/{index}/documents", json=batch, headers=_headers(key))
            ar.raise_for_status()
            wait_task(client, host, key, ar.json()["taskUid"], timeout=120.0)
    return len(docs)


def query_meilisearch(host: str, index: str, key: str, query: str, limit: int = 5) -> list[dict[str, Any]]:
    url = f"{host.rstrip('/')}/indexes/{index}/search"
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    resp = httpx.post(url, json={"q": query, "limit": limit}, headers=headers, timeout=15.0)
    resp.raise_for_status()
    hits = resp.json().get("hits", [])
    return [
        {
            "file_path": h.get("file_path") or h.get("path") or h.get("id"),
            "repository": h.get("repository", ""),
            "score": h.get("_rankingScore"),
        }
        for h in hits
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description="Capture Phase B like-for-like baseline search results.")
    parser.add_argument("--queries", default=str(REPO_ROOT / "benchmarks" / "phase-b-relevance-queries.json"))
    parser.add_argument("--output", default=str(REPO_ROOT / "backups" / "phase-b-pre-cutover" / "baseline-results.json"))
    parser.add_argument("--index", default="files_baseline_clean")
    parser.add_argument("--repos-config", default=str(REPO_ROOT / "config" / "repositories.yaml"))
    parser.add_argument("--limit", type=int, default=5)
    args = parser.parse_args()

    key = os.getenv("MEILISEARCH_MASTER_KEY")
    if not key:
        print("ERROR: MEILISEARCH_MASTER_KEY is required", file=sys.stderr)
        return 1
    host = os.getenv("MEILISEARCH_HOST", "http://127.0.0.1:7700").rstrip("/")

    corpus_size = build_clean_baseline_index(host, key, args.index, Path(args.repos_config))
    queries_doc = json.loads(Path(args.queries).read_text())
    results = []
    for item in queries_doc["queries"]:
        hits = query_meilisearch(host, args.index, key, item["query"], limit=args.limit)
        results.append({
            "id": item["id"],
            "query": item["query"],
            "kind": item.get("kind", "unknown"),
            "hits": hits,
        })

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(
            {
                "baseline_mode": "meilisearch_keyword_clean_corpus",
                "index": args.index,
                "corpus_size": corpus_size,
                "results": results,
            },
            indent=2,
        )
        + "\n"
    )
    print(f"Captured {len(results)} baseline queries from clean index={args.index} (corpus={corpus_size}) -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
