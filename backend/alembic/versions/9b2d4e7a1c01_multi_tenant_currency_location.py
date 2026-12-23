"""multi-tenant, branch isolation, currency, and location support

Revision ID: 9b2d4e7a1c01
Revises: 7fdf3ce64972
Create Date: 2026-12-23 17:40:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "9b2d4e7a1c01"
down_revision: Union[str, None] = "7fdf3ce64972"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    is_sqlite = bind.dialect.name == "sqlite"

    # 1. Create new multi-tenant & public calendar tables
    op.create_table(
        "tenants",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("slug", sa.String(length=100), nullable=False),
        sa.Column("country", sa.String(length=80), nullable=False, server_default=""),
        sa.Column("state_region", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("city", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("currency", sa.String(length=10), nullable=False, server_default="UNKNOWN"),
        sa.Column("currency_confirmed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("timezone_name", sa.String(length=64), nullable=False, server_default="UTC"),
        sa.Column("retail_category", sa.String(length=64), nullable=False, server_default="general"),
        sa.Column("has_stock_data", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("has_footfall_data", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_tenants_id", "tenants", ["id"], unique=False)
    op.create_index("ix_tenants_slug", "tenants", ["slug"], unique=True)

    op.create_table(
        "branches",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("branch_code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("country", sa.String(length=80), nullable=False, server_default=""),
        sa.Column("state_region", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("city", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("timezone_name", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "branch_code", name="uq_branch_tenant_code"),
    )
    op.create_index("ix_branches_id", "branches", ["id"], unique=False)
    op.create_index("ix_branches_tenant_id", "branches", ["tenant_id"], unique=False)
    op.create_index("ix_branches_branch_code", "branches", ["branch_code"], unique=False)

    op.create_table(
        "tenant_invites",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("branch_id", sa.Integer(), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("role_name", sa.String(length=32), nullable=False),
        sa.Column("invite_token", sa.String(length=128), nullable=False),
        sa.Column("invited_by_id", sa.Integer(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"]),
        sa.ForeignKeyConstraint(["invited_by_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_tenant_invites_id", "tenant_invites", ["id"], unique=False)
    op.create_index("ix_tenant_invites_tenant_id", "tenant_invites", ["tenant_id"], unique=False)
    op.create_index("ix_tenant_invites_email", "tenant_invites", ["email"], unique=False)
    op.create_index("ix_tenant_invites_invite_token", "tenant_invites", ["invite_token"], unique=True)

    op.create_table(
        "public_calendar_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("country_code", sa.String(length=16), nullable=False),
        sa.Column("region_code", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("city", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("event_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("event_type", sa.String(length=32), nullable=False, server_default="public_holiday"),
        sa.Column("source_name", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_variable_date", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_public_calendar_events_id", "public_calendar_events", ["id"], unique=False)
    op.create_index("ix_public_calendar_events_country_code", "public_calendar_events", ["country_code"], unique=False)
    op.create_index("ix_public_calendar_events_region_code", "public_calendar_events", ["region_code"], unique=False)
    op.create_index("ix_public_calendar_events_event_date", "public_calendar_events", ["event_date"], unique=False)
    op.create_index("ix_public_calendar_events_event_type", "public_calendar_events", ["event_type"], unique=False)

    # 2. Seed default Tenant #1 and Branch #1 for existing data backfill
    op.execute(
        sa.text(
            "INSERT INTO tenants (id, name, slug, country, state_region, city, currency, currency_confirmed, timezone_name, retail_category, is_active) "
            "VALUES (1, 'Default Retail Store', 'default-retail-store', '', '', '', 'UNKNOWN', FALSE, 'UTC', 'general', TRUE)"
        )
    )
    op.execute(
        sa.text(
            "INSERT INTO branches (id, tenant_id, branch_code, name, is_active) "
            "VALUES (1, 1, 'MAIN', 'Main Branch', TRUE)"
        )
    )
    if not is_sqlite:
        op.execute(sa.text("SELECT setval(pg_get_serial_sequence('tenants', 'id'), COALESCE((SELECT MAX(id) FROM tenants), 1))"))
        op.execute(sa.text("SELECT setval(pg_get_serial_sequence('branches', 'id'), COALESCE((SELECT MAX(id) FROM branches), 1))"))

    # 3. Add tenant_id / branch_id / currency / location columns to existing tables
    op.add_column("users", sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("users", sa.Column("default_branch_id", sa.Integer(), nullable=True))
    op.create_index("ix_users_tenant_id", "users", ["tenant_id"], unique=False)
    op.create_index("ix_users_default_branch_id", "users", ["default_branch_id"], unique=False)

    op.add_column("retailer_settings", sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("retailer_settings", sa.Column("city", sa.String(length=120), nullable=False, server_default=""))
    op.add_column("retailer_settings", sa.Column("currency_confirmed", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("retailer_settings", sa.Column("retail_category", sa.String(length=64), nullable=False, server_default="general"))
    op.create_index("ix_retailer_settings_tenant_id", "retailer_settings", ["tenant_id"], unique=True)

    # Categories, Products, DatasetVersions: scope unique constraints per tenant
    with op.batch_alter_table("categories", recreate="auto" if is_sqlite else "never") as batch_op:
        batch_op.add_column(sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"))
        batch_op.create_index("ix_categories_tenant_id", ["tenant_id"], unique=False)
        batch_op.create_unique_constraint("uq_category_tenant_name", ["tenant_id", "name"])

    with op.batch_alter_table("products", recreate="auto" if is_sqlite else "never") as batch_op:
        batch_op.add_column(sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"))
        batch_op.create_index("ix_products_tenant_id", ["tenant_id"], unique=False)
        batch_op.create_unique_constraint("uq_product_tenant_sku", ["tenant_id", "sku_id"])

    op.add_column("uploaded_files", sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("uploaded_files", sa.Column("branch_id", sa.Integer(), nullable=True))
    op.add_column("uploaded_files", sa.Column("detected_currency", sa.String(length=10), nullable=True))
    op.add_column("uploaded_files", sa.Column("currency_code", sa.String(length=10), nullable=True))
    op.add_column("uploaded_files", sa.Column("currency_confirmed", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_index("ix_uploaded_files_tenant_id", "uploaded_files", ["tenant_id"], unique=False)
    op.create_index("ix_uploaded_files_branch_id", "uploaded_files", ["branch_id"], unique=False)

    with op.batch_alter_table("dataset_versions", recreate="auto" if is_sqlite else "never") as batch_op:
        batch_op.add_column(sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"))
        batch_op.add_column(sa.Column("branch_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("currency_code", sa.String(length=10), nullable=True))
        batch_op.add_column(sa.Column("currency_confirmed", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.create_index("ix_dataset_versions_tenant_id", ["tenant_id"], unique=False)
        batch_op.create_index("ix_dataset_versions_branch_id", ["branch_id"], unique=False)
        batch_op.create_unique_constraint("uq_dataset_tenant_version", ["tenant_id", "version_number"])

    # Fast O(1) column additions on sales_transactions (165k+ rows preserved untouched)
    op.add_column("sales_transactions", sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("sales_transactions", sa.Column("branch_id", sa.Integer(), nullable=True))
    op.create_index("ix_sales_transactions_tenant_id", "sales_transactions", ["tenant_id"], unique=False)
    op.create_index("ix_sales_transactions_branch_id", "sales_transactions", ["branch_id"], unique=False)
    op.create_index("ix_sales_tenant_date_sku", "sales_transactions", ["tenant_id", "transaction_date", "sku_id"], unique=False)
    op.create_index("ix_sales_tenant_date_cat", "sales_transactions", ["tenant_id", "transaction_date", "category"], unique=False)

    for tbl in (
        "purchase_transactions",
        "promotions",
        "calendar_events",
        "model_versions",
        "forecast_results",
        "employee_shifts",
    ):
        op.add_column(tbl, sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"))
        op.add_column(tbl, sa.Column("branch_id", sa.Integer(), nullable=True))
        op.create_index(f"ix_{tbl}_tenant_id", tbl, ["tenant_id"], unique=False)
        op.create_index(f"ix_{tbl}_branch_id", tbl, ["branch_id"], unique=False)

    op.add_column("audit_logs", sa.Column("tenant_id", sa.Integer(), nullable=True, server_default="1"))
    op.create_index("ix_audit_logs_tenant_id", "audit_logs", ["tenant_id"], unique=False)


def downgrade() -> None:
    # Additive migration: downgrade omitted to protect live sales data.
    pass
