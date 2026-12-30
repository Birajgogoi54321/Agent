# AGENT OS

AGENT OS is a modular platform for configuring and coordinating AI agents and business workflows. **Phase 9: WordPress integration is implemented; live-site verification is pending.** The workspace includes provider adapters, bounded agents, structured memory, Celery workflows, source-backed SEO research, content review, Image Studio (OpenAI and Cloudflare Workers AI adapters), and approval-gated WordPress draft/scheduled publishing. Cloudflare's live model-catalog connectivity passed; a real image-generation/worker/storage round-trip is pending an existing user account in the configured PostgreSQL database. Live WordPress verification, analytics, and the 3D office also remain pending.

Appwrite Cloud project `6b34d2990016419828bb` is linked locally. Real database, profile-sync, storage, Realtime, media metadata, and owner-isolation checks have passed. PostgreSQL remains the source of truth for application data and execution-critical records.

## Implemented foundation

- Next.js dashboard shell with responsive navigation and dark/light theme.
- FastAPI backend health, registration/login/logout, user preferences, and provider configuration APIs.
- Opaque server-side sessions in PostgreSQL; passwords are salted and hashed with scrypt.
- Organization-scoped provider records; API credentials are encrypted before persistence.
- Operational metrics are explicitly unavailable until backed by later-phase domain APIs.

## Requirements

- Node.js 20.9 or newer and npm.
- Python 3.12 or newer.
- Docker with Compose, or an available PostgreSQL service.

## Local development

1. Start PostgreSQL and Redis:

   ```sh
   docker compose up -d postgres redis
   ```

2. Set up and start the API:

   ```sh
   cd apps/api
   python -m venv .venv
   . .venv/bin/activate
   pip install -e '.[test]'
   cp .env.example .env  # first setup only; do not overwrite an existing .env
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   alembic upgrade head
   uvicorn app.main:app --reload --port 8000
   ```

3. In another API terminal, start the Redis/Celery worker for workflows, content, image, and WordPress jobs:

   ```sh
   cd apps/api
   . .venv/bin/activate
   celery -A app.celery_app.celery_app worker --loglevel=info
   ```

4. In a separate terminal, start the web app:

   ```sh
   cd apps/web
   npm install
   npm run dev
   ```

5. Open <http://localhost:3000>. Browser API calls use the same-origin Next.js proxy, which forwards to `AGENT_OS_API_URL` (defaults to `http://127.0.0.1:8000`). Set `AGENT_OS_BACKEND_WEB_ORIGIN` to the same value as the API's `WEB_ORIGIN` if you customize it. For Codespaces or another forwarded-host environment, keep `NEXT_PUBLIC_API_URL` unset so the browser does not try to reach its own `localhost:8000`.

## Content Studio

Select a configured agent, website, saved research source excerpts, and optional keyword to queue an article. Generation runs through the agent's exact, validated provider/model in Celery and saves to PostgreSQL. The generated draft is not considered fact-checked: a human must review generated claims against attached sources, run quality checks, and approve it. Approval alone does not publish; use WordPress Manager to explicitly create a draft or schedule the approved article.

## Image Studio

Image Studio supports OpenAI (organization-configured) and Cloudflare Workers AI (backend environment-configured). For Cloudflare, set `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` in `apps/api/.env`, then restart the API and Celery worker. The configured model is `@cf/black-forest-labs/flux-1-schnell`; it uses native square output and the UI's low/medium/high inference setting maps to 2/4/8 steps. Credentials never go to the browser. See [IMAGE_STUDIO.md](./IMAGE_STUDIO.md) for provider behavior and verification status.

## WordPress Manager

Connect an existing SEO website using its HTTPS WordPress URL, username, and a WordPress Application Password. Credentials are encrypted by the backend. Test the connection before selecting an approved article to create a WordPress draft or schedule a future post. Existing WordPress posts are not updated or deleted. See [WORDPRESS_INTEGRATION.md](./WORDPRESS_INTEGRATION.md) for setup, limits, and live-verification status.

Copy the generated key into `CREDENTIAL_ENCRYPTION_KEY` in `apps/api/.env` before saving provider credentials. If the file already has a key, keep it; replacing it without re-encrypting stored values makes existing provider keys unrecoverable. The Compose database password is for local development only. Back up the credential-encryption key using a secure secret manager. Configure production keys and `COOKIE_SECURE=true` outside the repository. Do not expose `.env` files or commit credentials.

## Checks

```sh
cd apps/api && pytest
cd apps/web && npm run lint && npm run build
```

See [ARCHITECTURE.md](./ARCHITECTURE.md) and [DEVELOPMENT_ROADMAP.md](./DEVELOPMENT_ROADMAP.md) for boundaries and phase sequencing.

