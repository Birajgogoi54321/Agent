import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlsplit, urlunsplit

import httpx
from markdown_it import MarkdownIt

from app.api.seo import public_http_url

class WordPressIntegrationError(Exception):
    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind


class WordPressRemoteConflict(WordPressIntegrationError):
    def __init__(self):
        super().__init__(
            "remote_conflict",
            "A WordPress post already uses the reserved idempotency slug and was not changed.",
        )


@dataclass(frozen=True)
class WordPressPost:
    post_id: int
    url: str
    status: str


def validate_wordpress_base_url(base_url: str, website_domain: str) -> str:
    value = base_url.strip()
    try:
        parsed = urlsplit(value)
        host = parsed.hostname
        _ = parsed.port
    except ValueError as exc:
        raise ValueError("Enter a valid WordPress URL.") from exc
    if (
        parsed.scheme not in {"https", "http"}
        or not host
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Enter a public WordPress URL without credentials, query, or fragment.")

    site_host = urlsplit(f"//{website_domain}").hostname
    if not site_host:
        raise ValueError("The configured website domain is invalid.")
    normalized_host = host.casefold().rstrip(".")
    normalized_site = site_host.casefold().rstrip(".")
    if normalized_host.startswith("www."):
        normalized_host = normalized_host[4:]
    if normalized_site.startswith("www."):
        normalized_site = normalized_site[4:]
    if normalized_host != normalized_site and not normalized_host.endswith(f".{normalized_site}"):
        raise ValueError("WordPress URL host must match the selected website domain.")

    local_http_allowed = False
    if parsed.scheme == "http" and host.casefold() in {"localhost", "127.0.0.1", "::1"}:
        from app.core.config import get_settings

        local_http_allowed = get_settings().environment.casefold() in {"development", "test"}
    if parsed.scheme != "https" and not local_http_allowed:
        raise ValueError("WordPress connections must use HTTPS.")
    if not local_http_allowed and not public_http_url(value):
        raise ValueError("WordPress URL must resolve only to public IP addresses.")

    path = parsed.path.rstrip("/")
    return urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))


class WordPressRESTClient:
    timeout_seconds = 20.0
    markdown = MarkdownIt("commonmark", {"html": False, "linkify": False})

    def __init__(self, base_url: str, username: str, application_password: str):
        self.base_url = base_url.rstrip("/")
        self.username = username
        self.application_password = application_password
        self.api_url = f"{self.base_url}/wp-json/wp/v2"

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        payload: dict | None = None,
    ) -> dict | list:
        try:
            with httpx.Client(
                auth=(self.username, self.application_password),
                timeout=self.timeout_seconds,
                follow_redirects=False,
            ) as client:
                response = client.request(
                    method,
                    f"{self.api_url}/{path.lstrip('/')}",
                    params=params,
                    json=payload,
                    headers={"Accept": "application/json"},
                )
        except httpx.TimeoutException as exc:
            raise WordPressIntegrationError("timeout", "WordPress did not respond before the request timed out.") from exc
        except httpx.HTTPError as exc:
            raise WordPressIntegrationError("connection_error", "Could not connect to the configured WordPress site.") from exc

        if response.status_code == 401:
            raise WordPressIntegrationError("invalid_credentials", "WordPress rejected the application password.")
        if response.status_code == 403:
            raise WordPressIntegrationError("insufficient_permissions", "The WordPress account lacks permission for this action.")
        if response.is_redirect:
            raise WordPressIntegrationError("redirect_blocked", "WordPress redirected the API request; verify the configured site URL.")
        if not response.is_success:
            raise WordPressIntegrationError(
                f"http_{response.status_code}",
                f"WordPress REST API request failed (HTTP {response.status_code}).",
            )
        try:
            result = response.json()
        except ValueError as exc:
            raise WordPressIntegrationError("invalid_response", "WordPress returned an invalid REST API response.") from exc
        if not isinstance(result, (dict, list)):
            raise WordPressIntegrationError("invalid_response", "WordPress returned an unsupported REST API response.")
        return result

    def test_connection(self) -> None:
        user = self._request("GET", "users/me", params={"context": "edit"})
        if not isinstance(user, dict) or not isinstance(user.get("id"), int):
            raise WordPressIntegrationError("invalid_response", "WordPress did not return an authenticated user.")

    def create_or_recover_post(
        self,
        *,
        organization_id: int,
        article_id: int,
        title: str,
        markdown_body: str,
        excerpt: str,
        mode: str,
        scheduled_at: datetime | None,
    ) -> WordPressPost:
        idempotency_token = hashlib.sha256(
            f"agent-os:{organization_id}:{article_id}".encode("utf-8")
        ).hexdigest()
        slug = f"agent-os-{idempotency_token[:32]}"
        marker = f"<!-- agent-os-publication:{idempotency_token} -->"
        existing = self._request(
            "GET",
            "posts",
            params={"slug": slug, "status": "any", "context": "edit"},
        )
        if not isinstance(existing, list):
            raise WordPressIntegrationError("invalid_response", "WordPress returned an invalid post listing.")
        if existing:
            post = existing[0]
            content = post.get("content") if isinstance(post, dict) else None
            raw_content = content.get("raw") if isinstance(content, dict) else None
            if not isinstance(raw_content, str) or marker not in raw_content:
                raise WordPressRemoteConflict()
            return self._post_result(post)

        body = {
            "title": title,
            "content": f"{self.markdown.render(markdown_body)}\n{marker}",
            "excerpt": excerpt,
            "slug": slug,
            "status": "draft" if mode == "draft" else "future",
        }
        if mode == "schedule" and scheduled_at is not None:
            body["date_gmt"] = (
                scheduled_at.astimezone(UTC)
                .replace(microsecond=0)
                .isoformat()
            )
        post = self._request("POST", "posts", payload=body)
        if not isinstance(post, dict):
            raise WordPressIntegrationError("invalid_response", "WordPress returned an invalid created post.")
        return self._post_result(post)

    @staticmethod
    def _post_result(post: dict) -> WordPressPost:
        post_id = post.get("id")
        url = post.get("link")
        status = post.get("status")
        if not isinstance(post_id, int) or not isinstance(url, str) or not isinstance(status, str):
            raise WordPressIntegrationError("invalid_response", "WordPress did not return the created post details.")
        return WordPressPost(post_id=post_id, url=url, status=status)
