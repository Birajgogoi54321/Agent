# Appwrite Integration

## Project verification

- Project name: `AGENT OS`
- Project ID: `6b34d2990016419828bb`
- Region: `sgp`
- Endpoint: `https://sgp.cloud.appwrite.io/v1`
- Local CLI config: `appwrite.config.json`
- Web platforms: `local-agent-os` for `localhost`; `agent-os-codespaces` for the exact active Codespaces hostname `zany-garbanzo-v6x76w75j96pc5rg-3000.app.github.dev`
- Database: `agent_os_cloud`
- Media bucket: `agent_os_media`

The CLI is logged in and the project, database, bucket, and tables were listed successfully. Public Appwrite cloud connectivity was verified at `/v1/health/version`.

## Resource inventory

Appwrite database `agent_os_cloud` contains:

- `profiles`
- `organizations`
- `agents`
- `tasks`
- `workflows`
- `notifications`
- `media_assets`

Bucket `agent_os_media` is encrypted, uses antivirus scanning, gzip compression, image transformations, file security, and allows media/document formats needed by the product.

No PostgreSQL rows were migrated or deleted. The existing PostgreSQL database remains the source of truth for execution-critical application state.

## Security and architecture

AGENT OS authenticates users through its existing FastAPI session. The backend resolves or provisions the corresponding Appwrite user by the authenticated account email, synchronizes profile/workspace metadata, and issues a short-lived Appwrite user JWT for browser Realtime. The browser uses the official Appwrite Web SDK with that user JWT; it never receives the Appwrite server API key or user password. Profile and organization rows are owner-readable and backend-writable. Storage files receive owner-specific read/delete permissions.

The Appwrite tables have row security enabled and no broad table-level grants. The media bucket has file security enabled and no broad bucket-level grants. PostgreSQL remains the source of truth for execution-critical state; Appwrite is used for the verified user/profile, metadata, media, and Realtime bridge. AI provider credentials and agent execution stay in FastAPI/Celery/Redis/PostgreSQL and do not move into Appwrite Functions or browser code.

Set these backend environment variables:

```text
APPWRITE_ENDPOINT=https://sgp.cloud.appwrite.io/v1
APPWRITE_PROJECT_ID=6b34d2990016419828bb
APPWRITE_API_KEY=<server-key-from-console>
APPWRITE_DATABASE_ID=agent_os_cloud
APPWRITE_MEDIA_BUCKET_ID=agent_os_media
```

Set these browser variables in `apps/web/.env.local`:

```text
NEXT_PUBLIC_APPWRITE_ENDPOINT=https://sgp.cloud.appwrite.io/v1
NEXT_PUBLIC_APPWRITE_PROJECT_ID=6b34d2990016419828bb
NEXT_PUBLIC_APPWRITE_DATABASE_ID=agent_os_cloud
```

Create a standard server API key in the Appwrite Console under **Overview / Integrations / API keys**. Grant only the scopes required for the enabled bridge, preferably separate keys for database/storage/users when deployed:

- Database operations: `databases.read/write`, `tables.read/write`, `columns.read/write`, `rows.read/write`
- User/profile operations: `users.read/write`
- Storage: `buckets.read/write`, `files.read/write`
- Messaging only if providers/topics are used: `messaging.read/write`

Never place `APPWRITE_API_KEY` in `NEXT_PUBLIC_*`, commit it, log it, or send it to browser code.

## Current verification status

Verified against the live Agent OS Cloud project using disposable users and records:

- Backend server SDK successfully read the configured database and bucket.
- Real database writes/reads succeeded for profiles, organizations, and a notification row.
- Authenticated FastAPI profile sync provisioned/resolved users and synchronized organization/profile rows; repeating sync preserved IDs and updated safely.
- Real Appwrite user JWTs were validated by the Account API and used for row/file permissions and Realtime.
- Real PNG upload and backend plus owner-authenticated download returned identical bytes.
- A disposable Phase 8 media record was written to and read back from `media_assets`; its file was uploaded and downloaded byte-for-byte from `agent_os_media`. The temporary row, file, and user were removed afterward.
- A second authenticated user could not read the first user's profile/organization rows or download the first user's media.
- A real owner-readable notification row triggered an authenticated Realtime event.
- All seven tables retain row security with zero table-level grants; bucket file security remains enabled.
- Temporary users, rows, and files were removed after verification; all seven tables and the bucket were empty afterward.
- Backend tests, frontend lint, and production build passed after the bridge changes.

The Cloud project's email/password method is enabled and its existing `local-agent-os` localhost platform is registered. A direct guest `Account.createEmailPasswordSession` request returned `general_unauthorized_scope` (`guests` missing `account`), so the application does not depend on direct browser credential login. Instead, it uses the already authenticated FastAPI session to provision/resolve the Appwrite account and mint a short-lived, user-scoped JWT on the backend. The server API key remains backend-only. This direct guest-login behavior remains a project-level limitation and should be investigated separately if direct Appwrite sign-in is later required.

The current Codespaces forwarded web hostname is separately registered as the exact `agent-os-codespaces` platform. It is not a wildcard; update the platform if the Codespace hostname changes. The Next.js proxy permits the request's actual same-origin host plus the exact hostname derived from `CODESPACE_NAME` and `GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN`, then forwards to FastAPI using its configured `WEB_ORIGIN`. This keeps the backend origin check and credentialed CORS allow-list narrow.

Messaging/topic delivery was not part of the required verification and remains untested. No PostgreSQL data was migrated, deleted, or replaced.

Phase 8 Image Studio uses these verified Appwrite media APIs for real provider outputs. The OpenAI generation path itself is not part of the Appwrite Cloud check; it requires an enabled OpenAI API credential and model access, and no live generation has been claimed.

Keep the server key only in the ignored backend `apps/api/.env` file with owner-only permissions. Do not copy it into this document, `.env.example`, frontend variables, or chat.
