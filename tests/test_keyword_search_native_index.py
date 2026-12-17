# File: /Users/liborballaty/LocalProjects/GitHubProjectsDocuments/myragdb/tests/test_keyword_search_native_index.py
# Description: Keyword search reads the native index in native mode; MCP middleware binds to localhost by default.
# Author: Libor Ballaty <libor@arionetworks.com>, with Claude Opus 5.5 (myragdb-lead-05a8ae)
# Created: 2026-12-17

import inspect
from unittest.mock import MagicMock, patch

from myragdb.indexers import meilisearch_indexer as mi


def _indexer_without_network():
    """Build an indexer with stand-in indexes; never touches the live Meilisearch."""
    indexer = object.__new__(mi.MeilisearchIndexer)
    indexer.index = MagicMock(name="legacy_files")
    indexer.hybrid_index = MagicMock(name="files_hybrid_v2")
    indexer.dual_write_hybrid = True
    for idx in (indexer.index, indexer.hybrid_index):
        idx.search.return_value = {"hits": []}
    return indexer


def test_keyword_search_uses_native_index_in_native_mode():
    indexer = _indexer_without_network()
    with patch.object(mi.app_settings, "search_backend", "meilisearch_native"):
        indexer.search("anything", limit=5)
    indexer.hybrid_index.search.assert_called_once()
    indexer.index.search.assert_not_called()


def test_keyword_search_keeps_legacy_index_in_legacy_mode():
    indexer = _indexer_without_network()
    with patch.object(mi.app_settings, "search_backend", "legacy"):
        indexer.search("anything", limit=5)
    indexer.index.search.assert_called_once()
    indexer.hybrid_index.search.assert_not_called()


def test_mcp_middleware_binds_localhost_by_default():
    from mcp_server.http_middleware import start_server
    assert inspect.signature(start_server).parameters["host"].default == "127.0.0.1"
