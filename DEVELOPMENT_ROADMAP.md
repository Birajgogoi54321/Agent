# AGENT OS Development Roadmap

## Phase 1 — Project foundation

- [x] Inspect existing workspace and establish the monorepo foundation.
- [x] Document architecture, boundaries, and delivery gates.
- [x] Add Next.js/TypeScript/Tailwind dashboard shell and responsive navigation.
- [x] Add functional dark/light theme preference.
- [x] Add FastAPI health endpoint and PostgreSQL-backed account/session auth.
- [x] Add an initial Alembic migration and auth-focused tests.
- [x] Connect frontend auth and API health to real backend endpoints.
- [x] Avoid invented operational counts; unavailable features are visibly labelled.
- [x] Run API tests, frontend lint/build, and verify browser/API integration.
- [x] Record production hardening gaps (email lifecycle, abuse controls, RBAC) as pending.

## Phase 2 — Database and provider management (current)

- [x] Add an organization per account and enforce tenant-scoped provider queries.
- [x] Persist user theme, locale, and IANA time-zone settings.
- [x] Encrypt provider API credentials at rest; return only masked suffixes.
- [x] Add provider configuration CRUD, audit events, and explicit untested state.
- [x] Expose supported provider choices and allow manual default-model ID configuration.
- [ ] Implement live provider connection checks and model discovery (Phase 3 adapters required).
- [ ] Add provider usage and error observability (requires real provider calls).
- [x] Verify settings/provider CRUD, secret masking, key deletion, tenant isolation, and the PostgreSQL migration.
- [x] Run API tests, frontend lint/build, dependency audit, and live HTTP smoke checks.

## Phase 3 — Provider adapters and agent runtime

- [x] Add HTTP adapters for Claude, Gemini, OpenAI-compatible providers, Groq, OpenRouter, and Mistral.
- [x] Verify adapter error mapping and model catalog parsing with mocked provider responses.
- [x] Add persisted model catalogs and exact-model routing.
- [x] Add bounded agent CRUD, task execution, limits, status, and execution history.
- [x] Surface real provider states and agent execution in the workspace UI.
- [ ] Run live provider calls only with user credentials in later verification.

## Phase 4 — Agent builder, task engine, orchestrator, and memory (current)

- [x] Add reusable agent templates and permission profiles.
- [x] Add structured tenant-isolated memory CRUD, search, scopes, confidence, sources, and expiry.
- [x] Add persisted orchestrator runs and dependency-backed sequential steps.
- [x] Add bounded depth, steps, concurrency, token, retry, and time constraints.
- [x] Add execution reports, task history, and explicit failures.
- [ ] Add durable Redis/Celery execution and independent parallel orchestration (later hardening).

## Phase 5 — Workflow Studio

- [x] Persist tenant-isolated workflow definitions and immutable version records.
- [x] Validate DAG structure, trigger/edge/node requirements, agent references, and node configuration.
- [x] Execute trigger, agent, condition, API, approval, and delay node types through Celery.
- [x] Retain execution status, Celery task ID, result/error, and persisted events.
- [x] Provide approval resume handling and React Flow graph editing.
- [ ] Add scheduled triggers and WebSocket/live-stream updates (later infrastructure phase).

## Phase 6 — SEO research and keyword intelligence

- [x] Add tenant-isolated websites and niche configuration.
- [x] Add source storage and public RSS/Atom ingestion with timestamps.
- [x] Store locale-aware keywords and historical metric observations.
- [x] Calculate opportunity scores only from supplied search/difficulty/competition inputs.
- [x] Add deterministic keyword clustering and competitor-set gap analysis.
- [x] Separate verified, predicted, question, and seasonal trend observations.
- [ ] Add authorized Google Trends/Search Console/keyword-provider adapters (later integration phase).

## Appwrite Cloud integration

- [x] Link CLI project context to project `6b34d2990016419828bb` in the Singapore region.
- [x] Register localhost web platform `local-agent-os`.
- [x] Create database `agent_os_cloud` and encrypted media bucket `agent_os_media`.
- [x] Create profiles, organizations, agents, tasks, workflows, notifications, and media-assets tables.
- [x] Add backend Appwrite SDK status/health and profile-sync guard.
- [x] Add backend profile synchronization and short-lived user JWT issuance through the authenticated AGENT OS session.
- [x] Add frontend Appwrite Web SDK realtime panel using the backend-issued user JWT.
- [x] Configure a backend-only key and verify Appwrite database and bucket resource checks.
- [x] Remove broad table-level user grants while preserving row security on all seven tables.
- [x] Verify real database row writes/reads, idempotent profile sync, storage upload/download, authenticated realtime delivery, and two-user row/file isolation against Appwrite Cloud.
- [x] Clean up all temporary cloud users, rows, and files after live verification; no PostgreSQL data was migrated or deleted.
- [ ] Investigate direct guest `Account.createEmailPasswordSession` returning `general_unauthorized_scope`; current app uses the authenticated FastAPI-to-Appwrite JWT bridge instead.

## Phase 7 — Content production and quality control (implemented)

- [x] Gate production on configured Appwrite server key and successful database/bucket resource checks; keep content records in PostgreSQL pending a separately approved data migration.
- [x] Add source-grounded generation using attached tenant/site research excerpts and an existing exact-model agent.
- [x] Persist Celery job state, agent task usage, content articles, source links, and immutable article revisions.
- [x] Add deterministic quality checks, human fact review, revision reset, retry handling, and approval gates.
- [x] Add an API-backed responsive Content Studio; approval does not publish.
- [x] Verify backend tests, additive Alembic migration, frontend lint, and production build.

## Phase 8 — Image and creative studio (in progress)

- [x] Add an OpenAI Images API adapter with explicit supported model IDs and safe provider-error handling.
- [x] Add Cloudflare Workers AI using the configured `@cf/black-forest-labs/flux-1-schnell` model; keep credentials backend-only and OpenAI optional.
- [x] Add provider selection/status and a Cloudflare model-catalog connection check; map quality settings to 2/4/8 model steps and enforce the model's square output and prompt limits.
- [x] Persist bounded generation jobs in PostgreSQL and run them in the existing Celery worker.
- [x] Validate provider image bytes, enforce pixel/size limits, optimize to WebP, and store attribution and optional reviewed alt text.
- [x] Store media files and owner-readable metadata in the existing Appwrite bucket/table; proxy downloads through tenant/owner-checked API routes.
- [x] Add generation history, status/error reporting, alt-text editing, and non-destructive regeneration to the responsive Image Studio.
- [x] Apply additive migration `0008_image_studio` to the configured PostgreSQL database; `alembic check` reports no schema drift. Existing tables and rows were preserved.
- [x] Verify Cloudflare environment loading without exposing values, live model-catalog connectivity, PostgreSQL/Redis connectivity, and Appwrite database/bucket readiness.
- [x] Pass all 33 backend tests and frontend lint/production build; provider/worker tests use mocked model and storage responses.
- [x] Previously verify a real Appwrite media file plus metadata write/read/download with disposable records, then clean them up.
- [ ] Run one real Cloudflare image generation through Celery and verify its Appwrite file and PostgreSQL metadata. The current PostgreSQL database has no user account; the user chose to register an account before creating the persistent test asset.
- [ ] Verify a real OpenAI image generation using an enabled API credential with model access; no live OpenAI generation is claimed.

## Phase 9 — WordPress integration (implemented; live site verification pending)

- [x] Add per-website, tenant-scoped WordPress connections using encrypted Application Passwords.
- [x] Validate host/domain binding, HTTPS, public DNS results, and non-redirecting REST requests.
- [x] Add authenticated REST client behavior for user tests, post lookup, draft creation, and future scheduling.
- [x] Require explicit article approval, passing quality checks, and verified fact checks before queueing or worker execution.
- [x] Add durable Celery publishing jobs, status/error history, explicit retries, and remote idempotency recovery without updating/deleting existing posts.
- [x] Add the responsive WordPress Manager UI for credentials, connection tests, approved article selection, draft/schedule, and job status.
- [x] Add migration `0009_wordpress_publishing` for isolated connection/job metadata.
- [ ] Run an end-to-end test against a real WordPress site with a user-supplied Application Password; automated REST tests use mocked responses.
- [ ] Add categories/tags, featured image upload, and plugin-specific SEO metadata in a later increment.

See [WORDPRESS_INTEGRATION.md](./WORDPRESS_INTEGRATION.md) for credential setup, security behavior, API routes, and scope limits.

## Phase 10 — Analytics and scheduled automation

- [ ] Integrate authorized analytics sources and distinguish missing permissions/data.
- [ ] Add durable scheduled jobs, retries, pause/resume, and quality-gated publishing.

## Phase 11 — Virtual Office

- [ ] Build a performance-aware 3D office and 2D fallback.
- [ ] Drive character states only from actual agent execution events.

## Phase 12 — Hardening and deployment

- [ ] Add security, integration, recovery, and tenant-isolation test coverage.
- [ ] Add production monitoring, backups, deployment configuration, and operational runbooks.
- [ ] Complete remaining product documentation and verify deployment from a clean environment.

## Phase gate

Do not begin the next major phase until the current phase’s focused tests pass, its behavior is verified end-to-end where applicable, documentation is current, and the user approves continuing.

