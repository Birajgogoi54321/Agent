import json
import logging
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query as QueryParam, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import current_user, require_same_origin
from app.api.seo import public_http_url
from app.core.database import get_db
from app.models import (
    AuditLog,
    ContentArticle,
    ContentFactCheck,
    SeoWebsite,
    User,
    WordPressConnection,
    WordPressPublishingJob,
)
from app.schemas import (
    WordPressConnectionInput,
    WordPressConnectionOutput,
    WordPressPublishInput,
    WordPressPublishingJobOutput,
)
from app.security import (
    CredentialEncryptionUnavailable,
    decrypt_credential,
    encrypt_credential,
    write_audit,
)
from app.wordpress_integration import (
    WordPressIntegrationError,
    WordPressRESTClient,
    validate_wordpress_base_url,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/wordpress", tags=["wordpress"])


def owned_website(db: Session, organization_id: int, website_id: int) -> SeoWebsite:
    website = db.scalar(
        select(SeoWebsite).where(
            SeoWebsite.id == website_id,
            SeoWebsite.organization_id == organization_id,
        )
    )
    if website is None:
        raise HTTPException(status_code=404, detail="Website not found")
    return website


def connection_output(
    db: Session,
    connection: WordPressConnection,
) -> WordPressConnectionOutput:
    website = db.get(SeoWebsite, connection.website_id)
    if website is None:
        raise HTTPException(status_code=404, detail="Website not found")
    return WordPressConnectionOutput(
        website_id=website.id,
        website_name=website.name,
        domain=website.domain,
        base_url=connection.base_url,
        username=connection.username,
        credential_configured=bool(connection.credential_ciphertext),
        enabled=connection.enabled,
        connection_status=connection.connection_status,
        last_error=connection.last_error,
        last_validated_at=connection.last_validated_at,
    )


def publishing_job_output(job: WordPressPublishingJob) -> WordPressPublishingJobOutput:
    return WordPressPublishingJobOutput(
        id=job.id,
        website_id=job.website_id,
        article_id=job.article_id,
        mode=job.mode,
        scheduled_at=job.scheduled_at,
        status=job.status,
        wordpress_post_id=job.wordpress_post_id,
        wordpress_post_url=job.wordpress_post_url,
        error_type=job.error_type,
        error_message=job.error_message,
        created_at=job.created_at,
        completed_at=job.completed_at,
    )


def same_schedule(left: datetime | None, right: datetime | None) -> bool:
    if left is None or right is None:
        return left is right
    if left.tzinfo is None:
        left = left.replace(tzinfo=UTC)
    if right.tzinfo is None:
        right = right.replace(tzinfo=UTC)
    return left == right


def enqueue_publishing_job(db: Session, job: WordPressPublishingJob) -> None:
    try:
        from app.wordpress_tasks import publish_to_wordpress

        publish_to_wordpress.apply_async(args=[job.id], task_id=job.celery_task_id)
    except Exception as exc:
        logger.exception("Could not enqueue WordPress publishing job %s", job.id)
        db.rollback()
        persisted = db.get(WordPressPublishingJob, job.id)
        if persisted is not None:
            persisted.status = "Failed"
            persisted.error_type = "queue_unavailable"
            persisted.error_message = "The publishing job could not be queued. Check the worker and retry."
            persisted.completed_at = datetime.now(UTC)
            db.commit()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The publishing job could not be queued. Check the worker and retry.",
        ) from exc


@router.get("/sites", response_model=list[WordPressConnectionOutput])
def list_wordpress_sites(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[WordPressConnectionOutput]:
    connections = db.scalars(
        select(WordPressConnection)
        .where(WordPressConnection.organization_id == user.organization_id)
        .order_by(WordPressConnection.updated_at.desc())
    ).all()
    return [connection_output(db, connection) for connection in connections]


@router.put(
    "/sites/{website_id}",
    response_model=WordPressConnectionOutput,
    dependencies=[Depends(require_same_origin)],
)
def configure_wordpress_site(
    website_id: int,
    payload: WordPressConnectionInput,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> WordPressConnectionOutput:
    website = owned_website(db, user.organization_id, website_id)
    try:
        base_url = validate_wordpress_base_url(payload.base_url, website.domain)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    username = payload.username.strip()
    application_password = payload.application_password.get_secret_value().strip()
    if not username or not application_password:
        raise HTTPException(status_code=422, detail="WordPress username and application password are required.")
    try:
        ciphertext = encrypt_credential(application_password)
    except CredentialEncryptionUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    connection = db.scalar(
        select(WordPressConnection).where(
            WordPressConnection.website_id == website.id,
            WordPressConnection.organization_id == user.organization_id,
        )
    )
    is_new = connection is None
    if connection is None:
        connection = WordPressConnection(
            organization_id=user.organization_id,
            website_id=website.id,
            base_url=base_url,
            username=username,
            credential_ciphertext=ciphertext,
            enabled=True,
            connection_status="untested",
        )
        db.add(connection)
    else:
        connection.base_url = base_url
        connection.username = username
        connection.credential_ciphertext = ciphertext
        connection.enabled = True
        connection.connection_status = "untested"
        connection.last_error = None
        connection.last_validated_at = None
    db.flush()
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="wordpress.connection_created" if is_new else "wordpress.credentials_updated",
        resource_type="wordpress_connection",
        resource_id=str(website.id),
    )
    db.commit()
    db.refresh(connection)
    return connection_output(db, connection)


@router.post(
    "/sites/{website_id}/test",
    response_model=WordPressConnectionOutput,
    dependencies=[Depends(require_same_origin)],
)
def test_wordpress_connection(
    website_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> WordPressConnectionOutput:
    connection = db.scalar(
        select(WordPressConnection).where(
            WordPressConnection.website_id == website_id,
            WordPressConnection.organization_id == user.organization_id,
        )
    )
    if connection is None:
        raise HTTPException(status_code=404, detail="WordPress connection not found")
    try:
        website = owned_website(db, user.organization_id, website_id)
        safe_url = validate_wordpress_base_url(connection.base_url, website.domain)
        WordPressRESTClient(
            safe_url,
            connection.username,
            decrypt_credential(connection.credential_ciphertext),
        ).test_connection()
    except CredentialEncryptionUnavailable as exc:
        connection.connection_status = "failed"
        connection.last_error = str(exc)[:300]
        connection.last_validated_at = datetime.now(UTC)
        db.commit()
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (ValueError, WordPressIntegrationError) as exc:
        safe_message = str(exc)[:300]
        connection.connection_status = "failed"
        connection.last_error = safe_message
        connection.last_validated_at = datetime.now(UTC)
        db.commit()
        if isinstance(exc, ValueError):
            raise HTTPException(status_code=422, detail=safe_message) from exc
        raise HTTPException(status_code=502, detail=safe_message) from exc

    connection.connection_status = "connected"
    connection.last_error = None
    connection.last_validated_at = datetime.now(UTC)
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="wordpress.connection_tested",
        resource_type="wordpress_connection",
        resource_id=str(website_id),
    )
    db.commit()
    db.refresh(connection)
    return connection_output(db, connection)


@router.delete(
    "/sites/{website_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_same_origin)],
)
def disconnect_wordpress_site(
    website_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> Response:
    connection = db.scalar(
        select(WordPressConnection).where(
            WordPressConnection.website_id == website_id,
            WordPressConnection.organization_id == user.organization_id,
        )
    )
    if connection is None:
        raise HTTPException(status_code=404, detail="WordPress connection not found")
    db.delete(connection)
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="wordpress.connection_disconnected",
        resource_type="wordpress_connection",
        resource_id=str(website_id),
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/articles/{article_id}/publish",
    response_model=WordPressPublishingJobOutput,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_same_origin)],
)
def queue_article_publication(
    article_id: int,
    payload: WordPressPublishInput,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> WordPressPublishingJobOutput:
    article = db.scalar(
        select(ContentArticle).where(
            ContentArticle.id == article_id,
            ContentArticle.organization_id == user.organization_id,
        )
    )
    if article is None:
        raise HTTPException(status_code=404, detail="Content article not found")
    if article.status != "Approved":
        raise HTTPException(status_code=409, detail="Only explicitly approved articles can be sent to WordPress.")
    if not all((article.title, article.meta_description, article.body_markdown)):
        raise HTTPException(status_code=409, detail="The approved article package is incomplete.")
    try:
        quality_report = json.loads(article.quality_report_json or "{}")
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=500, detail="Stored article quality report is invalid.") from exc
    if not quality_report.get("passed"):
        raise HTTPException(status_code=409, detail="The article must pass quality checks before publishing.")
    unverified_claims = db.scalar(
        select(ContentFactCheck.id).where(
            ContentFactCheck.article_id == article.id,
            ContentFactCheck.organization_id == user.organization_id,
            ContentFactCheck.status != "Verified",
        ).limit(1)
    )
    if unverified_claims is not None:
        raise HTTPException(status_code=409, detail="Every article fact check must be verified before publishing.")

    connection = db.scalar(
        select(WordPressConnection).where(
            WordPressConnection.website_id == article.website_id,
            WordPressConnection.organization_id == user.organization_id,
        )
    )
    if connection is None or not connection.enabled or connection.connection_status != "connected":
        raise HTTPException(status_code=409, detail="Connect and test this website's WordPress integration first.")

    scheduled_at = (
        payload.scheduled_at.astimezone(UTC)
        if payload.scheduled_at is not None
        else None
    )
    existing = db.scalar(
        select(WordPressPublishingJob).where(
            WordPressPublishingJob.article_id == article.id,
            WordPressPublishingJob.organization_id == user.organization_id,
        ).with_for_update()
    )
    if existing is not None:
        same_request = (
            existing.mode == payload.mode
            and same_schedule(existing.scheduled_at, scheduled_at)
        )
        if same_request and existing.status != "Failed":
            return publishing_job_output(existing)
        if existing.status != "Failed":
            raise HTTPException(status_code=409, detail="This article already has a WordPress publication job.")
        existing.mode = payload.mode
        existing.scheduled_at = scheduled_at
        existing.status = "Queued"
        existing.error_type = None
        existing.error_message = None
        existing.completed_at = None
        existing.celery_task_id = uuid4().hex
        existing.created_by_user_id = user.id
        write_audit(
            db,
            organization_id=user.organization_id,
            actor_user_id=user.id,
            action="wordpress.publication_retried",
            resource_type="wordpress_publishing_job",
            resource_id=str(existing.id),
        )
        db.commit()
        db.refresh(existing)
        enqueue_publishing_job(db, existing)
        return publishing_job_output(existing)

    job = WordPressPublishingJob(
        organization_id=user.organization_id,
        website_id=article.website_id,
        article_id=article.id,
        created_by_user_id=user.id,
        celery_task_id=uuid4().hex,
        idempotency_token=uuid4().hex,
        mode=payload.mode,
        scheduled_at=scheduled_at,
        status="Queued",
    )
    db.add(job)
    try:
        db.flush()
        write_audit(
            db,
            organization_id=user.organization_id,
            actor_user_id=user.id,
            action="wordpress.publication_queued",
            resource_type="wordpress_publishing_job",
            resource_id=str(job.id),
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        existing = db.scalar(
            select(WordPressPublishingJob).where(
                WordPressPublishingJob.article_id == article.id,
                WordPressPublishingJob.organization_id == user.organization_id,
            )
        )
        if (
            existing is not None
            and existing.mode == payload.mode
            and same_schedule(existing.scheduled_at, scheduled_at)
        ):
            return publishing_job_output(existing)
        raise HTTPException(status_code=409, detail="This article already has a WordPress publication job.") from exc
    db.refresh(job)
    enqueue_publishing_job(db, job)
    return publishing_job_output(job)


@router.get("/publishing-jobs", response_model=list[WordPressPublishingJobOutput])
def list_publishing_jobs(
    website_id: int | None = QueryParam(default=None),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[WordPressPublishingJobOutput]:
    statement = select(WordPressPublishingJob).where(
        WordPressPublishingJob.organization_id == user.organization_id
    )
    if website_id is not None:
        statement = statement.where(WordPressPublishingJob.website_id == website_id)
    jobs = db.scalars(statement.order_by(WordPressPublishingJob.created_at.desc()).limit(100)).all()
    return [publishing_job_output(job) for job in jobs]


@router.post(
    "/publishing-jobs/{job_id}/retry",
    response_model=WordPressPublishingJobOutput,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_same_origin)],
)
def retry_publishing_job(
    job_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> WordPressPublishingJobOutput:
    job = db.scalar(
        select(WordPressPublishingJob).where(
            WordPressPublishingJob.id == job_id,
            WordPressPublishingJob.organization_id == user.organization_id,
        ).with_for_update()
    )
    if job is None:
        raise HTTPException(status_code=404, detail="WordPress publishing job not found")
    if job.status != "Failed":
        raise HTTPException(status_code=409, detail="Only failed WordPress publishing jobs can be retried.")
    if job.mode == "schedule" and job.scheduled_at is not None:
        scheduled_at = job.scheduled_at
        if scheduled_at.tzinfo is None:
            scheduled_at = scheduled_at.replace(tzinfo=UTC)
        if scheduled_at <= datetime.now(UTC):
            raise HTTPException(
                status_code=409,
                detail="This schedule time has passed. Queue a new future schedule after reviewing the site connection.",
            )
    connection = db.scalar(
        select(WordPressConnection).where(
            WordPressConnection.website_id == job.website_id,
            WordPressConnection.organization_id == user.organization_id,
        )
    )
    if connection is None or not connection.enabled or connection.connection_status != "connected":
        raise HTTPException(status_code=409, detail="Reconnect and test the WordPress site before retrying.")
    article = db.scalar(
        select(ContentArticle).where(
            ContentArticle.id == job.article_id,
            ContentArticle.organization_id == user.organization_id,
        )
    )
    if article is None or article.status != "Approved":
        raise HTTPException(status_code=409, detail="The article must remain approved before retrying.")

    job.status = "Queued"
    job.error_type = None
    job.error_message = None
    job.completed_at = None
    job.celery_task_id = uuid4().hex
    job.created_by_user_id = user.id
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="wordpress.publication_retried",
        resource_type="wordpress_publishing_job",
        resource_id=str(job.id),
    )
    db.commit()
    db.refresh(job)
    enqueue_publishing_job(db, job)
    return publishing_job_output(job)
