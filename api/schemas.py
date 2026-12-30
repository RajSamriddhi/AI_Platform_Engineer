"""Pydantic request/response schemas for the FastAPI RAG service."""

from __future__ import annotations

from typing import Any
from pydantic import BaseModel, Field


class SyncRequest(BaseModel):
    force_reindex: bool = Field(default=False, description="Ignore checksums and re-process all documents.")
    async_mode: bool = Field(default=False, description="Run sync in the background and return a job_id immediately.")


class SyncFileEvent(BaseModel):
    doc_id: str
    file_name: str
    folder_path: str = ""
    action: str  # added | updated | renamed | unchanged | deleted | skipped | failed | duplicate
    reason: str = ""
    chunks: int = 0


class SyncResponse(BaseModel):
    status: str
    job_id: str | None = None
    added: int = 0
    updated: int = 0
    renamed: int = 0
    unchanged: int = 0
    deleted: int = 0
    skipped: int = 0
    failed: int = 0
    duplicates: int = 0
    total_chunks_indexed: int = 0
    duration_seconds: float = 0.0
    events: list[SyncFileEvent] = Field(default_factory=list)


class AskRequest(BaseModel):
    query: str = Field(..., min_length=1, description="User question to answer from indexed documents.")
    top_k: int | None = Field(default=None, ge=1, le=20)
    filters: dict[str, Any] | None = Field(
        default=None,
        description="Optional metadata filters: folder, file_name, doc_id, source, mime_type, exclude_folders, include_archived.",
    )
    include_restricted: bool = Field(
        default=False,
        description="Allow retrieval from Restricted/ documents (excluded by default for safety).",
    )
    include_chunks: bool = Field(default=False, description="Include retrieved chunk details in the response.")


class ChunkResult(BaseModel):
    chunk_id: str
    score: float
    file_name: str
    folder_path: str
    source: str
    text: str
    metadata: dict[str, Any]


class AskResponse(BaseModel):
    answer: str
    sources: list[str]
    provider: str = "extractive"
    cached: bool = False
    chunks: list[ChunkResult] | None = None


class DocumentInfo(BaseModel):
    doc_id: str
    file_name: str
    folder_path: str
    mime_type: str
    source: str
    status: str
    reason: str
    access_level: str
    is_archived: bool
    chunk_count: int
    modified_time: str


class HealthResponse(BaseModel):
    status: str
    source_mode: str
    embedding_model: str
    cache_size: int
    stats: dict[str, int]
