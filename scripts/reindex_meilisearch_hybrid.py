#!/usr/bin/env python3
# File: /Users/liborballaty/LocalProjects/GitHubProjectsDocuments/myragdb/scripts/reindex_meilisearch_hybrid.py
# Description: Stage Meilisearch 1.31.0 native hybrid index (files_hybrid_v2) with local huggingFace embedder and Graphify read-only summaries
# Author: Libor Ballaty <libor@arionetworks.com>
# Created: 2026-11-28

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import os
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from myragdb.indexers.graphify_adapter import collect_all_enabled_repos  # noqa: E402
from myragdb.indexers.file_scanner import DirectoryScanner  # noqa: E402
from myragdb.db.file_metadata import FileMetadataDatabase  # noqa: E402
from myragdb.utils.id_generator import generate_document_id  # noqa: E402

EXCLUDE_DIRS = {
    ".git", "venv", ".venv", "env", "node_modules", "__pycache__", ".pytest_cache",
    "data", "backups", "archive", "benchmarks", "dist", "build", ".mypy_cache",
    "graphify-out",
}
INCLUDE_EXTS = {
    ".py", ".js", ".ts", ".tsx", ".jsx", ".md", ".yaml", ".yml", ".json",
    ".sh", ".sql", ".html", ".css", ".toml", ".txt",
}
MAX_FILE_BYTES = 512 * 1024
MAX_CONTENT_CHARS = 8000


def _headers(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}


def wait_task(client: httpx.Client, host: str, key: str, task_uid: int, timeout: float = 120.0) -> dict[str, Any]:
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = client.get(f"{host}/tasks/{task_uid}", headers=_headers(key))
        r.raise_for_status()
        data = r.json()
        if data.get("status") in ("succeeded", "failed", "canceled"):
            if data["status"] != "succeeded":
                raise RuntimeError(f"Meilisearch task {task_uid} {data['status']}: {data.get('error')}")
            return data
        time.sleep(0.25)
    raise TimeoutError(f"Meilisearch task {task_uid} timed out")


def configure_hybrid_index(client: httpx.Client, host: str, key: str, index: str, embedder: str, model: str) -> None:
    check = client.get(f"{host}/indexes/{index}", headers=_headers(key))
    if check.status_code == 404:
        r = client.post(f"{host}/indexes", json={"uid": index, "primaryKey": "id"}, headers=_headers(key))
        if r.status_code in (200, 201, 202):
            wait_task(client, host, key, r.json()["taskUid"])

    settings_payload = {
        "searchableAttributes": ["file_name", "relative_path", "folder_name", "directory_path", "content"],
        "filterableAttributes": [
            "file_path", "relative_path", "directory_path", "extension", "last_modified", "size",
            "repository", "source_type", "source_id", "folder_name", "kind",
        ],
        "embedders": {
            embedder: {
                "source": "huggingFace",
                "model": model,
                "documentTemplate": "{{doc.repository}} {{doc.file_name}} {{doc.file_path}}: {{doc.content|truncatewords:250}}",
            }
        },
    }
    sr = client.patch(f"{host}/indexes/{index}/settings", json=settings_payload, headers=_headers(key))
    sr.raise_for_status()
    wait_task(client, host, key, sr.json()["taskUid"], timeout=300.0)


def smoke_test_embedder(client: httpx.Client, host: str, key: str, index: str, embedder: str) -> None:
    sample = [{
        "id": "smoke_test_doc",
        "repository": "myragdb",
        "file_path": "smoke_test.md",
        "title": "Smoke Test",
        "file_name": "smoke_test.md",
        "relative_path": "smoke_test.md",
        "folder_name": "",
        "directory_path": "",
        "extension": ".md",
        "last_modified": 0,
        "size": 0,
        "source_type": "repository",
        "source_id": "myragdb",
        "kind": "smoke",
        "content": "Hybrid search smoke test verifying Meilisearch local huggingFace embedder.",
    }]
    ar = client.post(f"{host}/indexes/{index}/documents", json=sample, headers=_headers(key))
    ar.raise_for_status()
    wait_task(client, host, key, ar.json()["taskUid"], timeout=300.0)
    q = client.post(
        f"{host}/indexes/{index}/search",
        json={"q": "local huggingFace embedder", "hybrid": {"embedder": embedder, "semanticRatio": 0.5}},
        headers=_headers(key),
    )
    q.raise_for_status()
    hits = q.json().get("hits", [])
    if not hits:
        raise RuntimeError("Smoke test hybrid search returned 0 hits")
    dr = client.delete(f"{host}/indexes/{index}/documents/smoke_test_doc", headers=_headers(key))
    dr.raise_for_status()
    wait_task(client, host, key, dr.json()["taskUid"])


def iter_repo_documents(repositories: list[dict[str, Any]]) -> list[dict[str, Any]]:
    docs: list[dict[str, Any]] = []
    for repo in repositories:
        if not repo.get("enabled", True):
            continue
        name = repo.get("name")
        root = Path(repo.get("path", ""))
        if not name or not root.is_dir():
            continue
        # Honor the repo's own exclude patterns with the same directory rule the watcher's
        # FileScanner._should_exclude_dir uses, so full rescans and live updates agree (2026-12-17).
        repo_excludes = [
            pat.replace("**/", "").replace("/**", "")
            for pat in ((repo.get("file_patterns") or {}).get("exclude") or [])
        ]
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [
                d for d in dirnames
                if d not in EXCLUDE_DIRS and not d.startswith(".")
                and not any(
                    fnmatch.fnmatch(str((Path(dirpath) / d).relative_to(root)), pat)
                    for pat in repo_excludes
                )
            ]
            for fn in filenames:
                p = Path(dirpath) / fn
                if p.suffix.lower() not in INCLUDE_EXTS:
                    continue
                try:
                    if p.stat().st_size > MAX_FILE_BYTES:
                        continue
                    text = p.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                if not text.strip():
                    continue
                doc_id = hashlib.sha1(f"{name}:{p}".encode("utf-8")).hexdigest()
                stat = p.stat()
                docs.append({
                    "id": doc_id,
                    "repository": name,
                    "file_path": str(p),
                    "title": p.name,
                    "file_name": p.name,
                    "relative_path": p.relative_to(root).as_posix(),
                    "folder_name": p.parent.name,
                    "directory_path": str(p.parent),
                    "extension": p.suffix.lower(),
                    "last_modified": int(stat.st_mtime),
                    "size": stat.st_size,
                    "source_type": "repository",
                    "source_id": name,
                    "kind": "file",
                    "content": text[:MAX_CONTENT_CHARS],
                })
    for gdoc in collect_all_enabled_repos(repositories):
        doc_id = hashlib.sha1(gdoc.doc_id.encode("utf-8")).hexdigest()
        file_path = str(gdoc.file_path)
        file_path_obj = Path(file_path)
        try:
            stat = file_path_obj.stat()
            modified = int(stat.st_mtime)
            size = stat.st_size
        except OSError:
            modified = 0
            size = len(gdoc.content.encode("utf-8"))
        docs.append({
            "id": doc_id,
            "repository": gdoc.repository,
            "file_path": file_path,
            "title": gdoc.title,
            "file_name": file_path_obj.name or gdoc.title,
            "relative_path": file_path_obj.name or gdoc.title,
            "folder_name": file_path_obj.parent.name,
            "directory_path": str(file_path_obj.parent),
            "extension": file_path_obj.suffix.lower(),
            "last_modified": modified,
            "size": size,
            "source_type": "repository",
            "source_id": gdoc.repository,
            "kind": gdoc.kind,
            "content": gdoc.content[:MAX_CONTENT_CHARS],
        })
    return docs


def iter_directory_documents(directories: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Scan enabled managed directories into the same filterable native shape."""
    docs: list[dict[str, Any]] = []
    for directory in directories:
        path = str(directory.get("path") or "")
        directory_id = int(directory["id"])
        if not path or not Path(path).is_dir():
            continue
        for scanned in DirectoryScanner(path, directory_id).scan():
            file_path = Path(scanned.file_path)
            try:
                stat = file_path.stat()
                modified, size = int(stat.st_mtime), stat.st_size
            except OSError:
                modified, size = 0, scanned.size_bytes
            docs.append({
                "id": generate_document_id(str(file_path)),
                "repository": None,
                "file_path": str(file_path),
                "title": file_path.name,
                "file_name": file_path.name,
                "relative_path": scanned.relative_path,
                "folder_name": file_path.parent.name,
                "directory_path": str(file_path.parent),
                "extension": scanned.file_type,
                "last_modified": modified,
                "size": size,
                "source_type": "directory",
                "source_id": str(directory_id),
                "kind": "file",
                "content": scanned.content[:MAX_CONTENT_CHARS],
            })
    return docs


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage Meilisearch 1.31.0 native hybrid index.")
    parser.add_argument("--index", default="files_hybrid_v2")
    parser.add_argument("--embedder", default="local-minilm")
    parser.add_argument("--model", default="sentence-transformers/all-MiniLM-L6-v2")
    parser.add_argument("--repos-config", default=str(REPO_ROOT / "config" / "repositories.yaml"))
    parser.add_argument("--batch-size", type=int, default=200)
    parser.add_argument("--staging", action="store_true")
    parser.add_argument("--smoke-only", action="store_true")
    args = parser.parse_args()

    key = os.getenv("MEILISEARCH_MASTER_KEY")
    if not key:
        print("ERROR: MEILISEARCH_MASTER_KEY is required", file=sys.stderr)
        return 1
    host = os.getenv("MEILISEARCH_HOST", "http://127.0.0.1:7700").rstrip("/")

    with httpx.Client(timeout=60.0) as client:
        configure_hybrid_index(client, host, key, args.index, args.embedder, args.model)
        smoke_test_embedder(client, host, key, args.index, args.embedder)
        print(f"Smoke test passed on index={args.index} embedder={args.embedder} ({args.model})")
        if args.smoke_only:
            return 0

        cfg = yaml.safe_load(Path(args.repos_config).read_text(encoding="utf-8"))
        repos = cfg.get("repositories", [])
        docs = iter_repo_documents(repos)
        docs.extend(iter_directory_documents(FileMetadataDatabase().list_directories(enabled_only=True)))
        print(f"Indexing {len(docs)} documents (including Graphify summaries) into {args.index}...")
        for i in range(0, len(docs), args.batch_size):
            batch = docs[i : i + args.batch_size]
            r = client.post(f"{host}/indexes/{args.index}/documents", json=batch, headers=_headers(key))
            r.raise_for_status()
            wait_task(client, host, key, r.json()["taskUid"], timeout=600.0)
            if (i // args.batch_size) % 10 == 0:
                print(f"  indexed {min(i + len(batch), len(docs))}/{len(docs)}")
    print("Staging reindex complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
