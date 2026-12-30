import logging
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import current_user, require_same_origin
from app.core.appwrite import AppwriteNotConfigured, AppwriteService, AppwriteUnavailable
from app.core.config import get_settings
from app.core.database import get_db
from app.models import AuditLog, ImageGenerationJob, MediaAsset, ProviderConfig, User
from app.providers_adapters import CloudflareWorkersAIImageAdapter, ProviderAdapterError
from app.schemas import (
    CloudflareImageConnectionOutput,
    ImageGenerationInput,
    ImageGenerationJobOutput,
    ImageProviderOption,
    MediaAssetAltTextInput,
    MediaAssetOutput,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/images", tags=["image studio"])
MAX_ACTIVE_IMAGE_JOBS = 2


def image_job_output(db: Session, job: ImageGenerationJob) -> ImageGenerationJobOutput:
    asset_id = db.scalar(
        select(MediaAsset.id).where(
            MediaAsset.generation_job_id == job.id,
            MediaAsset.organization_id == job.organization_id,
        )
    )
    return ImageGenerationJobOutput(
        id=job.id,
        provider=job.provider,
        model_id=job.model_id,
        prompt=job.prompt,
        category=job.category,
        size=job.size,
        quality=job.quality,
        alt_text=job.alt_text,
        status=job.status,
        error_type=job.error_type,
        error_message=job.error_message,
        asset_id=asset_id,
        created_at=job.created_at,
        completed_at=job.completed_at,
    )


def media_asset_output(asset: MediaAsset) -> MediaAssetOutput:
    return MediaAssetOutput(
        id=asset.id,
        name=asset.name,
        prompt=asset.prompt,
        mime_type=asset.mime_type,
        size_bytes=asset.size_bytes,
        width=asset.width,
        height=asset.height,
        category=asset.category,
        alt_text=asset.alt_text,
        provider=asset.provider,
        model_id=asset.model_id,
        attribution=asset.attribution,
        image_url=f"/api/images/assets/{asset.id}/file",
        created_at=asset.created_at,
    )


@router.get("/providers", response_model=list[ImageProviderOption])
def list_image_providers(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[ImageProviderOption]:
    openai = db.scalar(
        select(ProviderConfig).where(
            ProviderConfig.organization_id == user.organization_id,
            ProviderConfig.provider == "openai",
        )
    )
    settings = get_settings()
    return [
        ImageProviderOption(
            provider="openai",
            display_name="OpenAI",
            configured=bool(openai and openai.enabled and openai.credential_ciphertext),
            model_ids=["gpt-image-2.6-flare", "gpt-image-2.6-sunburst"],
        ),
        ImageProviderOption(
            provider="cloudflare",
            display_name="Cloudflare Workers AI",
            configured=bool(
                settings.cloudflare_account_id
                and settings.cloudflare_api_token
                and settings.cloudflare_api_token.get_secret_value()
            ),
            model_ids=[CloudflareWorkersAIImageAdapter.model_id],
        ),
    ]


@router.post(
    "/providers/cloudflare/test",
    response_model=CloudflareImageConnectionOutput,
    dependencies=[Depends(require_same_origin)],
)
def test_cloudflare_image_provider(
    user: User = Depends(current_user),
) -> CloudflareImageConnectionOutput:
    settings = get_settings()
    if not settings.cloudflare_account_id or not settings.cloudflare_api_token:
        raise HTTPException(status_code=409, detail="Cloudflare Workers AI is not configured on the backend.")
    try:
        adapter = CloudflareWorkersAIImageAdapter(
            settings.cloudflare_account_id,
            settings.cloudflare_api_token.get_secret_value(),
        )
        adapter.test_connection()
    except ProviderAdapterError as exc:
        logger.warning("Cloudflare image provider connection test failed: %s", exc.kind)
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return CloudflareImageConnectionOutput(
        connected=True,
        model_id=CloudflareWorkersAIImageAdapter.model_id,
    )


@router.post(
    "/generations",
    response_model=ImageGenerationJobOutput,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_same_origin)],
)
def create_image_generation(
    payload: ImageGenerationInput,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> ImageGenerationJobOutput:
    prompt = payload.prompt.strip()
    if len(prompt) < 12:
        raise HTTPException(status_code=422, detail="Image prompt must contain at least 12 non-space characters.")
    if payload.provider == "openai":
        provider = db.scalar(
            select(ProviderConfig).where(
                ProviderConfig.organization_id == user.organization_id,
                ProviderConfig.provider == "openai",
            )
        )
        if provider is None or not provider.enabled or provider.credential_ciphertext is None:
            raise HTTPException(
                status_code=409,
                detail="Configure and enable an OpenAI API credential before generating images.",
            )
    else:
        settings = get_settings()
        if (
            not settings.cloudflare_account_id
            or not settings.cloudflare_api_token
            or not settings.cloudflare_api_token.get_secret_value()
        ):
            raise HTTPException(
                status_code=409,
                detail="Cloudflare Workers AI is not configured on the backend.",
            )
    active_jobs = db.scalar(
        select(func.count(ImageGenerationJob.id)).where(
            ImageGenerationJob.organization_id == user.organization_id,
            ImageGenerationJob.status.in_(("Queued", "Generating")),
        )
    ) or 0
    if active_jobs >= MAX_ACTIVE_IMAGE_JOBS:
        raise HTTPException(status_code=429, detail="Image generation concurrency limit reached.")

    job = ImageGenerationJob(
        organization_id=user.organization_id,
        created_by_user_id=user.id,
        celery_task_id=uuid4().hex,
        provider=payload.provider,
        model_id=payload.model_id,
        prompt=prompt,
        category=payload.category,
        size=payload.size,
        quality=payload.quality,
        alt_text=payload.alt_text.strip() if payload.alt_text and payload.alt_text.strip() else None,
        status="Queued",
    )
    db.add(job)
    db.flush()
    db.add(
        AuditLog(
            organization_id=user.organization_id,
            actor_user_id=user.id,
            action="image.generation_queued",
            resource_type="image_generation_job",
            resource_id=str(job.id),
        )
    )
    db.commit()
    try:
        from app.image_tasks import generate_image

        generate_image.apply_async(args=[job.id], task_id=job.celery_task_id)
    except Exception as exc:
        logger.exception("Could not enqueue image generation job %s", job.id)
        db.rollback()
        persisted = db.get(ImageGenerationJob, job.id)
        if persisted is not None:
            persisted.status = "Failed"
            persisted.error_type = "queue_unavailable"
            persisted.error_message = "The image job could not be queued. Check the worker and retry."
            persisted.completed_at = datetime.now(UTC)
            db.commit()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The image job could not be queued. Check the worker and retry.",
        ) from exc
    db.refresh(job)
    return image_job_output(db, job)


@router.get("/generations", response_model=list[ImageGenerationJobOutput])
def list_image_generations(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[ImageGenerationJobOutput]:
    jobs = db.scalars(
        select(ImageGenerationJob)
        .where(ImageGenerationJob.organization_id == user.organization_id)
        .order_by(ImageGenerationJob.created_at.desc())
        .limit(50)
    ).all()
    return [image_job_output(db, job) for job in jobs]


@router.get("/generations/{job_id}", response_model=ImageGenerationJobOutput)
def get_image_generation(
    job_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> ImageGenerationJobOutput:
    job = db.scalar(
        select(ImageGenerationJob).where(
            ImageGenerationJob.id == job_id,
            ImageGenerationJob.organization_id == user.organization_id,
        )
    )
    if job is None:
        raise HTTPException(status_code=404, detail="Image generation job not found.")
    return image_job_output(db, job)


@router.get("/assets", response_model=list[MediaAssetOutput])
def list_media_assets(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[MediaAssetOutput]:
    assets = db.scalars(
        select(MediaAsset)
        .where(
            MediaAsset.organization_id == user.organization_id,
            MediaAsset.owner_user_id == user.id,
        )
        .order_by(MediaAsset.created_at.desc())
        .limit(100)
    ).all()
    return [media_asset_output(asset) for asset in assets]


@router.get("/assets/{asset_id}/file")
def download_media_asset(
    asset_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> Response:
    asset = db.scalar(
        select(MediaAsset).where(
            MediaAsset.id == asset_id,
            MediaAsset.organization_id == user.organization_id,
            MediaAsset.owner_user_id == user.id,
        )
    )
    if asset is None:
        raise HTTPException(status_code=404, detail="Media asset not found.")
    try:
        content = AppwriteService().download_file(asset.appwrite_file_id)
    except AppwriteNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AppwriteUnavailable as exc:
        raise HTTPException(status_code=502, detail=f"Appwrite media retrieval failed: {exc}") from exc
    return Response(
        content=content,
        media_type=asset.mime_type,
        headers={
            "Content-Disposition": f'inline; filename="{asset.name}"',
            "Cache-Control": "private, no-store",
        },
    )


@router.patch(
    "/assets/{asset_id}",
    response_model=MediaAssetOutput,
    dependencies=[Depends(require_same_origin)],
)
def update_media_alt_text(
    asset_id: int,
    payload: MediaAssetAltTextInput,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> MediaAssetOutput:
    asset = db.scalar(
        select(MediaAsset).where(
            MediaAsset.id == asset_id,
            MediaAsset.organization_id == user.organization_id,
            MediaAsset.owner_user_id == user.id,
        )
    )
    if asset is None:
        raise HTTPException(status_code=404, detail="Media asset not found.")
    appwrite = AppwriteService()
    try:
        appwrite_user_id = appwrite.ensure_user(email=user.email, name=user.email.split("@", 1)[0])
        appwrite.update_media_alt_text(
            asset_id=asset.appwrite_asset_id,
            owner_user_id=appwrite_user_id,
            alt_text=payload.alt_text.strip() if payload.alt_text and payload.alt_text.strip() else None,
        )
    except AppwriteNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AppwriteUnavailable as exc:
        raise HTTPException(status_code=502, detail=f"Appwrite media update failed: {exc}") from exc
    asset.alt_text = payload.alt_text.strip() if payload.alt_text and payload.alt_text.strip() else None
    db.commit()
    db.refresh(asset)
    return media_asset_output(asset)
