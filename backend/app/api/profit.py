from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import ROLE_FINANCE, ROLE_OWNER, log_audit, require_roles
from app.models.entities import PurchaseTransaction, UploadedFile, User
from app.services.file_storage import save_file_blob
from app.services.ingestion import (
    ALLOWED_EXTENSIONS,
    clean_purchase_dataframe,
    compute_sha256,
    inspect_dataframe,
    read_tabular_file,
)
from app.services.profit import compute_profitability

router = APIRouter(prefix="/profit", tags=["Profit Intelligence"])


@router.get("/summary")
def get_profit_summary(
    user: User = Depends(require_roles([ROLE_OWNER, ROLE_FINANCE])),
    db: Session = Depends(get_db),
):
    return compute_profitability(db, tenant_id=user.tenant_id)


@router.post("/purchases/upload", status_code=status.HTTP_201_CREATED)
async def upload_purchases(
    file: UploadFile = File(...),
    owner: User = Depends(require_roles([ROLE_OWNER])),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    orig_name = Path(file.filename or "purchases.csv").name
    ext = Path(orig_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Unsupported file type. Use CSV, XLSX, or XLS.")

    dest = settings.upload_path / f"purch_{uuid.uuid4().hex}_{orig_name}"
    total_bytes = 0
    try:
        with open(dest, "wb") as f:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > settings.max_upload_bytes:
                    raise HTTPException(status_code=413, detail="File exceeds maximum upload size.")
                f.write(chunk)
    except HTTPException:
        dest.unlink(missing_ok=True)
        raise

    try:
        df = read_tabular_file(dest)
        inspection = inspect_dataframe(df, upload_type="purchase")
        auto_map = {
            k: v["source_column"]
            for k, v in inspection["proposed_mapping"].items()
            if v.get("source_column")
        }
        cleaned = clean_purchase_dataframe(df, auto_map)
    except Exception as exc:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Could not process purchase file: {exc}")

    if cleaned["valid_rows"] == 0:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="No valid purchase-cost rows found in file.")

    upload = UploadedFile(
        tenant_id=owner.tenant_id,
        original_filename=orig_name,
        stored_path=str(dest),
        file_type=ext.lstrip("."),
        upload_type="purchase",
        file_size_bytes=total_bytes,
        file_hash=compute_sha256(dest),
        row_count=cleaned["valid_rows"],
        status="approved",
        uploaded_by_id=owner.id,
        confirmed_mapping=auto_map,
    )
    db.add(upload)
    db.flush()
    save_file_blob(db, upload.id, "raw", dest)

    records = []
    for r in cleaned["valid_df"].itertuples(index=False):
        records.append({
            "tenant_id": owner.tenant_id,
            "uploaded_file_id": upload.id,
            "purchase_date": r.purchase_date,
            "supplier_invoice": None if r.supplier_invoice in (None, "nan", "None") else str(r.supplier_invoice)[:100],
            "supplier_name": None if r.supplier_name in (None, "nan", "None") else str(r.supplier_name)[:160],
            "sku_id": str(r.sku_id)[:100],
            "product_name": str(r.product_name)[:255],
            "quantity_purchased": float(r.quantity_purchased),
            "unit_cost": float(r.unit_cost),
            "total_cost": float(r.total_cost),
            "is_return": bool(r.is_return),
        })
    db.bulk_insert_mappings(PurchaseTransaction, records)
    db.commit()
    log_audit(db, owner, "upload_purchases", "uploaded_file", str(upload.id), {"valid_rows": cleaned["valid_rows"]})
    return {
        "upload_id": upload.id,
        "filename": orig_name,
        "total_rows": cleaned["total_rows"],
        "valid_rows": cleaned["valid_rows"],
        "rejected_rows": cleaned["rejected_rows"],
        "mapping_used": auto_map,
    }
