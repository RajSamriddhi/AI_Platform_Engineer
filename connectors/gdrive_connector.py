"""Google Drive API connector supporting Service Account and OAuth2 authentication."""

from __future__ import annotations

import io
import logging
import re
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2 import service_account
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload

from .models import RemoteDocument

logger = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
FOLDER_MIME = "application/vnd.google-apps.folder"
GOOGLE_DOC_MIME = "application/vnd.google-apps.document"
GOOGLE_SHEET_MIME = "application/vnd.google-apps.spreadsheet"
GOOGLE_SLIDES_MIME = "application/vnd.google-apps.presentation"

# Export native Google Workspace files to plain text / CSV so our parser handles them cleanly.
GOOGLE_EXPORT_MAP = {
    GOOGLE_DOC_MIME: ("text/plain", ".txt"),
    GOOGLE_SHEET_MIME: ("text/csv", ".csv"),
    GOOGLE_SLIDES_MIME: ("text/plain", ".txt"),
}


def _safe_filename(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._\- ]+", "_", name).strip() or "document"


class GoogleDriveConnector:
    """Connects to Google Drive using either a Service Account or OAuth2 desktop flow."""

    def __init__(
        self,
        folder_name: str = "Nimbus_RAG_Test",
        folder_id: str | None = None,
        service_account_file: str | None = None,
        oauth_client_secrets: str = "credentials.json",
        oauth_token_file: str = "token.json",
    ) -> None:
        self.folder_name = folder_name
        self.folder_id = folder_id or None
        self.service_account_file = service_account_file or None
        self.oauth_client_secrets = oauth_client_secrets
        self.oauth_token_file = oauth_token_file
        self._service = None

    def _authenticate(self):
        if self.service_account_file and Path(self.service_account_file).exists():
            logger.info("Authenticating to Google Drive via service account: %s", self.service_account_file)
            creds = service_account.Credentials.from_service_account_file(
                self.service_account_file,
                scopes=SCOPES,
            )
            return build("drive", "v3", credentials=creds, cache_discovery=False)

        creds: Credentials | None = None
        token_path = Path(self.oauth_token_file)
        if token_path.exists():
            creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                secrets_path = Path(self.oauth_client_secrets)
                if not secrets_path.exists():
                    raise FileNotFoundError(
                        "Google Drive credentials not found. Provide either "
                        f"GDRIVE_SERVICE_ACCOUNT_FILE or OAuth client secrets at '{secrets_path}'."
                    )
                flow = InstalledAppFlow.from_client_secrets_file(str(secrets_path), SCOPES)
                creds = flow.run_local_server(port=0)
            token_path.write_text(creds.to_json(), encoding="utf-8")

        logger.info("Authenticating to Google Drive via OAuth2 token: %s", token_path)
        return build("drive", "v3", credentials=creds, cache_discovery=False)

    @property
    def service(self):
        if self._service is None:
            self._service = self._authenticate()
        return self._service

    def _resolve_root_folder_id(self) -> str:
        if self.folder_id:
            return self.folder_id

        safe_name = self.folder_name.replace("'", "\\'")
        query = f"name = '{safe_name}' and mimeType = '{FOLDER_MIME}' and trashed = false"
        resp = self.service.files().list(
            q=query,
            pageSize=5,
            fields="files(id, name)",
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
        ).execute()
        files = resp.get("files", [])
        if not files:
            raise FileNotFoundError(f"Google Drive folder '{self.folder_name}' not found.")
        self.folder_id = files[0]["id"]
        logger.info("Resolved Drive folder '%s' -> id=%s", self.folder_name, self.folder_id)
        return self.folder_id

    def _list_folder_recursive(self, folder_id: str, prefix: str = "") -> list[RemoteDocument]:
        docs: list[RemoteDocument] = []
        page_token: str | None = None

        while True:
            query = f"'{folder_id}' in parents and trashed = false"
            resp = self.service.files().list(
                q=query,
                pageSize=100,
                pageToken=page_token,
                fields="nextPageToken, files(id, name, mimeType, modifiedTime, md5Checksum, size, version)",
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
            ).execute()

            for item in resp.get("files", []):
                mime = item.get("mimeType", "")
                name = item.get("name", "")
                if mime == FOLDER_MIME:
                    sub_prefix = f"{prefix}/{name}" if prefix else name
                    docs.extend(self._list_folder_recursive(item["id"], sub_prefix))
                else:
                    # For native Google Docs, md5Checksum is absent; modifiedTime/version tracks edits.
                    checksum = item.get("md5Checksum") or f"gdoc-v{item.get('version', '0')}-{item.get('modifiedTime', '')}"
                    docs.append(
                        RemoteDocument(
                            doc_id=item["id"],
                            file_name=name,
                            mime_type=mime,
                            folder_path=prefix,
                            modified_time=item.get("modifiedTime", ""),
                            md5_checksum=checksum,
                            size_bytes=int(item.get("size") or 0),
                            is_google_doc=mime in GOOGLE_EXPORT_MAP,
                            source="gdrive",
                            extra={"version": item.get("version")},
                        )
                    )

            page_token = resp.get("nextPageToken")
            if not page_token:
                break

        return docs

    def list_documents(self) -> list[RemoteDocument]:
        root_id = self._resolve_root_folder_id()
        return self._list_folder_recursive(root_id, prefix="")

    def download_document(self, doc: RemoteDocument, dest_dir: str) -> str:
        out_dir = Path(dest_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        safe_name = _safe_filename(doc.file_name)

        if doc.mime_type in GOOGLE_EXPORT_MAP:
            export_mime, ext = GOOGLE_EXPORT_MAP[doc.mime_type]
            if not safe_name.lower().endswith(ext):
                safe_name = f"{safe_name}{ext}"
            request = self.service.files().export_media(fileId=doc.doc_id, mimeType=export_mime)
        else:
            request = self.service.files().get_media(fileId=doc.doc_id, supportsAllDrives=True)

        dest_path = out_dir / f"{doc.doc_id}__{safe_name}"
        with io.FileIO(dest_path, "wb") as fh:
            downloader = MediaIoBaseDownload(fh, request)
            done = False
            while not done:
                _, done = downloader.next_chunk()

        return str(dest_path)
