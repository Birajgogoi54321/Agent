from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends
from pydantic import field_validator
from sqlalchemy.orm import Session

from app.api.dependencies import current_user, require_same_origin
from app.core.database import get_db
from app.models import User, UserSettings
from app.schemas import SettingsInput, SettingsOutput
from app.security import ensure_user_settings, write_audit

router = APIRouter(prefix="/api/settings", tags=["settings"])


class ValidatedSettingsInput(SettingsInput):
    @field_validator("time_zone")
    @classmethod
    def validate_time_zone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("A valid IANA time zone is required") from exc
        return value


def settings_output(settings: UserSettings) -> SettingsOutput:
    return SettingsOutput(
        theme=settings.theme,
        time_zone=settings.time_zone,
        locale=settings.locale,
        updated_at=settings.updated_at,
    )


@router.get("", response_model=SettingsOutput)
def get_settings(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> SettingsOutput:
    record = ensure_user_settings(db, user)
    db.commit()
    db.refresh(record)
    return settings_output(record)


@router.put(
    "",
    response_model=SettingsOutput,
    dependencies=[Depends(require_same_origin)],
)
def update_settings(
    payload: ValidatedSettingsInput,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> SettingsOutput:
    record = ensure_user_settings(db, user)
    record.theme = payload.theme
    record.time_zone = payload.time_zone
    record.locale = payload.locale
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="settings.updated",
        resource_type="user_settings",
        resource_id=str(user.id),
    )
    db.commit()
    db.refresh(record)
    return settings_output(record)

