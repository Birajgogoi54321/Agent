from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import current_user, require_same_origin
from app.core.database import get_db
from app.models import AIModel, AuditLog, ProviderConfig, User
from app.schemas import AIModelOutput, AuditLogOutput, ProviderConfigInput, ProviderConfigOutput
from app.security import (
    CredentialEncryptionUnavailable,
    decrypt_credential,
    encrypt_credential,
    write_audit,
)
from app.providers_adapters import ProviderAdapterError, create_adapter

ProviderName = Literal["anthropic", "gemini", "openai", "groq", "openrouter", "mistral"]

router = APIRouter(prefix="/api/providers", tags=["providers"])


def provider_output(record: ProviderConfig) -> ProviderConfigOutput:
    has_credential = record.credential_ciphertext is not None
    masked = f"****{record.credential_last_four}" if has_credential else None
    return ProviderConfigOutput(
        provider=record.provider,
        enabled=record.enabled,
        default_model=record.default_model,
        credential_configured=has_credential,
        masked_credential=masked,
        connection_status=record.connection_status if record.connection_status != "untested" else ("untested" if record.enabled else "disabled"),
        model_discovery_available=record.connection_status == "connected",
        connection_status_detail=record.connection_status if record.connection_status != "untested" else ("untested" if record.enabled else "disabled"),
        last_validated_at=record.last_validated_at,
        last_error=record.last_error,
        fallback_provider=record.fallback_provider,
    )


def get_provider_config(db: Session, user: User, provider: str) -> ProviderConfig | None:
    return db.scalar(
        select(ProviderConfig).where(
            ProviderConfig.organization_id == user.organization_id,
            ProviderConfig.provider == provider,
        )
    )


@router.get("", response_model=list[ProviderConfigOutput])
def list_providers(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[ProviderConfigOutput]:
    records = db.scalars(
        select(ProviderConfig)
        .where(ProviderConfig.organization_id == user.organization_id)
        .order_by(ProviderConfig.provider)
    ).all()
    return [provider_output(record) for record in records]


@router.get("/models", response_model=list[AIModelOutput])
def list_models(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[AIModelOutput]:
    rows = db.scalars(
        select(AIModel)
        .where(AIModel.organization_id == user.organization_id)
        .order_by(AIModel.provider, AIModel.model_id)
    ).all()
    return [
        AIModelOutput(
            provider=row.provider,
            model_id=row.model_id,
            display_name=row.display_name,
            context_window=row.context_window,
            supports_tools=row.supports_tools,
            supports_structured_output=row.supports_structured_output,
            discovered_at=row.discovered_at,
        )
        for row in rows
    ]


@router.put(
    "/{provider}",
    response_model=ProviderConfigOutput,
    dependencies=[Depends(require_same_origin)],
)
def configure_provider(
    provider: ProviderName,
    payload: ProviderConfigInput,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> ProviderConfigOutput:
    record = get_provider_config(db, user, provider)
    is_new = record is None
    has_key_input = "api_key" in payload.model_fields_set and payload.api_key is not None
    credential = payload.api_key.get_secret_value().strip() if has_key_input else None
    if has_key_input and not credential:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="API key cannot be empty")

    if record is None:
        record = ProviderConfig(
            organization_id=user.organization_id,
            provider=provider,
            enabled=False,
        )
        db.add(record)

    if payload.enabled is not None:
        record.enabled = payload.enabled
    if "default_model" in payload.model_fields_set:
        record.default_model = payload.default_model.strip() if payload.default_model else None
    if "fallback_provider" in payload.model_fields_set:
        fallback = payload.fallback_provider
        if fallback == provider:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="A provider cannot use itself as fallback",
            )
        record.fallback_provider = fallback
    if record.enabled and credential is None and record.credential_ciphertext is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Add an API key before enabling this provider",
        )
    if credential is not None:
        try:
            record.credential_ciphertext = encrypt_credential(credential)
        except CredentialEncryptionUnavailable as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc
        record.credential_last_four = credential[-4:]
        record.connection_status = "untested"
        record.last_validated_at = None
        record.last_error = None

    db.flush()
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="provider.created" if is_new else "provider.updated",
        resource_type="provider_config",
        resource_id=provider,
    )
    if credential is not None:
        write_audit(
            db,
            organization_id=user.organization_id,
            actor_user_id=user.id,
            action="provider.credential_updated",
            resource_type="provider_config",
            resource_id=provider,
        )
    db.commit()

    db.refresh(record)
    return provider_output(record)


@router.delete(
    "/{provider}/credential",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_same_origin)],
)
def delete_provider_credential(
    provider: ProviderName,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> Response:
    record = get_provider_config(db, user, provider)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider is not configured")
    if record.credential_ciphertext is not None:
        record.credential_ciphertext = None
        record.credential_last_four = None
        record.enabled = False
        record.connection_status = "disabled"
        record.last_error = None
        write_audit(
            db,
            organization_id=user.organization_id,
            actor_user_id=user.id,
            action="provider.credential_deleted",
            resource_type="provider_config",
            resource_id=provider,
        )
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/{provider}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_same_origin)],
)
def delete_provider(
    provider: ProviderName,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> Response:
    record = get_provider_config(db, user, provider)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider is not configured")
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="provider.deleted",
        resource_type="provider_config",
        resource_id=provider,
    )
    db.delete(record)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{provider}/test",
    response_model=ProviderConfigOutput,
    dependencies=[Depends(require_same_origin)],
)
def test_provider_connection(
    provider: ProviderName,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> ProviderConfigOutput:
    record = get_provider_config(db, user, provider)
    if record is None or record.credential_ciphertext is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Configure a provider credential before testing the connection",
        )
    try:
        api_key = decrypt_credential(record.credential_ciphertext)
        models = create_adapter(provider, api_key).test_connection()
    except CredentialEncryptionUnavailable as exc:
        record.connection_status = "failed"
        record.last_error = str(exc)
        db.commit()
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except ProviderAdapterError as exc:
        record.connection_status = "failed"
        record.last_error = exc.kind
        record.last_validated_at = datetime.now(UTC)
        write_audit(
            db,
            organization_id=user.organization_id,
            actor_user_id=user.id,
            action="provider.connection_failed",
            resource_type="provider_config",
            resource_id=provider,
        )
        db.commit()
        status_code = 401 if exc.kind == "invalid_key" else 429 if exc.kind == "rate_limited" else 502
        raise HTTPException(status_code=status_code, detail=exc.message) from exc

    db.execute(
        AIModel.__table__.delete().where(
            AIModel.organization_id == user.organization_id,
            AIModel.provider == provider,
        )
    )
    for model in models:
        db.add(
            AIModel(
                organization_id=user.organization_id,
                provider=provider,
                model_id=model.model_id,
                display_name=model.display_name,
                context_window=model.context_window,
                input_modalities=",".join(model.input_modalities),
                supports_tools=model.supports_tools,
                supports_structured_output=model.supports_structured_output,
            )
        )
    record.connection_status = "connected"
    record.last_error = None
    record.last_validated_at = datetime.now(UTC)
    record.model_catalog_updated_at = record.last_validated_at
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="provider.connection_succeeded",
        resource_type="provider_config",
        resource_id=provider,
    )
    db.commit()
    db.refresh(record)
    return provider_output(record)


@router.get("/audit", response_model=list[AuditLogOutput])
def list_provider_audit(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[AuditLogOutput]:
    entries = db.scalars(
        select(AuditLog)
        .where(
            AuditLog.organization_id == user.organization_id,
            AuditLog.resource_type == "provider_config",
        )
        .order_by(AuditLog.created_at.desc())
        .limit(50)
    ).all()
    return [
        AuditLogOutput(
            id=entry.id,
            action=entry.action,
            resource_id=entry.resource_id,
            created_at=entry.created_at,
        )
        for entry in entries
    ]

