import base64
from io import BytesIO

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app, settings
from app.providers_adapters import (
    CloudflareWorkersAIImageAdapter,
    GeneratedImage,
    OpenAIImageAdapter,
    ProviderAdapterError,
)


@pytest.fixture
def image_client():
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


def configure_openai(client: TestClient, origin: dict[str, str]) -> None:
    response = client.put(
        "/api/providers/openai",
        json={
            "api_key": "test-provider-key",
            "enabled": True,
            "default_model": "gpt-image-2.6-flare",
        },
        headers=origin,
    )
    assert response.status_code == 200


def image_bytes(image_format: str = "PNG") -> bytes:
    image = Image.new("RGB", (40, 20), color=(72, 132, 41))
    output = BytesIO()
    image.save(output, format=image_format)
    return output.getvalue()


def test_openai_image_adapter_parses_image_and_rejects_bad_responses(monkeypatch):
    source_image = image_bytes()
    request = httpx.Request("POST", "https://api.openai.com/v1/images/generations")
    response = httpx.Response(
        200,
        json={
            "model": "gpt-image-2.6-flare",
            "data": [{"b64_json": base64.b64encode(source_image).decode()}],
        },
        request=request,
    )

    class FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def post(self, url, *, headers, json):
            assert url == "https://api.openai.com/v1/images/generations"
            assert headers["Authorization"] == "Bearer test-key"
            assert json["output_format"] == "webp"
            return response

    monkeypatch.setattr("app.providers_adapters.httpx.Client", lambda **_kwargs: FakeClient())
    generated = OpenAIImageAdapter("test-key").generate(
        model_id="gpt-image-2.6-flare",
        prompt="A botanical illustration of a garden.",
        size="1024x1024",
        quality="medium",
        safety_identifier="non-reversible-user-hash",
    )
    assert generated == GeneratedImage(source_image, "gpt-image-2.6-flare")

    bad_response = httpx.Response(
        200,
        json={"data": [{"b64_json": "%%%"}]},
        request=request,
    )
    monkeypatch.setattr(
        "app.providers_adapters.httpx.Client",
        lambda **_kwargs: type("Client", (), {
            "__enter__": lambda self: self,
            "__exit__": lambda self, *_args: None,
            "post": lambda self, *_args, **_kwargs: bad_response,
        })(),
    )
    with pytest.raises(ProviderAdapterError, match="invalid image data"):
        OpenAIImageAdapter("test-key").generate(
            model_id="gpt-image-2.6-flare",
            prompt="A botanical illustration of a garden.",
            size="1024x1024",
            quality="medium",
            safety_identifier="non-reversible-user-hash",
        )


def test_cloudflare_image_adapter_checks_connection_and_parses_generated_image(monkeypatch):
    source_image = image_bytes("JPEG")
    request = httpx.Request("POST", "https://api.cloudflare.com/client/v4/ai/run")
    model_response = httpx.Response(
        200,
        json={"success": True, "result": [{"name": "@cf/black-forest-labs/flux-1-schnell"}]},
        request=httpx.Request("GET", "https://api.cloudflare.com/client/v4/ai/models/search"),
    )
    run_response = httpx.Response(
        200,
        json={"success": True, "result": {"image": base64.b64encode(source_image).decode()}},
        request=request,
    )

    class FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def get(self, url, *, headers, params):
            assert url.endswith("/ai/models/search")
            assert headers["Authorization"] == "Bearer test-cloudflare-token"
            assert params["search"] == "@cf/black-forest-labs/flux-1-schnell"
            return model_response

        def post(self, url, *, headers, json):
            assert url.endswith("/run/@cf/black-forest-labs/flux-1-schnell")
            assert headers["Authorization"] == "Bearer test-cloudflare-token"
            assert json == {"prompt": "A botanical illustration of a garden.", "steps": 8}
            return run_response

    monkeypatch.setattr("app.providers_adapters.httpx.Client", lambda **_kwargs: FakeClient())
    adapter = CloudflareWorkersAIImageAdapter("a" * 32, "test-cloudflare-token")
    adapter.test_connection()
    generated = adapter.generate(
        prompt="A botanical illustration of a garden.",
        quality="high",
    )
    assert generated == GeneratedImage(source_image, "@cf/black-forest-labs/flux-1-schnell")


def test_image_job_generates_private_asset_and_enforces_tenant_scope(
    image_client,
    monkeypatch,
):
    client, test_session = image_client
    monkeypatch.setattr(settings, "credential_encryption_key", SecretStr(Fernet.generate_key().decode()))
    origin = register_user(client, "image-owner@example.com")
    configure_openai(client, origin)

    queued: list[dict] = []
    monkeypatch.setattr(
        "app.image_tasks.generate_image.apply_async",
        lambda **kwargs: queued.append(kwargs),
    )
    queued_response = client.post(
        "/api/images/generations",
        json={
            "prompt": "A botanical illustration of a garden at sunrise.",
            "category": "featured_image",
            "model_id": "gpt-image-2.6-flare",
            "size": "1536x1024",
            "quality": "medium",
            "alt_text": "A garden at sunrise",
        },
        headers=origin,
    )
    assert queued_response.status_code == 202
    job = queued_response.json()
    assert job["status"] == "Queued"
    assert queued[0]["args"] == [job["id"]]

    captured: dict = {}

    class FakeAppwrite:
        bucket_id = "agent_os_media"

        def ensure_user(self, *, email, name):
            assert email == "image-owner@example.com"
            assert name == "image-owner"
            return "owner-cloud-id"

        def upload_file_bytes(self, **kwargs):
            captured.update(kwargs)

        def create_media_metadata(self, **kwargs):
            captured["metadata"] = kwargs

        def delete_file(self, _file_id):
            captured.pop("content", None)

        def delete_media_metadata(self, _asset_id):
            captured.pop("metadata", None)

        def download_file(self, _file_id):
            return captured["content"]

        def update_media_alt_text(self, *, asset_id, owner_user_id, alt_text):
            assert asset_id == captured["metadata"]["asset_id"]
            assert owner_user_id == "owner-cloud-id"
            captured["metadata"]["alt_text"] = alt_text

    monkeypatch.setattr("app.image_tasks.AppwriteService", FakeAppwrite)
    monkeypatch.setattr("app.api.images.AppwriteService", FakeAppwrite)
    monkeypatch.setattr(
        "app.image_tasks.OpenAIImageAdapter.generate",
        lambda _self, **_kwargs: GeneratedImage(image_bytes(), "gpt-image-2.6-flare"),
    )
    monkeypatch.setattr("app.image_tasks.SessionLocal", lambda: test_session())

    from app.image_tasks import generate_image

    result = generate_image.run(job["id"])
    assert result["status"] == "completed"
    assert captured["mime_type"] == "image/webp"
    assert captured["owner_user_id"] == "owner-cloud-id"
    assert captured["metadata"]["alt_text"] == "A garden at sunrise"
    assert Image.open(BytesIO(captured["content"])).format == "WEBP"

    refreshed_job = client.get(f"/api/images/generations/{job['id']}")
    assert refreshed_job.status_code == 200
    assert refreshed_job.json()["status"] == "Completed"
    assets = client.get("/api/images/assets")
    assert assets.status_code == 200
    assert len(assets.json()) == 1
    asset = assets.json()[0]
    downloaded = client.get(asset["image_url"])
    assert downloaded.status_code == 200
    assert downloaded.headers["content-type"] == "image/webp"
    assert downloaded.content == captured["content"]

    updated = client.patch(
        f"/api/images/assets/{asset['id']}",
        json={"alt_text": "Updated garden image description"},
        headers=origin,
    )
    assert updated.status_code == 200
    assert updated.json()["alt_text"] == "Updated garden image description"
    assert captured["metadata"]["alt_text"] == "Updated garden image description"

    second_origin = register_user(client, "other-image-user@example.com")
    assert client.get("/api/images/assets").json() == []
    assert client.get(asset["image_url"]).status_code == 404
    assert client.patch(
        f"/api/images/assets/{asset['id']}",
        json={"alt_text": "Unauthorized edit"},
        headers=second_origin,
    ).status_code == 404


def test_generation_requires_provider_and_marks_queue_failure(image_client, monkeypatch):
    client, _test_session = image_client
    monkeypatch.setattr(settings, "credential_encryption_key", SecretStr(Fernet.generate_key().decode()))
    origin = register_user(client, "queue-owner@example.com")
    payload = {
        "prompt": "A clean editorial image of a spring garden.",
        "category": "featured_image",
    }
    assert client.post("/api/images/generations", json=payload, headers=origin).status_code == 409

    configure_openai(client, origin)

    def fail_queue(**_kwargs):
        raise RuntimeError("queue unavailable")

    monkeypatch.setattr("app.image_tasks.generate_image.apply_async", fail_queue)
    failed = client.post("/api/images/generations", json=payload, headers=origin)
    assert failed.status_code == 503
    jobs = client.get("/api/images/generations")
    assert jobs.status_code == 200
    assert jobs.json()[0]["status"] == "Failed"
    assert jobs.json()[0]["error_type"] == "queue_unavailable"


def test_cloudflare_generation_dispatches_worker_and_saves_private_asset(image_client, monkeypatch):
    client, test_session = image_client
    monkeypatch.setattr(settings, "cloudflare_account_id", "a" * 32)
    monkeypatch.setattr(settings, "cloudflare_api_token", SecretStr("test-cloudflare-token"))
    origin = register_user(client, "cloudflare-image-owner@example.com")

    provider_options = client.get("/api/images/providers")
    assert provider_options.status_code == 200
    assert provider_options.json()[1]["configured"] is True
    assert "test-cloudflare-token" not in provider_options.text

    monkeypatch.setattr(CloudflareWorkersAIImageAdapter, "test_connection", lambda _self: None)
    connection = client.post("/api/images/providers/cloudflare/test", headers=origin)
    assert connection.status_code == 200
    assert connection.json()["connected"] is True
    assert "test-cloudflare-token" not in connection.text

    queued: list[dict] = []
    monkeypatch.setattr(
        "app.image_tasks.generate_image.apply_async",
        lambda **kwargs: queued.append(kwargs),
    )
    response = client.post(
        "/api/images/generations",
        json={
            "prompt": "A botanical illustration of a garden at sunrise.",
            "provider": "cloudflare",
            "category": "featured_image",
            "model_id": "@cf/black-forest-labs/flux-1-schnell",
            "size": "1024x1024",
            "quality": "high",
            "alt_text": "A garden at sunrise",
        },
        headers=origin,
    )
    assert response.status_code == 202
    job = response.json()
    assert job["provider"] == "cloudflare"
    assert queued[0]["args"] == [job["id"]]

    stored: dict = {}

    class FakeAppwrite:
        bucket_id = "agent_os_media"

        def ensure_user(self, *, email, name):
            assert email == "cloudflare-image-owner@example.com"
            assert name == "cloudflare-image-owner"
            return "owner-cloud-id"

        def upload_file_bytes(self, **kwargs):
            stored.update(kwargs)

        def create_media_metadata(self, **kwargs):
            stored["metadata"] = kwargs

        def download_file(self, _file_id):
            return stored["content"]

        def delete_file(self, _file_id):
            stored.pop("content", None)

        def delete_media_metadata(self, _asset_id):
            stored.pop("metadata", None)

    monkeypatch.setattr("app.image_tasks.AppwriteService", FakeAppwrite)
    monkeypatch.setattr("app.api.images.AppwriteService", FakeAppwrite)

    def generate_cloudflare_image(_self, **kwargs):
        stored["quality"] = kwargs["quality"]
        return GeneratedImage(image_bytes("JPEG"), "@cf/black-forest-labs/flux-1-schnell")

    monkeypatch.setattr(
        "app.image_tasks.CloudflareWorkersAIImageAdapter.generate",
        generate_cloudflare_image,
    )
    monkeypatch.setattr("app.image_tasks.SessionLocal", lambda: test_session())

    from app.image_tasks import generate_image

    result = generate_image.run(job["id"])
    assert result["status"] == "completed"
    assert stored["quality"] == "high"
    assert stored["mime_type"] == "image/webp"
    assert stored["metadata"]["owner_user_id"] == "owner-cloud-id"
    assets = client.get("/api/images/assets").json()
    assert len(assets) == 1
    assert assets[0]["provider"] == "cloudflare"
    assert assets[0]["model_id"] == "@cf/black-forest-labs/flux-1-schnell"
    assert client.get(assets[0]["image_url"]).content == stored["content"]

    with test_session() as db:
        from app.models import ImageGenerationJob, MediaAsset

        persisted_job = db.get(ImageGenerationJob, job["id"])
        persisted_asset = db.query(MediaAsset).filter_by(generation_job_id=job["id"]).one()
        assert persisted_job.status == "Completed"
        assert persisted_asset.provider == "cloudflare"
        assert persisted_asset.model_id == "@cf/black-forest-labs/flux-1-schnell"


def test_image_alt_text_patch_is_allowed_by_api_cors(image_client):
    client, _test_session = image_client
    response = client.options(
        "/api/images/assets/1",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "PATCH",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert response.status_code == 200
    assert "PATCH" in response.headers["access-control-allow-methods"]
