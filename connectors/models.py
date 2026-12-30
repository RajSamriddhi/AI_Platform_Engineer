"""Shared data models for document connectors."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class RemoteDocument:
    """Represents a document discovered from Google Drive (or local mirror)."""

    doc_id: str
    file_name: str
    mime_type: str
    folder_path: str = ""
    modified_time: str = ""
    md5_checksum: str = ""
    size_bytes: int = 0
    is_google_doc: bool = False
    source: str = "gdrive"
    raw_path: str | None = None
    extra: dict = field(default_factory=dict)


class DocumentConnector(Protocol):
    """Interface implemented by GoogleDriveConnector and LocalDirectoryConnector."""

    def list_documents(self) -> list[RemoteDocument]:
        """Recursively list all non-trashed documents under the configured root."""
        ...

    def download_document(self, doc: RemoteDocument, dest_dir: str) -> str:
        """Download or export a document into dest_dir and return the local file path."""
        ...
