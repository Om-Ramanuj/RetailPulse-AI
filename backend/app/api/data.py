from __future__ import annotations

import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

import pandas as pd
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.currency import detect_dataset_currency, normalize_currency_code
from app.core.database import get_db
from app.core.deps import ROLE_OWNER, get_current_user, log_audit, require_roles, resolve_authorized_branch_id
from app.models.entities import (
    Category,
    CleaningLog,
    DataQualityReport,
    DatasetVersion,
    ForecastResult,
    ModelVersion,
    Product,
    PurchaseTransaction,
    RetailerSettings,
    SalesTransaction,
    UploadedFile,
    User,
)
from app.schemas.data import (
    ApproveDatasetRequest,
    ConfirmMappingRequest,
    DataQualityReportResponse,
    DatasetVersionResponse,
    UploadedFileSummary,
)
from app.services.file_storage import ensure_local_file, save_file_blob
from app.services.ingestion import (
    ALLOWED_EXTENSIONS,
    clean_sales_dataframe,
    compute_sha256,
    inspect_dataframe,
    read_tabular_file,
)

router = APIRouter(prefix="/data", tags=["Data Management"])


def _to_file_summary(u: UploadedFile) -> UploadedFileSummary:
    return UploadedFileSummary(
        id=u.id,
        tenant_id=u.tenant_id,
        branch_id=u.branch_id,
        original_filename=u.original_filename,
        file_type=u.file_type,
        upload_type=u.upload_type,
        file_size_bytes=u.file_size_bytes,
        file_hash=u.file_hash,
        row_count=u.row_count,
        status=u.status,
        is_demo=u.is_demo,
        detected_currency=u.detected_currency,
        currency_code=u.currency_code,
        currency_confirmed=bool(u.currency_confirmed),
        created_at=u.created_at,
        notes=u.notes or "",
    )


def _build_quality_response(db: Session, upload: UploadedFile) -> DataQualityReportResponse:
    report = upload.quality_report
    logs = [
        {
            "id": l.id,
            "step": l.step,
            "severity": l.severity,
            "affected_rows": l.affected_rows,
            "message": l.message,
            "sample_data": l.sample_data or [],
            "created_at": l.created_at.isoformat(),
        }
        for l in db.query(CleaningLog)
        .filter(CleaningLog.uploaded_file_id == upload.id)
        .order_by(CleaningLog.id.asc())
        .all()
    ]
    sample_rejected = []
    rej_path = ensure_local_file(db, upload.id, "rejected", upload.rejected_path)
    if rej_path and rej_path.exists():
        try:
            rej_df = pd.read_csv(rej_path, nrows=25)
            sample_rejected = rej_df.fillna("").astype(str).to_dict(orient="records")
        except Exception:
            sample_rejected = []

    sample_cleaned = []
    stg_path = ensure_local_file(db, upload.id, "staged", upload.staged_path)
    if stg_path and stg_path.exists():
        try:
            cln_df = pd.read_csv(stg_path, nrows=10)
            sample_cleaned = cln_df.fillna("").astype(str).to_dict(orient="records")
        except Exception:
            sample_cleaned = []

    if report is None:
        return DataQualityReportResponse(
            uploaded_file=_to_file_summary(upload),
            total_rows=upload.row_count,
            valid_rows=0,
            rejected_rows=0,
            duplicate_rows=0,
            return_rows=0,
            missing_values={},
            mapping_confidence={},
            proposed_mapping=upload.proposed_mapping or {},
            confirmed_mapping=upload.confirmed_mapping,
            column_profile={},
            warnings=[],
            available_granularity="unknown",
            has_low_confidence_mapping=True,
            duplicate_import_detected=False,
            cleaning_logs=logs,
            sample_rejected_rows=sample_rejected,
            sample_cleaned_rows=sample_cleaned,
        )

    return DataQualityReportResponse(
        uploaded_file=_to_file_summary(upload),
        total_rows=report.total_rows,
        valid_rows=report.valid_rows,
        rejected_rows=report.rejected_rows,
        duplicate_rows=report.duplicate_rows,
        return_rows=report.return_rows,
        missing_values=report.missing_values or {},
        mapping_confidence=report.mapping_confidence or {},
        proposed_mapping=upload.proposed_mapping or {},
        confirmed_mapping=upload.confirmed_mapping,
        column_profile=report.column_profile or {},
        warnings=report.warnings or [],
        detected_date_start=report.detected_date_start,
        detected_date_end=report.detected_date_end,
        available_granularity=report.available_granularity,
        has_low_confidence_mapping=report.has_low_confidence_mapping,
        duplicate_import_detected=report.duplicate_import_detected,
        cleaning_logs=logs,
        sample_rejected_rows=sample_rejected,
        sample_cleaned_rows=sample_cleaned,
    )


def _sync_products_and_categories(db: Session, df: pd.DataFrame, tenant_id: int) -> None:
    existing_cats = {
        c.name: c for c in db.query(Category).filter(Category.tenant_id == tenant_id).all()
    }
    for cat_name in df["category"].dropna().unique().tolist():
        if cat_name not in existing_cats:
            c = Category(tenant_id=tenant_id, name=str(cat_name)[:120])
            db.add(c)
            db.flush()
            existing_cats[c.name] = c

    existing_skus = {
        p.sku_id for p in db.query(Product.sku_id).filter(Product.tenant_id == tenant_id).all()
    }
    grouped = (
        df.groupby("sku_id", as_index=False)
        .agg(
            product_name=("product_name", "first"),
            category=("category", "first"),
            unit_price=("unit_price", "median"),
        )
    )
    new_products = []
    for row in grouped.itertuples(index=False):
        if row.sku_id not in existing_skus:
            cat = existing_cats.get(row.category)
            new_products.append(
                Product(
                    tenant_id=tenant_id,
                    sku_id=str(row.sku_id)[:100],
                    product_name=str(row.product_name)[:255],
                    category_id=cat.id if cat else None,
                    default_unit_price=float(row.unit_price) if pd.notna(row.unit_price) else None,
                )
            )
    if new_products:
        db.bulk_save_objects(new_products)
        db.flush()


def _bulk_insert_sales(
    db: Session,
    df: pd.DataFrame,
    dataset_version_id: int,
    tenant_id: int,
    branch_id: Optional[int] = None,
    is_demo: bool = False,
    chunk_size: int = 2000,
) -> int:
    records = []
    for row in df.itertuples(index=False):
        dt_val = row.transaction_datetime
        if isinstance(dt_val, str):
            dt_val = pd.to_datetime(dt_val, utc=True).to_pydatetime()
        elif isinstance(dt_val, pd.Timestamp):
            dt_val = dt_val.to_pydatetime()
        d_val = row.transaction_date
        if isinstance(d_val, str):
            d_val = pd.to_datetime(d_val).date()
        elif isinstance(d_val, pd.Timestamp):
            d_val = d_val.date()

        records.append(
            {
                "tenant_id": tenant_id,
                "branch_id": branch_id,
                "dataset_version_id": dataset_version_id,
                "transaction_id": None if pd.isna(row.transaction_id) else str(row.transaction_id)[:100],
                "transaction_datetime": dt_val,
                "transaction_date": d_val,
                "has_time_component": bool(row.has_time_component),
                "sku_id": str(row.sku_id)[:100],
                "product_name": str(row.product_name)[:255],
                "category": str(row.category)[:120],
                "quantity": float(row.quantity),
                "unit_price": float(row.unit_price),
                "discount_amount": float(row.discount_amount) if pd.notna(row.discount_amount) else 0.0,
                "net_revenue": float(row.net_revenue),
                "is_return": bool(row.is_return),
                "store_id": None if pd.isna(row.store_id) else str(row.store_id)[:64],
                "is_demo": is_demo,
                "row_fingerprint": str(row.row_fingerprint)[:64],
            }
        )

    for i in range(0, len(records), chunk_size):
        db.bulk_insert_mappings(SalesTransaction, records[i : i + chunk_size])
    return len(records)


@router.get("/uploads", response_model=List[UploadedFileSummary])
def list_uploads(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(UploadedFile)
        .filter(UploadedFile.tenant_id == user.tenant_id)
        .order_by(UploadedFile.created_at.desc())
        .all()
    )
    return [_to_file_summary(r) for r in rows]


@router.post("/upload", response_model=DataQualityReportResponse, status_code=status.HTTP_201_CREATED)
async def upload_sales_file(
    file: UploadFile = File(...),
    is_demo: bool = Query(default=False),
    branch_id: Optional[int] = Query(default=None),
    notes: str = Query(default=""),
    owner: User = Depends(require_roles([ROLE_OWNER])),
    db: Session = Depends(get_db),
):
    resolved_branch_id = resolve_authorized_branch_id(db, owner.tenant_id, branch_id)
    settings = get_settings()
    orig_name = Path(file.filename or "upload.csv").name
    ext = Path(orig_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Upload CSV, XLSX, or XLS.",
        )

    safe_name = f"{uuid.uuid4().hex}_{orig_name}"
    dest_path = settings.upload_path / safe_name

    total_bytes = 0
    try:
        with open(dest_path, "wb") as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > settings.max_upload_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"File exceeds maximum size limit ({settings.MAX_UPLOAD_SIZE_MB} MB).",
                    )
                out.write(chunk)
    except HTTPException:
        dest_path.unlink(missing_ok=True)
        raise
    except Exception as exc:
        dest_path.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail=f"Failed to save upload: {exc}")

    if total_bytes == 0:
        dest_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    file_hash = compute_sha256(dest_path)
    duplicate_import = (
        db.query(UploadedFile)
        .filter(
            UploadedFile.tenant_id == owner.tenant_id,
            UploadedFile.file_hash == file_hash,
            UploadedFile.status == "approved",
        )
        .first()
        is not None
    )

    try:
        df = read_tabular_file(dest_path)
        inspection = inspect_dataframe(df, upload_type="sales")
        rs = db.query(RetailerSettings).filter(RetailerSettings.tenant_id == owner.tenant_id).first()
        det_cur, det_conf, det_reason = detect_dataset_currency(
            df, filename=orig_name, country_hint=rs.country if rs else ""
        )
    except Exception as exc:
        dest_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Could not read file: {exc}")

    if inspection["row_count"] == 0:
        dest_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="Uploaded file has headers but zero data rows.")

    upload = UploadedFile(
        tenant_id=owner.tenant_id,
        branch_id=resolved_branch_id,
        original_filename=orig_name,
        stored_path=str(dest_path),
        file_type=ext.lstrip("."),
        upload_type="sales",
        file_size_bytes=total_bytes,
        file_hash=file_hash,
        row_count=inspection["row_count"],
        status="inspected",
        is_demo=is_demo,
        detected_currency=det_cur,
        currency_code=det_cur if det_cur != "UNKNOWN" else None,
        currency_confirmed=False,
        uploaded_by_id=owner.id,
        proposed_mapping=inspection["proposed_mapping"],
        notes=notes,
    )
    db.add(upload)
    db.flush()
    save_file_blob(db, upload.id, "raw", dest_path)
    db.commit()
    db.refresh(upload)

    warnings = []
    if duplicate_import:
        warnings.append("This exact file (matching SHA-256 hash) was previously approved. Double-importing may cause double counting.")
    if inspection["has_low_confidence_mapping"]:
        warnings.append("One or more required or financial/date columns have low confidence or ambiguity. Confirm mapping before cleaning.")
    if inspection["duplicate_rows_raw"] > 0:
        warnings.append(f"Detected {inspection['duplicate_rows_raw']} exact duplicate rows in the raw file.")
    if det_cur == "UNKNOWN":
        warnings.append("Currency could not be detected from this file. Please confirm the dataset currency before approving.")
    else:
        warnings.append(f"Detected currency: {det_cur} ({det_reason}). Please confirm or correct it.")

    report = DataQualityReport(
        uploaded_file_id=upload.id,
        total_rows=inspection["row_count"],
        valid_rows=0,
        rejected_rows=0,
        duplicate_rows=inspection["duplicate_rows_raw"],
        missing_values=inspection["missing_values"],
        mapping_confidence=inspection["mapping_confidence"],
        column_profile=inspection["column_profile"],
        warnings=warnings,
        available_granularity="unknown",
        has_low_confidence_mapping=inspection["has_low_confidence_mapping"],
        duplicate_import_detected=duplicate_import,
    )
    db.add(report)
    db.add(
        CleaningLog(
            uploaded_file_id=upload.id,
            step="file_inspection",
            severity="warning" if (duplicate_import or inspection["has_low_confidence_mapping"]) else "info",
            affected_rows=inspection["row_count"],
            message=f"Inspected '{orig_name}' ({inspection['row_count']} rows, {len(inspection['columns'])} columns). Raw file preserved unmodified.",
        )
    )
    db.commit()
    db.refresh(upload)
    log_audit(db, owner, "upload_sales_file", "uploaded_file", str(upload.id), {"filename": orig_name, "rows": inspection["row_count"]})
    return _build_quality_response(db, upload)


@router.post("/uploads/{upload_id}/mapping", response_model=DataQualityReportResponse)
def confirm_mapping_and_clean(
    upload_id: int,
    payload: ConfirmMappingRequest,
    owner: User = Depends(require_roles([ROLE_OWNER])),
    db: Session = Depends(get_db),
):
    upload = (
        db.query(UploadedFile)
        .filter(UploadedFile.id == upload_id, UploadedFile.tenant_id == owner.tenant_id)
        .first()
    )
    if not upload:
        raise HTTPException(status_code=404, detail="Uploaded file not found.")
    if upload.status == "approved":
        raise HTTPException(status_code=400, detail="This upload is already approved. Upload a new file to make changes.")

    raw_path = ensure_local_file(db, upload.id, "raw", upload.stored_path)
    if not raw_path or not raw_path.exists():
        raise HTTPException(status_code=404, detail="Preserved raw file not found in storage.")

    try:
        raw_df = read_tabular_file(raw_path)
        result = clean_sales_dataframe(
            raw_df,
            mapping=payload.mapping,
            dayfirst=payload.dayfirst,
            deduplicate_exact=payload.deduplicate_exact,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    settings = get_settings()
    staged_path = settings.upload_path / f"staged_{upload.id}.csv"
    rejected_path = settings.upload_path / f"rejected_{upload.id}.csv"
    result["valid_df"].to_csv(staged_path, index=False)
    save_file_blob(db, upload.id, "staged", staged_path)
    if result["rejected_rows"] > 0:
        result["rejected_df"].to_csv(rejected_path, index=False)
        save_file_blob(db, upload.id, "rejected", rejected_path)
        upload.rejected_path = str(rejected_path)
    else:
        upload.rejected_path = None

    upload.confirmed_mapping = payload.mapping
    upload.staged_path = str(staged_path)
    upload.status = "awaiting_approval"
    if payload.currency_code:
        cur = normalize_currency_code(payload.currency_code)
        upload.currency_code = cur if cur != "UNKNOWN" else None
        upload.currency_confirmed = bool(payload.currency_confirmed) and (cur != "UNKNOWN")
    if payload.notes:
        upload.notes = payload.notes

    report = upload.quality_report
    warnings = list(result["warnings"])
    if report and report.duplicate_import_detected:
        warnings.insert(0, "Duplicate file hash detected — confirm whether you intend to re-import.")

    if report is None:
        report = DataQualityReport(uploaded_file_id=upload.id)
        db.add(report)

    report.total_rows = result["total_rows"]
    report.valid_rows = result["valid_rows"]
    report.rejected_rows = result["rejected_rows"]
    report.duplicate_rows = result["duplicate_rows"]
    report.return_rows = result["return_rows"]
    report.warnings = warnings
    report.detected_date_start = result["detected_date_start"]
    report.detected_date_end = result["detected_date_end"]
    report.available_granularity = result["available_granularity"]
    report.has_low_confidence_mapping = False

    db.query(CleaningLog).filter(
        CleaningLog.uploaded_file_id == upload.id,
        CleaningLog.step != "file_inspection",
    ).delete()
    for log_item in result["cleaning_logs"]:
        db.add(
            CleaningLog(
                uploaded_file_id=upload.id,
                step=log_item["step"],
                severity=log_item["severity"],
                affected_rows=log_item["affected_rows"],
                message=log_item["message"],
                sample_data=log_item.get("sample_data"),
            )
        )

    db.commit()
    db.refresh(upload)
    log_audit(
        db,
        owner,
        "clean_sales_file",
        "uploaded_file",
        str(upload.id),
        {"valid_rows": result["valid_rows"], "rejected_rows": result["rejected_rows"]},
    )
    return _build_quality_response(db, upload)


@router.get("/uploads/{upload_id}/report", response_model=DataQualityReportResponse)
def get_upload_report(
    upload_id: int,
    owner: User = Depends(require_roles([ROLE_OWNER])),
    db: Session = Depends(get_db),
):
    upload = (
        db.query(UploadedFile)
        .filter(UploadedFile.id == upload_id, UploadedFile.tenant_id == owner.tenant_id)
        .first()
    )
    if not upload:
        raise HTTPException(status_code=404, detail="Uploaded file not found.")
    return _build_quality_response(db, upload)


@router.post("/uploads/{upload_id}/approve", response_model=DatasetVersionResponse)
def approve_upload(
    upload_id: int,
    payload: ApproveDatasetRequest,
    owner: User = Depends(require_roles([ROLE_OWNER])),
    db: Session = Depends(get_db),
):
    upload = (
        db.query(UploadedFile)
        .filter(UploadedFile.id == upload_id, UploadedFile.tenant_id == owner.tenant_id)
        .first()
    )
    if not upload:
        raise HTTPException(status_code=404, detail="Uploaded file not found.")
    if upload.status != "awaiting_approval":
        raise HTTPException(
            status_code=400,
            detail=f"Upload status is '{upload.status}'. Run column mapping & cleaning before approval.",
        )
    if upload.quality_report and upload.quality_report.duplicate_import_detected and not payload.allow_duplicate_import:
        raise HTTPException(
            status_code=409,
            detail="Duplicate import detected (identical file hash already approved). Explicitly confirm allow_duplicate_import to proceed.",
        )
    staged_path = ensure_local_file(db, upload.id, "staged", upload.staged_path)
    if not staged_path or not staged_path.exists():
        raise HTTPException(status_code=404, detail="Cleaned staging file missing. Re-run cleaning.")

    staged_df = pd.read_csv(staged_path, low_memory=False)
    if len(staged_df) == 0:
        raise HTTPException(status_code=400, detail="Zero valid rows available to import.")

    staged_df["transaction_datetime"] = pd.to_datetime(staged_df["transaction_datetime"], utc=True)
    staged_df["transaction_date"] = pd.to_datetime(staged_df["transaction_date"]).dt.date

    branch_id = resolve_authorized_branch_id(db, owner.tenant_id, payload.branch_id or upload.branch_id)

    if payload.currency_code:
        cur = normalize_currency_code(payload.currency_code)
        upload.currency_code = cur if cur != "UNKNOWN" else None
        upload.currency_confirmed = bool(payload.currency_confirmed) and (cur != "UNKNOWN")

    if payload.mode == "replace":
        # Explicitly authorized replacement of THIS tenant's historical dataset only
        db.query(SalesTransaction).filter(SalesTransaction.tenant_id == owner.tenant_id).delete()
        db.query(DatasetVersion).filter(DatasetVersion.tenant_id == owner.tenant_id).update({"is_active": False})
        db.flush()

    max_ver = (
        db.query(func.max(DatasetVersion.version_number))
        .filter(DatasetVersion.tenant_id == owner.tenant_id)
        .scalar()
        or 0
    )
    version = DatasetVersion(
        tenant_id=owner.tenant_id,
        branch_id=branch_id,
        version_number=max_ver + 1,
        uploaded_file_id=upload.id,
        import_mode="demo" if upload.is_demo else payload.mode,
        row_count=len(staged_df),
        date_start=staged_df["transaction_datetime"].min().to_pydatetime(),
        date_end=staged_df["transaction_datetime"].max().to_pydatetime(),
        has_timestamps=bool(staged_df["has_time_component"].any()),
        currency_code=upload.currency_code or ("GBP" if upload.is_demo else None),
        currency_confirmed=bool(upload.currency_confirmed or upload.is_demo),
        is_demo=upload.is_demo,
        is_active=True,
        approved_by_id=owner.id,
        approved_at=datetime.now(timezone.utc),
        notes=payload.notes or upload.notes or "",
    )
    db.add(version)
    db.flush()

    _sync_products_and_categories(db, staged_df, tenant_id=owner.tenant_id)
    inserted = _bulk_insert_sales(
        db,
        staged_df,
        dataset_version_id=version.id,
        tenant_id=owner.tenant_id,
        branch_id=branch_id,
        is_demo=upload.is_demo,
    )
    upload.status = "approved"
    db.commit()
    db.refresh(version)

    log_audit(
        db,
        owner,
        "approve_dataset",
        "dataset_version",
        str(version.id),
        {"mode": payload.mode, "rows_inserted": inserted, "filename": upload.original_filename},
        tenant_id=owner.tenant_id,
    )
    return DatasetVersionResponse(
        id=version.id,
        tenant_id=version.tenant_id,
        branch_id=version.branch_id,
        version_number=version.version_number,
        uploaded_file_id=version.uploaded_file_id,
        import_mode=version.import_mode,
        row_count=version.row_count,
        date_start=version.date_start,
        date_end=version.date_end,
        has_timestamps=version.has_timestamps,
        currency_code=version.currency_code,
        currency_confirmed=version.currency_confirmed,
        is_demo=version.is_demo,
        is_active=version.is_active,
        approved_at=version.approved_at,
        notes=version.notes,
    )


@router.delete("/uploads/{upload_id}")
def delete_upload(
    upload_id: int,
    owner: User = Depends(require_roles([ROLE_OWNER])),
    db: Session = Depends(get_db),
):
    upload = (
        db.query(UploadedFile)
        .filter(UploadedFile.id == upload_id, UploadedFile.tenant_id == owner.tenant_id)
        .first()
    )
    if not upload:
        raise HTTPException(status_code=404, detail="Uploaded file not found.")

    deleted_sales = 0
    deleted_purchases = 0

    # 1. Remove purchase transactions linked to this upload (prevents FK error)
    deleted_purchases = (
        db.query(PurchaseTransaction)
        .filter(
            PurchaseTransaction.uploaded_file_id == upload.id,
            PurchaseTransaction.tenant_id == owner.tenant_id,
        )
        .delete(synchronize_session=False)
    )

    # 2. Remove sales transactions & unlink/remove dataset versions linked to this upload
    versions = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.uploaded_file_id == upload.id, DatasetVersion.tenant_id == owner.tenant_id)
        .all()
    )
    for v in versions:
        deleted_sales += (
            db.query(SalesTransaction)
            .filter(
                SalesTransaction.dataset_version_id == v.id,
                SalesTransaction.tenant_id == owner.tenant_id,
            )
            .delete(synchronize_session=False)
        )
        db.delete(v)

    db.flush()

    # 3. If tenant has no remaining sales, clear stale forecasts/models for this tenant
    remaining_sales = (
        db.query(SalesTransaction)
        .filter(SalesTransaction.tenant_id == owner.tenant_id)
        .count()
    )
    if remaining_sales == 0:
        db.query(ForecastResult).filter(ForecastResult.tenant_id == owner.tenant_id).delete(synchronize_session=False)
        db.query(ModelVersion).filter(ModelVersion.tenant_id == owner.tenant_id).delete(synchronize_session=False)

    for p_str in (upload.stored_path, upload.staged_path, upload.rejected_path):
        if p_str:
            Path(p_str).unlink(missing_ok=True)

    fname = upload.original_filename
    db.delete(upload)
    db.commit()
    log_audit(
        db,
        owner,
        "delete_upload",
        "uploaded_file",
        str(upload_id),
        {
            "filename": fname,
            "deleted_sales_rows": deleted_sales,
            "deleted_purchase_rows": deleted_purchases,
        },
        tenant_id=owner.tenant_id,
    )
    return {
        "message": f"Deleted '{fname}' ({deleted_sales} sales rows, {deleted_purchases} purchase rows removed).",
        "deleted_sales_rows": deleted_sales,
        "deleted_purchase_rows": deleted_purchases,
    }


@router.delete("/versions/{version_id}")
def delete_dataset_version(
    version_id: int,
    owner: User = Depends(require_roles([ROLE_OWNER])),
    db: Session = Depends(get_db),
):
    version = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.id == version_id, DatasetVersion.tenant_id == owner.tenant_id)
        .first()
    )
    if not version:
        raise HTTPException(status_code=404, detail="Dataset version not found.")

    deleted_sales = (
        db.query(SalesTransaction)
        .filter(
            SalesTransaction.dataset_version_id == version.id,
            SalesTransaction.tenant_id == owner.tenant_id,
        )
        .delete(synchronize_session=False)
    )
    ver_num = version.version_number
    db.delete(version)
    db.flush()

    remaining_sales = (
        db.query(SalesTransaction)
        .filter(SalesTransaction.tenant_id == owner.tenant_id)
        .count()
    )
    if remaining_sales == 0:
        db.query(ForecastResult).filter(ForecastResult.tenant_id == owner.tenant_id).delete(synchronize_session=False)
        db.query(ModelVersion).filter(ModelVersion.tenant_id == owner.tenant_id).delete(synchronize_session=False)

    db.commit()
    log_audit(
        db,
        owner,
        "delete_dataset_version",
        "dataset_version",
        str(version_id),
        {"version_number": ver_num, "deleted_sales_rows": deleted_sales},
        tenant_id=owner.tenant_id,
    )
    return {
        "message": f"Deleted Dataset Version v{ver_num} ({deleted_sales} sales rows removed).",
        "deleted_sales_rows": deleted_sales,
    }


@router.get("/versions", response_model=List[DatasetVersionResponse])
def list_dataset_versions(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.tenant_id == user.tenant_id)
        .order_by(DatasetVersion.version_number.desc())
        .all()
    )
    return [
        DatasetVersionResponse(
            id=v.id,
            tenant_id=v.tenant_id,
            branch_id=v.branch_id,
            version_number=v.version_number,
            uploaded_file_id=v.uploaded_file_id,
            import_mode=v.import_mode,
            row_count=v.row_count,
            date_start=v.date_start,
            date_end=v.date_end,
            has_timestamps=v.has_timestamps,
            currency_code=v.currency_code,
            currency_confirmed=bool(v.currency_confirmed),
            is_demo=v.is_demo,
            is_active=v.is_active,
            approved_at=v.approved_at,
            notes=v.notes or "",
        )
        for v in rows
    ]


@router.patch("/versions/{version_id}/currency", response_model=DatasetVersionResponse)
def update_dataset_currency(
    version_id: int,
    currency_code: str = Query(..., min_length=3, max_length=10),
    currency_confirmed: bool = Query(default=True),
    owner: User = Depends(require_roles([ROLE_OWNER])),
    db: Session = Depends(get_db),
):
    v = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.id == version_id, DatasetVersion.tenant_id == owner.tenant_id)
        .first()
    )
    if not v:
        raise HTTPException(status_code=404, detail="Dataset version not found.")
    cur = normalize_currency_code(currency_code)
    v.currency_code = cur
    v.currency_confirmed = bool(currency_confirmed) and (cur != "UNKNOWN")
    if v.uploaded_file_id:
        uf = db.query(UploadedFile).filter(UploadedFile.id == v.uploaded_file_id).first()
        if uf:
            uf.currency_code = v.currency_code
            uf.currency_confirmed = v.currency_confirmed
    db.commit()
    db.refresh(v)
    log_audit(db, owner, "update_dataset_currency", "dataset_version", str(v.id), {"currency": cur}, tenant_id=owner.tenant_id)
    return DatasetVersionResponse(
        id=v.id,
        tenant_id=v.tenant_id,
        branch_id=v.branch_id,
        version_number=v.version_number,
        uploaded_file_id=v.uploaded_file_id,
        import_mode=v.import_mode,
        row_count=v.row_count,
        date_start=v.date_start,
        date_end=v.date_end,
        has_timestamps=v.has_timestamps,
        currency_code=v.currency_code,
        currency_confirmed=v.currency_confirmed,
        is_demo=v.is_demo,
        is_active=v.is_active,
        approved_at=v.approved_at,
        notes=v.notes or "",
    )


@router.post("/demo/import-uci", response_model=DataQualityReportResponse)
def import_uci_demo_dataset(
    max_rows: int = Query(default=25000, ge=500, le=100000),
    owner: User = Depends(require_roles([ROLE_OWNER])),
    db: Session = Depends(get_db),
):
    """Stage the downloaded real UCI Online Retail II dataset (Dec 2009 - Dec 2011) for Owner review.

    Never fabricates data; requires backend/data/online_retail_II.xlsx from scripts/download_uci_dataset.py.
    """
    data_file = Path(__file__).resolve().parent.parent.parent / "data" / "online_retail_II.xlsx"
    if not data_file.exists():
        raise HTTPException(
            status_code=404,
            detail=(
                "UCI Online Retail II dataset not found on disk. "
                "Run 'python backend/scripts/download_uci_dataset.py' or download manually from "
                "https://archive.ics.uci.edu/dataset/502/online+retail+ii into backend/data/online_retail_II.xlsx."
            ),
        )

    settings = get_settings()
    dest_path = settings.upload_path / f"{uuid.uuid4().hex}_uci_online_retail_II.xlsx"
    shutil.copyfile(data_file, dest_path)

    df = pd.read_excel(dest_path, engine="openpyxl", nrows=max_rows)
    inspection = inspect_dataframe(df, upload_type="sales")
    file_hash = compute_sha256(dest_path)

    upload = UploadedFile(
        tenant_id=owner.tenant_id,
        original_filename=f"UCI_Online_Retail_II_sample_{len(df)}rows.xlsx",
        stored_path=str(dest_path),
        file_type="xlsx",
        upload_type="sales",
        file_size_bytes=dest_path.stat().st_size,
        file_hash=file_hash,
        row_count=len(df),
        status="inspected",
        is_demo=True,
        detected_currency="GBP",
        currency_code="GBP",
        currency_confirmed=True,
        uploaded_by_id=owner.id,
        proposed_mapping=inspection["proposed_mapping"],
        notes="Real historical UCI Online Retail II dataset (2009-2011). Demonstration mode only; not current sales.",
    )
    db.add(upload)
    db.flush()
    save_file_blob(db, upload.id, "raw", dest_path)
    db.commit()
    db.refresh(upload)

    report = DataQualityReport(
        uploaded_file_id=upload.id,
        total_rows=len(df),
        duplicate_rows=inspection["duplicate_rows_raw"],
        missing_values=inspection["missing_values"],
        mapping_confidence=inspection["mapping_confidence"],
        column_profile=inspection["column_profile"],
        warnings=[
            "DEMONSTRATION DATA: Real historical UCI Online Retail II records (2009–2011). Kept separate from live retailer data.",
            "Missing fields (purchase costs, stock availability, employee shifts, footfall) are NOT fabricated.",
        ],
        available_granularity="unknown",
        has_low_confidence_mapping=inspection["has_low_confidence_mapping"],
    )
    db.add(report)
    db.commit()
    db.refresh(upload)
    log_audit(db, owner, "stage_uci_demo", "uploaded_file", str(upload.id), {"rows": len(df)})
    return _build_quality_response(db, upload)
