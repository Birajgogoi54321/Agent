import hashlib
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app, settings
from app.models import ContentArticle, SeoWebsite, User, WordPressConnection
from app.wordpress_integration import (
    WordPressIntegrationError,
    WordPressRESTClient,
    validate_wordpress_base_url,
)

WORDPRESS_SECRET = "wp-app-password-test-secret"


@pytest.fixture
def wordpress_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_get_db():
        with test_session() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client, test_session
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()


def register_user(client: TestClient, email: str) -> dict[str, str]:
    origin = {"Origin": "http://localhost:3000"}
    response = client.post(
        "/api/auth/register",
        json={"email": email, "password": "a-long-correct-horse"},
        headers=origin,
    )
    assert response.status_code == 201
    return origin


def wordpress_response(method: str, url: str, status: int, payload) -> httpx.Response:
    return httpx.Response(
        status,
        json=payload,
        request=httpx.Request(method, url),
    )


def test_wordpress_url_validation_blocks_internal_and_wrong_site_hosts(monkeypatch):
    with pytest.raises(ValueError, match="public IP"):
        validate_wordpress_base_url("https://127.0.0.1/wp", "127.0.0.1")
    with pytest.raises(ValueError, match="match the selected website"):
        validate_wordpress_base_url("https://other.example.test", "garden.example.test")

    monkeypatch.setattr("app.wordpress_integration.public_http_url", lambda _url: True)
    assert validate_wordpress_base_url(
        "https://www.garden.example.test/wp/",
        "garden.example.test",
    ) == "https://www.garden.example.test/wp"
    with pytest.raises(ValueError, match="HTTPS"):
        validate_wordpress_base_url("http://garden.example.test", "garden.example.test")


def test_rest_adapter_schedules_and_recovers_its_own_post_without_overwriting(monkeypatch):
    token = hashlib.sha256(b"agent-os:7:41").hexdigest()
    marker = f"<!-- agent-os-publication:{token} -->"
    calls: list[tuple[str, str, dict | None]] = []
    post_content: dict | None = None

    class FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def request(self, method, url, *, params=None, json=None, headers=None):
            nonlocal post_content
            calls.append((method, url, json))
            if method == "GET" and url.endswith("/posts") and post_content is None:
                return wordpress_response(method, url, 200, [])
            if method == "POST" and url.endswith("/posts"):
                post_content = json
                return wordpress_response(
                    method,
                    url,
                    201,
                    {"id": 91, "link": "https://garden.example.test/queued-post", "status": "future"},
                )
            if method == "GET" and url.endswith("/posts") and post_content is not None:
                return wordpress_response(
                    method,
                    url,
                    200,
                    [{
                        "id": 91,
                        "link": "https://garden.example.test/queued-post",
                        "status": "future",
                        "content": {"raw": post_content["content"]},
                    }],
                )
            raise AssertionError(f"Unexpected WordPress request: {method} {url}")

    monkeypatch.setattr("app.wordpress_integration.httpx.Client", lambda **_kwargs: FakeClient())
    client = WordPressRESTClient(
        "https://garden.example.test",
        "publisher",
        WORDPRESS_SECRET,
    )
    scheduled_at = datetime.now(UTC) + timedelta(days=3)
    created = client.create_or_recover_post(
        organization_id=7,
        article_id=41,
        title="A garden guide",
        markdown_body="# Garden guide\n\n<script>not trusted</script>\n\n**Useful advice.**",
        excerpt="A short verified summary.",
        mode="schedule",
        scheduled_at=scheduled_at,
    )
    assert created.post_id == 91
    assert created.status == "future"
    assert post_content is not None
    assert post_content["status"] == "future"
    assert post_content["date_gmt"] == scheduled_at.replace(microsecond=0).isoformat()
    assert "<h1>Garden guide</h1>" in post_content["content"]
    assert "&lt;script&gt;" in post_content["content"]
    assert marker in post_content["content"]

    recovered = client.create_or_recover_post(
        organization_id=7,
        article_id=41,
        title="A garden guide",
        markdown_body="# Garden guide",
        excerpt="A short verified summary.",
        mode="schedule",
        scheduled_at=scheduled_at,
    )
    assert recovered == created
    assert [call[0] for call in calls].count("POST") == 1


def test_connection_and_approved_article_publish_are_tenant_scoped_and_idempotent(
    wordpress_client,
    monkeypatch,
):
    client, test_session = wordpress_client
    monkeypatch.setattr(settings, "credential_encryption_key", SecretStr(Fernet.generate_key().decode()))
    monkeypatch.setattr("app.wordpress_integration.public_http_url", lambda _url: True)
    origin = register_user(client, "wordpress-owner@example.com")
    website_response = client.post(
        "/api/seo/websites",
        json={
            "name": "Garden Notes",
            "domain": "garden.example.test",
            "niche": "Gardening",
            "country": "US",
            "language": "en",
            "target_audience": "Home gardeners",
        },
        headers=origin,
    )
    assert website_response.status_code == 201
    website_id = website_response.json()["id"]

    wp_calls: list[tuple[str, str, dict | None]] = []
    created_payload: dict | None = None

    class FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def request(self, method, url, *, params=None, json=None, headers=None):
            nonlocal created_payload
            wp_calls.append((method, url, json))
            if method == "GET" and url.endswith("/users/me"):
                return wordpress_response(method, url, 200, {"id": 5, "name": "Publisher"})
            if method == "GET" and url.endswith("/posts"):
                if created_payload is None:
                    return wordpress_response(method, url, 200, [])
                return wordpress_response(method, url, 200, [{
                    "id": 201,
                    "link": "https://garden.example.test/agent-post",
                    "status": "draft",
                    "content": {"raw": created_payload["content"]},
                }])
            if method == "POST" and url.endswith("/posts"):
                created_payload = json
                return wordpress_response(
                    method,
                    url,
                    201,
                    {"id": 201, "link": "https://garden.example.test/agent-post", "status": "draft"},
                )
            raise AssertionError(f"Unexpected WordPress request: {method} {url}")

    monkeypatch.setattr("app.wordpress_integration.httpx.Client", lambda **_kwargs: FakeClient())
    configured = client.put(
        f"/api/wordpress/sites/{website_id}",
        json={
            "base_url": "https://garden.example.test/wp",
            "username": "publisher",
            "application_password": WORDPRESS_SECRET,
        },
        headers=origin,
    )
    assert configured.status_code == 200
    assert WORDPRESS_SECRET not in configured.text
    assert configured.json()["connection_status"] == "untested"
    with test_session() as db:
        connection = db.scalar(select(WordPressConnection).where(WordPressConnection.website_id == website_id))
        assert connection is not None
        assert connection.credential_ciphertext != WORDPRESS_SECRET.encode()

    tested = client.post(f"/api/wordpress/sites/{website_id}/test", headers=origin)
    assert tested.status_code == 200
    assert tested.json()["connection_status"] == "connected"
    assert wp_calls[0][0:2] == ("GET", "https://garden.example.test/wp/wp-json/wp/v2/users/me")

    owner = client.get("/api/auth/me").json()
    with test_session() as db:
        article = ContentArticle(
            organization_id=owner["organization_id"],
            website_id=website_id,
            created_by_user_id=owner["id"],
            working_title="Garden soil",
            brief="Produce a researched garden soil article.",
            target_word_count=500,
            title="A practical garden soil guide",
            seo_title="Garden Soil Guide",
            meta_description="Practical steps for improving garden soil safely and effectively.",
            body_markdown="# Garden soil\n\n**Useful, reviewed advice.**",
            quality_report_json='{"passed": true}',
            status="Approved",
        )
        unapproved = ContentArticle(
            organization_id=owner["organization_id"],
            website_id=website_id,
            created_by_user_id=owner["id"],
            working_title="Unreviewed article",
            brief="This article has not passed the publishing approval gate.",
            target_word_count=500,
            title="Unreviewed article",
            seo_title="Unreviewed",
            meta_description="This draft has not been approved by a person.",
            body_markdown="Unreviewed content.",
            quality_report_json='{"passed": true}',
            status="NeedsReview",
        )
        db.add_all([article, unapproved])
        db.commit()
        db.refresh(article)
        db.refresh(unapproved)
        article_id = article.id
        unapproved_id = unapproved.id

    queued: list[dict] = []
    monkeypatch.setattr(
        "app.wordpress_tasks.publish_to_wordpress.apply_async",
        lambda **kwargs: queued.append(kwargs),
    )
    rejected = client.post(
        f"/api/wordpress/articles/{unapproved_id}/publish",
        json={"mode": "draft"},
        headers=origin,
    )
    assert rejected.status_code == 409
    queued_response = client.post(
        f"/api/wordpress/articles/{article_id}/publish",
        json={"mode": "draft"},
        headers=origin,
    )
    assert queued_response.status_code == 202
    job = queued_response.json()
    assert job["status"] == "Queued"
    assert len(queued) == 1

    monkeypatch.setattr("app.wordpress_tasks.SessionLocal", lambda: test_session())
    from app.wordpress_tasks import publish_to_wordpress

    result = publish_to_wordpress.run(job["id"])
    assert result["status"] == "drafted"
    assert created_payload is not None
    assert created_payload["status"] == "draft"
    assert created_payload["title"] == "A practical garden soil guide"
    assert created_payload["excerpt"] == "Practical steps for improving garden soil safely and effectively."

    completed = client.get("/api/wordpress/publishing-jobs", params={"website_id": website_id})
    assert completed.status_code == 200
    assert completed.json()[0]["status"] == "Drafted"
    duplicate = client.post(
        f"/api/wordpress/articles/{article_id}/publish",
        json={"mode": "draft"},
        headers=origin,
    )
    assert duplicate.status_code == 202
    assert duplicate.json()["id"] == job["id"]
    assert len(queued) == 1

    other_origin = register_user(client, "wordpress-other@example.com")
    assert client.get("/api/wordpress/sites").json() == []
    assert client.get("/api/wordpress/publishing-jobs").json() == []
    assert client.post(
        f"/api/wordpress/articles/{article_id}/publish",
        json={"mode": "draft"},
        headers=other_origin,
    ).status_code == 404


def test_wordpress_connection_rejects_bad_credentials_without_leaking_them(monkeypatch):
    from app.wordpress_integration import WordPressRESTClient

    class UnauthorizedClient:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def request(self, method, url, **_kwargs):
            return wordpress_response(method, url, 401, {"message": "unauthorized"})

    monkeypatch.setattr("app.wordpress_integration.httpx.Client", lambda **_kwargs: UnauthorizedClient())
    with pytest.raises(WordPressIntegrationError, match="rejected the application password"):
        WordPressRESTClient("https://garden.example.test", "publisher", WORDPRESS_SECRET).test_connection()
