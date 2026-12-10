# StrataMark AI — SaaS REST API Backend (`v5.9`)

Built with **Starlette + Pydantic + Uvicorn** and connected to **Neon Cloud PostgreSQL** (or local SQLite automatically when `DATABASE_URL` is unset).

## Run Locally
```bash
./venv/bin/uvicorn api.server:app --reload --port 8000
```

## Public Endpoints
- `GET /health` — Service status, version, and secret-safe storage status (`PostgreSQL` or `SQLite`)
- `GET /pricing` — Structured `FREE / PRO / AGENCY` pricing catalog
- `POST /billing/webhook` — HMAC-SHA256 signed payment webhook (`X-Razorpay-Signature` or `X-Webhook-Signature`) that idempotently upgrades/downgrades workspaces

## Protected SaaS Endpoints (Optional `X-API-Key` via `STRATAMARK_API_KEY`)
- `POST /auth/register` & `POST /auth/login` — Customer accounts (PBKDF2-SHA256)
- `GET /workspaces` & `POST /workspaces` — Multi-tenant client workspaces
- `GET /workspaces/{id}/usage` — Current-month quota usage
- `GET /workspaces/{id}/settings` & `PUT /workspaces/{id}/settings` — Saved business profile & hard spend caps
- `PUT /workspaces/{id}/plan` — Admin plan tier upgrades (`FREE` / `PRO` / `AGENCY`)
- `GET /workspaces/{id}/integrations` & `PUT /workspaces/{id}/integrations` — Fernet-encrypted channel credentials (never returns plaintext tokens)
- `GET /workspaces/{id}/runs`, `GET /workspaces/{id}/calendar`, `GET /workspaces/{id}/billing`
- `POST /workflows/run` — Runs the guardrail-protected 3-agent marketing workflow

## Deploy Free ($0) on Render
1. Open **https://dashboard.render.com** → **New +** → **Blueprint** → select `rajatdudeja64-cpu/ai-marketing-agent`.
2. Render automatically reads `render.yaml` and `Dockerfile`.
3. Paste your private environment variables (`DATABASE_URL`, `GEMINI_API_KEY`, `STRATAMARK_API_KEY`, `STRATAMARK_ENCRYPTION_KEY`, `BILLING_WEBHOOK_SECRET`) securely in Render's dashboard and click **Apply**!
