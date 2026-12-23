from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from app.core.deps import get_current_user
from app.models.entities import User
from app.services.manuals import CATEGORY_MANUALS, generate_category_manual_pdf

router = APIRouter(prefix="/manuals", tags=["Retail Category Manuals"])


@router.get("")
def list_manuals(_user: User = Depends(get_current_user)):
    return [
        {
            "key": k,
            "title": str(v["title"]),
            "subtitle": str(v["subtitle"]),
            "download_url": f"/api/v1/manuals/{k}/pdf",
        }
        for k, v in CATEGORY_MANUALS.items()
    ]


@router.get("/{category_key}/pdf")
def download_manual_pdf(
    category_key: str,
    _user: User = Depends(get_current_user),
):
    if category_key not in CATEGORY_MANUALS:
        raise HTTPException(status_code=404, detail="Manual category not found.")
    pdf_bytes = generate_category_manual_pdf(category_key)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="RetailPulse_{category_key}_manual.pdf"'
        },
    )
