from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "agent_os",
    broker=settings.redis_url,
    backend=settings.redis_url,
)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
)
celery_app.conf.include = [
    "app.workflow_tasks",
    "app.content_tasks",
    "app.image_tasks",
    "app.wordpress_tasks",
]
