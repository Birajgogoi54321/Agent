# Image Studio

## Provider setup

Image generation is dispatched to the existing Celery worker. OpenAI remains available when an organization has an enabled OpenAI credential. Cloudflare Workers AI is configured once for the backend with:

```dotenv
CLOUDFLARE_ACCOUNT_ID=
CLOUDFLARE_API_TOKEN=
```

Set these values in `apps/api/.env` and restart both the API and worker. Never put either value in frontend configuration or source control. The API returns provider readiness only, not credential values.

Cloudflare currently uses `@cf/black-forest-labs/flux-1-schnell`. The provider uses the model's native square output, accepts prompts up to 2048 characters, and receives 2, 4, or 8 inference steps for the UI's low, medium, or high setting. The connection test reads Cloudflare's model catalog; a successful test does not by itself prove image-run permission.

## Request and persistence flow

1. The authenticated Image Studio client selects OpenAI or Cloudflare.
2. `POST /api/images/generations` validates the provider/model combination and queues a tenant-owned PostgreSQL job.
3. The Celery worker calls the selected provider, validates image data, optimizes it to WebP, uploads the file and metadata to Appwrite, and saves the media-asset record in PostgreSQL.
4. Provider, worker, or storage failures are recorded on the job; no placeholder asset is produced.

The Cloudflare account token is read only by backend settings and the worker. Per-organization OpenAI credentials continue to be encrypted in PostgreSQL. Existing PostgreSQL data is not migrated or replaced by this integration.

## Verification status

- Backend settings loaded both Cloudflare environment variables; only configured/not-configured booleans were printed.
- Live Cloudflare model-catalog connectivity succeeded.
- PostgreSQL and Redis connections succeeded. Appwrite reported its configured database and media bucket ready.
- Backend suite: 33 passed. Frontend lint and production build passed. Adapter, API, and worker dispatch tests use mocked provider/storage responses.
- No live Cloudflare image has been generated or uploaded yet. The configured PostgreSQL database had no user accounts, and the user requested waiting until they register one rather than creating persistent test ownership records. The actual Celery execution, Cloudflare image response, Appwrite upload, and PostgreSQL asset row therefore remain unverified.

Once an account exists, submit exactly one harmless test prompt in Image Studio and verify the completed job, Appwrite file retrieval, and matching `media_assets` row before reporting the live round-trip as complete.
