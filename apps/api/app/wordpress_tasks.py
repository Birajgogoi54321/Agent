import json
import logging
from datetime import UTC, datetime

from sqlalchemy import select

from app.celery_app import celery_app
from app.core.database import SessionLocal
from app.models import (
    ContentArticle,
    ContentFactCheck,
    SeoWebsite,
    WordPressConnection,
    WordPressPublishingJob,
)
from app.security import CredentialEncryptionUnavailable, decrypt_credential
from app.wordpress_integration import (
    WordPressIntegrationError,
    WordPressRESTClient,
    validate_wordpress_base_url,
)

logger = logging.getLogger(__name__)


def fail_publishing_job(db, job: WordPressPublishingJob, error_type: str, message: str) -> dict[str, str]:
    db.rollback()
    persisted = db.get(WordPressPublishingJob, job.id)
    if persisted is None:
        return {"status": "failed", "error_type": "job_not_found"}
    persisted.status = "Failed"
    persisted.error_type = error_type[:64]
    persisted.error_message = message[:500]
    persisted.completed_at = datetime.now(UTC)
    db.commit()
    return {"status": "failed", "error_type": persisted.error_type}


@celery_app.task(name="app.wordpress_tasks.publish_to_wordpress", acks_late=True)
def publish_to_wordpress(job_id: int) -> dict[str, str]:
    with SessionLocal() as db:
        job = db.scalar(
            select(WordPressPublishingJob)
            .where(WordPressPublishingJob.id == job_id)
            .with_for_update()
        )
        if job is None:
            return {"status": "failed", "error_type": "job_not_found"}
        if job.status in {"Drafted", "Scheduled", "Published"}:
            return {"status": job.status.lower(), "job_id": str(job.id)}
        if job.status not in {"Queued", "Publishing"}:
            return {"status": job.status.lower(), "job_id": str(job.id)}

        article = db.scalar(
            select(ContentArticle).where(
                ContentArticle.id == job.article_id,
                ContentArticle.organization_id == job.organization_id,
                ContentArticle.website_id == job.website_id,
            )
        )
        connection = db.scalar(
            select(WordPressConnection).where(
                WordPressConnection.website_id == job.website_id,
                WordPressConnection.organization_id == job.organization_id,
            )
        )
        if article is None or article.status != "Approved":
            return fail_publishing_job(
                db,
                job,
                "approval_required",
                "The article is no longer approved for WordPress publishing.",
            )
        if connection is None or not connection.enabled or connection.connection_status != "connected":
            return fail_publishing_job(
                db,
                job,
                "connection_unavailable",
                "Connect and test this website's WordPress integration before retrying.",
            )
        if not all((article.title, article.meta_description, article.body_markdown)):
            return fail_publishing_job(
                db,
                job,
                "article_incomplete",
                "The approved article package is incomplete.",
            )
        try:
            quality_report = json.loads(article.quality_report_json or "{}")
        except json.JSONDecodeError:
            return fail_publishing_job(
                db,
                job,
                "quality_report_invalid",
                "The article quality report could not be read.",
            )
        if not quality_report.get("passed"):
            return fail_publishing_job(
                db,
                job,
                "quality_check_failed",
                "The article must pass quality checks before publishing.",
            )
        unverified_fact = db.scalar(
            select(ContentFactCheck.id).where(
                ContentFactCheck.article_id == article.id,
                ContentFactCheck.organization_id == job.organization_id,
                ContentFactCheck.status != "Verified",
            ).limit(1)
        )
        if unverified_fact is not None:
            return fail_publishing_job(
                db,
                job,
                "fact_check_required",
                "Every article fact check must be verified before publishing.",
            )

        try:
            website = db.scalar(
                select(SeoWebsite).where(
                    SeoWebsite.id == job.website_id,
                    SeoWebsite.organization_id == job.organization_id,
                )
            )
            if website is None:
                return fail_publishing_job(
                    db,
                    job,
                    "website_missing",
                    "The selected WordPress website is no longer available.",
                )
            base_url = validate_wordpress_base_url(connection.base_url, website.domain)
            application_password = decrypt_credential(connection.credential_ciphertext)
            job.status = "Publishing"
            job.started_at = datetime.now(UTC)
            job.error_type = None
            job.error_message = None
            db.flush()

            post = WordPressRESTClient(
                base_url,
                connection.username,
                application_password,
            ).create_or_recover_post(
                organization_id=job.organization_id,
                article_id=article.id,
                title=article.title,
                markdown_body=article.body_markdown,
                excerpt=article.meta_description,
                mode=job.mode,
                scheduled_at=job.scheduled_at,
            )
            job.wordpress_post_id = post.post_id
            job.wordpress_post_url = post.url
            if post.status == "draft":
                job.status = "Drafted"
            elif post.status == "future":
                job.status = "Scheduled"
            elif post.status == "publish":
                job.status = "Published"
            else:
                return fail_publishing_job(
                    db,
                    job,
                    "unexpected_remote_status",
                    "WordPress returned a post status that is not supported by this publishing flow.",
                )
            job.completed_at = datetime.now(UTC)
            db.commit()
            return {"status": job.status.lower(), "job_id": str(job.id)}
        except CredentialEncryptionUnavailable as exc:
            return fail_publishing_job(db, job, "credential_error", str(exc))
        except (ValueError, WordPressIntegrationError) as exc:
            kind = exc.kind if isinstance(exc, WordPressIntegrationError) else "invalid_site_url"
            return fail_publishing_job(db, job, kind, str(exc))
        except Exception as exc:
            logger.error(
                "WordPress publication job %s failed unexpectedly (%s)",
                job.id,
                type(exc).__name__,
            )
            return fail_publishing_job(
                db,
                job,
                "internal_error",
                "Unexpected WordPress publishing failure. Check server logs.",
            )
