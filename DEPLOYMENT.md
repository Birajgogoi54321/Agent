# Deployment

## Local development

`compose.yaml` starts PostgreSQL 17 and Redis 7. Start services with `docker compose up -d postgres redis`, apply migrations from `apps/api` using `alembic upgrade head`, then run FastAPI and Next.js using the commands in [README.md](./README.md).

Before using provider credential storage locally, create `apps/api/.env` from `.env.example` and generate a Fernet key as shown in the README. Keep that key stable for the lifetime of stored credentials.

For workflow execution, run the Celery worker separately from FastAPI:

```sh
cd apps/api
. .venv/bin/activate
celery -A app.celery_app.celery_app worker --loglevel=INFO
```

## Production status

This Phase 5 foundation is not production-ready for public signup. Compose does not yet package the applications or define production TLS, backups, monitoring, or deployment automation. Before production, configure managed secret delivery (including the encryption key), TLS, `COOKIE_SECURE=true`, production database credentials, Redis durability/limits, Celery worker supervision, backups and restore drills, health/readiness checks, structured logs, and the remaining security controls. The local Compose database password is development-only.

## Appwrite Sites frontend

The Next.js frontend is deployed separately from FastAPI, PostgreSQL, Redis, and Celery. For an Appwrite Site connected to this repository, use:

- Framework: Next.js with server-side rendering (SSR); do not use static export.
- Branch: `main`.
- Application/root directory: `apps/web` (the package manifest and lockfile are here).
- Install command: `npm ci`.
- Build command: `npm run build`.
- Build output: `.next`.

Provide the public Appwrite client configuration at build time with `NEXT_PUBLIC_APPWRITE_ENDPOINT`, `NEXT_PUBLIC_APPWRITE_PROJECT_ID`, and `NEXT_PUBLIC_APPWRITE_DATABASE_ID`. These values are used by the browser client and are not secrets.

Configure these server-side Site variables after the Site has a generated origin:

- `AGENT_OS_API_URL`: stable, publicly reachable HTTPS base URL for FastAPI. The local default `http://127.0.0.1:8000` will not work from Appwrite Sites.
- `AGENT_OS_BACKEND_WEB_ORIGIN`: the exact deployed frontend origin, without a trailing slash.
- `AGENT_OS_ALLOWED_FRONTEND_ORIGINS`: the exact deployed frontend origin, without a trailing slash.

Add that same exact origin to the Appwrite project's Web Platform allow-list and the backend's `WEB_ORIGINS`. Keep origin validation enabled. In production, set `COOKIE_SECURE=true`. Do not put database credentials, provider keys, session secrets, or encryption keys in frontend variables or any `NEXT_PUBLIC_*` variable.

## Separate FastAPI hosting requirements

Appwrite Sites hosts the Next.js application; it does not host this Python API, PostgreSQL, Redis, or Celery worker. Host those services separately on infrastructure you control. FastAPI must have a stable HTTPS endpoint reachable from Appwrite Sites. Keep PostgreSQL and Redis on private networking, run Celery as a supervised worker, configure production secrets through the backend host's secret manager, and use persistent database storage with backups. Expose only the API through the TLS reverse proxy, and allow the deployed Site origin through the backend's exact `WEB_ORIGINS` list.

Until a real FastAPI HTTPS endpoint is deployed and configured, Site build/deployment may succeed but registration, login, and API-backed features cannot work or be verified.

## Render deployment

Render is the recommended beginner-friendly option for this stack: it provides managed PostgreSQL, private internal networking, Redis-compatible Key Value, HTTPS web services, and a separate Celery worker. The [Render Blueprint](./render.yaml) creates a **new** database, queue, API service, and worker in Singapore; it does not import or connect to local PostgreSQL data. Its dated resource names reduce accidental collisions, but verify the Render review screen says each resource will be created before confirming.

The Blueprint uses paid starter resources, not production-inappropriate free tiers:

- API web service: 0.5 CPU / 512 MB.
- Celery worker: 0.5 CPU / 512 MB, concurrency 1.
- PostgreSQL: 0.5 CPU / 1 GB, PostgreSQL 17, private-only networking.
- Key Value: 256 MB, persistence enabled, queue-safe `noeviction` policy, private-only networking.

At the currently listed Render rates, the compute subtotal is approximately **$43/month**, before any applicable storage, bandwidth, tax, or usage charges. Confirm the current total in Render's deploy review. Free Render Postgres expires after 30 days, and free Key Value has no persistence; do not use those plans for production. The worker can be upgraded if memory pressure or queue latency requires it.

### Deploy the new backend stack

1. Push `render.yaml` to the connected GitHub repository's `main` branch. In Render, choose **New → Blueprint**, select that repository and branch, and review the plan before deploying. Do not proceed if Render says it will modify an existing resource or if the displayed resources/prices differ from the intended new stack.
2. Keep the database and Key Value external IP allow-lists empty. The API and worker reference their internal connection URLs; the API is the only internet-facing backend service.
3. During Blueprint setup, enter `APPWRITE_API_KEY`, `CLOUDFLARE_ACCOUNT_ID`, and `CLOUDFLARE_API_TOKEN` only into Render's secret prompts. Those prompts are defined for both API and worker, so enter the same values for each service. The Blueprint generates and shares `APP_SECRET` and `CREDENTIAL_ENCRYPTION_KEY` between them. Keep the encryption key stable; rotating it makes previously stored provider and WordPress credentials undecryptable. Never put these values in GitHub or this document.
4. Deploy. The API's paid pre-deploy step runs `alembic upgrade head` against the newly created remote database only. It creates the schema there; it does not connect to or alter local PostgreSQL. Confirm the API health check at `/api/health` and inspect API/worker logs without printing environment variables.
5. The Blueprint initially restricts `WEB_ORIGIN` to localhost because the Appwrite Site origin does not exist yet. After Appwrite Sites creates the frontend, copy its exact origin, such as `https://<site-host>` (no path or trailing slash). In Render, set **both** `WEB_ORIGIN` and `WEB_ORIGINS` on the API to that exact origin, then redeploy before testing registration. Keep `COOKIE_SECURE=true`; do not use `*` or disable origin validation.
6. In the Appwrite project, add the same origin under **Platforms → Web**. In the Appwrite Site's server-side runtime settings, set `AGENT_OS_API_URL` to the Render API's HTTPS URL, and set `AGENT_OS_BACKEND_WEB_ORIGIN` and `AGENT_OS_ALLOWED_FRONTEND_ORIGINS` to the exact Appwrite Site origin. Do not use `NEXT_PUBLIC_*` for backend URLs or secrets.
7. Verify `/api/health`, then test registration, login, logout, and one queued Celery task. Check that the session cookie is Secure/HttpOnly and that an unlisted Origin is rejected.

The `DATABASE_URL` supplied by Render uses `postgresql://`; the API normalizes this to SQLAlchemy's installed `psycopg` 3 driver. Do not paste the database or Redis connection URLs into chat or frontend settings.
