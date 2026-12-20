# RetailPulse AI — Architecture

## High-Level Overview
```
React + Vite + TypeScript (UI)
          │  REST JSON + JWT Bearer Token
          ▼
FastAPI Backend (Auth, RBAC, Validation, Orchestration)
          ├── Data Ingestion & Cleaning Engine (Pandas, OpenPyXL, XLRD)
          ├── Analytics & Product Intelligence Engine
          ├── Forecasting & Prediction Reliability Engine (LightGBM, XGBoost, Sklearn, Statsmodels)
          ├── Calendar Intelligence & Employee Planning Services
          └── Profit Intelligence Service (COGS / Gross Margin)
          │
          ▼
SQLAlchemy 2 + Alembic Migrations
          ├── PostgreSQL (Production)
          └── SQLite (Zero-config local dev / testing fallback)
          │
          ▼
Local / Persistent File Storage (Original Uploads & DB Backups)
```

## Key Technical Decisions
1. **PostgreSQL-first schema with SQLite dev fallback**: All SQLAlchemy models use portable types and explicit indexes so the exact same code runs on PostgreSQL in production and SQLite locally without installing a database server first.
2. **Rule-based header mapping (zero paid AI APIs)**: Column mapping combines normalized alias dictionaries, regex pattern checks, dtype inference, and sample-value heuristics. Confidence scores (`0.0–1.0`) determine whether a column is auto-suggested (`>= 0.80`) or flagged for mandatory Owner confirmation (`< 0.80`), and ambiguous financial/date columns are never silently auto-applied.
3. **Immutable raw file preservation & approval gate**: Every uploaded file is saved unmodified with a SHA-256 hash. Staging inspection/cleaning creates a `data_quality_reports` record and `cleaning_logs` entries. No rows enter `sales_transactions` until an `OWNER` explicitly approves the dataset version (`append` or `replace`).
4. **Direct `bcrypt` + `PyJWT`**: Avoids deprecated `passlib` compatibility issues on Python 3.13 while maintaining strong salted password hashing and signed JWT verification on every protected route.
5. **Chronological backtesting & leakage prevention**: Feature builders shift all target-derived aggregations strictly backward (`shift(1)` or earlier). Model evaluation splits strictly by time. If no ML model beats the simple baseline, the baseline wins automatically.
6. **Honest analytics & missing-data discipline**:
   - Missing dates are flagged as unknown/missing rather than silently treated as zero sales.
   - Without inventory stock levels, forecasts include a stockout-underestimation caveat.
   - Without visitor counter data, transactions are labeled as a *traffic proxy*, not footfall.
   - Without purchase-cost uploads, gross profit/margin is explicitly marked *unavailable*.
