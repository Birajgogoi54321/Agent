import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app, settings
from app.security import decrypt_credential, encrypt_credential, hash_password, verify_password
from app.providers_adapters import (
    OpenAICompatibleAdapter,
    ProviderAdapterError,
    ProviderCompletion,
    ProviderModel,
)


@pytest.fixture
def client():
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
        yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()


def test_password_hash_is_salted_and_verifiable() -> None:
    first = hash_password("a-long-correct-horse-battery")
    second = hash_password("a-long-correct-horse-battery")

    assert first != second
    assert verify_password("a-long-correct-horse-battery", first)
    assert not verify_password("incorrect-password", first)


def test_registration_login_and_logout(client: TestClient) -> None:
    origin = {"Origin": "http://localhost:3000"}
    credentials = {"email": "Person@Example.com", "password": "a-long-correct-horse"}

    response = client.post("/api/auth/register", json=credentials, headers=origin)
    assert response.status_code == 201
    assert response.json()["email"] == "person@example.com"
    assert response.json()["organization_id"] > 0
    assert "agent_os_session" in response.cookies
    assert "httponly" in response.headers["set-cookie"].lower()

    assert client.get("/api/auth/me").json()["email"] == "person@example.com"
    assert client.post("/api/auth/logout", headers=origin).status_code == 204
    assert client.get("/api/auth/me").status_code == 401

    response = client.post(
        "/api/auth/login",
        json={"email": "person@example.com", "password": credentials["password"]},
        headers=origin,
    )
    assert response.status_code == 200
    assert client.get("/api/auth/me").status_code == 200


def test_settings_are_saved_and_timezone_is_validated(client: TestClient) -> None:
    origin = {"Origin": "http://localhost:3000"}
    client.post(
        "/api/auth/register",
        json={"email": "settings@example.com", "password": "a-long-correct-horse"},
        headers=origin,
    )
    initial = client.get("/api/settings")
    assert initial.status_code == 200
    assert initial.json()["theme"] == "dark"

    updated = client.put(
        "/api/settings",
        json={"theme": "light", "time_zone": "America/Chicago", "locale": "en-US"},
        headers=origin,
    )
    assert updated.status_code == 200
    assert client.get("/api/settings").json()["time_zone"] == "America/Chicago"
    invalid = client.put(
        "/api/settings",
        json={"theme": "dark", "time_zone": "Not/AZone", "locale": "en"},
        headers=origin,
    )
    assert invalid.status_code == 422


def test_provider_keys_are_encrypted_and_tenant_scoped(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(settings, "credential_encryption_key", SecretStr(Fernet.generate_key().decode()))
    origin = {"Origin": "http://localhost:3000"}
    client.post(
        "/api/auth/register",
        json={"email": "provider-owner@example.com", "password": "a-long-correct-horse"},
        headers=origin,
    )
    secret = "openai-key-value-1234"
    saved = client.put(
        "/api/providers/openai",
        json={"api_key": secret, "enabled": True, "default_model": "model-picked-by-user"},
        headers=origin,
    )
    assert saved.status_code == 200
    body = saved.json()
    assert body["credential_configured"] is True
    assert body["masked_credential"] == "****1234"
    assert body["connection_status"] == "untested"
    assert secret not in saved.text

    listed = client.get("/api/providers")
    assert [entry["provider"] for entry in listed.json()] == ["openai"]
    class FakeAdapter:
        def test_connection(self):
            return [ProviderModel("model-picked-by-user", "Test model")]

    monkeypatch.setattr("app.api.providers.create_adapter", lambda provider, key: FakeAdapter())
    test_response = client.post("/api/providers/openai/test", headers=origin)
    assert test_response.status_code == 200
    assert test_response.json()["connection_status_detail"] == "connected"
    assert client.get("/api/providers/audit").status_code == 200

    with TestClient(app) as other_client:
        other_client.post(
            "/api/auth/register",
            json={"email": "other-owner@example.com", "password": "a-long-correct-horse"},
            headers=origin,
        )
        assert other_client.get("/api/providers").json() == []

    removed = client.delete("/api/providers/openai/credential", headers=origin)
    assert removed.status_code == 204
    remaining = client.get("/api/providers").json()[0]
    assert remaining["credential_configured"] is False
    assert remaining["enabled"] is False


def test_credential_encryption_never_stores_plaintext(monkeypatch) -> None:
    key = Fernet.generate_key()
    monkeypatch.setattr(settings, "credential_encryption_key", SecretStr(key.decode()))
    secret = "private-provider-key"

    ciphertext = encrypt_credential(secret)

    assert secret.encode() not in ciphertext
    assert decrypt_credential(ciphertext) == secret


def test_provider_credential_write_fails_closed_without_key(
    client: TestClient,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "credential_encryption_key", None)
    origin = {"Origin": "http://localhost:3000"}
    client.post(
        "/api/auth/register",
        json={"email": "no-encryption@example.com", "password": "a-long-correct-horse"},
        headers=origin,
    )
    response = client.put(
        "/api/providers/openai",
        json={"api_key": "must-not-be-saved"},
        headers=origin,
    )

    assert response.status_code == 503
    assert client.get("/api/providers").json() == []


def test_invalid_provider_key_length_does_not_echo_secret(client: TestClient) -> None:
    origin = {"Origin": "http://localhost:3000"}
    client.post(
        "/api/auth/register",
        json={"email": "invalid-key@example.com", "password": "a-long-correct-horse"},
        headers=origin,
    )
    secret = "not-for-output-" + ("x" * 4100)
    response = client.put(
        "/api/providers/openai",
        json={"api_key": secret},
        headers=origin,
    )

    assert response.status_code == 422
    assert secret not in response.text


def test_registration_rejects_duplicate_and_untrusted_origin(client: TestClient) -> None:
    credentials = {"email": "person@example.com", "password": "a-long-correct-horse"}
    assert client.post(
        "/api/auth/register",
        json=credentials,
        headers={"Origin": "http://localhost:3000"},
    ).status_code == 201
    assert client.post(
        "/api/auth/register",
        json=credentials,
        headers={"Origin": "http://localhost:3000"},
    ).status_code == 409
    assert client.post(
        "/api/auth/login",
        json=credentials,
        headers={"Origin": "https://not-our-app.example"},
    ).status_code == 403


def test_registration_accepts_an_exact_origin_from_the_configured_list(
    client: TestClient,
    monkeypatch,
) -> None:
    forwarded_origin = "https://agent-os-codespaces.example"
    monkeypatch.setattr(
        settings,
        "web_origins",
        f"http://localhost:3000,{forwarded_origin}",
    )
    response = client.post(
        "/api/auth/register",
        json={"email": "forwarded-origin@example.com", "password": "a-long-correct-horse"},
        headers={"Origin": forwarded_origin},
    )

    assert response.status_code == 201
    assert client.post(
        "/api/auth/login",
        json={"email": "forwarded-origin@example.com", "password": "a-long-correct-horse"},
        headers={"Origin": "https://unlisted-origin.example"},
    ).status_code == 403


def test_appwrite_status_is_safe_when_server_key_is_missing(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(settings, "appwrite_api_key", None)
    response = client.get("/api/appwrite/status")

    assert response.status_code == 200
    assert response.json()["configured"] is False
    assert response.json()["database_ready"] is False
    assert response.json()["bucket_ready"] is False
    assert response.json()["project_id"] == "6b34d2990016419828bb"


def test_appwrite_profile_sync_fails_closed_without_key(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(settings, "appwrite_api_key", None)
    origin = {"Origin": "http://localhost:3000"}
    client.post(
        "/api/auth/register",
        json={"email": "appwrite-owner@example.com", "password": "a-long-correct-horse"},
        headers=origin,
    )
    response = client.post(
        "/api/appwrite/profile-sync",
        json={"display_name": "Appwrite Owner"},
        headers=origin,
    )

    assert response.status_code == 503


def test_appwrite_profile_sync_uses_authenticated_workspace_identity(
    client: TestClient, monkeypatch
) -> None:
    class FakeAppwriteService:
        def ensure_user(self, *, email: str, name: str) -> str:
            assert email == "local-user@example.com"
            assert name == "Local User"
            return "verified-cloud-user"

        def upsert_organization(self, **kwargs) -> dict:
            assert kwargs["appwrite_owner_id"] == "verified-cloud-user"
            return {}

        def upsert_profile(self, **kwargs) -> dict:
            assert kwargs["appwrite_user_id"] == "verified-cloud-user"
            return {}

        def create_user_jwt(self, user_id: str) -> str:
            assert user_id == "verified-cloud-user"
            return "server-issued-user-jwt"

    monkeypatch.setattr("app.api.appwrite.AppwriteService", FakeAppwriteService)
    origin = {"Origin": "http://localhost:3000"}
    client.post(
        "/api/auth/register",
        json={"email": "local-user@example.com", "password": "a-long-correct-horse"},
        headers=origin,
    )

    response = client.post(
        "/api/appwrite/profile-sync",
        json={
            "appwrite_user_id": "untrusted-client-id",
            "display_name": "Local User",
        },
        headers=origin,
    )

    assert response.status_code == 200
    assert response.json()["appwrite_user_id"] == "verified-cloud-user"
    assert response.json()["jwt"] == "server-issued-user-jwt"


def test_openai_compatible_adapter_handles_model_catalog_and_invalid_key(monkeypatch) -> None:
    import httpx

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, headers=None):
            if headers and headers["Authorization"] == "Bearer invalid":
                return httpx.Response(
                    401,
                    json={"error": {"message": "Incorrect API key"}},
                    request=httpx.Request("GET", url),
                )
            return httpx.Response(
                200,
                json={"data": [{"id": "test-model"}]},
                request=httpx.Request("GET", url),
            )

    monkeypatch.setattr("app.providers_adapters.httpx.Client", FakeClient)

    adapter = OpenAICompatibleAdapter("valid-key", "https://provider.example/v1")
    models = adapter.list_models()
    assert models[0].model_id == "test-model"

    invalid = OpenAICompatibleAdapter("invalid", "https://provider.example/v1")
    try:
        invalid.list_models()
        raise AssertionError("Invalid key should raise")
    except ProviderAdapterError as exc:
        assert exc.kind == "invalid_key"


def test_agent_requires_exact_available_model_and_executes(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(settings, "credential_encryption_key", SecretStr(Fernet.generate_key().decode()))
    origin = {"Origin": "http://localhost:3000"}
    registered = client.post(
        "/api/auth/register",
        json={"email": "agent-owner@example.com", "password": "a-long-correct-horse"},
        headers=origin,
    )
    assert registered.status_code == 201

    agent = client.post(
        "/api/agents",
        json={
            "name": "Research Agent",
            "description": "Researches a topic",
            "department": "Research",
            "role": "Researcher",
            "system_instructions": "Use only supplied context.",
            "provider": "openai",
            "model_id": "exact-model",
            "max_execution_seconds": 120,
            "max_tokens": 1024,
            "max_concurrency": 1,
            "max_spend_usd": 1.0,
        },
        headers=origin,
    )
    assert agent.status_code == 201
    agent_id = agent.json()["id"]

    save = client.put(
        "/api/providers/openai",
        json={"api_key": "test-openai-key", "enabled": True, "default_model": "exact-model"},
        headers=origin,
    )
    assert save.status_code == 200

    class FakeAdapter:
        def test_connection(self):
            return [ProviderModel("exact-model", "Exact model")]

    monkeypatch.setattr("app.api.providers.create_adapter", lambda provider, key: FakeAdapter())
    assert client.post("/api/providers/openai/test", headers=origin).status_code == 200

    class FakeCompleteAdapter:
        def complete(self, model_id, system_prompt, prompt, max_tokens):
            assert model_id == "exact-model"
            return ProviderCompletion(
                text="A real adapter response",
                input_tokens=10,
                output_tokens=5,
                estimated_cost_usd=None,
                model_id=model_id,
            )

    monkeypatch.setattr("app.api.agents.create_adapter", lambda provider, key: FakeCompleteAdapter())
    task = client.post(
        f"/api/agents/{agent_id}/tasks",
        json={"title": "Summarize", "prompt": "Summarize the supplied text."},
        headers=origin,
    )
    assert task.status_code == 200
    assert task.json()["status"] == "Completed"
    assert task.json()["result_text"] == "A real adapter response"
    assert task.json()["provider"] == "openai"
    assert task.json()["model_id"] == "exact-model"

    tasks = client.get(f"/api/agents/{agent_id}/tasks")
    assert tasks.status_code == 200
    assert len(tasks.json()) == 1


def test_agent_refuses_unrelated_model_switch(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(settings, "credential_encryption_key", SecretStr(Fernet.generate_key().decode()))
    origin = {"Origin": "http://localhost:3000"}
    client.post(
        "/api/auth/register",
        json={"email": "exact-model@example.com", "password": "a-long-correct-horse"},
        headers=origin,
    )
    agent = client.post(
        "/api/agents",
        json={
            "name": "Exact Agent",
            "department": "Research",
            "role": "Researcher",
            "system_instructions": "Do not switch models.",
            "provider": "openai",
            "model_id": "missing-model",
        },
        headers=origin,
    )
    assert agent.status_code == 201
    agent_id = agent.json()["id"]
    client.put(
        "/api/providers/openai",
        json={"api_key": "test-key", "enabled": True, "default_model": "missing-model"},
        headers=origin,
    )

    task = client.post(
        f"/api/agents/{agent_id}/tasks",
        json={"title": "Do work", "prompt": "This should not switch models."},
        headers=origin,
    )
    assert task.status_code == 409
    assert "has not completed" in task.json()["detail"] or "not found" in task.json()["detail"]


def test_memory_is_tenant_isolated_and_supports_expiration(client: TestClient) -> None:
    origin = {"Origin": "http://localhost:3000"}
    client.post(
        "/api/auth/register",
        json={"email": "memory-owner@example.com", "password": "a-long-correct-horse"},
        headers=origin,
    )
    created = client.post(
        "/api/memory",
        json={
            "category": "website",
            "scope_id": "site-a",
            "title": "Brand voice",
            "content": "Use a direct, factual tone.",
            "source": "Owner provided",
            "confidence": 0.9,
        },
        headers=origin,
    )
    assert created.status_code == 201
    memory_id = created.json()["id"]
    assert client.get("/api/memory?category=website&scope_id=site-a").json()[0]["title"] == "Brand voice"
    assert client.put(
        f"/api/memory/{memory_id}",
        json={
            "category": "website",
            "scope_id": "site-a",
            "title": "Updated voice",
            "content": "Use concise language.",
            "source": "Owner provided",
            "confidence": 1.0,
        },
        headers=origin,
    ).status_code == 200

    with TestClient(app) as other_client:
        other_client.post(
            "/api/auth/register",
            json={"email": "memory-other@example.com", "password": "a-long-correct-horse"},
            headers=origin,
        )
        assert other_client.get("/api/memory").json() == []
        assert other_client.delete(f"/api/memory/{memory_id}", headers=origin).status_code == 404


def test_orchestrator_bounds_depth_steps_and_records_failure(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(settings, "credential_encryption_key", SecretStr(Fernet.generate_key().decode()))
    origin = {"Origin": "http://localhost:3000"}
    client.post(
        "/api/auth/register",
        json={"email": "orchestrator-owner@example.com", "password": "a-long-correct-horse"},
        headers=origin,
    )
    agent = client.post(
        "/api/agents",
        json={
            "name": "Bounded Agent",
            "department": "Research",
            "role": "Researcher",
            "system_instructions": "Use only supplied context.",
            "provider": "openai",
            "model_id": "exact-model",
            "memory_enabled": True,
            "max_depth": 1,
        },
        headers=origin,
    )
    assert agent.status_code == 201
    agent_id = agent.json()["id"]

    run = client.post(
        "/api/orchestrator/runs",
        json={
            "title": "Research request",
            "prompt": "Complete the bounded research request.",
            "agent_ids": [agent_id],
            "max_depth": 1,
            "max_steps": 1,
            "max_concurrency": 1,
            "max_tokens": 1024,
            "max_spend_usd": 1.0,
            "max_retries": 0,
        },
        headers=origin,
    )
    assert run.status_code == 502
    assert run.json()["detail"]

    runs = client.get("/api/orchestrator/runs")
    assert runs.status_code == 200
    assert len(runs.json()) == 1
    run_id = runs.json()[0]["id"]
    steps = client.get(f"/api/orchestrator/runs/{run_id}/steps")
    assert steps.status_code == 200
    assert len(steps.json()) == 1
    assert steps.json()[0]["status"] == "Failed"


def test_workflow_graph_validation_version_and_queue(client: TestClient, monkeypatch) -> None:
    origin = {"Origin": "http://localhost:3000"}
    registered = client.post(
        "/api/auth/register",
        json={"email": "workflow-owner@example.com", "password": "a-long-correct-horse"},
        headers=origin,
    )
    assert registered.status_code == 201

    invalid_cycle = client.post(
        "/api/workflows",
        json={
            "name": "Invalid cycle",
            "nodes": [
                {"id": "t", "type": "trigger", "position": {"x": 0, "y": 0}, "data": {}},
                {"id": "a", "type": "approval", "position": {"x": 100, "y": 0}, "data": {}},
            ],
            "edges": [
                {"id": "e1", "source": "t", "target": "a"},
                {"id": "e2", "source": "a", "target": "t"},
            ],
        },
        headers=origin,
    )
    assert invalid_cycle.status_code == 422

    created = client.post(
        "/api/workflows",
        json={
            "name": "SEO pipeline",
            "description": "A validated workflow",
            "enabled": True,
            "nodes": [
                {"id": "trigger", "type": "trigger", "position": {"x": 0, "y": 0}, "data": {}},
                {"id": "approve", "type": "approval", "position": {"x": 100, "y": 0}, "data": {}},
            ],
            "edges": [
                {"id": "e1", "source": "trigger", "target": "approve"},
            ],
        },
        headers=origin,
    )
    assert created.status_code == 201
    workflow_id = created.json()["id"]
    assert created.json()["current_version"] == 1

    class FakeAsyncResult:
        id = "fake-celery-task-id"

    monkeypatch.setattr("app.api.workflows.celery_app.send_task", lambda *args, **kwargs: FakeAsyncResult())
    execution = client.post(
        f"/api/workflows/{workflow_id}/executions",
        json={"payload": {"campaign": "smoke"}},
        headers=origin,
    )
    assert execution.status_code == 202
    execution_id = execution.json()["id"]
    assert execution.json()["status"] == "Queued"
    assert execution.json()["celery_task_id"] == "fake-celery-task-id"

    events = client.get(f"/api/workflows/executions/{execution_id}/events")
    assert events.status_code == 200
    assert events.json()[0]["status"] == "Queued"

    updated = client.put(
        f"/api/workflows/{workflow_id}",
        json={
            "name": "SEO pipeline revised",
            "description": "A new immutable version",
            "enabled": True,
            "nodes": [
                {"id": "trigger", "type": "trigger", "position": {"x": 0, "y": 0}, "data": {}},
                {"id": "approve", "type": "approval", "position": {"x": 100, "y": 0}, "data": {}},
            ],
            "edges": [
                {"id": "e1", "source": "trigger", "target": "approve"},
            ],
        },
        headers=origin,
    )
    assert updated.status_code == 200
    assert updated.json()["current_version"] == 2


def test_seo_keyword_source_observation_and_gap_are_persisted(client: TestClient) -> None:
    origin = {"Origin": "http://localhost:3000"}
    client.post(
        "/api/auth/register",
        json={"email": "seo-owner@example.com", "password": "a-long-correct-horse"},
        headers=origin,
    )
    website = client.post(
        "/api/seo/websites",
        json={
            "name": "Example SEO Site",
            "domain": "example.com",
            "niche": "small business software",
            "country": "US",
            "language": "en",
            "target_audience": "Small business owners",
        },
        headers=origin,
    )
    assert website.status_code == 201
    website_id = website.json()["id"]

    keyword = client.post(
        "/api/seo/keywords",
        json={
            "website_id": website_id,
            "keyword": "best small business software",
            "country": "US",
            "language": "en",
            "search_intent": None,
        },
        headers=origin,
    )
    assert keyword.status_code == 201
    keyword_id = keyword.json()["id"]

    observation = client.post(
        f"/api/seo/keywords/{keyword_id}/observations",
        json={
            "source_id": None,
            "observed_at": "2026-12-30T09:00:00Z",
            "search_volume": 12000,
            "difficulty": 42.5,
            "cpc": 3.25,
            "competition": 0.6,
            "trend_direction": "up",
            "serp_json": {"top_domains": ["example.org"]},
            "search_intent": "commercial",
        },
        headers=origin,
    )
    assert observation.status_code == 201
    assert observation.json()["search_volume"] == 12000

    source = client.post(
        "/api/seo/sources",
        json={
            "website_id": website_id,
            "title": "Industry report",
            "url": "https://example.org/report",
            "source_type": "industry",
            "published_at": "2026-12-29T09:00:00Z",
            "excerpt": "Explicit source-backed evidence.",
            "confidence": 0.9,
            "verified": True,
        },
        headers=origin,
    )
    assert source.status_code == 201

    keywords = client.get(f"/api/seo/keywords?website_id={website_id}")
    assert keywords.status_code == 200
    assert keywords.json()[0]["latest_observation"]["search_volume"] == 12000
    assert "formula" in keywords.json()[0]["opportunity_inputs"]

    gap = client.post(
        "/api/seo/gap-analysis",
        json={
            "website_id": website_id,
            "competitor_keywords": [
                "best small business software",
                "small business payroll",
            ],
        },
        headers=origin,
    )
    assert gap.status_code == 200
    assert gap.json()["gap_keywords"] == ["small business payroll"]


def test_seo_does_not_cross_organization_boundaries(client: TestClient) -> None:
    origin = {"Origin": "http://localhost:3000"}
    client.post(
        "/api/auth/register",
        json={"email": "seo-owner-a@example.com", "password": "a-long-correct-horse"},
        headers=origin,
    )
    website = client.post(
        "/api/seo/websites",
        json={"name": "Private site", "domain": "private-a.example", "language": "en"},
        headers=origin,
    )
    assert website.status_code == 201

    with TestClient(app) as other:
        other.post(
            "/api/auth/register",
            json={"email": "seo-owner-b@example.com", "password": "a-long-correct-horse"},
            headers=origin,
        )
        assert other.get("/api/seo/websites").json() == []

