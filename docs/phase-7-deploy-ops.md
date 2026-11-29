# Phase 7: Cloud Deployment (Vercel + Heroku), Docker & Operations

M-Stint is configured to deploy the **Next.js Frontend (`web/`) on Vercel** and the **Python FastAPI + WebSocket Backend (`src/mstint/`) on Heroku** (or self-hosted via Docker).

---

## 1. Deploy Frontend to Vercel (`web/`)

1. Push your repository to GitHub.
2. In **Vercel** -> **Add New Project** -> import `M-Stint`.
3. Set **Root Directory** to `web`.
   - Keep Vercel's *"Include files outside the root directory"* setting enabled (default) so `web` resolves `@mstint/types` (`../packages/types/src/timing.ts`) and `@fixtures/*` (`../fixtures/snapshots/*`).
4. (After deploying Heroku in Step 2) add the Environment Variable in **Vercel Project Settings -> Environment Variables**:
   - `NEXT_PUBLIC_API_URL` = `https://<your-heroku-app>.herokuapp.com`
   - Optional: `NEXT_PUBLIC_DEFAULT_SOURCE` = `ws` (automatically enabled whenever `NEXT_PUBLIC_API_URL` is set)
5. Deploy! `web/vercel.json` sets security headers (`X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`).

---

## 2. Deploy Backend to Heroku (Root Directory)

The repository root contains Heroku deployment files:
- `Procfile`: `web: uvicorn mstint.deploy.asgi:create_app --factory --host 0.0.0.0 --port ${PORT:-8000} --workers 1`
- `requirements.txt` + `pyproject.toml`: installs `mstint` and all dependencies (`fastapi`, `uvicorn[standard]`, `websockets`, `psycopg[binary]`, `redis`, `httpx`, `pydantic`).
- `.python-version`: pins `3.11.9`.

### Heroku CLI Commands

```powershell
# 1. Create Heroku app
heroku create mstint-api

# 2. (Optional) Attach Heroku Postgres & Redis for persistent calendar & cache
heroku addons:create heroku-postgresql:essential-0 -a mstint-api
heroku addons:create heroku-redis:mini -a mstint-api

# 3. Configure environment variables
# Default MSTINT_MODE=replay streams all 7 championships + /api/hub over live WebSockets 24/7!
# Always set MSTINT_ADMIN_TOKEN in public production so schedule/replay mutations stay locked down.
heroku config:set `
  MSTINT_MODE=replay `
  MSTINT_REPLAY_SPEED=1.5 `
  MSTINT_REPLAY_LOOP=true `
  MSTINT_CORS_ORIGINS=https://<your-vercel-app>.vercel.app `
  MSTINT_ADMIN_TOKEN=<strong-random-secret> `
  MSTINT_THROTTLE_MS=300 `
  -a mstint-api

# Optional Discord or Telegram 30s stall/error alert webhook:
# heroku config:set MSTINT_DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/... -a mstint-api

# 4. Deploy to Heroku
git push heroku main

# 5. Verify health endpoint
heroku open /health -a mstint-api
```

### Switching Heroku to Live Engine Mode (`MSTINT_MODE=engine`)

When running scheduled real feeds with the auto-scheduler (`-15m` ON / `+30m` OFF) and 30s stall watchdog:

```powershell
heroku config:set MSTINT_MODE=engine MSTINT_AUTO_SCHEDULER=true -a mstint-api
```

Upload upcoming weekend schedules using your operator token:

```powershell
Invoke-RestMethod -Method Post `
  -Uri "https://mstint-api.herokuapp.com/api/schedule/bulk" `
  -Headers @{ "X-Admin-Token" = "<strong-random-secret>" } `
  -ContentType "application/json" `
  -Body '[{"sessionId":"f1-race","seriesId":"f1","eventId":"2026-f1","eventName":"Grand Prix","sessionName":"Race","sessionType":"RACE","startsAt":"2026-11-29T13:00:00Z","endsAt":"2026-11-29T15:00:00Z"}]'
```

`PostgresScheduleRepository` automatically runs `CREATE TABLE IF NOT EXISTS race_sessions` when `DATABASE_URL` is attached, and `RedisStateStore` activates automatically when `REDIS_URL` is attached.

---

## 3. Monitoring & Stall Alerts (`src/mstint/ops/alerts.py`)

- `FeedWatchdog` inspects all active `SessionScheduler` workers every `10s`.
- If a live adapter throws an error or sends **no upstream updates for 30 seconds** (`MSTINT_STALL_THRESHOLD_MS=30000`), `WebhookAlertNotifier` sends a deduplicated alert to **Discord** (`MSTINT_DISCORD_WEBHOOK_URL`), **Telegram** (`MSTINT_TELEGRAM_BOT_TOKEN` + `MSTINT_TELEGRAM_CHAT_ID`), or a generic JSON webhook (`MSTINT_ALERT_WEBHOOK_URL`), plus a `RECOVERED` alert once data resumes.

---

## 4. Optional Docker Self-Hosting (`Dockerfile` + `docker-compose.yml`)

```powershell
docker compose up --build -d
```
