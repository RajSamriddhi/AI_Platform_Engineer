"""End-to-end incremental RAG sync pipeline and query orchestrator."""

from __future__ import annotations

import hashlib
import logging
import threading
import time
import uuid
from typing import Any

from config import settings
from connectors import GoogleDriveConnector, LocalDirectoryConnector, RemoteDocument
from connectors.models import DocumentConnector
from embedding import BaseEmbedder, get_embedder
from processing import chunk_text, parse_document
from search import AnswerGenerator, MetadataAndVectorStore, QueryCache

logger = logging.getLogger(__name__)


class RAGPipeline:
    """Coordinates document syncing, chunking, embedding, FAISS storage, caching, and Q&A."""

    def __init__(
        self,
        connector: DocumentConnector | None = None,
        embedder: BaseEmbedder | None = None,
        store: MetadataAndVectorStore | None = None,
        cache: QueryCache | None = None,
        answerer: AnswerGenerator | None = None,
    ) -> None:
        settings.ensure_dirs()
        self._connector = connector
        self._embedder = embedder
        self.store = store or MetadataAndVectorStore(settings.db_path, settings.faiss_index_path)
        self.cache = cache or QueryCache(
            enabled=settings.cache_enabled,
            ttl_seconds=settings.cache_ttl_seconds,
        )
        self.answerer = answerer or AnswerGenerator()
        self._sync_lock = threading.Lock()
        self._jobs: dict[str, dict[str, Any]] = {}

    @property
    def connector(self) -> DocumentConnector:
        if self._connector is None:
            if settings.sync_source_mode.lower() == "local":
                self._connector = LocalDirectoryConnector(settings.local_drive_dir, source_label="gdrive")
            else:
                self._connector = GoogleDriveConnector(
                    folder_name=settings.gdrive_folder_name,
                    folder_id=settings.gdrive_folder_id,
                    service_account_file=settings.gdrive_service_account_file,
                    oauth_client_secrets=settings.gdrive_oauth_client_secrets,
                    oauth_token_file=settings.gdrive_oauth_token_file,
                )
        return self._connector

    @property
    def embedder(self) -> BaseEmbedder:
        if self._embedder is None:
            self._embedder = get_embedder()
        return self._embedder

    def sync(self, force_reindex: bool = False) -> dict[str, Any]:
        """Run an incremental sync against the configured connector."""
        with self._sync_lock:
            start = time.time()
            remote_docs = sorted(
                self.connector.list_documents(),
                key=lambda d: ("archive" in d.folder_path.lower().split("/"), d.folder_path.lower(), d.file_name.lower()),
            )
            existing_docs = self.store.get_all_documents()
            remote_by_id: dict[str, RemoteDocument] = {d.doc_id: d for d in remote_docs}

            counts = {
                "added": 0,
                "updated": 0,
                "renamed": 0,
                "unchanged": 0,
                "deleted": 0,
                "skipped": 0,
                "failed": 0,
                "duplicates": 0,
            }
            events: list[dict[str, Any]] = []
            index_dirty = False

            # 1. Detect deletions (documents previously indexed but now gone or trashed).
            for doc_id, prev in existing_docs.items():
                if doc_id not in remote_by_id:
                    self.store.delete_document(doc_id)
                    counts["deleted"] += 1
                    index_dirty = True
                    events.append(
                        {
                            "doc_id": doc_id,
                            "file_name": prev["file_name"],
                            "folder_path": prev["folder_path"],
                            "action": "deleted",
                            "reason": "removed_or_trashed",
                            "chunks": 0,
                        }
                    )

            # 2. Process adds, updates, renames, and unchanged docs.
            for doc in remote_docs:
                prev = existing_docs.get(doc.doc_id)
                folder_parts = doc.folder_path.lower().split("/")
                access_level = "restricted" if "restricted" in folder_parts else "standard"
                is_archived = "archive" in folder_parts

                if prev and not force_reindex:
                    same_content = (
                        prev["md5_checksum"] == doc.md5_checksum
                        and (not doc.is_google_doc or prev["modified_time"] == doc.modified_time)
                    )
                    same_location = (
                        prev["file_name"] == doc.file_name
                        and prev["folder_path"] == doc.folder_path
                    )
                    if same_content and same_location:
                        counts["unchanged"] += 1
                        events.append(
                            {
                                "doc_id": doc.doc_id,
                                "file_name": doc.file_name,
                                "folder_path": doc.folder_path,
                                "action": "unchanged",
                                "reason": prev.get("reason", ""),
                                "chunks": prev.get("chunk_count", 0),
                            }
                        )
                        continue
                    if same_content and not same_location:
                        self.store.rename_document_metadata(
                            doc_id=doc.doc_id,
                            new_file_name=doc.file_name,
                            new_folder_path=doc.folder_path,
                            modified_time=doc.modified_time,
                        )
                        counts["renamed"] += 1
                        index_dirty = True
                        events.append(
                            {
                                "doc_id": doc.doc_id,
                                "file_name": doc.file_name,
                                "folder_path": doc.folder_path,
                                "action": "renamed",
                                "reason": f"from {prev['file_name']}",
                                "chunks": prev.get("chunk_count", 0),
                            }
                        )
                        continue

                # Download & parse.
                try:
                    local_path = self.connector.download_document(doc, settings.raw_docs_dir)
                except Exception as exc:  # noqa: BLE001
                    logger.error("Failed downloading %s (%s): %s", doc.file_name, doc.doc_id, exc)
                    self.store.upsert_document_status(
                        doc_id=doc.doc_id,
                        file_name=doc.file_name,
                        folder_path=doc.folder_path,
                        mime_type=doc.mime_type,
                        modified_time=doc.modified_time,
                        md5_checksum=doc.md5_checksum,
                        source=doc.source,
                        status="failed",
                        reason=f"download_error: {exc}",
                        access_level=access_level,
                        is_archived=is_archived,
                    )
                    counts["failed"] += 1
                    index_dirty = True
                    events.append(
                        {
                            "doc_id": doc.doc_id,
                            "file_name": doc.file_name,
                            "folder_path": doc.folder_path,
                            "action": "failed",
                            "reason": f"download_error: {exc}",
                            "chunks": 0,
                        }
                    )
                    continue

                parsed = parse_document(local_path, mime_type=doc.mime_type, file_name=doc.file_name)
                if parsed.status != "ok":
                    self.store.upsert_document_status(
                        doc_id=doc.doc_id,
                        file_name=doc.file_name,
                        folder_path=doc.folder_path,
                        mime_type=doc.mime_type,
                        modified_time=doc.modified_time,
                        md5_checksum=doc.md5_checksum,
                        source=doc.source,
                        status=parsed.status,
                        reason=parsed.reason,
                        access_level=access_level,
                        is_archived=is_archived,
                    )
                    counts["skipped" if parsed.status == "skipped" else "failed"] += 1
                    if prev:
                        index_dirty = True
                    events.append(
                        {
                            "doc_id": doc.doc_id,
                            "file_name": doc.file_name,
                            "folder_path": doc.folder_path,
                            "action": parsed.status,
                            "reason": parsed.reason,
                            "chunks": 0,
                        }
                    )
                    continue

                content_hash = hashlib.sha256(parsed.text.strip().encode("utf-8")).hexdigest()

                # Exact content deduplication (e.g., Archive/Copy of security steps FINAL(2).txt).
                if settings.enable_deduplication:
                    dup = self.store.find_indexed_by_content_hash(content_hash, exclude_doc_id=doc.doc_id)
                    if dup:
                        self.store.upsert_document_status(
                            doc_id=doc.doc_id,
                            file_name=doc.file_name,
                            folder_path=doc.folder_path,
                            mime_type=doc.mime_type,
                            modified_time=doc.modified_time,
                            md5_checksum=doc.md5_checksum,
                            content_hash=content_hash,
                            source=doc.source,
                            status="duplicate",
                            reason=f"duplicate_of:{dup['file_name']}",
                            access_level=access_level,
                            is_archived=is_archived,
                        )
                        counts["duplicates"] += 1
                        if prev:
                            index_dirty = True
                        events.append(
                            {
                                "doc_id": doc.doc_id,
                                "file_name": doc.file_name,
                                "folder_path": doc.folder_path,
                                "action": "duplicate",
                                "reason": f"duplicate_of:{dup['file_name']}",
                                "chunks": 0,
                            }
                        )
                        continue

                chunks = chunk_text(
                    parsed.text,
                    doc_id=doc.doc_id,
                    file_name=doc.file_name,
                    folder_path=doc.folder_path,
                    mime_type=doc.mime_type,
                    modified_time=doc.modified_time,
                    source=doc.source,
                    chunk_size=settings.chunk_size,
                    chunk_overlap=settings.chunk_overlap,
                    content_hash=content_hash,
                )
                if not chunks:
                    self.store.upsert_document_status(
                        doc_id=doc.doc_id,
                        file_name=doc.file_name,
                        folder_path=doc.folder_path,
                        mime_type=doc.mime_type,
                        modified_time=doc.modified_time,
                        md5_checksum=doc.md5_checksum,
                        source=doc.source,
                        status="skipped",
                        reason="empty_after_cleaning",
                        access_level=access_level,
                        is_archived=is_archived,
                    )
                    counts["skipped"] += 1
                    events.append(
                        {
                            "doc_id": doc.doc_id,
                            "file_name": doc.file_name,
                            "folder_path": doc.folder_path,
                            "action": "skipped",
                            "reason": "empty_after_cleaning",
                            "chunks": 0,
                        }
                    )
                    continue

                embeddings = self.embedder.embed_texts([c.text for c in chunks])
                self.store.upsert_document_chunks(
                    doc_id=doc.doc_id,
                    file_name=doc.file_name,
                    folder_path=doc.folder_path,
                    mime_type=doc.mime_type,
                    modified_time=doc.modified_time,
                    md5_checksum=doc.md5_checksum,
                    content_hash=content_hash,
                    source=doc.source,
                    chunks=chunks,
                    embeddings=embeddings,
                )
                action = "updated" if prev else "added"
                counts[action] += 1
                index_dirty = True
                reason = "prompt_injection_sanitized" if any(
                    c.metadata.get("prompt_injection_detected") for c in chunks
                ) else ""
                events.append(
                    {
                        "doc_id": doc.doc_id,
                        "file_name": doc.file_name,
                        "folder_path": doc.folder_path,
                        "action": action,
                        "reason": reason,
                        "chunks": len(chunks),
                    }
                )

            if index_dirty:
                total_chunks = self.store.rebuild_index()
                self.cache.clear()
            else:
                total_chunks = self.store.stats()["total_chunks"]

            duration = round(time.time() - start, 3)
            return {
                "status": "completed",
                **counts,
                "total_chunks_indexed": total_chunks,
                "duration_seconds": duration,
                "events": events,
            }

    def start_async_sync(self, force_reindex: bool = False) -> str:
        job_id = str(uuid.uuid4())
        self._jobs[job_id] = {"status": "running", "job_id": job_id}

        def _worker() -> None:
            try:
                result = self.sync(force_reindex=force_reindex)
                self._jobs[job_id] = {**result, "job_id": job_id}
            except Exception as exc:  # noqa: BLE001
                logger.exception("Async sync job %s failed", job_id)
                self._jobs[job_id] = {
                    "status": "failed",
                    "job_id": job_id,
                    "error": str(exc),
                }

        threading.Thread(target=_worker, daemon=True).start()
        return job_id

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        return self._jobs.get(job_id)

    def ask(
        self,
        query: str,
        top_k: int | None = None,
        filters: dict[str, Any] | None = None,
        include_restricted: bool = False,
        include_chunks: bool = False,
    ) -> dict[str, Any]:
        k = top_k or settings.default_top_k
        exclude_restricted = settings.exclude_restricted_by_default and not include_restricted

        cache_key = self.cache.make_key(query, k, filters, include_restricted)
        cached_resp = self.cache.get(cache_key)
        if cached_resp is not None:
            cached_resp["cached"] = True
            if not include_chunks:
                cached_resp["chunks"] = None
            return cached_resp

        query_vec = self.embedder.embed_query(query)
        hits = self.store.search(
            query_vector=query_vec,
            top_k=k,
            min_score=settings.min_similarity_score,
            filters=filters,
            exclude_restricted=exclude_restricted,
        )
        generated = self.answerer.generate(query, hits)

        chunks_payload = [
            {
                "chunk_id": h.chunk_id,
                "score": h.score,
                "file_name": h.metadata.get("file_name", ""),
                "folder_path": h.metadata.get("folder_path", ""),
                "source": h.metadata.get("source", "gdrive"),
                "text": h.text,
                "metadata": h.metadata,
            }
            for h in hits
        ]
        response = {
            "answer": generated.answer,
            "sources": generated.sources,
            "provider": generated.provider,
            "cached": False,
            "chunks": chunks_payload if include_chunks else None,
        }
        cacheable = {**response, "chunks": chunks_payload}
        self.cache.set(cache_key, cacheable)
        return response
