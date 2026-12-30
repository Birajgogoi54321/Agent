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
