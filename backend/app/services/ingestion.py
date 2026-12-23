from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

CANONICAL_FIELDS: List[Dict[str, Any]] = [
    {
        "name": "transaction_id",
        "required": False,
        "kind": "string",
        "aliases": [
            "transaction_id", "invoice", "invoiceno", "invoice_no", "invoice_id",
            "order_id", "orderno", "receipt", "receipt_no", "bill_no", "txn_id", "txnid",
        ],
    },
    {
        "name": "transaction_datetime",
        "required": True,
        "kind": "datetime",
        "aliases": [
            "transaction_datetime", "invoicedate", "invoice_date", "sales_date", "sale_date",
            "order_date", "date", "timestamp", "transaction_time", "transaction_date",
            "datetime", "created_at", "bill_date", "purchase_time",
        ],
    },
    {
        "name": "transaction_time",
        "required": False,
        "kind": "string",
        "aliases": [
            "invoice_time", "sale_time", "order_time", "bill_time", "time", "txn_time",
        ],
    },
    {
        "name": "sku_id",
        "required": False,
        "kind": "string",
        "aliases": [
            "sku_id", "sku", "stockcode", "stock_code", "item_code", "product_id",
            "product_code", "code", "barcode", "ean", "upc", "article_no",
        ],
    },
    {
        "name": "product_name",
        "required": True,
        "kind": "string",
        "aliases": [
            "product_name", "description", "product_description", "item", "item_name",
            "sku_name", "product", "item_description", "title", "goods", "merchandise",
        ],
    },
    {
        "name": "category",
        "required": False,
        "kind": "string",
        "aliases": [
            "category", "product_category", "dept", "department", "group", "product_group",
            "class", "sub_category", "subcategory", "section", "family",
        ],
    },
    {
        "name": "quantity",
        "required": True,
        "kind": "numeric",
        "aliases": [
            "quantity", "qty", "units", "units_sold", "sold_qty", "volume", "count",
            "item_qty", "order_qty", "sales_qty",
        ],
    },
    {
        "name": "unit_price",
        "required": True,
        "kind": "numeric",
        "aliases": [
            "unit_price", "price", "unitprice", "rate", "selling_price", "sale_price",
            "item_price", "mrp", "amount_per_unit", "retail_price",
        ],
    },
    {
        "name": "discount_amount",
        "required": False,
        "kind": "numeric",
        "aliases": [
            "discount_amount", "discount", "disc", "markdown", "rebate", "promo_discount",
            "disc_amount", "reduction",
        ],
    },
    {
        "name": "store_id",
        "required": False,
        "kind": "string",
        "aliases": [
            "store_id", "store", "branch", "location", "outlet", "shop", "site", "store_code",
        ],
    },
]

PURCHASE_FIELDS: List[Dict[str, Any]] = [
    {
        "name": "purchase_date",
        "required": True,
        "kind": "datetime",
        "aliases": ["purchase_date", "date", "invoice_date", "bill_date", "po_date", "order_date"],
    },
    {
        "name": "supplier_invoice",
        "required": False,
        "kind": "string",
        "aliases": ["supplier_invoice", "invoice", "invoice_no", "bill_no", "po_number", "ref"],
    },
    {
        "name": "supplier_name",
        "required": False,
        "kind": "string",
        "aliases": ["supplier_name", "supplier", "vendor", "vendor_name"],
    },
    {
        "name": "sku_id",
        "required": False,
        "kind": "string",
        "aliases": ["sku_id", "sku", "stockcode", "stock_code", "item_code", "product_id", "code"],
    },
    {
        "name": "product_name",
        "required": True,
        "kind": "string",
        "aliases": ["product_name", "product", "item", "item_name", "description"],
    },
    {
        "name": "quantity_purchased",
        "required": True,
        "kind": "numeric",
        "aliases": ["quantity_purchased", "quantity", "qty", "units", "units_purchased", "received_qty"],
    },
    {
        "name": "unit_cost",
        "required": True,
        "kind": "numeric",
        "aliases": ["unit_cost", "cost", "cost_price", "purchase_price", "rate", "buy_price", "landed_cost"],
    },
]


ALLOWED_EXTENSIONS = {".csv", ".xlsx", ".xls"}


def compute_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 256), b""):
            h.update(chunk)
    return h.hexdigest()


def normalize_header(col: str) -> str:
    s = str(col).strip().lower()
    s = re.sub(r"[^a-z0-9]+", "_", s)
    return s.strip("_")


def read_tabular_file(path: Path, nrows: Optional[int] = None) -> pd.DataFrame:
    ext = path.suffix.lower()
    if ext == ".csv":
        for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                return pd.read_csv(path, encoding=enc, nrows=nrows, low_memory=False)
            except UnicodeDecodeError:
                continue
        return pd.read_csv(path, encoding="latin-1", errors="replace", nrows=nrows, low_memory=False)
    if ext == ".xlsx":
        return pd.read_excel(path, engine="openpyxl", nrows=nrows)
    if ext == ".xls":
        return pd.read_excel(path, engine="xlrd", nrows=nrows)
    raise ValueError(f"Unsupported file format: {ext}. Allowed: CSV, XLSX, XLS.")


def _parse_numeric_series(series: pd.Series) -> pd.Series:
    if pd.api.types.is_numeric_dtype(series):
        return pd.to_numeric(series, errors="coerce")
    cleaned = (
        series.astype(str)
        .str.strip()
        .str.replace(r"[\$£€₹,\s]", "", regex=True)
        .str.replace(r"^\((.*)\)$", r"-\1", regex=True)
    )
    cleaned = cleaned.replace({"": np.nan, "nan": np.nan, "None": np.nan, "null": np.nan, "N/A": np.nan})
    return pd.to_numeric(cleaned, errors="coerce")


def _sample_values(series: pd.Series, limit: int = 5) -> List[str]:
    vals = series.dropna().head(limit).tolist()
    return [str(v)[:60] for v in vals]


def _score_column_for_field(col_name: str, series: pd.Series, field_def: Dict[str, Any]) -> Tuple[float, str]:
    norm = normalize_header(col_name)
    aliases = field_def["aliases"]
    kind = field_def["kind"]

    header_score = 0.0
    reason = ""
    if norm == field_def["name"] or norm in aliases:
        header_score = 0.90
        reason = f"Exact alias match for '{col_name}'"
    else:
        for alias in aliases:
            if len(alias) >= 3 and (alias in norm or norm in alias):
                header_score = max(header_score, 0.62)
                reason = f"Partial header match ('{alias}' in '{norm}')"
            else:
                norm_tokens = set(norm.split("_"))
                alias_tokens = set(alias.split("_"))
                overlap = norm_tokens & alias_tokens
                if overlap:
                    ratio = len(overlap) / max(len(norm_tokens), len(alias_tokens))
                    if ratio >= 0.5:
                        header_score = max(header_score, 0.45 + 0.25 * ratio)
                        reason = f"Token overlap ({', '.join(sorted(overlap))})"

    # Data-type / sample value verification
    sample = series.dropna().head(200)
    type_bonus = 0.0
    if len(sample) > 0:
        if kind == "datetime":
            parsed = pd.to_datetime(sample, errors="coerce", format="mixed")
            ratio = float(parsed.notna().mean())
            if ratio >= 0.85:
                type_bonus = 0.10
            elif ratio < 0.30 and header_score > 0:
                type_bonus = -0.35
                reason += " (warning: few valid date values)"
        elif kind == "numeric":
            num = _parse_numeric_series(sample)
            ratio = float(num.notna().mean())
            if ratio >= 0.85:
                type_bonus = 0.10
            elif ratio < 0.30 and header_score > 0:
                type_bonus = -0.40
                reason += " (warning: few numeric values)"
        elif kind == "string":
            if pd.api.types.is_object_dtype(sample) or pd.api.types.is_string_dtype(sample):
                type_bonus = 0.05

    # Penalize total/revenue columns when mapping unit_price
    if field_def["name"] == "unit_price" and any(k in norm for k in ("total", "revenue", "sales_amt", "grand", "subtotal")):
        header_score = min(header_score, 0.35)
        reason = "Looks like total revenue rather than unit price — confirm manually"

    # Penalize customer_id when mapping sku_id or transaction_id
    if field_def["name"] in ("sku_id", "transaction_id") and "customer" in norm:
        return 0.0, ""

    score = max(0.0, min(1.0, round(header_score + type_bonus, 2)))
    return score, reason or "No clear match"


def inspect_dataframe(df: pd.DataFrame, upload_type: str = "sales") -> Dict[str, Any]:
    fields = PURCHASE_FIELDS if upload_type == "purchase" else CANONICAL_FIELDS
    columns = list(df.columns)

    column_profile: Dict[str, Any] = {}
    missing_values: Dict[str, int] = {}
    for col in columns:
        s = df[col]
        null_count = int(s.isna().sum())
        missing_values[str(col)] = null_count
        column_profile[str(col)] = {
            "dtype": str(s.dtype),
            "missing": null_count,
            "missing_pct": round((null_count / len(df) * 100.0), 2) if len(df) else 0.0,
            "unique": int(s.nunique(dropna=True)),
            "samples": _sample_values(s),
        }

    # Score every (field, column) pair
    proposed: Dict[str, Any] = {}
    used_cols: set[str] = set()
    confidence_map: Dict[str, float] = {}
    low_confidence = False

    # First pass: sort best global matches so one column isn't greedily stolen by a weaker match
    scored_pairs: List[Tuple[float, str, str, str]] = []
    field_lookup = {f["name"]: f for f in fields}
    candidates_by_field: Dict[str, List[Dict[str, Any]]] = {f["name"]: [] for f in fields}

    for f in fields:
        for col in columns:
            sc, rsn = _score_column_for_field(str(col), df[col], f)
            if sc >= 0.30:
                candidates_by_field[f["name"]].append(
                    {"column": str(col), "confidence": sc, "reason": rsn}
                )
                scored_pairs.append((sc, f["name"], str(col), rsn))

    for fname in candidates_by_field:
        candidates_by_field[fname].sort(key=lambda x: x["confidence"], reverse=True)

    scored_pairs.sort(key=lambda x: x[0], reverse=True)
    assigned: Dict[str, Tuple[str, float, str]] = {}
    for sc, fname, col, rsn in scored_pairs:
        if fname in assigned or col in used_cols:
            continue
        if sc >= 0.50:
            assigned[fname] = (col, sc, rsn)
            used_cols.add(col)

    for f in fields:
        fname = f["name"]
        cands = candidates_by_field[fname]
        if fname in assigned:
            col, sc, rsn = assigned[fname]
            # Check ambiguity: second candidate within 0.12 of top candidate
            ambiguous = len(cands) >= 2 and (sc - cands[1]["confidence"]) < 0.12
            if ambiguous and fname in ("transaction_datetime", "unit_price", "quantity", "discount_amount", "purchase_date", "unit_cost"):
                rsn += " (AMBIGUOUS: multiple similar columns found — confirmation required)"
                low_confidence = True
            if f["required"] and sc < 0.80:
                low_confidence = True
            proposed[fname] = {
                "canonical_field": fname,
                "required": f["required"],
                "source_column": col,
                "confidence": sc,
                "reason": rsn,
                "ambiguous": ambiguous,
                "candidates": cands[:5],
            }
            confidence_map[fname] = sc
        else:
            if f["required"]:
                low_confidence = True
            proposed[fname] = {
                "canonical_field": fname,
                "required": f["required"],
                "source_column": None,
                "confidence": 0.0,
                "reason": "No confident match detected — please select manually" if f["required"] else "Optional column not detected",
                "ambiguous": False,
                "candidates": cands[:5],
            }
            confidence_map[fname] = 0.0

    # Quick raw duplicate count
    dup_count = int(df.duplicated().sum()) if len(df) else 0

    return {
        "row_count": int(len(df)),
        "columns": [str(c) for c in columns],
        "missing_values": missing_values,
        "column_profile": column_profile,
        "proposed_mapping": proposed,
        "mapping_confidence": confidence_map,
        "has_low_confidence_mapping": low_confidence,
        "duplicate_rows_raw": dup_count,
    }


def _slug_sku(name: str) -> str:
    clean = re.sub(r"[^A-Z0-9]+", "-", name.upper().strip()).strip("-")
    return f"AUTO-{clean[:40]}" if clean else "AUTO-UNKNOWN"


def _detect_time_component(dt_series: pd.Series) -> bool:
    valid = dt_series.dropna()
    if len(valid) == 0:
        return False
    nonzero_time = ((valid.dt.hour != 0) | (valid.dt.minute != 0) | (valid.dt.second != 0)).mean()
    return float(nonzero_time) > 0.05


def _build_fingerprint(row: pd.Series) -> str:
    raw = f"{row['transaction_id']}|{row['transaction_datetime']}|{row['sku_id']}|{row['quantity']}|{row['unit_price']}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def clean_sales_dataframe(
    df: pd.DataFrame,
    mapping: Dict[str, Optional[str]],
    dayfirst: Optional[bool] = None,
    deduplicate_exact: bool = True,
) -> Dict[str, Any]:
    """Clean, validate, and normalize a raw sales dataframe without silently dropping records."""
    logs: List[Dict[str, Any]] = []
    warnings: List[str] = []
    total_rows = len(df)

    required_fields = ("transaction_datetime", "product_name", "quantity", "unit_price")
    for rf in required_fields:
        col = mapping.get(rf)
        if not col or col not in df.columns:
            raise ValueError(f"Required canonical field '{rf}' must be mapped to a valid column.")

    if total_rows == 0:
        raise ValueError("Uploaded file contains zero rows.")

    work = df.copy()
    work["__orig_row"] = np.arange(1, total_rows + 1)

    # Exact raw duplicates
    exact_dups = 0
    if deduplicate_exact:
        dup_mask = work.drop(columns=["__orig_row"]).duplicated(keep="first")
        exact_dups = int(dup_mask.sum())
        if exact_dups > 0:
            logs.append({
                "step": "deduplicate_exact",
                "severity": "warning",
                "affected_rows": exact_dups,
                "message": f"Identified and separated {exact_dups} exact duplicate rows to prevent double counting.",
                "sample_data": work.loc[dup_mask].head(5).astype(str).to_dict(orient="records"),
            })
            warnings.append(f"{exact_dups} exact duplicate rows removed from active import (preserved in raw file).")
            work = work.loc[~dup_mask].copy()

    # Build canonical dataframe
    canon = pd.DataFrame(index=work.index)
    canon["__orig_row"] = work["__orig_row"]

    # Date parsing (handle mixed formats; respect optional dayfirst hint)
    raw_dt = work[mapping["transaction_datetime"]]
    if dayfirst is None:
        parsed_dt = pd.to_datetime(raw_dt, errors="coerce", format="mixed")
    else:
        parsed_dt = pd.to_datetime(raw_dt, errors="coerce", dayfirst=dayfirst, format="mixed")

    time_col = mapping.get("transaction_time")
    if time_col and time_col in work.columns and not _detect_time_component(parsed_dt):
        combined = raw_dt.astype(str).str.strip() + " " + work[time_col].astype(str).str.strip()
        parsed_combined = (
            pd.to_datetime(combined, errors="coerce", format="mixed")
            if dayfirst is None
            else pd.to_datetime(combined, errors="coerce", dayfirst=dayfirst, format="mixed")
        )
        if parsed_combined.notna().sum() >= parsed_dt.notna().sum() * 0.9:
            parsed_dt = parsed_combined
            logs.append({
                "step": "combine_date_time",
                "severity": "info",
                "affected_rows": int(parsed_dt.notna().sum()),
                "message": f"Combined date column '{mapping['transaction_datetime']}' with time column '{time_col}' for hourly support.",
            })

    has_time = _detect_time_component(parsed_dt)
    canon["transaction_datetime"] = parsed_dt

    # String cleanup + inconsistency detection
    def _clean_text(s: pd.Series) -> pd.Series:
        out = s.astype(str).str.strip().str.replace(r"\s+", " ", regex=True)
        return out.replace({"nan": "", "None": "", "null": "", "NaN": ""})

    raw_prod = _clean_text(work[mapping["product_name"]])
    canon["product_name"] = raw_prod.str.title()
    prod_variants = (
        pd.DataFrame({"raw": raw_prod, "norm": canon["product_name"]})
        .loc[raw_prod != ""]
        .groupby("norm")["raw"]
        .nunique()
    )
    inconsistent_prod_count = int((prod_variants > 1).sum())
    if inconsistent_prod_count > 0:
        logs.append({
            "step": "normalize_product_names",
            "severity": "warning",
            "affected_rows": inconsistent_prod_count,
            "message": f"Detected and standardized {inconsistent_prod_count} product name(s) with inconsistent casing/spacing.",
        })

    tx_col = mapping.get("transaction_id")
    if tx_col and tx_col in work.columns:
        canon["transaction_id"] = _clean_text(work[tx_col]).replace({"": None})
    else:
        canon["transaction_id"] = None
        warnings.append("No transaction/invoice ID mapped; possible duplicate invoice-line checks are limited.")

    sku_col = mapping.get("sku_id")
    if sku_col and sku_col in work.columns:
        canon["sku_id"] = _clean_text(work[sku_col]).str.upper()
    else:
        canon["sku_id"] = canon["product_name"].apply(_slug_sku)
        logs.append({
            "step": "derive_sku",
            "severity": "info",
            "affected_rows": len(canon),
            "message": "Derived deterministic SKU identifiers from normalized product names because no SKU column was mapped.",
        })
        warnings.append("No SKU column mapped; deterministic SKUs were derived from product names.")

    cat_col = mapping.get("category")
    if cat_col and cat_col in work.columns:
        raw_cats = _clean_text(work[cat_col])
        cats = raw_cats.str.title()
        cat_variants = (
            pd.DataFrame({"raw": raw_cats, "norm": cats})
            .loc[raw_cats != ""]
            .groupby("norm")["raw"]
            .nunique()
        )
        inconsistent_cat_count = int((cat_variants > 1).sum())
        if inconsistent_cat_count > 0:
            logs.append({
                "step": "normalize_categories",
                "severity": "warning",
                "affected_rows": inconsistent_cat_count,
                "message": f"Standardized {inconsistent_cat_count} category name(s) with inconsistent casing/spacing.",
            })
        missing_cats = int((cats == "").sum())
        canon["category"] = cats.replace({"": "Uncategorized"})
        if missing_cats > 0:
            logs.append({
                "step": "fill_missing_category",
                "severity": "warning",
                "affected_rows": missing_cats,
                "message": f"Assigned 'Uncategorized' to {missing_cats} rows with missing categories.",
            })
    else:
        canon["category"] = "Uncategorized"
        warnings.append("No category column mapped; all products assigned to 'Uncategorized' until categorized.")

    # Identify unmapped / unnecessary columns (preserved in raw file, excluded from sales table)
    mapped_cols = {v for v in mapping.values() if v}
    unmapped_cols = [str(c) for c in df.columns if str(c) not in mapped_cols]
    if unmapped_cols:
        logs.append({
            "step": "unmapped_columns",
            "severity": "info",
            "affected_rows": len(unmapped_cols),
            "message": f"Ignored {len(unmapped_cols)} unmapped column(s) during sales import (preserved in raw file): {', '.join(unmapped_cols[:10])}.",
        })

    store_col = mapping.get("store_id")
    if store_col and store_col in work.columns:
        canon["store_id"] = _clean_text(work[store_col]).replace({"": None})
    else:
        canon["store_id"] = None

    # Numeric cleanup
    canon["quantity"] = _parse_numeric_series(work[mapping["quantity"]])
    canon["unit_price"] = _parse_numeric_series(work[mapping["unit_price"]])

    disc_col = mapping.get("discount_amount")
    if disc_col and disc_col in work.columns:
        disc = _parse_numeric_series(work[disc_col]).fillna(0.0)
        canon["discount_amount"] = disc.clip(lower=0.0)
    else:
        canon["discount_amount"] = 0.0

    # Validation & rejection reasons
    reject_reason = pd.Series("", index=canon.index, dtype=object)

    def _add_reason(mask: pd.Series, msg: str) -> None:
        nonlocal reject_reason
        reject_reason.loc[mask] = np.where(
            reject_reason.loc[mask] == "",
            msg,
            reject_reason.loc[mask] + "; " + msg,
        )

    _add_reason(canon["transaction_datetime"].isna(), "Invalid or missing date")
    _add_reason(canon["product_name"] == "", "Missing product name")
    _add_reason(canon["quantity"].isna() | (canon["quantity"] == 0), "Invalid or zero quantity")
    _add_reason(canon["unit_price"].isna() | (canon["unit_price"] <= 0), "Invalid or non-positive unit price")

    # Fill missing sku_id on otherwise valid rows
    empty_sku_mask = canon["sku_id"] == ""
    if empty_sku_mask.any():
        canon.loc[empty_sku_mask, "sku_id"] = canon.loc[empty_sku_mask, "product_name"].apply(_slug_sku)

    rejected_mask = reject_reason != ""
    rejected_df = canon.loc[rejected_mask].copy()
    rejected_df["rejection_reason"] = reject_reason.loc[rejected_mask]

    valid_df = canon.loc[~rejected_mask].copy()

    # Log rejection breakdown
    if len(rejected_df) > 0:
        logs.append({
            "step": "validate_rows",
            "severity": "error",
            "affected_rows": int(len(rejected_df)),
            "message": f"Quarantined {len(rejected_df)} invalid rows into rejected-rows report (never silently deleted).",
            "sample_data": rejected_df.head(5).astype(str).to_dict(orient="records"),
        })
        warnings.append(f"{len(rejected_df)} rows rejected due to invalid dates, prices, quantities, or blank product names.")

    # Mark negative quantities as returns (preserve them transparently!)
    valid_df["is_return"] = valid_df["quantity"] < 0
    return_count = int(valid_df["is_return"].sum())
    if return_count > 0:
        logs.append({
            "step": "flag_returns",
            "severity": "warning",
            "affected_rows": return_count,
            "message": f"Flagged {return_count} negative-quantity rows as possible sales returns/cancellations.",
        })
        warnings.append(f"{return_count} negative-quantity rows detected and flagged as returns.")

    # Compute net revenue & dates
    valid_df["net_revenue"] = (valid_df["quantity"] * valid_df["unit_price"]) - valid_df["discount_amount"]
    valid_df["transaction_datetime"] = valid_df["transaction_datetime"].dt.tz_localize(
        timezone.utc, ambiguous="NaT", nonexistent="shift_forward"
    ) if valid_df["transaction_datetime"].dt.tz is None else valid_df["transaction_datetime"].dt.tz_convert(timezone.utc)
    valid_df["transaction_date"] = valid_df["transaction_datetime"].dt.date
    valid_df["has_time_component"] = has_time

    # Fingerprint for row-level audit & possible duplicate detection
    valid_df["row_fingerprint"] = (
        valid_df["transaction_id"].fillna("").astype(str) + "|"
        + valid_df["transaction_datetime"].astype(str) + "|"
        + valid_df["sku_id"].astype(str) + "|"
        + valid_df["quantity"].astype(str) + "|"
        + valid_df["unit_price"].astype(str)
    ).apply(lambda s: hashlib.sha256(s.encode("utf-8")).hexdigest()[:32])

    # Possible duplicate invoice lines (flag only — NEVER auto-merge)
    if valid_df["transaction_id"].notna().any():
        coll_mask = valid_df.duplicated(subset=["transaction_id", "sku_id", "transaction_date"], keep=False)
        coll_count = int(coll_mask.sum())
        if coll_count > 0:
            logs.append({
                "step": "detect_invoice_line_collisions",
                "severity": "warning",
                "affected_rows": coll_count,
                "message": (
                    f"Found {coll_count} rows sharing the same invoice ID, SKU, and date. "
                    "Preserved without auto-merging so distinct invoice lines are not lost."
                ),
            })

    # Detect date range & granularity
    if len(valid_df) > 0:
        d_start = valid_df["transaction_datetime"].min().isoformat()
        d_end = valid_df["transaction_datetime"].max().isoformat()
        granularity = "hourly" if has_time else "daily"
        if not has_time:
            warnings.append("Dataset contains dates without timestamps; hourly forecasting is disabled to avoid inventing patterns.")
    else:
        d_start = None
        d_end = None
        granularity = "unknown"

    valid_df = valid_df.drop(columns=["__orig_row"])
    logs.append({
        "step": "cleaning_complete",
        "severity": "info",
        "affected_rows": int(len(valid_df)),
        "message": f"Prepared {len(valid_df)} validated rows ready for Owner approval (granularity: {granularity}).",
    })

    return {
        "valid_df": valid_df,
        "rejected_df": rejected_df,
        "total_rows": int(total_rows),
        "valid_rows": int(len(valid_df)),
        "rejected_rows": int(len(rejected_df)),
        "duplicate_rows": exact_dups,
        "return_rows": return_count,
        "detected_date_start": d_start,
        "detected_date_end": d_end,
        "available_granularity": granularity,
        "warnings": warnings,
        "cleaning_logs": logs,
    }


def clean_purchase_dataframe(
    df: pd.DataFrame,
    mapping: Dict[str, Optional[str]],
) -> Dict[str, Any]:
    """Validate and normalize supplier purchase-cost data for Profit Intelligence."""
    for rf in ("purchase_date", "product_name", "quantity_purchased", "unit_cost"):
        col = mapping.get(rf)
        if not col or col not in df.columns:
            raise ValueError(f"Required purchase field '{rf}' must be mapped.")

    work = df.copy()
    out = pd.DataFrame(index=work.index)
    out["purchase_date"] = pd.to_datetime(work[mapping["purchase_date"]], errors="coerce", format="mixed").dt.date
    out["product_name"] = work[mapping["product_name"]].astype(str).str.strip().str.replace(r"\s+", " ", regex=True).str.title()

    sku_col = mapping.get("sku_id")
    if sku_col and sku_col in work.columns:
        out["sku_id"] = work[sku_col].astype(str).str.strip().str.upper()
    else:
        out["sku_id"] = out["product_name"].apply(_slug_sku)

    inv_col = mapping.get("supplier_invoice")
    out["supplier_invoice"] = work[inv_col].astype(str).str.strip() if inv_col and inv_col in work.columns else None

    sup_col = mapping.get("supplier_name")
    out["supplier_name"] = work[sup_col].astype(str).str.strip() if sup_col and sup_col in work.columns else None

    out["quantity_purchased"] = _parse_numeric_series(work[mapping["quantity_purchased"]])
    out["unit_cost"] = _parse_numeric_series(work[mapping["unit_cost"]])

    invalid = (
        out["purchase_date"].isna()
        | (out["product_name"] == "")
        | out["quantity_purchased"].isna()
        | (out["quantity_purchased"] == 0)
        | out["unit_cost"].isna()
        | (out["unit_cost"] <= 0)
    )
    valid = out.loc[~invalid].copy()
    valid["is_return"] = valid["quantity_purchased"] < 0
    valid["total_cost"] = valid["quantity_purchased"] * valid["unit_cost"]
    return {
        "valid_df": valid,
        "total_rows": int(len(df)),
        "valid_rows": int(len(valid)),
        "rejected_rows": int(invalid.sum()),
    }
