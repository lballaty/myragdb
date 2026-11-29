"""Regression tests for native-hybrid filter metadata generation."""

import importlib.util
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "reindex_meilisearch_hybrid.py"
SPEC = importlib.util.spec_from_file_location("reindex_meilisearch_hybrid", SCRIPT)
reindex = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(reindex)


def test_repository_documents_include_filter_fields(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    source = root / "src" / "search.py"
    source.parent.mkdir(parents=True)
    source.write_text("def hybrid_search():\n    return True\n", encoding="utf-8")
    monkeypatch.setattr(reindex, "collect_all_enabled_repos", lambda _repos: [])

    [document] = reindex.iter_repo_documents([{"name": "Demo", "path": str(root)}])

    assert document["repository"] == "Demo"
    assert document["relative_path"] == "src/search.py"
    assert document["file_name"] == "search.py"
    assert document["folder_name"] == "src"
    assert document["directory_path"] == str(source.parent)
    assert document["extension"] == ".py"
    assert document["last_modified"] > 0
    assert document["size"] == source.stat().st_size
    assert document["source_type"] == "repository"
    assert document["source_id"] == "Demo"


def test_managed_directory_documents_include_filter_fields(tmp_path):
    root = tmp_path / "documents"
    source = root / "notes" / "hybrid.md"
    source.parent.mkdir(parents=True)
    source.write_text("Hybrid search notes", encoding="utf-8")

    [document] = reindex.iter_directory_documents([{"id": 17, "path": str(root)}])

    assert document["repository"] is None
    assert document["relative_path"] == "notes/hybrid.md"
    assert document["file_name"] == "hybrid.md"
    assert document["folder_name"] == "notes"
    assert document["directory_path"] == str(source.parent)
    assert document["extension"] == ".md"
    assert document["last_modified"] > 0
    assert document["size"] == source.stat().st_size
    assert document["source_type"] == "directory"
    assert document["source_id"] == "17"
