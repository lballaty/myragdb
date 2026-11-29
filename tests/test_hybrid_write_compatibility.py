"""Regression tests for legacy/native Meilisearch dual writes."""

import hashlib
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from myragdb.indexers.file_scanner import ScannedFile
from myragdb.indexers.meilisearch_indexer import MeilisearchIndexer, MeilisearchWriteError
from myragdb.utils.id_generator import generate_document_id


def _indexer(tmp_path):
    path = tmp_path / "src" / "search.py"
    path.parent.mkdir(parents=True)
    path.write_text("def hybrid_search():\n    return True\n", encoding="utf-8")

    indexer = MeilisearchIndexer.__new__(MeilisearchIndexer)
    indexer.index_name = "files"
    indexer.dual_write_hybrid = True
    indexer.index = Mock()
    indexer.hybrid_index = Mock()
    indexer.metadata_db = Mock()
    indexer.last_indexed_time = {}
    task = SimpleNamespace(task_uid=123)
    indexer.index.add_documents.return_value = task
    indexer.hybrid_index.add_documents.return_value = SimpleNamespace(task_uid=456)
    scanned = ScannedFile(
        file_path=str(path),
        content=path.read_text(encoding="utf-8"),
        file_type=".py",
        size_bytes=path.stat().st_size,
        relative_path="src/search.py",
        repository_name="Demo",
    )
    return indexer, scanned, task


def test_single_file_write_updates_legacy_and_staging_indexes(tmp_path):
    indexer, scanned, legacy_task = _indexer(tmp_path)

    document_id = indexer.index_file(scanned)

    indexer.index.add_documents.assert_called_once()
    indexer.hybrid_index.add_documents.assert_called_once()
    native = indexer.hybrid_index.add_documents.call_args.args[0][0]
    assert native["id"] == hashlib.sha1(
        f"Demo:{scanned.file_path}".encode("utf-8")
    ).hexdigest()
    assert native["file_name"] == "search.py"
    assert native["kind"] == "file"
    assert document_id == generate_document_id(scanned.file_path)
    assert indexer.last_indexed_time[scanned.file_path] > 0
    assert indexer.last_write_task_uids == [123, 456]
    assert legacy_task.task_uid == 123


def test_batch_write_updates_both_indexes(tmp_path):
    indexer, scanned, _ = _indexer(tmp_path)

    assert indexer.index_files_batch([scanned], batch_size=1, incremental=False) == 1

    indexer.index.add_documents.assert_called_once()
    indexer.hybrid_index.add_documents.assert_called_once()
    indexer.metadata_db.update_file_metadata.assert_called_once()


def test_native_write_failure_is_not_swallowed_by_batch_indexer(tmp_path):
    indexer, scanned, _ = _indexer(tmp_path)
    indexer.hybrid_index.add_documents.side_effect = RuntimeError("candidate unavailable")

    with pytest.raises(MeilisearchWriteError, match="files_hybrid_v2 rejected"):
        indexer.index_files_batch([scanned], batch_size=1, incremental=False)


def test_legacy_write_failure_prevents_native_write(tmp_path):
    indexer, scanned, _ = _indexer(tmp_path)
    indexer.index.add_documents.side_effect = RuntimeError("legacy unavailable")

    with pytest.raises(MeilisearchWriteError, match="(?i)legacy.*rejected"):
        indexer.index_file(scanned)

    indexer.hybrid_index.add_documents.assert_not_called()


def test_wait_for_pending_tasks_accepts_meilisearch_task_results_objects(tmp_path):
    indexer, _, _ = _indexer(tmp_path)
    indexer.client = Mock()
    indexer.client.get_tasks.return_value = SimpleNamespace(results=[])

    assert indexer.wait_for_pending_tasks(timeout=1) is True


def test_delete_resolves_candidate_id_before_removing_legacy_document(tmp_path):
    indexer, scanned, _ = _indexer(tmp_path)
    indexer.index.search.return_value = {"hits": [{"repository": "Demo"}]}
    calls = Mock()
    calls.attach_mock(indexer.index.search, "lookup")
    calls.attach_mock(indexer.index.delete_document, "legacy_delete")
    calls.attach_mock(indexer.hybrid_index.delete_document, "native_delete")

    indexer.delete_document(scanned.file_path)

    expected_candidate_id = hashlib.sha1(
        f"Demo:{scanned.file_path}".encode("utf-8")
    ).hexdigest()
    indexer.index.search.assert_called_once()
    indexer.index.delete_document.assert_called_once_with(generate_document_id(scanned.file_path))
    indexer.hybrid_index.delete_document.assert_called_once_with(expected_candidate_id)
    assert [call[0] for call in calls.mock_calls] == ["lookup", "legacy_delete", "native_delete"]
