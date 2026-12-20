# RetailPulse AI — API Documentation

Base path: `/api/v1`. Interactive OpenAPI docs: `/docs`.

## Authentication & RBAC Matrix
| Role | Capabilities |
|---|---|
| `OWNER` | Full access: users, backups, settings, upload/map/clean/approve/replace/delete datasets, retrain models, calendar/planning, profit reports |
| `MANAGER` | Read dashboards, Product Intelligence, Calendar Intelligence, Forecast Centre, Employee Planning; manage shift availability; cannot modify datasets or view Profit Intelligence |
| `FINANCE` | Read Profit Intelligence, revenue summaries, Overview KPIs; cannot modify forecasting datasets or retrain models |

## Endpoint Groups
- **Auth (`/auth`)**: `POST /login`, `POST /logout`, `GET /me`, `POST /bootstrap` (only when zero users exist), `GET /users` (Owner), `POST /users` (Owner), `PATCH /users/{id}` (Owner)
- **Data Management (`/data`)**:
  - `POST /upload` (Owner): Upload CSV/XLSX/XLS sales file, store raw file, inspect schema & auto-map headers
  - `POST /uploads/{id}/mapping` (Owner): Confirm/edit column mapping and run cleaning & validation pipeline
  - `GET /uploads` (Owner/Manager/Finance read summary): List uploaded files & statuses
  - `GET /uploads/{id}/report` (Owner): Full quality report, rejected rows, warnings, cleaning logs
  - `POST /uploads/{id}/approve` (Owner): Commit staged cleaned rows (`mode: "append" | "replace"`)
  - `DELETE /uploads/{id}` (Owner): Delete unapproved upload or Owner-authorized dataset cleanup
  - `GET /versions` (Authenticated): Dataset version history
  - `POST /demo/import-uci` (Owner): Import real downloaded UCI Online Retail II sample CSV/XLSX strictly flagged `is_demo=true`
- **Analytics (`/analytics`)**:
  - `GET /overview`: KPIs, revenue/units trend, top products, category share, data coverage warnings
  - `GET /products`: Paginated SKU table with transparent 0–100 Product Intelligence Score
  - `GET /products/{sku_id}`: Single SKU detail, component scores, trend, consistency, warnings
  - `GET /categories`: Category comparison table
- **Forecasts (`/forecasts`)**:
  - `POST /train` (Owner): Run chronological backtesting across candidate models & persist winners
  - `GET /models`: Model registry & backtest metrics comparison vs baselines
  - `GET /results`: Filterable forecasts (`horizon`: `hourly` | `daily` | `weekly` | `monthly` | `yearly`, `sku_id`, `category`)
  - `GET /reliability`: Missing periods, duplicates, stockout caveat, outliers, drift alerts
  - `GET /export`: CSV download of forecast results
- **Calendar (`/calendar`)**:
  - `GET /month`: Interactive monthly calendar with green/amber/red workload bands and explanations
  - `GET /patterns`: Learned weekday, weekend, week-of-month demand indices
  - `GET /events`, `POST /events`, `PUT /events/{id}`, `DELETE /events/{id}` (write: Owner)
- **Employee Planning (`/planning`)**:
  - `GET /workload`: Busy/quiet days & hours heatmap (transaction traffic proxy)
  - `GET /shifts`, `POST /shifts`, `DELETE /shifts/{id}` (Owner/Manager)
- **Profit Intelligence (`/profit`)** *(OWNER & FINANCE only)*:
  - `POST /purchases/upload` (Owner): Upload purchase-cost CSV/XLSX
  - `GET /summary`: Purchase spend, revenue, COGS, gross profit, gross margin (honestly unavailable when no costs exist)
  - `GET /products`: SKU profitability & margin ranking
  - `GET /categories`: Category profitability breakdown
- **Settings (`/settings`)**:
  - `GET /store`, `PUT /store` (write: Owner)
  - `GET /audit-logs` (Owner)
  - `POST /backup` (Owner), `GET /backups` (Owner)
