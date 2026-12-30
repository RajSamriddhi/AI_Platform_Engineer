"""SQLite document/chunk registry paired with a persistent FAISS cosine-similarity index."""

from __future__ import annotations

import json
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import faiss
import numpy as np

from processing.chunker import Chunk


@dataclass
class SearchHit:
    """Single retrieved chunk with similarity score and metadata."""

    chunk_id: str
    score: float
    text: str
    metadata: dict[str, Any]


class MetadataAndVectorStore:
    """Persists document sync state, chunks, raw float32 embeddings, and a FAISS IndexFlatIP.

    Storing embeddings alongside chunks in SQLite makes incremental updates,
    renames, deletions, and exact metadata filtering atomic and straightforward:
    when a document is updated or deleted, we rebuild the compact in-memory
    IndexFlatIP (sub-millisecond for thousands of chunks) and persist it to disk.
    """

    def __init__(self, db_path: str, faiss_index_path: str) -> None:
        self.db_path = db_path
        self.faiss_index_path = faiss_index_path
        self._lock = threading.RLock()
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        Path(self.faiss_index_path).parent.mkdir(parents=True, exist_ok=True)

        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

        self._index: faiss.IndexFlatIP | None = None
        self._faiss_chunk_ids: list[str] = []
        self._load_or_rebuild_index()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    doc_id TEXT PRIMARY KEY,
                    file_name TEXT NOT NULL,
                    folder_path TEXT NOT NULL DEFAULT '',
                    mime_type TEXT NOT NULL DEFAULT '',
                    modified_time TEXT NOT NULL DEFAULT '',
                    md5_checksum TEXT NOT NULL DEFAULT '',
                    content_hash TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT 'gdrive',
                    status TEXT NOT NULL DEFAULT 'indexed',
                    reason TEXT NOT NULL DEFAULT '',
                    access_level TEXT NOT NULL DEFAULT 'standard',
                    is_archived INTEGER NOT NULL DEFAULT 0,
                    chunk_count INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS chunks (
                    chunk_id TEXT PRIMARY KEY,
                    doc_id TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    embedding_blob BLOB NOT NULL,
                    embedding_dim INTEGER NOT NULL,
                    FOREIGN KEY (doc_id) REFERENCES documents(doc_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_chunks_doc_id ON chunks(doc_id);
                """
            )
            self._conn.commit()

    def _load_or_rebuild_index(self) -> None:
        with self._lock:
            rows = self._conn.execute(
                "SELECT chunk_id, embedding_blob, embedding_dim FROM chunks ORDER BY doc_id, chunk_index"
            ).fetchall()
            if not rows:
                self._index = None
                self._faiss_chunk_ids = []
                return

            dim = int(rows[0]["embedding_dim"])
            vectors = np.vstack(
                [np.frombuffer(r["embedding_blob"], dtype=np.float32) for r in rows]
            )
            index = faiss.IndexFlatIP(dim)
            index.add(vectors)
            self._index = index
            self._faiss_chunk_ids = [r["chunk_id"] for r in rows]
            faiss.write_index(index, self.faiss_index_path)

    def get_all_documents(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM documents ORDER BY folder_path, file_name").fetchall()
            return {row["doc_id"]: dict(row) for row in rows}

    def list_documents(self, include_restricted: bool = True) -> list[dict[str, Any]]:
        with self._lock:
            if include_restricted:
                rows = self._conn.execute(
                    "SELECT * FROM documents ORDER BY folder_path, file_name"
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM documents WHERE access_level != 'restricted' ORDER BY folder_path, file_name"
                ).fetchall()
            return [dict(r) for r in rows]

    def find_indexed_by_content_hash(self, content_hash: str, exclude_doc_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM documents WHERE content_hash = ? AND status = 'indexed' AND doc_id != ? LIMIT 1",
                (content_hash, exclude_doc_id),
            ).fetchone()
            return dict(row) if row else None

    def upsert_document_status(
        self,
        *,
        doc_id: str,
        file_name: str,
        folder_path: str,
        mime_type: str,
        modified_time: str,
        md5_checksum: str,
        source: str,
        status: str,
        reason: str = "",
        content_hash: str = "",
        access_level: str = "standard",
        is_archived: bool = False,
    ) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM chunks WHERE doc_id = ?", (doc_id,))
            self._conn.execute(
                """
                INSERT INTO documents (
                    doc_id, file_name, folder_path, mime_type, modified_time,
                    md5_checksum, content_hash, source, status, reason,
                    access_level, is_archived, chunk_count, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, CURRENT_TIMESTAMP)
                ON CONFLICT(doc_id) DO UPDATE SET
                    file_name=excluded.file_name,
                    folder_path=excluded.folder_path,
                    mime_type=excluded.mime_type,
                    modified_time=excluded.modified_time,
                    md5_checksum=excluded.md5_checksum,
                    content_hash=excluded.content_hash,
                    source=excluded.source,
                    status=excluded.status,
                    reason=excluded.reason,
                    access_level=excluded.access_level,
                    is_archived=excluded.is_archived,
                    chunk_count=0,
                    updated_at=CURRENT_TIMESTAMP
                """,
                (
                    doc_id,
                    file_name,
                    folder_path,
                    mime_type,
                    modified_time,
                    md5_checksum,
                    content_hash,
                    source,
                    status,
                    reason,
                    access_level,
                    int(is_archived),
                ),
            )
            self._conn.commit()

    def upsert_document_chunks(
        self,
        *,
        doc_id: str,
        file_name: str,
        folder_path: str,
        mime_type: str,
        modified_time: str,
        md5_checksum: str,
        content_hash: str,
        source: str,
        chunks: list[Chunk],
        embeddings: np.ndarray,
    ) -> None:
        if len(chunks) != embeddings.shape[0]:
            raise ValueError("Number of chunks must match number of embeddings")

        folder_lower = folder_path.lower().split("/")
        access_level = "restricted" if "restricted" in folder_lower else "standard"
        is_archived = int("archive" in folder_lower)

        with self._lock:
            self._conn.execute("DELETE FROM chunks WHERE doc_id = ?", (doc_id,))
            self._conn.execute(
                """
                INSERT INTO documents (
                    doc_id, file_name, folder_path, mime_type, modified_time,
                    md5_checksum, content_hash, source, status, reason,
                    access_level, is_archived, chunk_count, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'indexed', '', ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(doc_id) DO UPDATE SET
                    file_name=excluded.file_name,
                    folder_path=excluded.folder_path,
                    mime_type=excluded.mime_type,
                    modified_time=excluded.modified_time,
                    md5_checksum=excluded.md5_checksum,
                    content_hash=excluded.content_hash,
                    source=excluded.source,
                    status='indexed',
                    reason='',
                    access_level=excluded.access_level,
                    is_archived=excluded.is_archived,
                    chunk_count=excluded.chunk_count,
                    updated_at=CURRENT_TIMESTAMP
                """,
                (
                    doc_id,
                    file_name,
                    folder_path,
                    mime_type,
                    modified_time,
                    md5_checksum,
                    content_hash,
                    source,
                    access_level,
                    is_archived,
                    len(chunks),
                ),
            )
            for idx, (chunk, vec) in enumerate(zip(chunks, embeddings)):
                vec_f32 = np.asarray(vec, dtype=np.float32)
                self._conn.execute(
                    """
                    INSERT INTO chunks (chunk_id, doc_id, chunk_index, text, metadata_json, embedding_blob, embedding_dim)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        chunk.chunk_id,
                        doc_id,
                        idx,
                        chunk.text,
                        json.dumps(chunk.metadata),
                        vec_f32.tobytes(),
                        int(vec_f32.shape[0]),
                    ),
                )
            self._conn.commit()

    def rename_document_metadata(
        self,
        *,
        doc_id: str,
        new_file_name: str,
        new_folder_path: str,
        modified_time: str,
    ) -> None:
        """Update document and chunk metadata in-place without re-embedding unchanged content."""
        folder_lower = new_folder_path.lower().split("/")
        access_level = "restricted" if "restricted" in folder_lower else "standard"
        is_archived = "archive" in folder_lower

        with self._lock:
            self._conn.execute(
                """
                UPDATE documents
                SET file_name = ?, folder_path = ?, modified_time = ?,
                    access_level = ?, is_archived = ?, updated_at = CURRENT_TIMESTAMP
                WHERE doc_id = ?
                """,
                (new_file_name, new_folder_path, modified_time, access_level, int(is_archived), doc_id),
            )
            rows = self._conn.execute(
                "SELECT chunk_id, metadata_json FROM chunks WHERE doc_id = ?",
                (doc_id,),
            ).fetchall()
            for row in rows:
                meta = json.loads(row["metadata_json"])
                meta["file_name"] = new_file_name
                meta["folder_path"] = new_folder_path
                meta["modified_time"] = modified_time
                meta["access_level"] = access_level
                meta["is_archived"] = is_archived
                self._conn.execute(
                    "UPDATE chunks SET metadata_json = ? WHERE chunk_id = ?",
                    (json.dumps(meta), row["chunk_id"]),
                )
            self._conn.commit()

    def delete_document(self, doc_id: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM chunks WHERE doc_id = ?", (doc_id,))
            self._conn.execute("DELETE FROM documents WHERE doc_id = ?", (doc_id,))
            self._conn.commit()

    def rebuild_index(self) -> int:
        with self._lock:
            self._load_or_rebuild_index()
            return len(self._faiss_chunk_ids)

    def _matches_filters(
        self,
        meta: dict[str, Any],
        filters: dict[str, Any] | None,
        exclude_restricted: bool,
    ) -> bool:
        if exclude_restricted and meta.get("access_level") == "restricted":
            return False
        include_archived = bool(filters.get("include_archived")) if filters else False
        if not include_archived and meta.get("is_archived"):
            return False
        if not filters:
            return True

        for key, value in filters.items():
            if value is None or value == "":
                continue
            if key == "exclude_folders":
                excluded = {str(f).lower() for f in (value if isinstance(value, list) else [value])}
                folder_parts = {p.lower() for p in str(meta.get("folder_path", "")).split("/") if p}
                if folder_parts & excluded:
                    return False
            elif key == "folder_path" or key == "folder":
                target = str(value).lower().strip("/")
                actual = str(meta.get("folder_path", "")).lower().strip("/")
                if not actual.startswith(target):
                    return False
            elif key == "file_name":
                if str(value).lower() not in str(meta.get("file_name", "")).lower():
                    return False
            elif key == "doc_id":
                if meta.get("doc_id") != value:
                    return False
            elif key == "source":
                if meta.get("source") != value:
                    return False
            elif key == "mime_type":
                if str(value).lower() not in str(meta.get("mime_type", "")).lower():
                    return False
            elif key == "access_level":
                if meta.get("access_level") != value:
                    return False
            elif key == "include_archived":
                if not value and meta.get("is_archived"):
                    return False
        return True

    def search(
        self,
        query_vector: np.ndarray,
        top_k: int = 5,
        min_score: float = 0.0,
        filters: dict[str, Any] | None = None,
        exclude_restricted: bool = True,
    ) -> list[SearchHit]:
        with self._lock:
            if self._index is None or not self._faiss_chunk_ids:
                return []

            q = np.asarray(query_vector, dtype=np.float32)
            if q.ndim == 1:
                q = q.reshape(1, -1)

            total = len(self._faiss_chunk_ids)
            # Over-fetch when filtering so metadata filters don't starve top_k results.
            search_k = min(total, max(top_k * 8, 25))
            scores, indices = self._index.search(q, search_k)

            candidate_ids = [
                self._faiss_chunk_ids[idx]
                for idx in indices[0]
                if 0 <= idx < total
            ]
            if not candidate_ids:
                return []

            placeholders = ",".join("?" for _ in candidate_ids)
            rows = self._conn.execute(
                f"SELECT chunk_id, text, metadata_json FROM chunks WHERE chunk_id IN ({placeholders})",
                candidate_ids,
            ).fetchall()
            row_map = {r["chunk_id"]: r for r in rows}

            hits: list[SearchHit] = []
            for score, idx in zip(scores[0], indices[0]):
                if idx < 0 or idx >= total:
                    continue
                if float(score) < min_score:
                    continue
                cid = self._faiss_chunk_ids[idx]
                row = row_map.get(cid)
                if not row:
                    continue
                meta = json.loads(row["metadata_json"])
                if not self._matches_filters(meta, filters, exclude_restricted=exclude_restricted):
                    continue
                hits.append(
                    SearchHit(
                        chunk_id=cid,
                        score=round(float(score), 4),
                        text=row["text"],
                        metadata=meta,
                    )
                )
                if len(hits) >= top_k:
                    break
            return hits

    def stats(self) -> dict[str, int]:
        with self._lock:
            doc_total = self._conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
            indexed = self._conn.execute("SELECT COUNT(*) FROM documents WHERE status = 'indexed'").fetchone()[0]
            skipped = self._conn.execute("SELECT COUNT(*) FROM documents WHERE status = 'skipped'").fetchone()[0]
            failed = self._conn.execute("SELECT COUNT(*) FROM documents WHERE status = 'failed'").fetchone()[0]
            duplicates = self._conn.execute("SELECT COUNT(*) FROM documents WHERE status = 'duplicate'").fetchone()[0]
            chunks = self._conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
            return {
                "total_documents": doc_total,
                "indexed_documents": indexed,
                "skipped_documents": skipped,
                "failed_documents": failed,
                "duplicate_documents": duplicates,
                "total_chunks": chunks,
            }

    def close(self) -> None:
        with self._lock:
            self._conn.close()
