from dataclasses import dataclass
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AIModel, Agent, ProviderConfig


class ModelRoutingError(Exception):
    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind


@dataclass(frozen=True)
class RoutingResult:
    provider: str
    model_id: str


def route_model(
    db: Session,
    *,
    organization_id: int,
    agent: Agent,
    task_type: str = "text",
) -> RoutingResult:
    requested_provider = agent.provider
    requested_model = agent.model_id

    if requested_model:
        provider = requested_provider
        if not provider:
            raise ModelRoutingError(
                "exact_model_requires_provider",
                "An exact model ID requires an explicitly selected provider",
            )
        config = db.scalar(
            select(ProviderConfig).where(
                ProviderConfig.organization_id == organization_id,
                ProviderConfig.provider == provider,
            )
        )
        if config is None or not config.enabled or config.credential_ciphertext is None:
            raise ModelRoutingError("provider_disabled", f"{provider} is not enabled with a credential")
        if config.connection_status != "connected":
            raise ModelRoutingError(
                "provider_not_validated",
                f"{provider} has not completed a successful connection test",
            )
        available = db.scalar(
            select(AIModel.id).where(
                AIModel.organization_id == organization_id,
                AIModel.provider == provider,
                AIModel.model_id == requested_model,
            )
        )
        if available is None:
            raise ModelRoutingError(
                "exact_model_unavailable",
                f"Model '{requested_model}' was not found in the latest {provider} model catalog",
            )
        return RoutingResult(provider=provider, model_id=requested_model)

    if not requested_provider:
        raise ModelRoutingError(
            "no_model_configured",
            "Configure an exact provider and model for this agent",
        )
    config = db.scalar(
        select(ProviderConfig).where(
            ProviderConfig.organization_id == organization_id,
            ProviderConfig.provider == requested_provider,
        )
    )
    if config is None or not config.enabled or config.credential_ciphertext is None:
        fallback = config.fallback_provider if config else None
        if not fallback:
            raise ModelRoutingError("provider_disabled", f"{requested_provider} is not available")
        fallback_config = db.scalar(
            select(ProviderConfig).where(
                ProviderConfig.organization_id == organization_id,
                ProviderConfig.provider == fallback,
            )
        )
        if fallback_config is None or not fallback_config.enabled or fallback_config.connection_status != "connected":
            raise ModelRoutingError("fallback_unavailable", f"Fallback provider '{fallback}' is unavailable")
        fallback_model = fallback_config.default_model
        if not fallback_model:
            raise ModelRoutingError("fallback_model_missing", f"Fallback provider '{fallback}' has no exact model configured")
        return RoutingResult(provider=fallback, model_id=fallback_model)

    if config.connection_status != "connected":
        raise ModelRoutingError(
            "provider_not_validated",
            f"{requested_provider} has not completed a successful connection test",
        )
    if not config.default_model:
        raise ModelRoutingError(
            "provider_model_missing",
            f"{requested_provider} has no exact default model configured",
        )
    available = db.scalar(
        select(AIModel.id).where(
            AIModel.organization_id == organization_id,
            AIModel.provider == requested_provider,
            AIModel.model_id == config.default_model,
        )
    )
    if available is None:
        raise ModelRoutingError(
            "exact_model_unavailable",
            f"Model '{config.default_model}' was not found in the latest {requested_provider} model catalog",
        )
    return RoutingResult(provider=requested_provider, model_id=config.default_model)
