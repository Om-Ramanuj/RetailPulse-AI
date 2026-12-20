# RetailPulse AI — Deployment Guide

This guide prepares **RetailPulse AI** for free-tier cloud deployment while keeping secrets out of GitHub.

> **Free-tier caveat**: Free cloud tiers frequently spin down after inactivity, impose row/storage limits, and may reset local container filesystems on redeploy. Always back up production PostgreSQL data and store uploaded raw files in persistent storage when running beyond demo use.

## Recommended Free-Tier Stack
- **Database**: Neon PostgreSQL (or Supabase PostgreSQL free tier) — provides SSL-enabled managed PostgreSQL.
- **Backend API**: Render Web Service (free Docker/Python service) or Railway trial / Fly.io.
- **Frontend**: Vercel or Cloudflare Pages (static Vite build).

## Step 1: GitHub Setup
```powershell
cd e:\RetailPulse
git init
git add .
git commit -m "Initial RetailPulse AI platform"
# Create a private/public repo on GitHub, then:
git remote add origin https://github.com/YOUR_USERNAME/retailpulse-ai.git
git push -u origin main
```
Verify `.env`, `*.db`, `backend/storage/uploads/*`, and `backend/data/*` are **not** committed.

## Step 2: Provision PostgreSQL
1. Create a free PostgreSQL database on Neon or Supabase.
2. Copy the connection string and format it for SQLAlchemy:
   `postgresql+psycopg2://USER:PASS@HOST:5432/DBNAME?sslmode=require`

## Step 3: Deploy Backend (Render)
Use the included `render.yaml` or configure manually:
- **Root Directory**: `backend`
- **Build Command**: `pip install -r requirements.txt`
- **Start Command**: `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- **Environment Variables**:
  - `APP_ENV=production`
  - `DATABASE_URL=<your postgres url>`
  - `SECRET_KEY=<generate 48-byte random string>`
  - `CORS_ORIGINS=https://your-frontend.vercel.app`
  - `MAX_UPLOAD_SIZE_MB=50`
  - `INITIAL_OWNER_EMAIL=<your email>`
  - `INITIAL_OWNER_PASSWORD=<strong unique password>`
- After first deploy, run `python scripts/seed_admin.py` once (or use the one-time `/api/v1/auth/bootstrap` endpoint).

## Step 4: Deploy Frontend (Vercel)
- **Root Directory**: `frontend`
- **Build Command**: `npm run build`
- **Output Directory**: `dist`
- **Environment Variable**:
  - `VITE_API_BASE_URL=https://your-backend.onrender.com/api/v1`

## Step 5: Post-Deployment Verification Checklist
1. `GET https://your-backend.onrender.com/health` returns `{"status": "ok"}` and database connectivity check passes.
2. Owner login succeeds and invalid login returns `401`.
3. CORS allows requests from your Vercel origin.
4. Upload a test CSV, review header mapping & cleaning report, approve dataset.
5. Run model training and verify forecasts load in the Forecast Centre.
6. Confirm a `MANAGER` user receives `403` on `/api/v1/profit/summary` and `/api/v1/data/upload`.

## Local Docker Compose (Optional)
```powershell
docker compose up --build
```
Starts PostgreSQL 16, FastAPI backend (`:8000`), and Nginx/Vite frontend (`:5173`).
