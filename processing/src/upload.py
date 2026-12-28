"""Local-first upload storage with type and size checks.

Storage is a small protocol so an S3 implementation can replace
LocalUploadStore later without changing the validation or pipeline code.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from status import STATUS_UPLOADED
from validate import validate_pdf_bytes


@dataclass
class UploadRecord:
    upload_id: str
    filename: str
    path: Path
    size_bytes: int
    page_count: int
    status: str = STATUS_UPLOADED


class Storage(Protocol):
    def save(self, filename: str, data: bytes) -> UploadRecord: ...


class LocalUploadStore:
    """Stores validated PDFs on disk (never commit this directory)."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def save(self, filename: str, data: bytes, **limits: int) -> UploadRecord:
        validation = validate_pdf_bytes(data, **limits)
        safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", Path(filename.replace("\\", "/")).name)
        upload_id = uuid.uuid4().hex[:12]
        path = self.root / f"{upload_id}_{safe_name}"
        path.write_bytes(data)
        return UploadRecord(
            upload_id=upload_id,
            filename=safe_name,
            path=path,
            size_bytes=validation.size_bytes,
            page_count=validation.page_count,
        )
