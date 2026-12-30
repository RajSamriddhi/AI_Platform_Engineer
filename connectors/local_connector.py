"""Local directory mirror connector for offline development, testing, and CI."""

from __future__ import annotations

import hashlib
import mimetypes
import shutil
from datetime import datetime, timezone
from pathlib import Path

from .models import RemoteDocument


def _md5_file(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


class LocalDirectoryConnector:
    """Mirrors GoogleDriveConnector semantics over a local directory tree.

    Each relative path maps deterministically to a stable doc_id by default, or
    callers can pass an explicit doc_id_overrides map (useful to simulate Google
    Drive renames where file_id stays constant while file_name changes).
    """

    def __init__(
        self,
        root_dir: str,
        source_label: str = "gdrive",
        doc_id_overrides: dict[str, str] | None = None,
    ) -> None:
        self.root_dir = Path(root_dir)
        self.source_label = source_label
        self.doc_id_overrides = doc_id_overrides or {}

    def list_documents(self) -> list[RemoteDocument]:
        if not self.root_dir.exists():
            raise FileNotFoundError(f"Local Drive mirror directory not found: {self.root_dir}")

        docs: list[RemoteDocument] = []
        for path in sorted(self.root_dir.rglob("*")):
            if not path.is_file() or path.name.startswith("."):
                continue

            rel = path.relative_to(self.root_dir)
            rel_posix = rel.as_posix()
            folder_path = rel.parent.as_posix()
            if folder_path == ".":
                folder_path = ""

            doc_id = self.doc_id_overrides.get(rel_posix) or (
                "local_" + hashlib.sha1(rel_posix.encode("utf-8")).hexdigest()[:16]
            )
            stat = path.stat()
            modified_time = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
            mime_type, _ = mimetypes.guess_type(path.name)
            if not mime_type:
                mime_type = "application/octet-stream"

            docs.append(
                RemoteDocument(
                    doc_id=doc_id,
                    file_name=path.name,
                    mime_type=mime_type,
                    folder_path=folder_path,
                    modified_time=modified_time,
                    md5_checksum=_md5_file(path),
                    size_bytes=stat.st_size,
                    is_google_doc=False,
                    source=self.source_label,
                    raw_path=str(path),
                )
            )
        return docs

    def download_document(self, doc: RemoteDocument, dest_dir: str) -> str:
        if not doc.raw_path:
            raise ValueError(f"Local document {doc.doc_id} has no raw_path")
        out_dir = Path(dest_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        dest_path = out_dir / f"{doc.doc_id}__{doc.file_name}"
        shutil.copy2(doc.raw_path, dest_path)
        return str(dest_path)
