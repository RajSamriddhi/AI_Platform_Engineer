"""Centralized configuration for the Highwatch AI Google Drive RAG service."""

from __future__ import annotations

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Connector settings
    sync_source_mode: str = "gdrive"  # "gdrive" | "local"
    gdrive_folder_name: str = "Nimbus_RAG_Test"
    gdrive_folder_id: str | None = None
    gdrive_service_account_file: str | None = None
    gdrive_oauth_client_secrets: str = "credentials.json"
    gdrive_oauth_token_file: str = "token.json"
    local_drive_dir: str = ""

    # Storage paths
    data_dir: str = "data"
    raw_docs_dir: str = "data/raw_docs"
    db_path: str = "data/rag_state.sqlite3"
    faiss_index_path: str = "data/faiss.index"

    # Processing / chunking
    chunk_size: int = 700
    chunk_overlap: int = 120
    enable_deduplication: bool = True
    exclude_restricted_by_default: bool = True

    # Embedding
    embedding_provider: str = "sentence-transformers"  # "sentence-transformers" | "openai"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_batch_size: int = 32

    # Retrieval & caching
    default_top_k: int = 5
    min_similarity_score: float = 0.35
    cache_enabled: bool = True
    cache_ttl_seconds: int = 3600

    # LLM answer generation
    llm_provider: str = "auto"  # "auto" | "openai" | "gemini" | "extractive"
    openai_api_key: str | None = None
    openai_model: str = "gpt-4o-mini"
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.0-flash"

    def ensure_dirs(self) -> None:
        Path(self.data_dir).mkdir(parents=True, exist_ok=True)
        Path(self.raw_docs_dir).mkdir(parents=True, exist_ok=True)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        Path(self.faiss_index_path).parent.mkdir(parents=True, exist_ok=True)


settings = Settings()
