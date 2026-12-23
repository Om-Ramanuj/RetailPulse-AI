from __future__ import annotations

import gzip
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

from app.models.entities import UploadedFileBlob


def save_file_blob(
    db: Session,
    uploaded_file_id: int,
    blob_kind: str,
    file_path: Path,
) -> None:
    """Persist a gzip-compressed copy of an uploaded/staged/rejected file in the database."""
    if not file_path.exists():
        return
    raw_bytes = file_path.read_bytes()
    compressed = gzip.compress(raw_bytes, compresslevel=6)
    existing = (
        db.query(UploadedFileBlob)
        .filter(
            UploadedFileBlob.uploaded_file_id == uploaded_file_id,
            UploadedFileBlob.blob_kind == blob_kind,
        )
        .first()
    )
    if existing:
        existing.filename = file_path.name[:255]
        existing.compressed_bytes = compressed
        existing.size_bytes = len(raw_bytes)
    else:
        db.add(
            UploadedFileBlob(
                uploaded_file_id=uploaded_file_id,
                blob_kind=blob_kind,
                filename=file_path.name[:255],
                compressed_bytes=compressed,
                size_bytes=len(raw_bytes),
            )
        )


def ensure_local_file(
    db: Session,
    uploaded_file_id: int,
    blob_kind: str,
    target_path_str: Optional[str],
) -> Optional[Path]:
    """Return local file Path if present, or restore it from database blob storage."""
    if not target_path_str:
        return None
    p = Path(target_path_str)
    if p.exists():
        return p

    blob = (
        db.query(UploadedFileBlob)
        .filter(
            UploadedFileBlob.uploaded_file_id == uploaded_file_id,
            UploadedFileBlob.blob_kind == blob_kind,
        )
        .first()
    )
    if not blob:
        return None

    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(gzip.decompress(blob.compressed_bytes))
    return p
