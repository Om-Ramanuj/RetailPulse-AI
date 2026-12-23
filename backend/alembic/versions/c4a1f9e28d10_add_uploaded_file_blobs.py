"""add uploaded_file_blobs for persistent cloud file storage

Revision ID: c4a1f9e28d10
Revises: 9b2d4e7a1c01
Create Date: 2026-12-24 00:45:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c4a1f9e28d10"
down_revision: Union[str, None] = "9b2d4e7a1c01"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if sa.inspect(bind).has_table("uploaded_file_blobs"):
        return

    op.create_table(
        "uploaded_file_blobs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("uploaded_file_id", sa.Integer(), nullable=False),
        sa.Column("blob_kind", sa.String(length=24), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("compressed_bytes", sa.LargeBinary(), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["uploaded_file_id"], ["uploaded_files.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("uploaded_file_id", "blob_kind", name="uq_file_blob_kind"),
    )
    op.create_index("ix_uploaded_file_blobs_id", "uploaded_file_blobs", ["id"], unique=False)
    op.create_index(
        "ix_uploaded_file_blobs_uploaded_file_id",
        "uploaded_file_blobs",
        ["uploaded_file_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_uploaded_file_blobs_uploaded_file_id", table_name="uploaded_file_blobs")
    op.drop_index("ix_uploaded_file_blobs_id", table_name="uploaded_file_blobs")
    op.drop_table("uploaded_file_blobs")
