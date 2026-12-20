# RetailPulse AI — Database Schema

All models live in `backend/app/models/entities.py` and are managed via Alembic migrations (`backend/alembic/`). Timestamps are stored as UTC timezone-aware datetimes where supported.

## Core Tables

| Table | Purpose | Key Indexes / Constraints |
|---|---|---|
| `roles` | Canonical roles: `OWNER`, `MANAGER`, `FINANCE` | Unique `name` |
| `users` | Retailer staff accounts with `bcrypt` password hashes | Unique `email`, FK `role_id` |
| `categories` | Normalized product categories | Unique `name` |
| `products` | Canonical SKU catalog (optional cost/category metadata) | Unique `sku_id`, FK `category_id` |
| `uploaded_files` | Immutable metadata for every uploaded sales/purchase file | SHA-256 `file_hash`, `upload_type`, `status` |
| `dataset_versions` | Versioned snapshots of approved sales datasets (`append`/`replace`) | Unique `version_number`, FK `uploaded_file_id` |
| `sales_transactions` | Cleaned, Owner-approved historical sales line items | Indexes on `transaction_datetime`, `sku_id`, `dataset_version_id`, `is_demo` |
| `purchase_transactions` | Optional supplier purchase cost records for COGS/profitability | Indexes on `purchase_date`, `sku_id`, `uploaded_file_id` |
| `data_quality_reports` | Inspection metrics, mapping JSON, confidence & warnings per upload | FK `uploaded_file_id` |
| `cleaning_logs` | Audit trail of every cleaning rule, warning, and rejected row sample | FK `uploaded_file_id`, `severity` |
| `promotions` | Optional promotional campaigns affecting products/categories | Indexes on `start_date`, `end_date` |
| `calendar_events` | Holidays, local festivals, custom events, and store closures | Indexes on `event_date`, `event_type` |
| `model_versions` | Trained forecasting model registry & selected winner metadata | `model_name`, `scope_type`, `horizon`, `is_active` |
| `model_metrics` | Chronological backtest metrics (`MAE`, `WAPE`, `RMSE`, `bias`, `interval_coverage`) | FK `model_version_id` |
| `forecast_results` | Stored point forecasts, lower/upper bounds, reliability & warnings | Indexes on `target_date`, `horizon`, `sku_id`, `category` |
| `employee_shifts` | Optional staff availability, shifts, and employee holidays | Indexes on `shift_date`, `employee_name` |
| `audit_logs` | Immutable security & data-mutation log across all actions | Indexes on `created_at`, `action`, `user_id` |
| `retailer_settings` | Single-retailer profile (name, currency, timezone, country/location) | Single row key `id=1` |

## PostgreSQL Setup (Production)
Set `DATABASE_URL` in `.env`:
```
DATABASE_URL=postgresql+psycopg2://retailpulse:PASSWORD@HOST:5432/retailpulse?sslmode=require
```
Run migrations:
```powershell
cd backend
alembic upgrade head
```

## Backups
Owners can trigger database backups via `POST /api/v1/settings/backup`. For PostgreSQL, `pg_dump` is recommended via scheduled automation in production; for local SQLite, an atomic `sqlite3` backup file is written into `backend/storage/backups/`.
