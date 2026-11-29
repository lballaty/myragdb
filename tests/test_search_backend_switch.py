import pytest
from pydantic import ValidationError

from myragdb.config import Settings


def test_search_backend_defaults_to_legacy(monkeypatch):
    monkeypatch.delenv("MYRAGDB_SEARCH_BACKEND", raising=False)
    assert Settings(_env_file=None).search_backend == "legacy"


def test_search_backend_accepts_native_value(monkeypatch):
    monkeypatch.setenv("MYRAGDB_SEARCH_BACKEND", "meilisearch_native")
    assert Settings(_env_file=None).search_backend == "meilisearch_native"


def test_search_backend_rejects_unknown_value(monkeypatch):
    monkeypatch.setenv("MYRAGDB_SEARCH_BACKEND", "meilisearch")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
