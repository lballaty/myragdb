# File: /Users/liborballaty/LocalProjects/GitHubProjectsDocuments/myragdb/tests/test_scanner_hidden_dirs.py
# Description: Verifies both file scanners skip hidden directories (credentials, tool state) during indexing.
# Author: Libor Ballaty <libor@arionetworks.com>, with Claude Opus 5.5 (myragdb-lead-05a8ae)
# Created: 2026-12-17

from myragdb.config import FilePatterns, RepositoryConfig
from myragdb.indexers.file_scanner import DirectoryScanner, FileScanner


def _make_tree(root):
    """Throwaway tree: one normal file, plus fake credentials inside hidden folders."""
    (root / "docs").mkdir()
    (root / "docs" / "guide.md").write_text("# Guide\nnormal content\n")
    (root / ".codex").mkdir()
    (root / ".codex" / "auth.json").write_text('{"token": "fake-test-token-not-real"}')
    (root / "sub" / ".claude").mkdir(parents=True)
    (root / "sub" / ".claude" / "settings.local.json").write_text('{"key": "fake"}')


def test_repository_scanner_skips_hidden_directories(tmp_path):
    _make_tree(tmp_path)
    config = RepositoryConfig(
        name="test-repo-hidden-dirs",
        path=str(tmp_path),
        file_patterns=FilePatterns(include=["**/*.md", "**/*.json"], exclude=[]),
    )
    found = sorted(f.file_path for f in FileScanner(config).scan())
    assert any(p.endswith("docs/guide.md") for p in found)
    assert not any("/.codex/" in p or "/.claude/" in p for p in found), found


def test_directory_scanner_skips_hidden_directories(tmp_path):
    _make_tree(tmp_path)
    scanner = DirectoryScanner(
        directory_path=str(tmp_path), directory_id=1,
        include_patterns=["**/*.md", "**/*.json"], exclude_patterns=[],
    )
    found = sorted(f.file_path for f in scanner.scan())
    assert any(p.endswith("docs/guide.md") for p in found)
    assert not any("/.codex/" in p or "/.claude/" in p for p in found), found
