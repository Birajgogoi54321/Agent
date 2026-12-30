# Security

## Implemented

- Passwords use per-password random salts and scrypt hashes.
- Session tokens are random, HttpOnly, SameSite=Lax cookies; only token hashes are persisted.
- Session expiry, logout revocation, and state-changing request origin checks are enforced.
- Credentialed CORS and state-changing Origin checks use the exact origins in `WEB_ORIGINS`, falling back to `WEB_ORIGIN` when the list is unset.
- Provider data queries are scoped to the authenticated user's organization.
- Provider API credentials are Fernet-encrypted before persistence; key writes fail closed without a valid configured key.
- Provider credentials, passwords, session tokens, and submitted validation inputs are not included in API responses or audit events.
- `.env` files are ignored and `.env.example` contains no secret values.
- Appwrite server keys are backend-only; `NEXT_PUBLIC_*` variables contain no secrets.
- The backend Appwrite key is kept in local `apps/api/.env` with owner-only permissions; Appwrite database and bucket resource checks pass.
- Appwrite profile sync is origin-checked and requires the existing FastAPI authenticated session.
- Content creation validates tenant ownership of its website, agent, keyword, and research sources; articles and revisions remain in PostgreSQL.
- Retrieved research text is treated as untrusted input. Generated claims are not marked verified; human evidence review and passing blocking quality checks gate approval.
- Article approval is not publishing and does not modify a WordPress site.

## Known gaps — do not expose publicly yet

Registration is open to the configured web origin. Rate limiting, email verification, account recovery, membership/invitation flows, RBAC, key rotation, security alerting, production secret delivery, and public-deployment hardening are pending. Appwrite row-level tenant isolation, profile identity binding/idempotency, row write, storage upload, and authenticated realtime are not verified; do not mirror tenant data until those checks pass. A Fernet key loss makes stored provider credentials unrecoverable; a secure backup is required. `APP_SECRET` is reserved for later signed features and is not the provider credential-encryption key.
