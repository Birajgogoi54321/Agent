import hashlib
import logging
from datetime import UTC, datetime
from io import BytesIO

from PIL import Image, UnidentifiedImageError
from sqlalchemy import select

from app.celery_app import celery_app
from app.core.appwrite import AppwriteNotConfigured, AppwriteService, AppwriteUnavailable
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models import AuditLog, ImageGenerationJob, MediaAsset, ProviderConfig, User
from app.providers_adapters import (
    CloudflareWorkersAIImageAdapter,
    OpenAIImageAdapter,
    ProviderAdapterError,
)
from app.security import CredentialEncryptionUnavailable, decrypt_credential

logger = logging.getLogger(__name__)
MAX_IMAGE_PIXELS = 16_000_000
MAX_MEDIA_BYTES = 24 * 1024 * 1024


def optimize_image(source: bytes) -> tuple[bytes, int, int]:
    try:
        image = Image.open(BytesIO(source))
        if image.format not in {"PNG", "WEBP", "JPEG"}:
            raise ValueError("The provider returned an unsupported image format.")
        if image.width * image.height > MAX_IMAGE_PIXELS:
            raise ValueError("The provider returned an image that exceeds the pixel limit.")
        image.load()
    except (Image.DecompressionBombError, UnidentifiedImageError, OSError) as exc:
        raise ValueError("The provider returned invalid image data.") from exc

    width, height = image.size
    prepared = image.convert("RGBA" if "A" in image.getbands() else "RGB")
    output = BytesIO()
    prepared.save(output, format="WEBP", quality=86, method=6)
    optimized = output.getvalue()
    if not optimized or len(optimized) > MAX_MEDIA_BYTES:
        raise ValueError("The optimized image exceeds the media storage limit.")
    return optimized, width, height


def fail_image_job(
    db,
    job: ImageGenerationJob,
    error_type: str,
    message: str,
) -> dict[str, str]:
    db.rollback()
    persisted = db.get(ImageGenerationJob, job.id)
    if persisted is None:
        return {"status": "failed", "error_type": "job_not_found"}
    now = datetime.now(UTC)
    persisted.status = "Failed"
    persisted.error_type = error_type[:64]
    persisted.error_message = message[:500]
    persisted.completed_at = now
    db.commit()
    return {"status": "failed", "error_type": persisted.error_type}


@celery_app.task(name="app.image_tasks.generate_image", acks_late=True)
def generate_image(job_id: int) -> dict[str, str]:
    with SessionLocal() as db:
        job = db.scalar(
            select(ImageGenerationJob)
            .where(ImageGenerationJob.id == job_id)
            .with_for_update()
        )
        if job is None:
            return {"status": "failed", "error_type": "job_not_found"}
        if job.status != "Queued":
            return {"status": job.status.lower()}

        user = db.get(User, job.created_by_user_id) if job.created_by_user_id else None
        provider = None
        cloudflare_settings = None
        if job.provider == "openai":
            provider = db.scalar(
                select(ProviderConfig).where(
                    ProviderConfig.organization_id == job.organization_id,
                    ProviderConfig.provider == "openai",
                )
            )
        elif job.provider == "cloudflare":
            cloudflare_settings = get_settings()

        if user is None:
            return fail_image_job(
                db,
                job,
                "missing_user",
                "The image job owner is unavailable.",
            )
        if job.provider == "openai" and (
            provider is None or not provider.enabled or provider.credential_ciphertext is None
        ):
            return fail_image_job(
                db,
                job,
                "provider_disabled",
                "Enable an OpenAI provider credential before generating images.",
            )
        if job.provider == "cloudflare" and (
            cloudflare_settings is None
            or not cloudflare_settings.cloudflare_account_id
            or not cloudflare_settings.cloudflare_api_token
            or not cloudflare_settings.cloudflare_api_token.get_secret_value()
        ):
            return fail_image_job(
                db,
                job,
                "provider_disabled",
                "Cloudflare Workers AI is not configured on the backend.",
            )
        if job.provider not in {"openai", "cloudflare"}:
            return fail_image_job(
                db,
                job,
                "unsupported_provider",
                "The configured image provider is not supported.",
            )

        job.status = "Generating"
        job.error_type = None
        job.error_message = None
        job.started_at = datetime.now(UTC)
        db.commit()

        uploaded_file_id: str | None = None
        metadata_id: str | None = None
        metadata_created = False
        try:
            if job.provider == "openai":
                api_key = decrypt_credential(provider.credential_ciphertext)
                safety_identifier = hashlib.sha256(
                    f"agent-os-user:{user.id}".encode("utf-8")
                ).hexdigest()
                generated = OpenAIImageAdapter(api_key).generate(
                    model_id=job.model_id,
                    prompt=job.prompt,
                    size=job.size,
                    quality=job.quality,
                    safety_identifier=safety_identifier,
                )
            else:
                generated = CloudflareWorkersAIImageAdapter(
                    cloudflare_settings.cloudflare_account_id,
                    cloudflare_settings.cloudflare_api_token.get_secret_value(),
                ).generate(
                    prompt=job.prompt,
                    quality=job.quality,
                )
            optimized, width, height = optimize_image(generated.data)

            appwrite = AppwriteService()
            appwrite_user_id = appwrite.ensure_user(email=user.email, name=user.email.split("@", 1)[0])
            uploaded_file_id = f"image-{job.id}"
            metadata_id = f"asset-{job.id}"
            asset_name = f"agent-os-image-{job.id}.webp"
            appwrite.upload_file_bytes(
                file_id=uploaded_file_id,
                content=optimized,
                filename=asset_name,
                mime_type="image/webp",
                owner_user_id=appwrite_user_id,
            )
            appwrite.create_media_metadata(
                asset_id=metadata_id,
                owner_user_id=appwrite_user_id,
                organization_id=f"pg-org-{job.organization_id}",
                file_id=uploaded_file_id,
                name=asset_name,
                mime_type="image/webp",
                size_bytes=len(optimized),
                alt_text=job.alt_text,
            )
            metadata_created = True

            asset = MediaAsset(
                organization_id=job.organization_id,
                owner_user_id=user.id,
                generation_job_id=job.id,
                appwrite_asset_id=metadata_id,
                appwrite_file_id=uploaded_file_id,
                bucket_id=appwrite.bucket_id,
                name=asset_name,
                mime_type="image/webp",
                size_bytes=len(optimized),
                width=width,
                height=height,
                category=job.category,
                prompt=job.prompt,
                alt_text=job.alt_text,
                provider=job.provider,
                model_id=generated.model_id,
                attribution=f"AI-generated with {job.provider} {generated.model_id}",
            )
            db.add(asset)
            job.status = "Completed"
            job.error_type = None
            job.error_message = None
            job.completed_at = datetime.now(UTC)
            db.add(
                AuditLog(
                    organization_id=job.organization_id,
                    actor_user_id=user.id,
                    action="image.generated",
                    resource_type="media_asset",
                    resource_id=metadata_id,
                )
            )
            db.commit()
            return {"status": "completed", "job_id": str(job.id)}
        except ProviderAdapterError as exc:
            safe_message = str(exc)
            if "api_key" in locals() and api_key:
                safe_message = safe_message.replace(api_key, "[redacted]")
            return fail_image_job(db, job, exc.kind, safe_message)
        except (AppwriteNotConfigured, AppwriteUnavailable) as exc:
            if uploaded_file_id:
                try:
                    appwrite.delete_file(uploaded_file_id)
                except AppwriteUnavailable:
                    logger.exception("Could not clean up Appwrite file for image job %s", job.id)
            if metadata_id and metadata_created:
                try:
                    appwrite.delete_media_metadata(metadata_id)
                except AppwriteUnavailable:
                    logger.exception("Could not clean up Appwrite metadata for image job %s", job.id)
            return fail_image_job(db, job, "storage_error", str(exc))
        except CredentialEncryptionUnavailable as exc:
            return fail_image_job(db, job, "credential_error", str(exc))
        except ValueError as exc:
            return fail_image_job(db, job, "invalid_image", str(exc))
        except Exception:
            if uploaded_file_id:
                try:
                    appwrite.delete_file(uploaded_file_id)
                except (AppwriteNotConfigured, AppwriteUnavailable):
                    logger.exception("Could not clean up Appwrite file for image job %s", job.id)
            if metadata_id and metadata_created:
                try:
                    appwrite.delete_media_metadata(metadata_id)
                except (AppwriteNotConfigured, AppwriteUnavailable):
                    logger.exception("Could not clean up Appwrite metadata for image job %s", job.id)
            logger.exception("Image generation failed unexpectedly for job %s", job.id)
            return fail_image_job(
                db,
                job,
                "internal_error",
                "Unexpected image generation failure. Check server logs.",
            )
