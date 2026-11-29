from types import SimpleNamespace
from unittest.mock import Mock

from fastapi.testclient import TestClient

from myragdb.api import server
from myragdb.search import hybrid_search as hybrid_search_module
from myragdb.search.hybrid_search import HybridSearchEngine, HybridSearchResult


def _engine_with_native_backend(monkeypatch, hits):
    monkeypatch.setattr(hybrid_search_module.settings, "search_backend", "meilisearch_native")
    native_index = Mock()
    native_index.search.return_value = {"hits": hits}
    client = Mock()
    client.index.return_value = native_index
    engine = HybridSearchEngine(
        meilisearch_indexer=SimpleNamespace(client=client),
        vector_indexer=Mock(),
        query_rewriter=Mock(),
    )
    monkeypatch.setattr(engine, "_load_repository_priorities", lambda: {})
    return engine, native_index


def test_native_hybrid_search_uses_embedder_and_maps_results(monkeypatch):
    hit = {
        "id": "doc-1",
        "file_path": "/repos/MyRepo/src/HTTPRoute.py",
        "repository": "MyRepo",
        "file_name": "HTTPRoute.py",
        "relative_path": "src/HTTPRoute.py",
        "extension": ".py",
        "content": "class HTTPRoute:",
        "_rankingScore": 0.92,
    }
    engine, native_index = _engine_with_native_backend(monkeypatch, [hit])

    import asyncio
    results = asyncio.run(engine.hybrid_search(
        "HTTPRoute", limit=7, repository_filter="MyRepo", folder_filter="src",
        extension_filter=".py", directories=[4, 9], date_from="2026-01-02",
        date_to="2026-01-03",
    ))

    assert len(results) == 1
    result = results[0]
    assert result.file_path == hit["file_path"]
    assert result.repository == "MyRepo"
    assert result.keyword_score is None
    assert result.semantic_distance is None
    assert result.rrf_score == 0.92

    query, params = native_index.search.call_args.args
    assert query == "HTTPRoute"
    assert params["limit"] == 7
    assert params["hybrid"] == {"embedder": "local-minilm", "semanticRatio": 0.15}
    assert 'repository = "MyRepo"' in params["filter"]
    assert 'folder_name = "src"' in params["filter"]
    assert 'extension = ".py"' in params["filter"]
    assert 'source_type = "directory"' in params["filter"]
    assert 'source_id = "4"' in params["filter"]
    assert 'source_id = "9"' in params["filter"]
    assert "last_modified >=" in params["filter"]
    assert "last_modified <=" in params["filter"]
    engine.vector.collection.query.assert_not_called()


def test_native_hybrid_search_uses_balanced_ratio_for_plain_language(monkeypatch):
    engine, native_index = _engine_with_native_backend(monkeypatch, [])

    import asyncio
    assert asyncio.run(engine.hybrid_search("How does login work?")) == []

    params = native_index.search.call_args.args[1]
    assert params["hybrid"]["semanticRatio"] == 0.50
    engine.vector.collection.query.assert_not_called()


def test_native_search_response_keeps_optional_component_scores_null(monkeypatch):
    result = HybridSearchResult(
        document_id="doc-1",
        file_path="/repos/MyRepo/src/HTTPRoute.py",
        rrf_score=0.02,
        keyword_rank=None,
        semantic_rank=None,
        keyword_score=None,
        semantic_distance=None,
        snippet="class HTTPRoute:",
        repository="MyRepo",
        file_name="HTTPRoute.py",
        relative_path="src/HTTPRoute.py",
    )

    class Engine:
        async def hybrid_search(self, **kwargs):
            return [result]

    monkeypatch.setattr(server, "get_search_engines", lambda: (None, None, Engine()))
    response = TestClient(server.app).post("/search/hybrid", json={"query": "HTTPRoute", "repository_filter": "MyRepo"})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["results"][0]["keyword_score"] is None
    assert body["results"][0]["vector_score"] is None
