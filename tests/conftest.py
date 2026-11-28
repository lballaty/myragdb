# File: /Users/liborballaty/LocalProjects/GitHubProjectsDocuments/myragdb/tests/conftest.py
# Description: Hermetic test fixtures isolating SQLite DBs and runtime env vars from live data/
# Author: Libor Ballaty <libor@arionetworks.com>
# Created: 2026-11-28

import os
import tempfile
from pathlib import Path

# Redirect runtime secrets and data directories BEFORE any test imports myragdb.api.server
_TEST_TMP_ROOT = Path(tempfile.mkdtemp(prefix="myragdb-pytest-"))
os.environ.setdefault("MEILISEARCH_MASTER_KEY", "test-meilisearch-key")
os.environ["MEILISEARCH_HOST"] = "http://127.0.0.1:17700"
os.environ.setdefault("MYRAGDB_API_TOKEN", "test-myragdb-api-token")
os.environ["MYRAGDB_DATA_DIR"] = str(_TEST_TMP_ROOT / "data")
os.environ["MYRAGDB_INDEX_DIR"] = str(_TEST_TMP_ROOT / "data" / "indexes")
os.environ["MYRAGDB_METADATA_DB"] = str(_TEST_TMP_ROOT / "data" / "metadata" / "myragdb.sqlite")

import pytest  # noqa: E402
import myragdb.db.file_metadata as file_metadata_mod  # noqa: E402
import myragdb.db.observability as observability_mod  # noqa: E402

_ORIG_FILE_METADATA_INIT = file_metadata_mod.FileMetadataDatabase.__init__
_ORIG_OBS_INIT = observability_mod.ObservabilityDatabase.__init__


@pytest.fixture(autouse=True)
def _hermetic_databases(tmp_path, monkeypatch):
    """Redirect default FileMetadataDatabase and ObservabilityDatabase paths to tmp_path."""
    meta_db_path = str(tmp_path / "file_metadata.db")
    obs_db_path = str(tmp_path / "observability.db")

    def _patched_meta_init(self, db_path: str = "data/file_metadata.db"):
        target = meta_db_path if db_path == "data/file_metadata.db" else db_path
        _ORIG_FILE_METADATA_INIT(self, target)

    def _patched_obs_init(self, db_path: str = "data/observability.db"):
        target = obs_db_path if db_path == "data/observability.db" else db_path
        _ORIG_OBS_INIT(self, target)

    monkeypatch.setattr(file_metadata_mod.FileMetadataDatabase, "__init__", _patched_meta_init)
    monkeypatch.setattr(observability_mod.ObservabilityDatabase, "__init__", _patched_obs_init)
    monkeypatch.setattr(file_metadata_mod, "_metadata_db_instance", None)
    yield
    monkeypatch.setattr(file_metadata_mod, "_metadata_db_instance", None)
