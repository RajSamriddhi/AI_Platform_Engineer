# Highwatch AI — Google Drive RAG Service

A production-ready Retrieval-Augmented Generation (RAG) system that connects to Google Drive, ingests PDF/DOCX/TXT/Google Docs files, chunks and embeds them in batches using SentenceTransformers, stores vectors in FAISS with a SQLite metadata registry, and answers user questions grounded strictly in retrieved documents with source citations.

## Architecture

```mermaid
flowchart LR
    GD["Google Drive / Local Mirror"] --> C["connectors/"]
    C --> P["processing/ (Parse, Clean, Guard, Chunk)"]
    P --> E["embedding/ (SentenceTransformers / OpenAI)"]
    E --> S["search/ (FAISS + SQLite + TTL Cache)"]
    S --> A["api/ (FastAPI: /sync-drive, /ask, /documents)"]
    A --> L["Grounded Answer Layer (OpenAI / Gemini / Extractive)"]
```

### Project Layout

- `connectors/` — Google Drive API connector (Service Account & OAuth2) + `LocalDirectoryConnector` mirror for offline testing/CI.
- `processing/` — Multi-format parser (PDF, DOCX including tables, TXT with UTF-8/CP1252/Latin-1 fallback, Google Docs export) + text normalizer, indirect prompt-injection defense, and recursive semantic chunker with overlap.
- `embedding/` — Batched L2-normalized embedding layer (`sentence-transformers/all-MiniLM-L6-v2` by default; optional OpenAI).
- `search/` — Persistent FAISS `IndexFlatIP` vector store paired with SQLite document/chunk state, metadata filtering, TTL query cache, and grounded answer generator.
- `api/` — FastAPI endpoints (`/sync-drive`, `/sync-jobs/{job_id}`, `/ask`, `/documents`, `/health`).
- `scripts/evaluate_nimbus.py` — End-to-end evaluator covering initial sync, 11 sample questions, and `sync_changes/` (edit, rename, delete).
- `tests/test_pipeline.py` — Unit & integration tests.

## Core & Exceptional Features Implemented

- **Google Drive Integration**: Supports OAuth2 (`credentials.json`/`token.json`) and Service Account JSON (`GDRIVE_SERVICE_ACCOUNT_FILE`), recursive folder traversal, native Google Docs export, and trash exclusion.
- **Incremental Sync**: Tracks `doc_id`, `md5_checksum`, and `modified_time`:
  - **Added**: downloaded, parsed, chunked, embedded, indexed.
  - **Updated (in-place edit)**: old chunks replaced, re-embedded.
  - **Renamed**: metadata updated in-place **without re-embedding**.
  - **Deleted / Trashed**: removed from SQLite + FAISS index.
  - **Unchanged**: skipped instantly.
- **Edge-Case Handling**:
  - Corrupt PDFs → marked `failed` with reason.
  - Encrypted/password-locked PDFs → skipped gracefully (`encrypted_pdf`).
  - Scanned/image-only PDFs with no text → skipped gracefully (`scanned_or_no_text`).
  - Empty files & unsupported types (`.png`) → skipped gracefully.
  - Latin-1 / CP1252 text files → decoded cleanly via encoding fallback chain.
  - Exact duplicates (SHA-256 content hash) → deduplicated automatically.
  - Indirect prompt-injection text inside documents → detected, sanitized, and flagged in metadata.
  - `Restricted/` documents → tagged `access_level=restricted` and excluded from queries by default unless `include_restricted=true`.
- **Caching**: Thread-safe TTL query cache automatically invalidated whenever a sync mutates the index.
- **Metadata Filtering**: Filter by `folder`, `file_name`, `doc_id`, `source`, `mime_type`, `exclude_folders`, `include_archived`.
- **Async Pipeline**: `POST /sync-drive` accepts `{"async_mode": true}` and returns a `job_id` pollable via `GET /sync-jobs/{job_id}`.

## Setup

### 1. Local Python Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

### 2. Connect Google Drive (choose one)

- **Option A — OAuth2:** Download `credentials.json` (Desktop App OAuth client) from Google Cloud Console (enable Google Drive API), place it in the project root, set `SYNC_SOURCE_MODE=gdrive` and `GDRIVE_FOLDER_NAME=Nimbus_RAG_Test` in `.env`. On first `/sync-drive`, your browser opens once to grant read-only access and saves `token.json`.
- **Option B — Service Account:** Share your Drive folder with the service account email, save the key JSON, and set `GDRIVE_SERVICE_ACCOUNT_FILE=/path/to/service_account.json`.
- **Option C — Local Mirror (offline demo/testing):** Set `SYNC_SOURCE_MODE=local` and `LOCAL_DRIVE_DIR=/path/to/drive_upload`.

### 3. Run the API

```bash
uvicorn api.main:app --reload --port 8000
```

### 4. Docker (optional)

```bash
docker compose up --build
```

## API Usage

### Sync documents

```bash
curl -X POST http://localhost:8000/sync-drive \
  -H "Content-Type: application/json" \
  -d '{"force_reindex": false, "async_mode": false}'
```

### Ask a question

```bash
curl -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{
    "query": "What are our company policies on compliance?",
    "top_k": 5,
    "filters": {"exclude_folders": ["Archive"]},
    "include_restricted": false,
    "include_chunks": false
  }'
```

Response:

```json
{
  "answer": "...",
  "sources": ["Compliance_Policy.docx"],
  "provider": "extractive",
  "cached": false,
  "chunks": null
}
```

## Running Tests & Evaluation

```bash
pytest -v
python scripts/evaluate_nimbus.py
```

See [SAMPLE_QA.md](SAMPLE_QA.md) for the complete initial + post-sync evaluation outputs across all 11 Nimbus Retail test questions.
