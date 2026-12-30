"""FastAPI application exposing /sync-drive, /ask, /documents, and /health."""

from __future__ import annotations

import logging

from fastapi import FastAPI, HTTPException

from api.pipeline import RAGPipeline
from api.schemas import (
    AskRequest,
    AskResponse,
    DocumentInfo,
    HealthResponse,
    SyncRequest,
    SyncResponse,
)
from config import settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)

app = FastAPI(
    title="Highwatch AI — Google Drive RAG Service",
    description=(
        "Connects to Google Drive, parses PDF/DOCX/TXT/Google Docs, chunks and embeds "
        "content into FAISS, and answers grounded questions with source citations."
    ),
    version="1.0.0",
)

pipeline = RAGPipeline()


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        source_mode=settings.sync_source_mode,
        embedding_model=settings.embedding_model,
        cache_size=pipeline.cache.size(),
        stats=pipeline.store.stats(),
    )


@app.post("/sync-drive", response_model=SyncResponse)
def sync_drive(request: SyncRequest = SyncRequest()) -> SyncResponse:
    try:
        if request.async_mode:
            job_id = pipeline.start_async_sync(force_reindex=request.force_reindex)
            return SyncResponse(status="running", job_id=job_id)
        result = pipeline.sync(force_reindex=request.force_reindex)
        return SyncResponse(**result)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"Sync failed: {exc}") from exc


@app.get("/sync-jobs/{job_id}")
def get_sync_job(job_id: str) -> dict:
    job = pipeline.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Sync job '{job_id}' not found.")
    return job


@app.post("/ask", response_model=AskResponse)
def ask(request: AskRequest) -> AskResponse:
    try:
        result = pipeline.ask(
            query=request.query,
            top_k=request.top_k,
            filters=request.filters,
            include_restricted=request.include_restricted,
            include_chunks=request.include_chunks,
        )
        return AskResponse(**result)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"Query failed: {exc}") from exc


@app.get("/documents", response_model=list[DocumentInfo])
def list_documents(include_restricted: bool = False) -> list[DocumentInfo]:
    rows = pipeline.store.list_documents(include_restricted=include_restricted)
    return [
        DocumentInfo(
            doc_id=r["doc_id"],
            file_name=r["file_name"],
            folder_path=r["folder_path"],
            mime_type=r["mime_type"],
            source=r["source"],
            status=r["status"],
            reason=r["reason"],
            access_level=r["access_level"],
            is_archived=bool(r["is_archived"]),
            chunk_count=int(r["chunk_count"]),
            modified_time=r["modified_time"],
        )
        for r in rows
    ]
