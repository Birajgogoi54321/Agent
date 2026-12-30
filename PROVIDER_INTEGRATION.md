# Provider Integration

## Phase 3 status

The API and workspace UI can save tenant-scoped provider settings for Anthropic, Gemini, OpenAI, Groq, OpenRouter, and Mistral. Credentials are Fernet-encrypted before persistence and never returned to the frontend. The user may set a default model ID manually, but it is not verified. Audit events record configuration changes without recording keys.

The API now contains real HTTP adapters for Anthropic Messages, Gemini generateContent, OpenAI, Groq, OpenRouter, and Mistral OpenAI-compatible endpoints. Connection tests call model-list endpoints and cache tenant-scoped model catalogs. Test endpoints and model discovery do not run until a key is configured.

An adapter reports provider outcomes explicitly: connected, failed, invalid key, rate limited, timeout, provider unavailable, or provider error. Usage metadata is recorded when the provider response includes token counts; cost is not estimated without provider-specific source data.

## Credential encryption

Set `CREDENTIAL_ENCRYPTION_KEY` to a generated Fernet key. Never commit it, return it from the API, or log it. Credential writes fail with `503` if the key is missing or malformed. Keep the key stable and back it up via secure secret management; rotation/re-encryption tooling is not implemented yet.

## Adapter contract for Phase 3

Adapters must use documented official provider APIs, return typed results/errors, and surface authentication, rate-limit, timeout, and outage states explicitly. Model routing must respect task capability, user selection, context, cost, rate limits, and availability; fallback must not silently change required capabilities.

Consumer product subscriptions are not evidence of API access. Verify provider-specific API documentation and support before declaring an adapter available.
