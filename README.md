# RetailPulse AI

Single-retailer sales forecasting and intelligence platform built with free, open-source technologies.

## Capabilities
- **Intelligent Data Management**: Upload CSV, XLSX, or XLS sales files with rule-based automatic header mapping, confidence scoring, data cleaning, warning/rejected-row reports, original file preservation, dataset versioning, duplicate-import detection, and explicit Owner approval.
- **Role-Based Access Control (RBAC)**: Strict backend authorization for `OWNER`, `MANAGER`, and `FINANCE` roles with `bcrypt` password hashing, signed JWT tokens, and audit logging.
- **Historical Analytics & Product Intelligence**: Transparent 0–100 Product Intelligence Score with component breakdown, growth trends, category comparisons, and honest "Insufficient History" handling.
- **Forecasting Engine & Reliability Checks**: Chronological rolling backtesting comparing Seasonal Naive, Moving Average, LightGBM, XGBoost, and Statsmodels (ETS/Holt-Winters where supported). Includes missing-data distinction, duplicate detection, stockout caveats, outlier flagging, drift warnings, and calibrated prediction ranges.
- **Calendar Intelligence**: Data-driven demand calendar (weekday, weekend, week-of-month, holidays, custom events, closures, promotions) with green/amber/red workload bands.
- **Employee Planning**: Workload heatmap using predicted transactions as a traffic proxy (explicitly not footfall without visitor counters) plus shift availability management.
- **Profit Intelligence**: Role-restricted COGS, gross profit, and gross margin analytics powered by separate purchase-cost uploads (marked unavailable when cost data is missing).

## Tech Stack
- **Frontend**: React 18, Vite, TypeScript, Tailwind CSS, Recharts, Lucide icons, shadcn-style UI primitives.
- **Backend**: Python 3.13, FastAPI, Pydantic v2, Pandas, NumPy, SQLAlchemy 2, Alembic.
- **ML**: LightGBM, XGBoost, Scikit-learn, Statsmodels.
- **Database**: PostgreSQL (production) with zero-config SQLite fallback for local development and testing.

## Quick Start (Local Development)

### 1. Backend
```powershell
cd e:\RetailPulse\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item ..\.env.example .env
# Edit .env with a real SECRET_KEY before production use
alembic upgrade head
python scripts/seed_admin.py
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend
```powershell
cd e:\RetailPulse\frontend
npm install
npm run dev
```

Open `http://localhost:5173`. API docs are available at `http://localhost:8000/docs`.

### 3. Optional: Real Historical Learning Dataset (UCI Online Retail II)
```powershell
cd e:\RetailPulse\backend
.\.venv\Scripts\python.exe scripts/download_uci_dataset.py
```
The script downloads the real historical **UCI Online Retail II** dataset (2009–2011) into `backend/data/`. It is kept strictly separate from live retailer uploads and never relabeled as current-year sales.

## Documentation
- [PROJECT_STATUS.md](./PROJECT_STATUS.md) — Current milestone, progress, tests, and next steps.
- [ARCHITECTURE.md](./ARCHITECTURE.md) — System architecture and key technical decisions.
- [DATABASE_SCHEMA.md](./DATABASE_SCHEMA.md) — Tables, relationships, indexes, and PostgreSQL setup.
- [API_DOCUMENTATION.md](./API_DOCUMENTATION.md) — FastAPI endpoints and RBAC matrix.
- [MODEL_EVALUATION.md](./MODEL_EVALUATION.md) — Backtesting methodology, metrics, and reliability rules.
- [DATA_DICTIONARY.md](./DATA_DICTIONARY.md) — Canonical schemas for sales and purchase imports.
- [DEPLOYMENT_GUIDE.md](./DEPLOYMENT_GUIDE.md) — Free-tier deployment guide and security checklist.
