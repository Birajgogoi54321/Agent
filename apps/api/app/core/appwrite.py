import secrets
from dataclasses import dataclass
import mimetypes
from pathlib import Path

from appwrite.client import Client
from appwrite.exception import AppwriteException
from appwrite.id import ID
from appwrite.input_file import InputFile
from appwrite.permission import Permission
from appwrite.query import Query
from appwrite.role import Role
from appwrite.services.storage import Storage
from appwrite.services.tables_db import TablesDB
from appwrite.services.users import Users

from app.core.config import get_settings


class AppwriteNotConfigured(Exception):
    pass


class AppwriteUnavailable(Exception):
    pass


class AppwriteIdentityMismatch(Exception):
    pass


@dataclass(frozen=True)
class AppwriteStatus:
    configured: bool
    project_id: str
    endpoint: str
    database_id: str
    bucket_id: str
    database_ready: bool
    bucket_ready: bool
    detail: str


class AppwriteService:
    def __init__(self) -> None:
        settings = get_settings()
        self.project_id = settings.appwrite_project_id
        self.endpoint = settings.appwrite_endpoint
        self.database_id = settings.appwrite_database_id
        self.bucket_id = settings.appwrite_media_bucket_id
        self.api_key = settings.appwrite_api_key

        self.client = Client()
        self.client.set_endpoint(self.endpoint)
        self.client.set_project(self.project_id)
        if self.api_key:
            self.client.set_key(self.api_key.get_secret_value())

        self.tables = TablesDB(self.client)
        self.storage = Storage(self.client)
        self.users = Users(self.client)

    @property
    def configured(self) -> bool:
        return self.api_key is not None

    def require_server_key(self) -> None:
        if not self.configured:
            raise AppwriteNotConfigured(
                "Appwrite server API key is not configured. Set APPWRITE_API_KEY in the backend environment."
            )

    def status(self) -> AppwriteStatus:
        if not self.configured:
            return AppwriteStatus(
                configured=False,
                project_id=self.project_id,
                endpoint=self.endpoint,
                database_id=self.database_id,
                bucket_id=self.bucket_id,
                database_ready=False,
                bucket_ready=False,
                detail="Server API key not configured",
            )
        database_ready = False
        bucket_ready = False
        detail = "Connected"
        try:
            self.tables.get(database_id=self.database_id)
            database_ready = True
        except AppwriteException as exc:
            detail = f"Database check failed: {exc.message}"
        try:
            self.storage.get_bucket(bucket_id=self.bucket_id)
            bucket_ready = True
        except AppwriteException as exc:
            if detail == "Connected":
                detail = f"Bucket check failed: {exc.message}"
            else:
                detail = f"{detail}; bucket check failed: {exc.message}"
        return AppwriteStatus(
            configured=True,
            project_id=self.project_id,
            endpoint=self.endpoint,
            database_id=self.database_id,
            bucket_id=self.bucket_id,
            database_ready=database_ready,
            bucket_ready=bucket_ready,
            detail=detail,
        )

    def ensure_user(self, *, email: str, name: str) -> str:
        self.require_server_key()

        def find_existing() -> str | None:
            try:
                response = self.users.list(
                    queries=[Query.equal("email", [email])],
                    total=False,
                    model_type=dict,
                ).to_dict()
            except AppwriteException as exc:
                raise AppwriteUnavailable(exc.message) from exc
            matches = response.get("users", [])
            if len(matches) > 1:
                raise AppwriteIdentityMismatch("More than one Appwrite account matches this email")
            if not matches:
                return None
            account = matches[0]
            if str(account.get("email", "")).casefold() != email.casefold():
                raise AppwriteIdentityMismatch("Appwrite account email does not match the workspace user")
            return str(account["$id"])

        existing_id = find_existing()
        if existing_id:
            return existing_id
        try:
            account = self.users.create(
                user_id=ID.unique(),
                email=email,
                password=secrets.token_urlsafe(48),
                name=name,
                model_type=dict,
            ).to_dict()
            return str(account["$id"])
        except AppwriteException as exc:
            if getattr(exc, "code", None) == 409:
                existing_id = find_existing()
                if existing_id:
                    return existing_id
            raise AppwriteUnavailable(exc.message) from exc

    def create_user_jwt(self, user_id: str) -> str:
        self.require_server_key()
        try:
            token = self.users.create_jwt(user_id=user_id, duration=3600).to_dict()
            jwt = token.get("jwt")
            if not isinstance(jwt, str) or not jwt:
                raise AppwriteUnavailable("Appwrite returned an empty user token")
            return jwt
        except AppwriteException as exc:
            raise AppwriteUnavailable(exc.message) from exc

    def _upsert_user_row(
        self,
        *,
        table_id: str,
        row_id: str,
        identity_field: str,
        identity_value: str,
        data: dict,
        owner_user_id: str,
    ) -> dict:
        self.require_server_key()
        permissions = [
            Permission.read(Role.user(owner_user_id)),
        ]
        try:
            current = self.tables.get_row(
                database_id=self.database_id,
                table_id=table_id,
                row_id=row_id,
                model_type=dict,
            ).to_dict()
        except AppwriteException as exc:
            if getattr(exc, "code", None) != 404:
                raise AppwriteUnavailable(exc.message) from exc
            try:
                row = self.tables.create_row(
                    database_id=self.database_id,
                    table_id=table_id,
                    row_id=row_id,
                    data=data,
                    permissions=permissions,
                    model_type=dict,
                ).to_dict()
                return row
            except AppwriteException as create_exc:
                if getattr(create_exc, "code", None) != 409:
                    raise AppwriteUnavailable(create_exc.message) from create_exc
                try:
                    current = self.tables.get_row(
                        database_id=self.database_id,
                        table_id=table_id,
                        row_id=row_id,
                        model_type=dict,
                    ).to_dict()
                except AppwriteException as get_exc:
                    raise AppwriteUnavailable(get_exc.message) from get_exc
        row_data = current.get("data")
        if not isinstance(row_data, dict) or row_data.get(identity_field) != identity_value:
            raise AppwriteIdentityMismatch("Appwrite row is owned by a different user")
        try:
            row = self.tables.update_row(
                database_id=self.database_id,
                table_id=table_id,
                row_id=row_id,
                data=data,
                permissions=permissions,
                model_type=dict,
            ).to_dict()
            return row
        except AppwriteException as exc:
            raise AppwriteUnavailable(exc.message) from exc

    def upsert_profile(
        self,
        *,
        appwrite_user_id: str,
        organization_id: str,
        display_name: str,
        email: str,
    ) -> dict:
        return self._upsert_user_row(
            table_id="profiles",
            row_id=appwrite_user_id,
            identity_field="userId",
            identity_value=appwrite_user_id,
            data={
                "userId": appwrite_user_id,
                "organizationId": organization_id,
                "displayName": display_name,
                "email": email,
            },
            owner_user_id=appwrite_user_id,
        )

    def upsert_organization(
        self,
        *,
        appwrite_owner_id: str,
        organization_id: str,
        name: str,
    ) -> dict:
        return self._upsert_user_row(
            table_id="organizations",
            row_id=organization_id,
            identity_field="ownerUserId",
            identity_value=appwrite_owner_id,
            data={
                "organizationId": organization_id,
                "ownerUserId": appwrite_owner_id,
                "name": name,
            },
            owner_user_id=appwrite_owner_id,
        )

    def upload_file(self, *, file_id: str, path: str | Path, owner_user_id: str) -> dict:
        path = Path(path)
        return self.upload_file_bytes(
            file_id=file_id,
            content=path.read_bytes(),
            filename=path.name,
            mime_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream",
            owner_user_id=owner_user_id,
        )

    def upload_file_bytes(
        self,
        *,
        file_id: str,
        content: bytes,
        filename: str,
        mime_type: str,
        owner_user_id: str,
    ) -> dict:
        self.require_server_key()
        permissions = [
            Permission.read(Role.user(owner_user_id)),
            Permission.delete(Role.user(owner_user_id)),
        ]
        try:
            file = self.storage.create_file(
                bucket_id=self.bucket_id,
                file_id=file_id,
                file=InputFile.from_bytes(content, filename, mime_type),
                permissions=permissions,
            ).to_dict()
            return file
        except AppwriteException as exc:
            raise AppwriteUnavailable(exc.message) from exc

    def create_media_metadata(
        self,
        *,
        asset_id: str,
        owner_user_id: str,
        organization_id: str,
        file_id: str,
        name: str,
        mime_type: str,
        size_bytes: int,
        alt_text: str | None,
    ) -> dict:
        self.require_server_key()
        try:
            row = self.tables.create_row(
                database_id=self.database_id,
                table_id="media_assets",
                row_id=asset_id,
                data={
                    "organizationId": organization_id,
                    "bucketId": self.bucket_id,
                    "fileId": file_id,
                    "name": name,
                    "mimeType": mime_type,
                    "size": size_bytes,
                    "altText": alt_text or "",
                },
                permissions=[Permission.read(Role.user(owner_user_id))],
                model_type=dict,
            ).to_dict()
            return row
        except AppwriteException as exc:
            raise AppwriteUnavailable(exc.message) from exc

    def update_media_alt_text(self, *, asset_id: str, owner_user_id: str, alt_text: str | None) -> None:
        self.require_server_key()
        try:
            self.tables.update_row(
                database_id=self.database_id,
                table_id="media_assets",
                row_id=asset_id,
                data={"altText": alt_text or ""},
                permissions=[Permission.read(Role.user(owner_user_id))],
                model_type=dict,
            )
        except AppwriteException as exc:
            raise AppwriteUnavailable(exc.message) from exc

    def delete_media_metadata(self, asset_id: str) -> None:
        self.require_server_key()
        try:
            self.tables.delete_row(
                database_id=self.database_id,
                table_id="media_assets",
                row_id=asset_id,
            )
        except AppwriteException as exc:
            raise AppwriteUnavailable(exc.message) from exc

    def download_file(self, file_id: str) -> bytes:
        self.require_server_key()
        try:
            return self.storage.get_file_download(
                bucket_id=self.bucket_id,
                file_id=file_id,
            )
        except AppwriteException as exc:
            raise AppwriteUnavailable(exc.message) from exc

    def delete_file(self, file_id: str) -> None:
        self.require_server_key()
        try:
            self.storage.delete_file(bucket_id=self.bucket_id, file_id=file_id)
        except AppwriteException as exc:
            raise AppwriteUnavailable(exc.message) from exc
