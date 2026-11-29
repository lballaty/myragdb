# File: /Users/liborballaty/LocalProjects/GitHubProjectsDocuments/myragdb/src/myragdb/indexers/vector_indexer.py
# Description: Vector embedding indexing and semantic search using ChromaDB
# Author: Libor Ballaty <libor@arionetworks.com>
# Created: 2026-01-04

import os
from pathlib import Path
from typing import List, Optional
from dataclasses import dataclass

import chromadb
from sentence_transformers import SentenceTransformer

from myragdb.indexers.file_scanner import ScannedFile
from myragdb.utils.id_generator import generate_document_id
from myragdb.config import settings
from myragdb.db.file_metadata import FileMetadataDatabase


@dataclass
class VectorSearchResult:
    """
    Result from vector semantic search.

    Business Purpose: Represents a semantically similar document with
    similarity score and metadata. Supports both repository and directory
    sourced files.

    Example:
        # Repository file
        result = VectorSearchResult(
            file_path="/path/to/file.py",
            repository="MyProject",
            score=0.92,
            snippet="Authentication implementation...",
            file_type=".py",
            relative_path="src/auth.py"
        )

        # Directory file (repository=None)
        result = VectorSearchResult(
            file_path="/Users/Documents/file.md",
            repository=None,
            score=0.85,
            snippet="Content snippet...",
            file_type=".md",
            relative_path="file.md"
        )
    """
    file_path: str
    repository: Optional[str]  # None for directory-sourced files
    score: float
    snippet: str
    file_type: str
    relative_path: str


class VectorIndexer:
    """
    Vector embedding indexer for semantic search using ChromaDB.

    Business Purpose: Provides semantic search using vector embeddings.
    Finds conceptually similar documents even if they don't share keywords.
    Complements Meilisearch keyword search by understanding meaning, not just matching words.

    Example:
        indexer = VectorIndexer()
        indexer.index_file(scanned_file)
        results = indexer.search("user login process")
        # Finds docs about authentication even without exact keywords
    """

    def __init__(self, index_dir: Optional[str] = None, collection_name: str = "myragdb"):
        """
        Initialize vector indexer.

        Args:
            index_dir: Directory to store ChromaDB data
            collection_name: Name of ChromaDB collection
        """
        self.index_dir = index_dir or os.path.join(settings.index_dir, "vectors")
        self.collection_name = collection_name

        # Initialize ChromaDB
        self.client = self._init_chromadb()
        self.collection = self._get_or_create_collection()

        # Initialize embedding model
        self.model = self._load_embedding_model()

        # Track last indexed time for incremental updates (persistent across restarts)
        self.metadata_db = FileMetadataDatabase()

    def _init_chromadb(self) -> chromadb.Client:
        """
        Initialize ChromaDB client.

        Business Purpose: Sets up local ChromaDB instance for vector storage.

        Returns:
            ChromaDB client
        """
        Path(self.index_dir).mkdir(parents=True, exist_ok=True)

        return chromadb.PersistentClient(
            path=self.index_dir,
        )

    def _get_or_create_collection(self):
        """
        Get or create ChromaDB collection.

        Business Purpose: Manages collection lifecycle for storing embeddings.

        Returns:
            ChromaDB collection
        """
        try:
            return self.client.get_collection(name=self.collection_name)
        except:
            return self.client.create_collection(
                name=self.collection_name,
                metadata={"description": "MyRAGDB document embeddings"}
            )

    def _load_embedding_model(self) -> SentenceTransformer:
        """
        Load sentence embedding model.

        Business Purpose: Initializes the model that converts text to vectors.
        Using all-MiniLM-L6-v2 for fast CPU inference with good quality.

        Returns:
            SentenceTransformer model
        """
        print(f"Loading embedding model: {settings.embedding_model}")
        model = SentenceTransformer(settings.embedding_model)
        model.to(settings.embedding_device)
        return model

    def _get_chunk_size_for_file_type(self, file_type: str) -> int:
        """
        Get optimal chunk size based on file type.

        Business Purpose: Different file types have different optimal chunk sizes
        based on their structure and content density. Code files benefit from smaller
        chunks (function-level), while documentation needs larger chunks for context.

        Args:
            file_type: File extension (e.g., '.py', '.md', '.js')

        Returns:
            Optimal chunk size in characters

        Example:
            chunk_size = self._get_chunk_size_for_file_type('.md')
            # Returns 1800 for markdown documentation
        """
        # Code files: smaller chunks (function/class level)
        code_extensions = {'.py', '.js', '.ts', '.tsx', '.jsx', '.java', '.cpp', '.c', '.go', '.rs', '.dart'}

        # Documentation: larger chunks (section level)
        doc_extensions = {'.md', '.txt', '.rst', '.adoc'}

        # Config files: don't chunk (usually small and structure matters)
        config_extensions = {'.json', '.yaml', '.yml', '.toml', '.ini', '.cfg', '.conf'}

        if file_type in code_extensions:
            return 800  # ~300 tokens - good for function-level chunks
        elif file_type in doc_extensions:
            return 1800  # ~500 tokens - good for section-level chunks
        elif file_type in config_extensions:
            return 10000  # Large size to avoid chunking small config files
        else:
            return 1000  # Default size

    def _chunk_content(self, content: str, chunk_size: int = 1000) -> List[str]:
        """
        Split content into chunks for embedding.

        Business Purpose: Large documents need to be split into smaller pieces
        for better embedding quality and to stay within model limits.

        Args:
            content: Text content to chunk
            chunk_size: Maximum characters per chunk

        Returns:
            List of text chunks

        Example:
            chunks = self._chunk_content(long_document)
            # Each chunk is <= 1000 characters
        """
        if len(content) <= chunk_size:
            return [content]

        chunks = []
        words = content.split()
        current_chunk = []
        current_length = 0

        for word in words:
            word_length = len(word) + 1  # +1 for space
            if current_length + word_length > chunk_size:
                if current_chunk:  # Don't add empty chunks
                    chunks.append(' '.join(current_chunk))
                current_chunk = [word]
                current_length = word_length
            else:
                current_chunk.append(word)
                current_length += word_length

        # Add final chunk
        if current_chunk:
            chunks.append(' '.join(current_chunk))

        return chunks

    def index_file(self, scanned_file: ScannedFile) -> None:
        """
        Index a single file by creating embeddings.

        Business Purpose: Converts file content to vector embeddings and
        stores in ChromaDB for semantic search. Uses Base64 hash IDs that
        match Meilisearch for perfect document parity. Supports both repository
        and directory sources via source_type and source_id metadata.

        Args:
            scanned_file: File to index

        Example:
            indexer.index_file(scanned_file)
            # File is now searchable by semantic meaning
        """
        try:
            # Prepare content with file metadata for better semantic matching
            file_path_obj = Path(scanned_file.file_path)
            file_name = file_path_obj.name
            directory_path = str(file_path_obj.parent)

            # Determine source information
            if scanned_file.repository_name:
                source_type = 'repository'
                source_id = scanned_file.repository_name
                source_display = f"Repository: {scanned_file.repository_name}"
            else:
                source_type = 'directory'
                source_id = str(scanned_file.directory_id)
                source_display = f"Directory ID: {scanned_file.directory_id}"

            # Add metadata header to improve file/directory name matching
            # This allows vector search to match on file names even if not in content
            metadata_header = f"""File: {file_name}
Directory: {directory_path}
{source_display}
Type: {scanned_file.file_type}

"""

            # Combine metadata with content
            content_with_metadata = metadata_header + (scanned_file.content or "")

            # Chunk content if needed (using content-aware chunk size)
            chunk_size = self._get_chunk_size_for_file_type(scanned_file.file_type)
            chunks = self._chunk_content(content_with_metadata, chunk_size)

            # Generate embeddings
            embeddings = self.model.encode(chunks, show_progress_bar=False)

            # Prepare metadata and IDs
            ids = []
            metadatas = []
            documents = []

            # Generate base document ID (same as Meilisearch for parity)
            base_doc_id = generate_document_id(scanned_file.file_path)

            for i, (chunk, embedding) in enumerate(zip(chunks, embeddings)):
                chunk_id = f"{base_doc_id}::chunk_{i}"
                ids.append(chunk_id)

                metadata = {
                    "file_path": scanned_file.file_path,
                    "source_type": source_type,                  # 'repository' or 'directory'
                    "source_id": source_id,                      # repo name or directory ID
                    "file_type": scanned_file.file_type,
                    "extension": scanned_file.file_type,
                    "file_name": file_name,
                    "folder_name": file_path_obj.parent.name,
                    "directory_path": directory_path,
                    "last_modified": int(os.path.getmtime(scanned_file.file_path)) if os.path.exists(scanned_file.file_path) else 0,
                    "size": scanned_file.size_bytes,
                    "relative_path": scanned_file.relative_path,
                    "chunk_index": i,
                    "total_chunks": len(chunks)
                }
                # Only add repository field if not None (ChromaDB doesn't accept None values)
                if scanned_file.repository_name:
                    metadata["repository"] = scanned_file.repository_name

                metadatas.append(metadata)
                documents.append(chunk)

            # Add to collection
            self.collection.add(
                ids=ids,
                embeddings=embeddings.tolist(),
                metadatas=metadatas,
                documents=documents
            )

            # Update metadata database
            # repository can be None for directory-sourced files
            self.metadata_db.update_file_metadata(
                scanned_file.file_path,
                scanned_file.repository_name,
                'vector',
                source_type=source_type,
                source_id=source_id
            )

        except Exception as e:
            print(f"Error indexing file {scanned_file.file_path}: {e}")
            raise

    def index_files(self, files: List[ScannedFile], incremental: bool = True) -> int:
        """
        Index multiple files with optional incremental indexing.

        Business Purpose: Batch indexes files for better efficiency. With incremental
        mode enabled, skips files that haven't changed since last indexing.

        Args:
            files: List of files to index
            incremental: If True, skip unchanged files (default: True)

        Returns:
            Number of files successfully indexed

        Example:
            files = scan_repository(repo_config)
            count = indexer.index_files(files, incremental=True)
            print(f"Indexed {count} files")
        """
        indexed = 0
        skipped_unchanged = 0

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

                self.index_file(scanned_file)
                indexed += 1

                if (i + 1) % 10 == 0:
                    print(f"[Vector] Indexed {i + 1} files...")

            except Exception as e:
                print(f"[Vector] Error indexing {scanned_file.file_path}: {e}")
                continue

        print(f"[Vector] Indexing complete: {indexed} indexed, {skipped_unchanged} skipped (unchanged)")
        return indexed

    def index_directory(
        self,
        directory_path: str,
        directory_id: int,
        incremental: bool = True
    ) -> int:
        """
        Index all files in a non-repository directory.

        Business Purpose: Scans a managed directory for indexable files and
        indexes them with source_type='directory' and source_id=directory_id.
        Creates semantic embeddings for all files.
        Supports incremental indexing to only update changed files.

        Args:
            directory_path: Absolute path to directory
            directory_id: Database ID of the managed directory
            incremental: Only index files modified since last indexing

        Returns:
            Number of files successfully indexed

        Example:
            count = indexer.index_directory("/path/to/docs", directory_id=1)
            print(f"Indexed {count} files from directory")
        """
        from myragdb.indexers.file_scanner import DirectoryScanner

        print(f"[Vector] Starting directory indexing: {directory_path} (ID={directory_id})")

        # Scan directory for files
        scanner = DirectoryScanner(directory_path, directory_id)
        files = list(scanner.scan())

        if not files:
            print(f"[Vector] No files found in directory: {directory_path}")
            return 0

        print(f"[Vector] Found {len(files)} files in directory, indexing...")

        # Use batch indexing
        return self.index_files(files, incremental=incremental)

    def search(
        self,
        query: str,
        limit: int = 10,
        repository: Optional[str] = None,
        directories: Optional[List[int]] = None
    ) -> List[VectorSearchResult]:
        """
        Semantic search using vector similarity.

        Business Purpose: Finds documents semantically similar to query,
        even if they don't share exact keywords. Understands meaning and context.
        Supports filtering by repositories and managed directories.

        Args:
            query: Search query (natural language)
            limit: Maximum results to return
            repository: Optional repository filter
            directories: Optional list of directory IDs to search (None = all)

        Returns:
            List of VectorSearchResult sorted by similarity

        Example:
            # Query doesn't mention "JWT" but finds relevant auth docs
            results = indexer.search("secure user login", limit=5)
            for result in results:
                print(f"{result.relative_path}: {result.score:.2f}")

            # Search only in specific directories
            results = indexer.search("config", directories=[1, 2], limit=10)
        """
        results = []

        try:
            # Generate query embedding
            query_embedding = self.model.encode([query], show_progress_bar=False)[0]

            # Build where clause for filtering
            where_clause = None
            filters_list = []

            if repository:
                filters_list.append({"repository": repository})

            if directories:
                # Create OR condition for multiple directories
                dir_conditions = [{"source_id": str(d)} for d in directories]
                if len(dir_conditions) == 1:
                    filters_list.append(dir_conditions[0])
                else:
                    filters_list.append({"$or": dir_conditions})

            # Combine all filters
            if len(filters_list) == 0:
                where_clause = None
            elif len(filters_list) == 1:
                where_clause = filters_list[0]
            else:
                where_clause = {"$and": filters_list}

            # Search ChromaDB
            search_results = self.collection.query(
                query_embeddings=[query_embedding.tolist()],
                n_results=limit * 3,  # Get more, then dedupe by file
                where=where_clause
            )

            # Process results and deduplicate by file
            seen_files = set()

            if search_results['ids'] and len(search_results['ids'][0]) > 0:
                for i in range(len(search_results['ids'][0])):
                    metadata = search_results['metadatas'][0][i]
                    file_path = metadata['file_path']

                    # Deduplicate (one result per file, take highest scoring chunk)
                    if file_path in seen_files:
                        continue

                    seen_files.add(file_path)

                    # Calculate similarity score (ChromaDB returns distance, convert to similarity)
                    distance = search_results['distances'][0][i]
                    similarity = 1.0 / (1.0 + distance)  # Convert distance to similarity

                    # Get snippet from document chunk
                    snippet = search_results['documents'][0][i][:600]

                    result = VectorSearchResult(
                        file_path=file_path,
                        repository=metadata.get('repository'),  # Can be None for directory files
                        score=similarity,
                        snippet=snippet,
                        file_type=metadata.get('file_type', ''),
                        relative_path=metadata['relative_path']
                    )
                    results.append(result)

                    # Stop when we have enough unique files
                    if len(results) >= limit:
                        break

        except Exception as e:
            print(f"Error during vector search: {e}")
            raise

        return results

    def get_document_count(self) -> int:
        """
        Get total number of indexed chunks.

        Business Purpose: Provides statistics about index size.

        Returns:
            Number of chunks in index
        """
        return self.collection.count()

    def clear_index(self) -> None:
        """
        Delete all documents from index.

        Business Purpose: Allows clean rebuild of index.
        """
        self.client.delete_collection(name=self.collection_name)
        self.collection = self.client.create_collection(
            name=self.collection_name,
            metadata={"description": "MyRAGDB document embeddings"}
        )

    def delete_document(self, file_path: str) -> None:
        """
        Remove all chunks of a document from index.

        Business Purpose: Removes deleted files from index.

        Args:
            file_path: Path of file to remove
        """
        # Find all chunks for this file
        results = self.collection.get(
            where={"file_path": file_path}
        )

        if results['ids']:
            self.collection.delete(ids=results['ids'])
