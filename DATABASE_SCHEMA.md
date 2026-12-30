# Database Schema

PostgreSQL tables are managed with Alembic. Migration `0001_auth` creates users and sessions. `0002_tenants_providers` adds organization ownership and provider configuration.

| Table | Ownership and key fields |
| --- | --- |
| `organizations` | Tenant id, workspace name, created timestamp |
| `users` | Unique email, password hash, organization foreign key, created timestamp |
| `user_sessions` | SHA-256 token hash primary key, user foreign key with cascade delete, expiry |
| `user_settings` | One row per user; theme, IANA time zone, locale |
| `provider_configs` | Organization foreign key, provider ID, enabled flag, manual default model ID, encrypted credential bytes, last-four suffix; unique organization/provider pair |
| `audit_logs` | Organization and actor foreign keys, action, resource type/id, timestamp; contains no credential values |
| `ai_models` | Tenant/provider/model catalog entry with context and capability metadata |
| `agents` | Tenant-owned persisted agent definition, status, provider/model selection, and execution limits |
| `agent_tasks` | Tenant/agent-owned execution record, status, exact route, result/error, token usage, and timestamps |
| `agent_memory` | Tenant-owned source-bearing memory record with category, scope, confidence, and expiry |
| `orchestrator_runs` | Tenant-owned bounded orchestration request, limits, status, result, and timestamps |
| `orchestrator_steps` | Dependency-backed run step assigned to a tenant-owned agent, with task link, retry count, and result/error |
| `workflows` | Tenant-owned named workflow and current version |
| `workflow_versions` | Immutable tenant-owned graph snapshot |
| `workflow_executions` | Tenant-owned queued/running/waiting/completed/failed workflow run with Celery task ID |
| `workflow_execution_events` | Ordered execution event for a node or workflow-level state change |
| `seo_websites` | Tenant-owned domain, niche, locale, audience, and website configuration |
| `research_sources` | Timestamped tenant-owned URL source, provenance, confidence, and verification |
| `keyword_records` | Tenant/site/language/country keyword identity and deterministic cluster |
| `keyword_observations` | Historical source-linked search volume, difficulty, CPC, competition, SERP, and trend observations |
| `seo_niche_reports` | Evidence-labelled niche report; profitability is never inferred without evidence |
| `seo_trend_observations` | Verified/predicted/question/seasonal trend record with source evidence |
| `content_articles` | Tenant/site-owned article draft, agent/task link, workflow status, SEO fields, quality report, and errors |
| `content_article_sources` | Article-to-research-source association; API validates that both belong to the same tenant and website scope |
| `content_revisions` | Immutable numbered article snapshots and editor/generation change summaries |
| `content_fact_checks` | Tenant/article claim review, attached evidence source, reviewer, result, note, and timestamp |

Migration 0002 backfills an organization and default settings record for existing Phase 1 users. New accounts are assigned a personal organization during registration. Provider API queries always filter by the authenticated user’s organization. Migration `0007_content_production` adds content tables without migrating or deleting existing PostgreSQL data.

Provider names are constrained to the supported integration list. Provider credentials use Fernet-encrypted bytes; the encryption key is external configuration and must be backed up securely. The key is not stored in PostgreSQL.

Content generation jobs are linked to existing `agent_tasks` and retain provider/model, token, cost, and execution status there. Article data is PostgreSQL-authoritative; Appwrite content mirroring is not enabled. Media, publishing jobs, analytics, notifications, and broader audit policies remain future schema work.
