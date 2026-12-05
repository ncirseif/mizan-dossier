"""Private file storage with validation (OWASP file upload rules). Owner: A.

- Files are saved under data/uploads/<random id>, never under the user's filename, never in a served folder.
- The real type is checked from the first bytes (magic numbers), not from the extension.
- Size, PDF page count and image pixel count are limited.
"""
from __future__ import annotations

import hashlib
import io
import secrets
from dataclasses import dataclass
from pathlib import Path

from app.core.config import settings


class UploadRejected(ValueError):
    """Raised with a message an accountant/client can understand."""


@dataclass
class StoredFile:
    stored_name: str
    mime: str
    sha256: str
    size_bytes: int
    pages: int | None


ALLOWED_EXT = {".pdf", ".png", ".jpg", ".jpeg", ".csv", ".xlsx"}


def sniff_mime(data: bytes, filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"PK\x03\x04") and ext == ".xlsx":
        return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    if ext == ".csv":
        head = data[:4096]
        if b"\x00" in head:
            raise UploadRejected("Le fichier CSV contient des données binaires.")
        try:
            head.decode("utf-8")
        except UnicodeDecodeError:
            try:
                head.decode("cp1252")
            except UnicodeDecodeError as e:
                raise UploadRejected("Encodage du CSV non reconnu (UTF-8 attendu).") from e
        return "text/csv"
    raise UploadRejected("Type de fichier non pris en charge. Formats acceptés : PDF, PNG, JPEG, CSV, XLSX.")


def _count_pages(data: bytes, mime: str) -> int | None:
    if mime == "application/pdf":
        import pymupdf  # PyMuPDF
        try:
            with pymupdf.open(stream=data, filetype="pdf") as doc:
                if doc.needs_pass:
                    raise UploadRejected("PDF protégé par mot de passe : merci d'envoyer une version non protégée.")
                return doc.page_count
        except UploadRejected:
            raise
        except Exception as e:  # noqa: BLE001
            raise UploadRejected("PDF illisible ou endommagé.") from e
    if mime.startswith("image/"):
        from PIL import Image
        try:
            with Image.open(io.BytesIO(data)) as im:
                w, h = im.size
        except Exception as e:  # noqa: BLE001
            raise UploadRejected("Image illisible ou endommagée.") from e
        if w * h > settings.max_image_pixels:
            raise UploadRejected("Image trop grande (nombre de pixels).")
        return 1
    return None


def save_upload(data: bytes, filename: str) -> StoredFile:
    if not data:
        raise UploadRejected("Fichier vide.")
    if len(data) > settings.max_upload_bytes:
        raise UploadRejected(f"Fichier trop volumineux (max {settings.max_upload_bytes // (1024 * 1024)} Mo).")
    if Path(filename).suffix.lower() not in ALLOWED_EXT:
        raise UploadRejected("Extension non autorisée. Formats acceptés : PDF, PNG, JPEG, CSV, XLSX.")
    mime = sniff_mime(data, filename)
    pages = _count_pages(data, mime)
    if pages is not None and mime == "application/pdf" and pages > settings.max_pdf_pages:
        raise UploadRejected(f"PDF trop long (max {settings.max_pdf_pages} pages).")
    stored_name = secrets.token_hex(16)
    (settings.upload_dir / stored_name).write_bytes(data)
    return StoredFile(stored_name=stored_name, mime=mime, sha256=hashlib.sha256(data).hexdigest(),
                      size_bytes=len(data), pages=pages)


def read_stored(stored_name: str) -> bytes:
    # stored_name is always a 32-hex id generated above: refuse anything else (no path traversal)
    if len(stored_name) != 32 or any(c not in "0123456789abcdef" for c in stored_name):
        raise FileNotFoundError(stored_name)
    return (settings.upload_dir / stored_name).read_bytes()


def stored_path(stored_name: str) -> Path:
    if len(stored_name) != 32 or any(c not in "0123456789abcdef" for c in stored_name):
        raise FileNotFoundError(stored_name)
    return settings.upload_dir / stored_name
