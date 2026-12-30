# WordPress Integration

## Status

Phase 9 implements tenant-scoped site connections, authenticated REST API checks, approval-gated draft/scheduled post creation, job history, and explicit retries. Automated REST tests use mocked responses. No live WordPress site or real Application Password was available for end-to-end testing.

## Connect a site

1. Add the website in AGENT OS **SEO Intelligence**.
2. In **WordPress Manager**, select that website and enter its HTTPS WordPress URL, a dedicated username, and a WordPress Application Password.
3. Generate an Application Password in the WordPress user profile. The user must have the capabilities needed to read its own posts and create posts.
4. Save the connection, then test it before publishing.

The backend encrypts the Application Password with the existing credential-encryption key. It is never returned to the browser or written to application logs. Rotate credentials by entering a new Application Password. Disconnecting removes only the saved AGENT OS connection; it does not change WordPress content.

Connections are scoped to the selected website and organization. The URL host must match that website's configured domain, use HTTPS, resolve only to public IP addresses, and must not redirect. Localhost HTTP is permitted only in development/test environments.

## Publishing workflow

An article must be explicitly **Approved**, have a passing persisted quality report, contain a complete title/body/description, and have all recorded fact checks verified. The API rechecks these conditions when the worker runs.

- **Create draft** sends a post with WordPress status `draft`; it is not publicly published.
- **Schedule** sends a post with WordPress status `future` and a timezone-aware future `date_gmt`.
- Each article has one persisted publishing job. Repeating the same request returns that job rather than enqueueing a second one.
- A deterministic slug and private HTML marker allow a retry to recognize a post created before a network interruption. If the slug exists without AGENT OS's marker, the worker fails safely and does not change it.
- Publishing errors and remote post IDs/links are retained with the job. A failed job can be explicitly retried after reconnecting and testing.

The worker uses the existing Celery runtime. WordPress credentials and post bodies are sent only from the backend. No Appwrite Function or browser-side REST request is used.

## API routes

- `GET /api/wordpress/sites`
- `PUT /api/wordpress/sites/{website_id}`
- `POST /api/wordpress/sites/{website_id}/test`
- `DELETE /api/wordpress/sites/{website_id}`
- `POST /api/wordpress/articles/{article_id}/publish`
- `GET /api/wordpress/publishing-jobs`
- `POST /api/wordpress/publishing-jobs/{job_id}/retry`

## Scope and verification limits

This phase creates posts using the WordPress core Posts endpoint and maps the article description to the post excerpt. Category/tag selection, featured media uploads, SEO-plugin-specific metadata, post editing, and deletion are intentionally not implemented. Existing post content is never overwritten.

Backend tests exercise the REST request/response contract, credential secrecy, connection scoping, approval gates, draft/scheduled payloads, idempotent recovery, and queue/worker flow with mocked HTTP responses. Live publishing still requires a user-provided WordPress site, Application Password, and explicit approval to test.

References: [WordPress REST API authentication](https://developer.wordpress.org/rest-api/using-the-rest-api/authentication/) and [Posts endpoint](https://developer.wordpress.org/rest-api/reference/posts/).

