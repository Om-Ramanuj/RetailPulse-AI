from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class MappingProposal(BaseModel):
    canonical_field: str
    required: bool
    source_column: Optional[str] = None
    confidence: float = 0.0
    reason: str = ""
    candidates: List[Dict[str, Any]] = Field(default_factory=list)


class ConfirmMappingRequest(BaseModel):
    # maps canonical_field -> source_column (or None to leave unmapped)
    mapping: Dict[str, Optional[str]]
    dayfirst: Optional[bool] = None
    deduplicate_exact: bool = True
    currency_code: Optional[str] = None
    currency_confirmed: bool = False
    notes: str = ""


class ApproveDatasetRequest(BaseModel):
    mode: str = Field(pattern="^(append|replace)$", default="append")
    allow_duplicate_import: bool = False
    branch_id: Optional[int] = None
    currency_code: Optional[str] = None
    currency_confirmed: bool = False
    notes: str = ""


class UploadedFileSummary(BaseModel):
    id: int
    tenant_id: int = 1
    branch_id: Optional[int] = None
    original_filename: str
    file_type: str
    upload_type: str
    file_size_bytes: int
    file_hash: str
    row_count: int
    status: str
    is_demo: bool
    detected_currency: Optional[str] = None
    currency_code: Optional[str] = None
    currency_confirmed: bool = False
    created_at: datetime
    notes: str = ""


class DataQualityReportResponse(BaseModel):
    uploaded_file: UploadedFileSummary
    total_rows: int
    valid_rows: int
    rejected_rows: int
    duplicate_rows: int
    return_rows: int
    missing_values: Dict[str, int]
    mapping_confidence: Dict[str, float]
    proposed_mapping: Dict[str, Any]
    confirmed_mapping: Optional[Dict[str, Any]] = None
    column_profile: Dict[str, Any]
    warnings: List[str]
    detected_date_start: Optional[str] = None
    detected_date_end: Optional[str] = None
    available_granularity: str
    has_low_confidence_mapping: bool
    duplicate_import_detected: bool
    cleaning_logs: List[Dict[str, Any]] = Field(default_factory=list)
    sample_rejected_rows: List[Dict[str, Any]] = Field(default_factory=list)
    sample_cleaned_rows: List[Dict[str, Any]] = Field(default_factory=list)


class DatasetVersionResponse(BaseModel):
    id: int
    tenant_id: int = 1
    branch_id: Optional[int] = None
    version_number: int
    uploaded_file_id: Optional[int] = None
    import_mode: str
    row_count: int
    date_start: Optional[datetime] = None
    date_end: Optional[datetime] = None
    has_timestamps: bool
    currency_code: Optional[str] = None
    currency_confirmed: bool = False
    is_demo: bool
    is_active: bool
    approved_at: datetime
    notes: str = ""
