import json
import logging
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.dependencies import current_user, require_same_origin
from app.content_quality import run_quality_checks
from app.core.database import get_db
from app.models import (
    Agent,
    AgentTask,
    ContentArticle,
    ContentArticleSource,
    ContentFactCheck,
    ContentRevision,
    KeywordRecord,
    ResearchSource,
    SeoWebsite,
)
from app.schemas import (
    ContentArticleCreateInput,
    ContentArticleOutput,
    ContentArticleSummaryOutput,
    ContentArticleUpdateInput,
    ContentFactCheckOutput,
    ContentFactCheckUpdateInput,
    ContentRevisionOutput,
    ContentSourceOutput,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/content", tags=["content"])


def owned_article(db: Session, organization_id: int, article_id: int) -> ContentArticle:
    article = db.scalar(
        select(ContentArticle).where(
            ContentArticle.id == article_id,
            ContentArticle.organization_id == organization_id,
        )
    )
    if article is None:
        raise HTTPException(status_code=404, detail="Content article not found")
    return article


def article_output(db: Session, article: ContentArticle) -> ContentArticleOutput:
    try:
        outline = json.loads(article.outline_json) if article.outline_json else []
        quality_report = json.loads(article.quality_report_json) if article.quality_report_json else None
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=500, detail="Stored article review data is invalid") from exc

    sources = db.execute(
        select(ResearchSource)
        .join(ContentArticleSource, ContentArticleSource.source_id == ResearchSource.id)
        .where(
            ContentArticleSource.article_id == article.id,
            ResearchSource.organization_id == article.organization_id,
        )
        .order_by(ResearchSource.id)
    ).scalars().all()
    fact_checks = db.scalars(
        select(ContentFactCheck)
        .where(
            ContentFactCheck.article_id == article.id,
            ContentFactCheck.organization_id == article.organization_id,
        )
        .order_by(ContentFactCheck.id)
    ).all()
    summary = ContentArticleSummaryOutput.model_validate(article).model_dump()
    return ContentArticleOutput(
        **summary,
        outline=outline,
        body_markdown=article.body_markdown,
        quality_report=quality_report,
        sources=[
            ContentSourceOutput(
                id=source.id,
                title=source.title,
                canonical_url=source.canonical_url,
                source_type=source.source_type,
                verified=source.verified,
                confidence=source.confidence,
            )
            for source in sources
        ],
        fact_checks=[ContentFactCheckOutput.model_validate(item) for item in fact_checks],
    )


def enqueue_generation(db: Session, article: ContentArticle, task: AgentTask) -> None:
    article.celery_task_id = uuid4().hex
    db.commit()
    try:
        from app.content_tasks import generate_content_article

        generate_content_article.apply_async(
            args=[article.id],
            task_id=article.celery_task_id,
        )
    except Exception as exc:
        logger.exception("Could not enqueue content article %s", article.id)
        db.rollback()
        article = db.get(ContentArticle, article.id)
        task = db.get(AgentTask, task.id)
        if article is not None and task is not None:
            now = datetime.now(UTC)
            article.status = "Failed"
            article.error_type = "queue_unavailable"
            article.error_message = "The content job could not be queued. Check the worker and retry."
            article.completed_at = now
            task.status = "Failed"
            task.error_type = article.error_type
            task.error_message = article.error_message
            task.completed_at = now
            db.commit()
        raise HTTPException(
            status_code=503,
            detail="The content job could not be queued. Check the worker and retry.",
        ) from exc


@router.get("/articles", response_model=list[ContentArticleSummaryOutput])
def list_articles(
    website_id: int | None = None,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> list[ContentArticleSummaryOutput]:
    statement = select(ContentArticle).where(
        ContentArticle.organization_id == user.organization_id
    )
    if website_id is not None:
        statement = statement.where(ContentArticle.website_id == website_id)
    articles = db.scalars(
        statement.order_by(ContentArticle.updated_at.desc()).limit(100)
    ).all()
    return [ContentArticleSummaryOutput.model_validate(article) for article in articles]


@router.post(
    "/articles",
    response_model=ContentArticleSummaryOutput,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_same_origin)],
)
def create_article(
    payload: ContentArticleCreateInput,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> ContentArticleSummaryOutput:
    website = db.scalar(
        select(SeoWebsite).where(
            SeoWebsite.id == payload.website_id,
            SeoWebsite.organization_id == user.organization_id,
        )
    )
    if website is None:
        raise HTTPException(status_code=404, detail="Website not found")

    agent = db.scalar(
        select(Agent)
        .where(
            Agent.id == payload.agent_id,
            Agent.organization_id == user.organization_id,
        )
        .with_for_update()
    )
    if agent is None:
        raise HTTPException(status_code=404, detail="Content agent not found")
    if agent.status == "Paused":
        raise HTTPException(status_code=409, detail="Content agent is paused")

    active_tasks = db.scalar(
        select(func.count(AgentTask.id)).where(
            AgentTask.organization_id == user.organization_id,
            AgentTask.agent_id == agent.id,
            AgentTask.status.in_(["Queued", "Planning", "Thinking", "Working"]),
        )
    ) or 0
    if active_tasks >= agent.max_concurrency:
        raise HTTPException(status_code=429, detail="Content agent concurrency limit reached")

    if len(set(payload.source_ids)) != len(payload.source_ids):
        raise HTTPException(status_code=422, detail="Duplicate research sources are not allowed")
    sources = db.scalars(
        select(ResearchSource).where(
            ResearchSource.organization_id == user.organization_id,
            ResearchSource.id.in_(payload.source_ids),
            or_(
                ResearchSource.website_id == payload.website_id,
                ResearchSource.website_id.is_(None),
            ),
        )
    ).all()
    if len(sources) != len(payload.source_ids):
        raise HTTPException(
            status_code=422,
            detail="Every research source must belong to this workspace and selected website",
        )
    if any(not source.excerpt or not source.excerpt.strip() for source in sources):
        raise HTTPException(
            status_code=422,
            detail="Selected research sources need an excerpt before they can ground an article",
        )

    keyword = None
    if payload.keyword_id is not None:
        keyword = db.scalar(
            select(KeywordRecord).where(
                KeywordRecord.id == payload.keyword_id,
                KeywordRecord.organization_id == user.organization_id,
                KeywordRecord.website_id == payload.website_id,
            )
        )
        if keyword is None:
            raise HTTPException(status_code=404, detail="Keyword not found for this website")

    task = AgentTask(
        organization_id=user.organization_id,
        agent_id=agent.id,
        title=f"Content: {payload.working_title[:170]}",
        prompt=payload.brief,
        status="Queued",
    )
    article = ContentArticle(
        organization_id=user.organization_id,
        website_id=website.id,
        keyword_id=keyword.id if keyword else None,
        agent_id=agent.id,
        created_by_user_id=user.id,
        working_title=payload.working_title,
        brief=payload.brief,
        target_word_count=payload.target_word_count,
        status="Queued",
    )
    db.add_all([task, article])
    db.flush()
    article.agent_task_id = task.id
    for source in sources:
        db.add(ContentArticleSource(article_id=article.id, source_id=source.id))
    db.commit()
    enqueue_generation(db, article, task)
    db.refresh(article)
    return ContentArticleSummaryOutput.model_validate(article)


@router.get("/articles/{article_id}", response_model=ContentArticleOutput)
def get_article(
    article_id: int,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> ContentArticleOutput:
    article = owned_article(db, user.organization_id, article_id)
    return article_output(db, article)


@router.post(
    "/articles/{article_id}/retry",
    response_model=ContentArticleSummaryOutput,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_same_origin)],
)
def retry_article(
    article_id: int,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> ContentArticleSummaryOutput:
    article = owned_article(db, user.organization_id, article_id)
    old_task = db.get(AgentTask, article.agent_task_id) if article.agent_task_id else None
    agent = db.scalar(
        select(Agent)
        .where(
            Agent.id == article.agent_id,
            Agent.organization_id == user.organization_id,
        )
        .with_for_update()
    ) if article.agent_id else None
    if agent is None:
        raise HTTPException(status_code=409, detail="The assigned content agent is unavailable")
    if agent.status == "Paused":
        raise HTTPException(status_code=409, detail="Content agent is paused")

    now = datetime.now(UTC)
    if article.status == "Generating":
        started_at = old_task.started_at if old_task else article.updated_at
        if started_at is not None and started_at.tzinfo is None:
            started_at = started_at.replace(tzinfo=UTC)
        if started_at is not None and now <= started_at + timedelta(
            seconds=agent.max_execution_seconds + 60
        ):
            raise HTTPException(status_code=409, detail="This article generation is still running")
    elif article.status == "Queued":
        queued_at = old_task.created_at if old_task else article.created_at
        if queued_at is not None and queued_at.tzinfo is None:
            queued_at = queued_at.replace(tzinfo=UTC)
        if queued_at is not None and now <= queued_at + timedelta(seconds=120):
            raise HTTPException(status_code=409, detail="This article is still waiting in the worker queue")
    elif article.status != "Failed":
        raise HTTPException(status_code=409, detail="Only failed or timed-out article jobs can be retried")

    if old_task is not None and old_task.status in {"Queued", "Planning", "Thinking", "Working"}:
        old_task.status = "Failed"
        old_task.error_type = "generation_interrupted"
        old_task.error_message = "A timed-out generation was explicitly retried."
        old_task.completed_at = datetime.now(UTC)
    db.flush()
    active_tasks = db.scalar(
        select(func.count(AgentTask.id)).where(
            AgentTask.organization_id == user.organization_id,
            AgentTask.agent_id == agent.id,
            AgentTask.status.in_(["Queued", "Planning", "Thinking", "Working"]),
        )
    ) or 0
    if active_tasks >= agent.max_concurrency:
        raise HTTPException(status_code=429, detail="Content agent concurrency limit reached")

    task = AgentTask(
        organization_id=user.organization_id,
        agent_id=agent.id,
        title=f"Content: {article.working_title[:170]}",
        prompt=article.brief,
        status="Queued",
    )
    db.add(task)
    db.flush()
    article.agent_task_id = task.id
    article.status = "Queued"
    article.error_type = None
    article.error_message = None
    article.completed_at = None
    if agent.status == "Failed" or agent.status == "Working":
        agent.status = "Idle"
    enqueue_generation(db, article, task)
    db.refresh(article)
    return ContentArticleSummaryOutput.model_validate(article)


@router.patch(
    "/articles/{article_id}",
    response_model=ContentArticleOutput,
    dependencies=[Depends(require_same_origin)],
)
def update_article(
    article_id: int,
    payload: ContentArticleUpdateInput,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> ContentArticleOutput:
    article = owned_article(db, user.organization_id, article_id)
    if article.status in {"Queued", "Generating", "Approved", "Failed"}:
        raise HTTPException(status_code=409, detail="This article cannot be edited in its current state")

    editable_fields = {"title", "seo_title", "meta_description", "body_markdown"}
    changed_fields = editable_fields.intersection(payload.model_fields_set)
    if not changed_fields:
        raise HTTPException(status_code=422, detail="Provide at least one article field to update")
    for field in changed_fields:
        value = getattr(payload, field)
        if value is None:
            raise HTTPException(status_code=422, detail=f"{field} cannot be empty")
        setattr(article, field, value)

    if not all((article.title, article.seo_title, article.meta_description, article.body_markdown)):
        raise HTTPException(status_code=409, detail="The generated article package is incomplete")

    article.quality_report_json = None
    article.status = "Draft"
    fact_checks = db.scalars(
        select(ContentFactCheck).where(
            ContentFactCheck.article_id == article.id,
            ContentFactCheck.organization_id == user.organization_id,
        )
    ).all()
    for fact_check in fact_checks:
        fact_check.status = "NeedsReview"
        fact_check.evidence_source_id = None
        fact_check.reviewer_note = None
        fact_check.reviewed_by_user_id = None
        fact_check.reviewed_at = None

    latest_revision = db.scalar(
        select(func.max(ContentRevision.revision_number)).where(
            ContentRevision.article_id == article.id,
            ContentRevision.organization_id == user.organization_id,
        )
    ) or 0
    db.add(
        ContentRevision(
            organization_id=user.organization_id,
            article_id=article.id,
            revision_number=latest_revision + 1,
            title=article.title,
            seo_title=article.seo_title,
            meta_description=article.meta_description,
            outline_json=article.outline_json or "[]",
            body_markdown=article.body_markdown,
            change_summary=payload.change_summary,
            created_by_user_id=user.id,
        )
    )
    db.commit()
    db.refresh(article)
    return article_output(db, article)


@router.get(
    "/articles/{article_id}/revisions",
    response_model=list[ContentRevisionOutput],
)
def list_revisions(
    article_id: int,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> list[ContentRevisionOutput]:
    article = owned_article(db, user.organization_id, article_id)
    revisions = db.scalars(
        select(ContentRevision)
        .where(
            ContentRevision.article_id == article.id,
            ContentRevision.organization_id == user.organization_id,
        )
        .order_by(ContentRevision.revision_number.desc())
        .limit(50)
    ).all()
    result = []
    for revision in revisions:
        try:
            outline = json.loads(revision.outline_json)
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=500, detail="Stored revision data is invalid") from exc
        result.append(
            ContentRevisionOutput(
                id=revision.id,
                article_id=revision.article_id,
                revision_number=revision.revision_number,
                title=revision.title,
                seo_title=revision.seo_title,
                meta_description=revision.meta_description,
                outline=outline,
                body_markdown=revision.body_markdown,
                change_summary=revision.change_summary,
                created_by_user_id=revision.created_by_user_id,
                created_at=revision.created_at,
            )
        )
    return result


@router.post(
    "/articles/{article_id}/quality-check",
    response_model=ContentArticleOutput,
    dependencies=[Depends(require_same_origin)],
)
def quality_check_article(
    article_id: int,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> ContentArticleOutput:
    article = owned_article(db, user.organization_id, article_id)
    if article.status in {"Queued", "Generating", "Failed", "Approved"}:
        raise HTTPException(status_code=409, detail="This article is not ready for quality checks")
    if not all((article.title, article.seo_title, article.meta_description, article.body_markdown)):
        raise HTTPException(status_code=409, detail="The generated article package is incomplete")

    try:
        outline = json.loads(article.outline_json or "[]")
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=500, detail="Stored article outline is invalid") from exc
    keyword = (
        db.scalar(
            select(KeywordRecord).where(
                KeywordRecord.id == article.keyword_id,
                KeywordRecord.organization_id == user.organization_id,
            )
        )
        if article.keyword_id
        else None
    )
    source_count = db.scalar(
        select(func.count(ContentArticleSource.source_id)).where(
            ContentArticleSource.article_id == article.id
        )
    ) or 0
    report = run_quality_checks(
        title=article.title,
        seo_title=article.seo_title,
        meta_description=article.meta_description,
        outline=outline,
        body_markdown=article.body_markdown,
        target_word_count=article.target_word_count,
        keyword=keyword.keyword if keyword else article.working_title,
        source_count=source_count,
    )
    article.quality_report_json = json.dumps(report)
    article.status = "NeedsReview" if report["passed"] else "NeedsRevision"
    db.commit()
    db.refresh(article)
    return article_output(db, article)


@router.put(
    "/articles/{article_id}/fact-checks/{fact_check_id}",
    response_model=ContentArticleOutput,
    dependencies=[Depends(require_same_origin)],
)
def review_fact_check(
    article_id: int,
    fact_check_id: int,
    payload: ContentFactCheckUpdateInput,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> ContentArticleOutput:
    article = owned_article(db, user.organization_id, article_id)
    if article.status == "Approved":
        raise HTTPException(status_code=409, detail="Approved article fact checks are locked")
    fact_check = db.scalar(
        select(ContentFactCheck).where(
            ContentFactCheck.id == fact_check_id,
            ContentFactCheck.article_id == article.id,
            ContentFactCheck.organization_id == user.organization_id,
        )
    )
    if fact_check is None:
        raise HTTPException(status_code=404, detail="Fact check not found")
    if payload.status == "Verified" and payload.evidence_source_id is None:
        raise HTTPException(status_code=422, detail="Verified claims require an attached evidence source")
    if payload.evidence_source_id is not None:
        source_id = db.scalar(
            select(ContentArticleSource.source_id)
            .join(ResearchSource, ResearchSource.id == ContentArticleSource.source_id)
            .where(
                ContentArticleSource.article_id == article.id,
                ContentArticleSource.source_id == payload.evidence_source_id,
                ResearchSource.organization_id == user.organization_id,
            )
        )
        if source_id is None:
            raise HTTPException(status_code=422, detail="Evidence source is not attached to this article")

    fact_check.claim = payload.claim
    fact_check.status = payload.status
    fact_check.evidence_source_id = payload.evidence_source_id
    fact_check.reviewer_note = payload.reviewer_note
    fact_check.reviewed_by_user_id = user.id
    fact_check.reviewed_at = datetime.now(UTC)
    db.commit()
    db.refresh(article)
    return article_output(db, article)


@router.post(
    "/articles/{article_id}/approve",
    response_model=ContentArticleOutput,
    dependencies=[Depends(require_same_origin)],
)
def approve_article(
    article_id: int,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> ContentArticleOutput:
    article = owned_article(db, user.organization_id, article_id)
    if article.status != "NeedsReview" or not article.quality_report_json:
        raise HTTPException(status_code=409, detail="Run a passing quality check before approval")
    try:
        report = json.loads(article.quality_report_json)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=500, detail="Stored quality report is invalid") from exc
    if not report.get("passed"):
        raise HTTPException(status_code=409, detail="Article quality checks did not pass")
    pending_count = db.scalar(
        select(func.count(ContentFactCheck.id)).where(
            ContentFactCheck.article_id == article.id,
            ContentFactCheck.organization_id == user.organization_id,
            ContentFactCheck.status != "Verified",
        )
    ) or 0
    if pending_count:
        raise HTTPException(
            status_code=409,
            detail="Every generated factual claim must be verified before approval",
        )
    article.status = "Approved"
    db.commit()
    db.refresh(article)
    return article_output(db, article)


