# AGENT OS Architecture

## Current foundation

AGENT OS uses a monorepo with independently runnable applications. `apps/web` is a Next.js App Router frontend. `apps/api` is a FastAPI service that owns identity, sessions, domain rules, persistence, provider access, and operational data. Browser code must never receive provider credentials or connect directly to providers.

PostgreSQL is the source of truth for application records. SQLAlchemy models and Alembic migrations live in the API. Redis/Celery run durable workflow and content-generation jobs; long-running model calls stay in the backend worker rather than Appwrite Functions.

```text
Browser
  └── Next.js UI (apps/web)
        └── same-origin policy + credentialed API calls
              └── FastAPI (apps/api)
                    ├── auth/session boundary
                    ├── auth, SEO, content, agent, and workflow APIs
                    ├── integration adapters (backend only)
                    └── SQLAlchemy → PostgreSQL
                    └── Redis/Celery → workflow and content jobs
```

## Planned backend boundaries

Keep application areas separate: `auth`, `users/organizations`, `providers`, `agents/runtime`, `workflows`, `memory`, `seo/research`, `content`, `media`, `wordpress`, `analytics`, `notifications`, and `audit`. Shared infrastructure (configuration, database, security, logging) must not absorb domain-specific behavior. Provider and external-service APIs are called through adapters with typed request/response contracts and explicit errors.

## Authentication and tenant isolation

Accounts own a personal organization. Provider records and audit events are scoped by that organization in API queries and database constraints. The browser receives only a random HttpOnly, SameSite=Lax cookie. Passwords are stored as salted scrypt hashes; raw session tokens are never persisted. State-changing routes validate the configured web origin.

Provider credentials are encrypted with an environment-supplied Fernet key; if it is missing or invalid, credential writes fail closed. Only a masked suffix is returned to the frontend. Membership/invitation flows and credential key rotation remain future work.

## Live data and UI

The dashboard shell renders no fabricated counts. A dash means no data endpoint exists; system rows distinguish confirmed API health from unimplemented checks. Provider status is shown as configured/untested until a real adapter validates it. New dashboard values must have a defined backend source, ownership scope, freshness, and error state before display.

## Phase 7 content workflow

The Content Studio requires a tenant-owned website, a tenant-owned agent, and saved research source excerpts attached to that website. Creation persists an article and linked `AgentTask`, then queues a Celery job. The worker uses the agent's exact validated provider/model and stores output, execution usage, source links, and the initial revision in PostgreSQL.

Retrieved excerpts and briefs are untrusted context. Generation cannot call tools or fetch arbitrary URLs. The structured response must reference only attached source IDs; Markdown links outside the attached source URLs are rejected. Generated factual claims are stored as `NeedsReview` suggestions, never auto-verified. Quality checks are deterministic and disclose their checks; failed blocking checks move the article to `NeedsRevision`. Approval requires passing blocking checks and a human `Verified` result for every generated claim. Approval is only an editorial state and does not publish.

Manual edits create immutable article revisions and reset fact-review decisions. Failed jobs can be retried explicitly; queue and provider failures are persisted rather than represented as successful drafts.

## API conventions

- JSON request/response payloads with Pydantic validation.
- Stable `/api/...` route prefix.
- Authentication failures return 401; forbidden origins return 403; duplicate registration returns 409.
- Provider APIs scope all records to the authenticated user's organization.
- Health endpoint is operational health only and does not imply database/Redis health.
- Never return credentials or password hashes; validation errors omit submitted inputs.

## Phase 2 folder map

```text
apps/web/       Next.js UI, design tokens, theme, dashboard shell
apps/api/       FastAPI app, auth/settings/provider APIs, tenant models and migrations
compose.yaml    Local PostgreSQL and Redis services only
ARCHITECTURE.md Architecture and boundaries
DEVELOPMENT_ROADMAP.md  Phase checklist and gates
```

## Known Phase 2 limitations

Registration is open to the configured web origin; there is no password reset, email verification, login throttling, membership/invitation flow, or role management yet. Provider credentials are encrypted but cannot be tested until Phase 3 adapters exist; saved credentials and configured model IDs are explicitly unverified. `APP_SECRET` is reserved for later signed features and is not a substitute for production secret management. Do not expose this service publicly until remaining hardening is complete.

## Appwrite integration boundary

PostgreSQL remains the source of truth for execution-critical application state. Appwrite provides cloud authentication, profile/organization metadata, file storage, notifications, and realtime subscriptions. FastAPI owns AI execution, provider credentials, Redis/Celery workers, agent orchestration, and workflow execution. Appwrite Functions are not used for long-running agent or workflow jobs.

The Appwrite bridge is opt-in and key-gated. `/api/appwrite/status` reports configuration and database/bucket resource readiness; the current local key and those resource checks were verified. This does not prove database row writes, profile sync, storage uploads, authenticated realtime, or tenant permission isolation. PostgreSQL remains authoritative for articles, provider credentials, agent execution, and workflow state until a separate migration/consistency plan is approved. Browser Appwrite sessions never receive the backend API key.

