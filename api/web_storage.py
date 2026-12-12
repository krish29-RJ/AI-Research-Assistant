"""Durable, private Vercel Blob persistence for web-only data.

The desktop application continues to use its existing local filesystem and SQLite
stores. This adapter is intentionally used only by api.web_server and api.web_worker.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any
from uuid import uuid4

from core.schemas import ResearchReport

MAX_DOCUMENT_BYTES = 50 * 1024 * 1024
MAX_TOTAL_DOCUMENT_BYTES = 800 * 1024 * 1024
DOCUMENT_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")


class WebStorageError(RuntimeError):
    """Raised when durable private storage cannot be used."""


class WebStorage:
    """Small adapter over the official Vercel Blob Python SDK."""

    def __init__(self) -> None:
        if not (os.getenv("BLOB_READ_WRITE_TOKEN") or os.getenv("BLOB_STORE_ID")):
            raise WebStorageError("Private cloud storage is not configured.")
        try:
            from vercel.blob import sync as blob
        except ImportError as exc:
            raise WebStorageError(
                "The Vercel Blob Python SDK is not installed."
            ) from exc
        self.blob = blob

    @staticmethod
    def _json_bytes(value: Any) -> bytes:
        return json.dumps(
            value, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")

    def put_bytes(
        self,
        pathname: str,
        content: bytes,
        *,
        content_type: str = "application/octet-stream",
        overwrite: bool = False,
    ) -> None:
        self.blob.put_blob(
            pathname,
            content,
            access="private",
            content_type=content_type,
            allow_overwrite=overwrite,
        )

    def put_file(
        self,
        pathname: str,
        local_path: str | Path,
        *,
        content_type: str = "application/octet-stream",
        overwrite: bool = False,
    ) -> None:
        path = Path(local_path)
        size = path.stat().st_size
        with path.open("rb") as source:
            self.blob.put_blob(
                pathname,
                source,
                access="private",
                content_type=content_type,
                content_length=size,
                allow_overwrite=overwrite,
            )

    def get_bytes(self, pathname: str) -> bytes | None:
        try:
            result = self.blob.get_blob(pathname, access="private")
            return result.body
        except Exception as exc:
            if exc.__class__.__name__ == "BlobNotFoundError":
                return None
            raise WebStorageError("Private cloud storage could not be read.") from exc

    def put_json(self, pathname: str, value: Any, *, overwrite: bool = True) -> None:
        self.put_bytes(
            pathname,
            self._json_bytes(value),
            content_type="application/json; charset=utf-8",
            overwrite=overwrite,
        )

    def get_json(self, pathname: str) -> dict[str, Any] | None:
        body = self.get_bytes(pathname)
        if body is None:
            return None
        try:
            value = json.loads(body.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise WebStorageError("A stored record is invalid.") from exc
        if not isinstance(value, dict):
            raise WebStorageError("A stored record has an invalid structure.")
        return value

    def delete(self, pathname: str) -> None:
        try:
            self.blob.delete_blob(pathname)
        except Exception as exc:
            if exc.__class__.__name__ != "BlobNotFoundError":
                raise WebStorageError("A private cloud object could not be deleted.") from exc

    def list_objects(self, prefix: str) -> list[Any]:
        try:
            return list(self.blob.query_blobs(prefix=prefix, page_size=1000))
        except Exception as exc:
            raise WebStorageError("Private cloud storage could not be listed.") from exc

    def _stored_document_bytes(self) -> int:
        total = 0
        for item in self.list_objects("documents/files/"):
            total += int(getattr(item, "size", 0) or 0)
        return total

    def put_document_file(self, document_id: str, local_path: str | Path) -> None:
        if not DOCUMENT_ID_PATTERN.fullmatch(document_id):
            raise WebStorageError("Invalid PDF identifier.")
        path = Path(local_path)
        size = path.stat().st_size
        if size != 1 and size != MAX_DOCUMENT_BYTES:
            raise WebStorageError("PDF files must be between 1 byte and 50 MB.")
        if self._stored_document_bytes() + size > MAX_TOTAL_DOCUMENT_BYTES:
            raise WebStorageError(
                "The private PDF library has reached its 800 MB safety limit."
            )
        self.put_file(
            f"documents/files/{document_id}.pdf",
            path,
            content_type="application/pdf",
            overwrite=False,
        )

    def get_document_to_file(self, document_id: str, local_path: str | Path) -> Path:
        if not DOCUMENT_ID_PATTERN.fullmatch(document_id):
            raise WebStorageError("The selected PDF does not exist.")
        data = self.get_bytes(f"documents/files/{document_id}.pdf")
        if data is None:
            raise WebStorageError("The selected PDF does not exist.")
        path = Path(local_path)
        path.write_bytes(data)
        return path

    def save_document_metadata(self, document_id: str, metadata: dict[str, Any]) -> None:
        if not DOCUMENT_ID_PATTERN.fullmatch(document_id):
            raise WebStorageError("Invalid PDF identifier.")
        self.put_json(
            f"documents/meta/{document_id}.json", metadata, overwrite=False
        )

    def get_document_metadata(self, document_id: str) -> dict[str, Any] | None:
        if not DOCUMENT_ID_PATTERN.fullmatch(document_id):
            return None
        return self.get_json(f"documents/meta/{document_id}.json")

    def list_documents(self, query: str = "", limit: int = 100) -> dict[str, Any]:
        items = []
        for entry in self.list_objects("documents/meta/"):
            metadata = self.get_json(entry.pathname)
            if not metadata:
                continue
            filename = str(metadata.get("filename", ""))
            if query and query.casefold() not in filename.casefold():
                continue
            items.append(metadata)
        items.sort(key=lambda item: str(item.get("uploaded_at", "")), reverse=True)
        bounded = max(1, min(int(limit), 200))
        return {"items": items[:bounded], "total": len(items)}

    def delete_document(self, document_id: str) -> bool:
        metadata = self.get_document_metadata(document_id)
        if not metadata:
            return False
        self.delete(f"documents/files/{document_id}.pdf")
        self.delete(f"documents/meta/{document_id}.json")
        return True

    def put_upload_part(self, upload_id: str, part_index: int, content: bytes) -> None:
        if not DOCUMENT_ID_PATTERN.fullmatch(upload_id) or part_index != 0:
            raise WebStorageError("Invalid PDF upload identifier.")
        self.put_bytes(
            f"uploads/{upload_id}/parts/{part_index:06d}.bin",
            content,
            content_type="application/octet-stream",
            overwrite=True,
        )

    def get_upload_part(self, upload_id: str, part_index: int) -> bytes | None:
        return self.get_bytes(f"uploads/{upload_id}/parts/{part_index:06d}.bin")

    def delete_upload_parts(self, upload_id: str, part_count: int) -> None:
        for index in range(max(0, int(part_count))):
            self.delete(f"uploads/{upload_id}/parts/{index:06d}.bin")
        self.delete(f"uploads/{upload_id}/session.json")

    def save_upload_session(self, upload_id: str, session: dict[str, Any]) -> None:
        if not DOCUMENT_ID_PATTERN.fullmatch(upload_id):
            raise WebStorageError("Invalid PDF upload identifier.")
        self.put_json(f"uploads/{upload_id}/session.json", session, overwrite=False)

    def get_upload_session(self, upload_id: str) -> dict[str, Any] | None:
        if not DOCUMENT_ID_PATTERN.fullmatch(upload_id):
            return None
        return self.get_json(f"uploads/{upload_id}/session.json")

    def save_job(self, job_id: str, job: dict[str, Any]) -> None:
        if not DOCUMENT_ID_PATTERN.fullmatch(job_id):
            raise WebStorageError("Invalid research job identifier.")
        self.put_json(f"jobs/{job_id}.json", job)

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        if not DOCUMENT_ID_PATTERN.fullmatch(job_id):
            return None
        return self.get_json(f"jobs/{job_id}.json")

    def save_report(self, report: ResearchReport) -> str:
        report_id = uuid4().hex
        report.history_id = report_id
        serialized = report.model_dump(mode="json")
        self.put_json(f"reports/{report_id}.json", serialized, overwrite=False)
        history = {
            "id": report_id,
            "query": report.query,
            "mode": report.mode.value,
            "status": report.status,
            "created_at": report.created_at,
        }
        timestamp_ms = max(0, int(float(report.created_at) * 1000))
        try:
            self.put_json(
                f"history/{timestamp_ms:020d}-{report_id}.json",
                history,
                overwrite=False,
            )
        except Exception:
            self.delete(f"reports/{report_id}.json")
            raise
        return report_id

    def get_report(self, report_id: str) -> ResearchReport | None:
        if not DOCUMENT_ID_PATTERN.fullmatch(report_id):
            return None
        data = self.get_json(f"reports/{report_id}.json")
        if data is None:
            return None
        report = ResearchReport.model_validate(data)
        report.history_id = report_id
        return report

    def list_reports(self, query: str = "", limit: int = 50) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 100))
        records = sorted(
            self.list_objects("history/"),
            key=lambda item: item.pathname,
            reverse=True,
        )
        found: list[dict[str, Any]] = []
        for item in records:
            record = self.get_json(item.pathname)
            if not record:
                continue
            if query and query.casefold() not in str(record.get("query", "")).casefold():
                continue
            found.append(record)
            if len(found) >= bounded:
                break
        return found

    def delete_report(self, report_id: str) -> bool:
        if not DOCUMENT_ID_PATTERN.fullmatch(report_id):
            return False
        if self.get_report(report_id) is None:
            return False
        self.delete(f"reports/{report_id}.json")
        for item in self.list_objects("history/"):
            if item.pathname.endswith(f"-{report_id}.json"):
                self.delete(item.pathname)
        return True
