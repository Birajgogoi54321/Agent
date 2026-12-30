# API Documentation

FastAPI's direct local base URL is `http://localhost:8000`; its interactive schema is available at `/docs`. The web app defaults to relative `/api/...` requests and proxies them through its same-origin Next.js route to `AGENT_OS_API_URL` (default `http://127.0.0.1:8000`).

State-changing requests must have an `Origin` header exactly matching one of `WEB_ORIGINS` (comma-separated exact origins), or the legacy `WEB_ORIGIN` when `WEB_ORIGINS` is unset. `WEB_ORIGIN` defaults to `http://localhost:3000`. The web proxy validates the request against its host and exact configured frontend-origin allow-list; in Codespaces it also derives the single exact hostname from `CODESPACE_NAME` and `GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN`. After that check, it forwards requests to FastAPI using `AGENT_OS_BACKEND_WEB_ORIGIN` (default `http://localhost:3000`); keep that setting equal to an allowed API origin. Direct cross-origin frontend/API deployments must configure the exact frontend origin in `WEB_ORIGINS` for both validation and credentialed CORS. Authenticated routes use the HttpOnly SameSite=Lax session cookie. Validation responses omit submitted input values.

## Health and authentication

| Method and path | Success | Notes |
| --- | --- | --- |
| `GET /api/health` | `200` process status | Does not check PostgreSQL or Redis |
| `POST /api/auth/register` | `201` current user | Requires valid email and password of 12–128 chars; creates personal organization/settings |
| `POST /api/auth/login` | `200` current user | Generic `401` on invalid credentials |
| `GET /api/auth/me` | `200` current user | `401` without a valid session |
| `POST /api/auth/logout` | `204` | Revokes session and clears cookie |

User output: `id`, `organization_id`, normalized `email`, and `created_at`; no password/session secret.

## Settings

- `GET /api/settings` returns theme (`dark`/`light`), IANA time zone, locale, and update time.
- `PUT /api/settings` accepts `{ "theme": "dark", "time_zone": "UTC", "locale": "en" }`.

## Provider configuration

Provider path IDs: `anthropic`, `gemini`, `openai`, `groq`, `openrouter`, and `mistral`.

- `GET /api/providers` returns the authenticated tenant's saved configurations only.
- `PUT /api/providers/{provider}` accepts optional `api_key`, `enabled`, and `default_model`. Credentials are encrypted before persistence. API key values are never returned; only `credential_configured` and a masked last-four suffix are returned.
- `DELETE /api/providers/{provider}/credential` removes the key and disables that provider.
- `DELETE /api/providers/{provider}` removes the provider configuration and stored credential.
- `POST /api/providers/{provider}/test` validates credentials and discovers model IDs using the provider adapter; it does not simulate success.
- `GET /api/providers/audit` returns up to 50 tenant-scoped provider configuration events, with no credential contents.

Provider configuration status is `untested`, `connected`, `failed`, or `disabled`. Model discovery is available after a successful provider test. A manually selected model is accepted only when it appears in the latest tenant/provider model catalog for an agent task.

## Phase 3 provider and agent routes

- `POST /api/providers/{provider}/test` validates credentials, caches discovered models, and returns real provider status.
- `GET /api/providers/models` returns tenant-scoped discovered model catalog entries.
- `GET|POST /api/agents`, `GET|PUT|DELETE /api/agents/{id}`, and pause/resume routes manage persisted bounded agents.
- `POST /api/agents/{id}/tasks` executes one real provider call synchronously and persists the result or failure.
- `GET /api/agents/{id}/tasks` returns the latest 100 execution records.

Agent output and provider errors contain no API keys. A missing catalog entry or unvalidated exact model rejects the task instead of silently switching models.

## Phase 4 memory and orchestrator routes

- `GET|POST /api/memory` searches or creates tenant-isolated memory; optional filters include category, scope, search text, and agent ID.
- `PUT|DELETE /api/memory/{id}` updates or deletes a memory record owned by the authenticated tenant.
- `POST /api/orchestrator/runs` creates a persisted run, assigns tenant-owned agents in sequence, and enforces depth, step, token, spend, retry, and timeout limits.
- `GET /api/orchestrator/runs` and `GET /api/orchestrator/runs/{id}/steps` return tenant-isolated execution reports and dependency-backed steps.

Orchestrator prompts include agent memory only when explicitly enabled. Memory content and provider output are treated as untrusted retrieved/generated context. The current orchestrator executes dependency order sequentially; it does not recursively create agents or claim parallel execution.

## Phase 5 workflow routes

- `GET|POST /api/workflows` lists or creates tenant-isolated workflows.
- `PUT|DELETE /api/workflows/{id}` creates an immutable new graph version or deletes the workflow.
- `GET /api/workflows/{id}/versions` lists saved graph versions.
- `POST /api/workflows/{id}/executions` validates Redis/Celery queue availability and returns a queued execution.
- `GET /api/workflows/{id}/executions` lists tenant-scoped execution history.
- `GET /api/workflows/executions/{id}` retrieves execution status.
- `GET /api/workflows/executions/{id}/events` retrieves ordered node/workflow events.
- `POST /api/workflows/executions/{id}/resume` approves/resumes waiting approval work.

Supported graph nodes: trigger, agent, condition, API, approval, and delay. Graphs must contain exactly one trigger, be acyclic, connected, and reachable. API actions only accept public HTTP(S) URLs and block loopback/private/link-local addresses.

## Phase 6 SEO routes

- `GET|POST /api/seo/websites` manages tenant-isolated SEO websites.
- `GET|POST /api/seo/sources` stores source provenance or retrieves source lists.
- `POST /api/seo/sources/rss` retrieves public RSS/Atom entries and stores timestamped source records.
- `GET|POST /api/seo/keywords` lists or creates locale-aware keyword records.
- `POST /api/seo/keywords/{id}/observations` appends historical metrics supplied by an explicit source or integration.
- `GET /api/seo/clusters` returns deterministic prefix clusters.
- `POST /api/seo/gap-analysis` calculates a set difference from explicitly supplied competitor keywords.
- `POST|GET /api/seo/trends` stores or lists verified/predicted/question/seasonal observations separately.
- `POST /api/seo/niches` stores an evidence-labelled niche report without claiming profitability.

Search volume, difficulty, CPC, competition, SERP, and trend direction are never generated by the platform. They remain null or are stored only after an actual source/integration supplies them.

## Phase 7 content routes

All article and revision routes are authenticated and organization-scoped. State-changing requests require the configured `Origin`.

- `GET /api/content/articles?website_id={id}` lists the latest 100 article summaries for the tenant.
- `POST /api/content/articles` returns `202` after persisting a queued article and `AgentTask` and submitting a Celery job. The request requires an owned website, an owned agent, a working title, a brief, and 1-8 attached source IDs with excerpts. An optional keyword must belong to that same website. Agent concurrency limits are enforced.
- `GET /api/content/articles/{id}` returns article content, attached source metadata, quality results, and fact-check records.
- `POST /api/content/articles/{id}/retry` retries a failed job, a queued job waiting over two minutes, or a generation that exceeded the agent timeout plus grace period. A running job cannot be duplicated.
- `PATCH /api/content/articles/{id}` saves an editor revision. Approved articles are immutable; edits clear the quality report and reset previous fact reviews.
- `GET /api/content/articles/{id}/revisions` returns retained article snapshots.
- `POST /api/content/articles/{id}/quality-check` runs deterministic checks for minimum word count, heading structure, title, source attachment, keyword coverage, and SEO metadata. Blocking failures set `NeedsRevision`; warnings are reported but do not alone block the quality gate.
- `PUT /api/content/articles/{id}/fact-checks/{fact_check_id}` records a human review. Marking a claim `Verified` requires a source attached to that article.
- `POST /api/content/articles/{id}/approve` requires a passing quality report and every generated factual claim to be human-verified. Approval does not publish.

Article jobs use the selected agent's exact validated model, existing provider adapter, and Celery worker. Provider/task failures persist as `Failed` with a safe error. Retrieved source text is treated as untrusted context, and model-generated claims remain unverified until a human review is saved.
