# RetailPulse AI — Production Deployment Guide

This guide deploys **RetailPulse AI** using free-tier cloud services while keeping secrets out of GitHub.

## Production Architecture
- **Source Code**: GitHub (`https://github.com/Om-Ramanuj/RetailPulse-AI`)
- **Frontend (React + Vite)**: Vercel (Hobby free tier, `frontend/` root, SPA rewrites in `frontend/vercel.json`)
- **Backend (FastAPI + ML)**: Render Web Service (Free tier, `backend/` root, single-worker `uvicorn`, `render.yaml`)
- **Database & Persistent File Blobs**: Neon PostgreSQL (Free tier, SSL required). Uploaded CSV/Excel files are gzip-compressed and stored in `uploaded_file_blobs` so they survive Render container restarts.

> **Free-tier notes**: Render's free Web Service has 512 MB RAM and sleeps after ~15 minutes of inactivity (~30–50s cold start). Neon's free tier provides 0.5 GB PostgreSQL storage.

---

## Step 1: Provision Neon PostgreSQL
1. Sign in to [neon.tech](https://neon.tech) and create a free project (e.g. `retailpulse-prod`).
2. Copy the PostgreSQL connection string and ensure it starts with `postgresql+psycopg2://` and ends with `?sslmode=require`:
   ```text
   postgresql+psycopg2://USER:PASSWORD@ep-xxxx.region.aws.neon.tech/neondb?sslmode=require
   ```
3. Never commit this connection string to GitHub.

---

## Step 2: Deploy Backend on Render
1. Sign in to [render.com](https://render.com) → **New +** → **Web Service** → connect `Om-Ramanuj/RetailPulse-AI`.
2. Render detects `render.yaml`, or configure:
   - **Root Directory**: `backend`
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1`
   - **Health Check Path**: `/health`
3. Set Environment Variables in Render:
   - `PYTHON_VERSION`: `3.12.8`
   - `APP_ENV`: `production`
   - `DATABASE_URL`: `<your Neon postgresql+psycopg2://... URL>`
   - `SECRET_KEY`: `<generate with python -c "import secrets; print(secrets.token_urlsafe(48))">`
   - `CORS_ORIGINS`: `https://<your-vercel-app>.vercel.app` (update after Step 3 if needed)
   - `MAX_UPLOAD_SIZE_MB`: `25`
   - `OMP_NUM_THREADS`: `1`
   - `OPENBLAS_NUM_THREADS`: `1`
4. Wait for deploy to succeed and verify `https://<your-render-app>.onrender.com/health` returns `{"status":"ok","database":"connected"}`.

---

## Step 3: Deploy Frontend on Vercel
1. Sign in to [vercel.com](https://vercel.com) → **Add New Project** → import `Om-Ramanuj/RetailPulse-AI`.
2. Configure:
   - **Root Directory**: `frontend`
   - **Framework Preset**: `Vite`
   - **Build Command**: `npm run build`
   - **Output Directory**: `dist`
3. Add Environment Variable:
   - `VITE_API_BASE_URL`: `https://<your-render-app>.onrender.com/api/v1`
4. Deploy and copy your live `https://<your-vercel-app>.vercel.app` URL.
5. Set `CORS_ORIGINS` in Render to `https://<your-vercel-app>.vercel.app` and trigger a Render restart/redeploy.

---

## Operations: Updates, Logs, Rollbacks & Backups
- **Update the website**: Push commits to `main` on GitHub. Render and Vercel automatically rebuild and redeploy.
- **View deployment logs**:
  - Render Dashboard → your service → **Logs** (live API, Alembic, and error logs).
  - Vercel Dashboard → your project → **Deployments** → **Build Logs**.
  - Neon Dashboard → **Monitoring** / **SQL Editor**.
- **Roll back a deployment**:
  - Vercel: **Deployments** → select previous working deployment → **Promote to Production**.
  - Render: **Events / Deploys** → select previous deploy → **Rollback to this deploy** (for schema safety, Alembic migrations are additive).
- **Back up the database**:
  - Neon Console → **Branches / Backups** (point-in-time restore) or run `pg_dump` locally:
    ```powershell
    pg_dump "postgresql://USER:PASSWORD@HOST/DBNAME?sslmode=require" -f retailpulse_prod_backup.sql
    ```
  - Local SQLite: use the in-app **Settings → Create Backup** button or `sqlite3.Connection.backup()`.
