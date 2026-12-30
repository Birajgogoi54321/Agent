from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import current_user, require_same_origin
from app.core.appwrite import (
    AppwriteIdentityMismatch,
    AppwriteNotConfigured,
    AppwriteUnavailable,
    AppwriteService,
)
from app.schemas import AppwriteProfileSyncInput, AppwriteStatusOutput

router = APIRouter(prefix="/api/appwrite", tags=["appwrite"])


@router.get("/status", response_model=AppwriteStatusOutput)
def appwrite_status() -> AppwriteStatusOutput:
    result = AppwriteService().status()
    return AppwriteStatusOutput(
        configured=result.configured,
        project_id=result.project_id,
        endpoint=result.endpoint,
        database_id=result.database_id,
        bucket_id=result.bucket_id,
        database_ready=result.database_ready,
        bucket_ready=result.bucket_ready,
        detail=result.detail,
    )


@router.post(
    "/profile-sync",
    dependencies=[Depends(require_same_origin)],
)
def sync_profile(
    payload: AppwriteProfileSyncInput,
    user=Depends(current_user),
) -> dict:
    service = AppwriteService()
    organization_id = f"pg-org-{user.organization_id}"
    display_name = (payload.display_name or user.email.split("@", 1)[0])[:120]
    try:
        appwrite_user_id = service.ensure_user(email=user.email, name=display_name)
        service.upsert_organization(
            appwrite_owner_id=appwrite_user_id,
            organization_id=organization_id,
            name=f"{display_name} workspace",
        )
        service.upsert_profile(
            appwrite_user_id=appwrite_user_id,
            organization_id=organization_id,
            display_name=display_name,
            email=user.email,
        )
        return {
            "synced": True,
            "appwrite_user_id": appwrite_user_id,
            "organization_id": organization_id,
            "email": user.email,
            "display_name": display_name,
            "jwt": service.create_user_jwt(appwrite_user_id),
        }
    except AppwriteIdentityMismatch as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except AppwriteNotConfigured as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except AppwriteUnavailable as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Appwrite operation failed: {exc}",
        ) from exc
