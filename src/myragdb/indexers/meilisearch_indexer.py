# File: /Users/liborballaty/LocalProjects/GitHubProjectsDocuments/myragdb/src/myragdb/indexers/meilisearch_indexer.py
# Description: Meilisearch keyword indexing optimized for 2M+ files with 128GB RAM
# Author: Libor Ballaty <libor@arionetworks.com>
# Created: 2026-01-04

import hashlib
import os
import time
from pathlib import Path
from typing import List, Optional, Dict, Any
from dataclasses import dataclass
from datetime import datetime

import meilisearch
from meilisearch.index import Index

from myragdb.indexers.file_scanner import ScannedFile
from myragdb.utils.id_generator import generate_document_id
from myragdb.config import settings as app_settings
from myragdb.db.file_metadata import FileMetadataDatabase


class MeilisearchWriteError(RuntimeError):
    """Raised when either side of the rollback-safe dual write fails."""


@dataclass
class MeilisearchResult:
    """
    Result from Meilisearch keyword search.

    Business Purpose: Represents a single search result with all information
    needed for display and hybrid ranking fusion.

    Example:
        result = MeilisearchResult(
            id="xK7JmH9vQpL2...",
            file_path="/path/to/file.py",
            repository="MyProject",
            score=0.95,
            snippet="def authenticate_user...",
            file_type=".py"
        )
    """
    id: str
    file_path: str
    repository: str
    score: float
    snippet: str
    file_type: str
    relative_path: str
    folder_name: str
    file_name: str


class MeilisearchIndexer:
    """
    Meilisearch keyword search indexer optimized for 2M+ files on 128GB RAM.

    Business Purpose: Provides ultra-fast keyword-based search using Meilisearch's
    Rust-based engine with memory-mapped indexes. Designed for massive scale
    with intelligent batching and incremental indexing.

    Architecture:
    - Searchable: file_name, folder_name, content (ranked in priority order)
    - Filterable: file_path, extension, last_modified, size (exact lookups)
    - Primary Key: Base64 hash of absolute path (matches ChromaDB IDs)
    - Batching: 50,000 documents per batch for optimal throughput
    - Memory: Configured for 32GiB max indexing memory

    Example:
        indexer = MeilisearchIndexer(
            host="http://localhost:7700",
            api_key="masterKey"
        )
        indexer.index_files(scanned_files, batch_size=50000)
        results = indexer.search("authentication", folder_filter="src/auth")
    """

    def __init__(
        self,
        host: Optional[str] = None,
        api_key: Optional[str] = None,
        index_name: Optional[str] = None
    ):
        """
        Initialize Meilisearch indexer.

        Args:
            host: Meilisearch server URL (defaults to config setting)
            api_key: Master API key for Meilisearch (defaults to config setting)
            index_name: Name of the Meilisearch index (defaults to config setting)
        """
        # Use config defaults if not provided
        host = host or app_settings.meilisearch_host
        api_key = api_key or app_settings.meilisearch_api_key
        index_name = index_name or app_settings.meilisearch_index

        # Initialize client with API key
        self.client = meilisearch.Client(host, api_key)
        self.index_name = index_name
        self.index: Index = self.client.index(index_name)
        self.dual_write_hybrid = index_name == "files"
        self.hybrid_index: Index = self.client.index("files_hybrid_v2")
        self._configure_index()

        # Track last indexed time for incremental updates (persistent across restarts)
        self.metadata_db = FileMetadataDatabase()
        self.last_indexed_time: Dict[str, float] = {}
        self.last_write_task_uids: List[int] = []

    def _native_document(self, document: Dict[str, Any]) -> Dict[str, Any]:
        """Map a legacy document to the matching native-index shape and stable ID."""
        native = dict(document)
        source_type = native.get("source_type")
        file_path = str(native.get("file_path") or "")
        repository = native.get("repository")
        if source_type == "repository" and repository:
            native["id"] = hashlib.sha1(f"{repository}:{file_path}".encode("utf-8")).hexdigest()
        else:
            native["id"] = generate_document_id(file_path)
        native["title"] = native.get("file_name") or Path(file_path).name
        native["kind"] = native.get("kind") or "file"
        return native

    def _add_documents_to_indexes(self, documents: List[Dict[str, Any]]):
        """Write the same mutation to the legacy and rollback indexes."""
        try:
            legacy_task = self.index.add_documents(documents)
        except Exception as exc:
            raise MeilisearchWriteError(
                f"Legacy Meilisearch index '{self.index_name}' rejected {len(documents)} document(s)"
            ) from exc

        tasks = [legacy_task]
        if self.dual_write_hybrid:
            native_documents = [self._native_document(document) for document in documents]
            try:
                tasks.append(self.hybrid_index.add_documents(native_documents))
            except Exception as exc:
                raise MeilisearchWriteError(
                    f"Legacy index '{self.index_name}' accepted {len(documents)} document(s), "
                    "but files_hybrid_v2 rejected the matching rollback update"
                ) from exc
        self.last_write_task_uids = [
            int(uid)
            for task in tasks
            if (uid := getattr(task, "task_uid", getattr(task, "uid", None))) is not None
        ]
        return legacy_task

    def _native_document_id_for_path(self, file_path: str) -> str:
        """Recover the existing candidate ID; repository IDs match the staging builder."""
        escaped_path = file_path.replace("\\", "\\\\").replace('"', '\\"')
        response = self.index.search("", {
            "filter": f'file_path = "{escaped_path}"',
            "limit": 1,
            "attributesToRetrieve": ["repository"],
        })
        hits = response.get("hits", [])
        repository = hits[0].get("repository") if hits else None
        if repository:
            return hashlib.sha1(f"{repository}:{file_path}".encode("utf-8")).hexdigest()
        return generate_document_id(file_path)

    def _configure_index(self) -> None:
        """
        Configure Meilisearch index settings for optimal 2M+ file performance.

        Business Purpose: Sets up searchable attributes (inverted index for fuzzy search)
        and filterable attributes (lookup table for exact filtering), plus ranking rules
        to prioritize file_name > folder_name > content matches.

        Settings:
        - searchableAttributes: Ranked in priority order (affects relevance scoring)
        - filterableAttributes: Enable fast exact-match filtering
        - rankingRules: Control result ordering (typo tolerance, proximity, etc.)
        - displayedAttributes: All fields visible in results

        This configuration is optimized for:
        - Fast folder/file name matching
        - Scoped searches (filter by path/extension first, then search)
        - Typo-tolerant search
        - 128GB RAM with memory-mapped indexes
        """
        try:
            # Searchable attributes (inverted index - ranked priority)
            self.index.update_searchable_attributes([
                'file_name',       # Highest priority: exact file name matches
                'relative_path',   # High priority: full relative path matches
                'folder_name',     # Medium priority: immediate parent folder matches
                'directory_path',  # Medium priority: full directory path matches
                'content'          # Lower priority: content matches
            ])

            # Filterable attributes (lookup table - exact matches)
            self.index.update_filterable_attributes([
                'file_path',      # Full absolute path
                'relative_path',  # Relative path from repo root
                'directory_path', # Full parent directory path
                'extension',      # File type (.py, .md, .js, etc.)
                'last_modified',  # Timestamp for incremental indexing
                'size',           # File size in bytes
                'repository',     # Repository name (for backward compatibility)
                'source_type',    # Source type: 'repository' or 'directory'
                'source_id',      # Source ID: repository name or directory ID
                'folder_name'     # Folder name (also searchable)
            ])

            # Ranking rules (order matters - earlier rules have higher weight)
            self.index.update_ranking_rules([
                'words',      # Number of matching query words
                'typo',       # Fewer typos = higher rank
                'proximity',  # Closer words = higher rank
                'attribute',  # Earlier in searchableAttributes = higher rank
                'exactness'   # Exact matches rank higher
            ])

            print(f"[Meilisearch] Index '{self.index_name}' configured successfully")

        except Exception as e:
            print(f"[Meilisearch] Warning: Failed to configure index: {e}")
            print(f"[Meilisearch] Index may already exist - continuing...")

    def _create_document(self, scanned_file: ScannedFile) -> Dict[str, Any]:
        """
        Create Meilisearch document from scanned file.

        Business Purpose: Transforms file metadata into Meilisearch document format
        with deterministic Base64 ID matching ChromaDB for perfect parity. Supports
        both repository and directory sources via source_type and source_id fields.

        Args:
            scanned_file: Scanned file with metadata and content

        Returns:
            Dictionary ready for Meilisearch indexing

        Example:
            doc = self._create_document(scanned_file)
            # {
            #     'id': 'xK7JmH9vQpL2...',
            #     'file_path': '/path/to/file.py',
            #     'file_name': 'file.py',
            #     'folder_name': 'to',
            #     'source_type': 'repository' or 'directory',
            #     'source_id': 'MyProject' or '1',
            #     'content': 'def main()...',
            #     ...
            # }
        """
        file_path_obj = Path(scanned_file.file_path)

        # Generate deterministic ID (same as ChromaDB)
        doc_id = generate_document_id(scanned_file.file_path)

        # Extract folder name (parent directory name)
        folder_name = file_path_obj.parent.name

        # Truncate content to 100k chars for indexing performance
        # (full content stored in filesystem, this is for search only)
        content_truncated = scanned_file.content[:100000] if scanned_file.content else ""

        # Get file stats
        try:
            stat = os.stat(scanned_file.file_path)
            last_modified = int(stat.st_mtime)
            size = stat.st_size
        except OSError:
            last_modified = int(time.time())
            size = len(scanned_file.content) if scanned_file.content else 0

        # Determine source type and source ID
        if scanned_file.repository_name:
            source_type = 'repository'
            source_id = scanned_file.repository_name
        else:
            source_type = 'directory'
            source_id = str(scanned_file.directory_id)

        return {
            'id': doc_id,
            'file_path': scanned_file.file_path,
            'file_name': file_path_obj.name,
            'folder_name': folder_name,
            'directory_path': str(file_path_obj.parent),
            'extension': scanned_file.file_type,
            'repository': scanned_file.repository_name,  # Kept for backward compatibility
            'source_type': source_type,                  # New: 'repository' or 'directory'
            'source_id': source_id,                      # New: repo name or directory ID
            'relative_path': scanned_file.relative_path,
            'content': content_truncated,
            'last_modified': last_modified,
            'size': size
        }

    def index_file(self, scanned_file: ScannedFile) -> str:
        """
        Index a single file (use index_files_batch for production).

        Business Purpose: Adds or updates a single file in the search index.
        For 2M+ files, use index_files_batch instead for better performance.

        Args:
            scanned_file: File to index

        Returns:
            Document ID

        Example:
            doc_id = indexer.index_file(scanned_file)
            print(f"Indexed: {doc_id}")
        """
        doc = self._create_document(scanned_file)
        self._add_documents_to_indexes([doc])
        self.last_indexed_time[scanned_file.file_path] = time.time()
        return doc['id']

    def index_files_batch(
        self,
        files: List[ScannedFile],
        batch_size: int = 50000,
        incremental: bool = True
    ) -> int:
        """
        Index multiple files in batches (optimized for 2M+ files).

        Business Purpose: Efficiently indexes massive numbers of files by batching
        writes to Meilisearch. Uses 50k batch size for optimal throughput on 128GB RAM.
        Supports incremental indexing (only process changed files).

        Args:
            files: List of files to index
            batch_size: Documents per batch (default: 50,000 for optimal RAM usage)
            incremental: Only index files modified since last_indexed_time

        Returns:
            Number of files successfully indexed

        Example:
            # Full re-index
            count = indexer.index_files_batch(files, incremental=False)

            # Incremental update (only changed files)
            count = indexer.index_files_batch(files, incremental=True)
            print(f"Indexed {count} new/changed files")
        """
        indexed = 0
        batch_docs = []
        skipped_unchanged = 0

        start_time = time.time()
        print(f"[Meilisearch] Starting batch indexing: {len(files)} files, batch_size={batch_size}, incremental={incremental}")

        for i, scanned_file in enumerate(files):
            try:
                # Incremental indexing: skip if file hasn't changed
                if incremental:
                    try:
                        stat = os.stat(scanned_file.file_path)
                        file_mtime = stat.st_mtime
                        last_indexed = self.metadata_db.get_last_indexed_time(scanned_file.file_path)

                        if file_mtime <= last_indexed:
                            skipped_unchanged += 1
                            continue
                    except OSError:
                        pass  # File doesn't exist, skip mtime check

                # Create document
                doc = self._create_document(scanned_file)
                batch_docs.append(doc)

                # Determine source type and source ID (same logic as _create_document)
                if scanned_file.repository_name:
                    source_type = 'repository'
                    source_id = scanned_file.repository_name
                else:
                    source_type = 'directory'
                    source_id = str(scanned_file.directory_id)

                # Update metadata database
                # repository can be None for directory-sourced files
                self.metadata_db.update_file_metadata(
                    scanned_file.file_path,
                    scanned_file.repository_name,
                    'keyword',
                    source_type=source_type,
                    source_id=source_id
                )

                # Send batch when full
                if len(batch_docs) >= batch_size:
                    task = self._add_documents_to_indexes(batch_docs)
                    indexed += len(batch_docs)
                    print(f"[Meilisearch] Indexed batch: {indexed}/{len(files)} files (task_uid={task.task_uid})")
                    batch_docs = []

                # Progress logging every 10k files
                if (i + 1) % 10000 == 0:
                    elapsed = time.time() - start_time
                    rate = (i + 1) / elapsed
                    print(f"[Meilisearch] Progress: {i+1}/{len(files)} scanned ({rate:.1f} files/sec)")

            except MeilisearchWriteError:
                raise
            except Exception as e:
                print(f"[Meilisearch] Error indexing {scanned_file.file_path}: {e}")
                continue

        # Send remaining batch
        if batch_docs:
            task = self._add_documents_to_indexes(batch_docs)
            indexed += len(batch_docs)
            print(f"[Meilisearch] Indexed final batch: {indexed} files (task_uid={task.task_uid})")

        elapsed = time.time() - start_time
        rate = indexed / elapsed if elapsed > 0 else 0
        print(f"[Meilisearch] Batch indexing complete: {indexed} indexed, {skipped_unchanged} skipped (unchanged)")
        print(f"[Meilisearch] Performance: {rate:.1f} files/sec, {elapsed:.1f} seconds total")

        return indexed

    def index_directory(
        self,
        directory_path: str,
        directory_id: int,
        incremental: bool = True,
        batch_size: int = 50000
    ) -> int:
        """
        Index all files in a non-repository directory.

        Business Purpose: Scans a managed directory for indexable files and
        indexes them with source_type='directory' and source_id=directory_id.
        Supports incremental indexing to only update changed files.

        Args:
            directory_path: Absolute path to directory
            directory_id: Database ID of the managed directory
            incremental: Only index files modified since last indexing
            batch_size: Documents per batch (default: 50,000)

        Returns:
            Number of files successfully indexed

        Example:
            count = indexer.index_directory("/path/to/docs", directory_id=1)
            print(f"Indexed {count} files from directory")
        """
        from myragdb.indexers.file_scanner import DirectoryScanner

        print(f"[Meilisearch] Starting directory indexing: {directory_path} (ID={directory_id})")

        # Scan directory for files
        scanner = DirectoryScanner(directory_path, directory_id)
        files = list(scanner.scan())

        if not files:
            print(f"[Meilisearch] No files found in directory: {directory_path}")
            return 0

        print(f"[Meilisearch] Found {len(files)} files in directory, indexing...")

        # Use batch indexing for performance
        return self.index_files_batch(files, batch_size=batch_size, incremental=incremental)

    def search(
        self,
        query: str,
        limit: int = 10,
        folder_filter: Optional[str] = None,
        extension_filter: Optional[str] = None,
        repository_filter: Optional[str] = None,
        directories: Optional[List[int]] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None
    ) -> List[MeilisearchResult]:
        """
        Search indexed files using keyword search with optional filters.

        Business Purpose: Finds files matching query using typo-tolerant keyword search.
        Supports scoped searching (filter by folder/extension/source first, then search within
        that subset) for instant searches even with 2M+ files. Can filter by repositories,
        managed directories, and date ranges.

        Args:
            query: Search query string
            limit: Maximum number of results
            folder_filter: Filter to specific folder name (e.g., "src/auth")
            extension_filter: Filter by file extension (e.g., ".py")
            repository_filter: Filter by repository name
            directories: Optional list of directory IDs to search (None = all)
            date_from: Optional start date filter (ISO 8601 format: YYYY-MM-DD)
            date_to: Optional end date filter (ISO 8601 format: YYYY-MM-DD)

        Returns:
            List of MeilisearchResult objects sorted by relevance

        Example:
            # Basic search
            results = indexer.search("authentication flow", limit=10)

            # Directory-scoped search
            results = indexer.search(
                "config",
                directories=[1, 2],  # Search only in directories 1 and 2
                extension_filter=".py"
            )

            # Repository-specific search
            results = indexer.search(
                "JWT",
                repository_filter="MyProject"
            )
        """
        try:
            # Build filter expression
            filters = []
            if folder_filter:
                # Exact match on folder_name
                filters.append(f'folder_name = "{folder_filter}"')
            if extension_filter:
                filters.append(f'extension = "{extension_filter}"')
            if repository_filter:
                filters.append(f'repository = "{repository_filter}"')

            # Add directory filtering (multiple directories with OR logic)
            # Must check both source_type='directory' AND source_id matches
            if directories:
                # Build filter: source_type = "directory" AND (source_id = "1" OR source_id = "2" ...)
                dir_filters = [f'source_id = "{d}"' for d in directories]
                if len(dir_filters) == 1:
                    # Single directory: source_type = "directory" AND source_id = "X"
                    filters.append(f'(source_type = "directory" AND {dir_filters[0]})')
                else:
                    # Multiple directories: source_type = "directory" AND (id1 OR id2 OR id3)
                    filters.append(f'(source_type = "directory" AND ({" OR ".join(dir_filters)}))')

            # Add date range filtering (last_modified is Unix timestamp in seconds)
            if date_from or date_to:
                import datetime
                date_filters = []
                if date_from:
                    # Convert ISO 8601 date to Unix timestamp (beginning of day)
                    date_obj = datetime.datetime.strptime(date_from, "%Y-%m-%d")
                    timestamp_from = int(date_obj.timestamp())
                    date_filters.append(f'last_modified >= {timestamp_from}')
                if date_to:
                    # Convert ISO 8601 date to Unix timestamp (end of day)
                    date_obj = datetime.datetime.strptime(date_to, "%Y-%m-%d")
                    # Add 23:59:59 to get end of day
                    date_obj = date_obj.replace(hour=23, minute=59, second=59)
                    timestamp_to = int(date_obj.timestamp())
                    date_filters.append(f'last_modified <= {timestamp_to}')
                if date_filters:
                    filters.append(' AND '.join(date_filters))

            filter_str = ' AND '.join(filters) if filters else None

            # Execute search
            search_params = {
                'limit': limit,
                'attributesToHighlight': ['content'],
                'attributesToCrop': ['content'],
                'cropLength': 600,
                'showRankingScore': True,  # CRITICAL: Without this, _rankingScore returns 0
            }
            if filter_str:
                search_params['filter'] = filter_str

            # In native mode the clean native index is the search source of truth. The legacy
            # `files` index is kept only for rollback and still holds stale worktree/hidden-folder
            # copies, so keyword search must not read it (2026-12-17).
            search_index = (
                self.hybrid_index
                if self.dual_write_hybrid and app_settings.search_backend == "meilisearch_native"
                else self.index
            )
            response = search_index.search(query, search_params)

            # Convert to MeilisearchResult objects
            results = []
            for hit in response.get('hits', []):
                # Extract snippet (use highlighted content if available)
                snippet = ''
                if '_formatted' in hit and 'content' in hit['_formatted']:
                    snippet = hit['_formatted']['content'][:600]
                elif 'content' in hit:
                    snippet = hit['content'][:600]

                result = MeilisearchResult(
                    id=hit.get('id', ''),
                    file_path=hit.get('file_path', ''),
                    repository=hit.get('repository', ''),
                    score=hit.get('_rankingScore', 0.0),  # Meilisearch relevance score
                    snippet=snippet,
                    file_type=hit.get('extension', ''),
                    relative_path=hit.get('relative_path', ''),
                    folder_name=hit.get('folder_name', ''),
                    file_name=hit.get('file_name', '')
                )
                results.append(result)

            return results

        except Exception as e:
            print(f"[Meilisearch] Error during search: {e}")
            return []

    def get_document_count(self) -> int:
        """
        Get total number of indexed documents.

        Business Purpose: Provides statistics about index size for monitoring.

        Returns:
            Number of documents in index

        Example:
            count = indexer.get_document_count()
            print(f"Index contains {count:,} documents")
        """
        try:
            stats = self.index.get_stats()
            # stats is an IndexStats object, not a dict - access attribute directly
            return stats.number_of_documents if hasattr(stats, 'number_of_documents') else 0
        except Exception as e:
            print(f"[Meilisearch] Error getting document count: {e}")
            return 0

    def clear_index(self) -> None:
        """
        Delete all documents from index (WARNING: destructive).

        Business Purpose: Allows clean rebuild of index when needed.
        Use with caution - this removes all indexed data.

        Example:
            indexer.clear_index()
            # Re-index all files from scratch
        """
        try:
            task = self.index.delete_all_documents()
            print(f"[Meilisearch] Cleared index (task_uid={task.task_uid})")
            if self.dual_write_hybrid:
                hybrid_task = self.hybrid_index.delete_all_documents()
                print(f"[Meilisearch] Cleared rollback index (task_uid={hybrid_task.task_uid})")
            # Note: We don't clear metadata_db here as it persists across clears
        except Exception as e:
            print(f"[Meilisearch] Error clearing index: {e}")
            raise MeilisearchWriteError("Failed to clear both Meilisearch search indexes") from e

    def delete_document(self, file_path: str) -> None:
        """
        Remove a document from the index.

        Business Purpose: Allows removal of deleted files from index
        to keep it in sync with filesystem.

        Args:
            file_path: Absolute path of file to remove

        Example:
            indexer.delete_document("/path/to/deleted/file.py")
        """
        try:
            native_doc_id = self._native_document_id_for_path(file_path) if self.dual_write_hybrid else None
            doc_id = generate_document_id(file_path)
            task = self.index.delete_document(doc_id)
            print(f"[Meilisearch] Deleted document {doc_id} (task_uid={task.task_uid})")
            if self.dual_write_hybrid:
                self.hybrid_index.delete_document(native_doc_id)
            self.metadata_db.remove_file(file_path)
        except Exception as e:
            print(f"[Meilisearch] Error deleting document: {e}")
            raise MeilisearchWriteError(f"Failed to delete indexed document for path {file_path}") from e

    def wait_for_pending_tasks(self, timeout: int = 300) -> bool:
        """
        Wait for all pending indexing tasks to complete.

        Business Purpose: Ensures all documents are fully indexed before
        performing searches or getting statistics. Useful after bulk indexing.

        Args:
            timeout: Maximum seconds to wait (default: 300 = 5 minutes)

        Returns:
            True if all tasks completed, False if timeout

        Example:
            indexer.index_files_batch(files)
            indexer.wait_for_pending_tasks()
            count = indexer.get_document_count()  # Now accurate
        """
        start = time.time()
        while True:
            try:
                tasks = self.client.get_tasks()
                task_rows = getattr(tasks, "results", None)
                if task_rows is None:
                    task_rows = tasks.get("results", []) if isinstance(tasks, dict) else []
                pending = [
                    task for task in task_rows
                    if getattr(task, "status", task.get("status") if isinstance(task, dict) else None)
                    in {"enqueued", "processing"}
                ]

                if not pending:
                    print(f"[Meilisearch] All tasks completed")
                    return True

                if time.time() - start > timeout:
                    print(f"[Meilisearch] Timeout waiting for tasks: {len(pending)} still pending")
                    return False

                time.sleep(1)

            except Exception as e:
                print(f"[Meilisearch] Error waiting for tasks: {e}")
                return False
