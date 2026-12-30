# Testing

## API, migration, and frontend checks

```sh
cd apps/api
. .venv/bin/activate
pytest -q
alembic upgrade head
alembic check

cd ../web
npm run lint
npm run build
npm audit
```

API tests use an isolated SQLite database and cover password hashing, registration, login/logout, duplicate accounts, origin validation, settings persistence/time-zone validation, encrypted credential handling, tenant isolation, unavailable encryption keys, secret-redacted validation errors, exact-model agent routing, bounded task execution, structured memory isolation, orchestrator step persistence, workflow cycle rejection, graph versioning, Celery queue submission, SEO source/website persistence, historical observations, opportunity inputs, and competitor-gap isolation. The Alembic migration and schema comparison are also run against local PostgreSQL.

Phase 7 tests cover queued content jobs, mocked provider output through the real worker path, untrusted research context, source/tenant boundaries, invalid source citations, deterministic quality checks, revision snapshots, human fact-review approval gates, queue failure persistence, and explicit retry.

Provider adapters are exercised with explicit mocked HTTP transports or adapter doubles. Live API keys are never placed in tests or the repository. Agent runtime, workflows, WordPress, analytics, recovery, and deployment tests remain pending with their implementation phases.

Appwrite tests cover safe missing-key status and profile-sync failure. The configured server key has passed backend SDK database/bucket readiness checks. Server row read/write, profile sync, storage upload/download, authentication, realtime, and tenant permission checks remain unverified and are not claimed as complete.
