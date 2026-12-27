"""Lightweight publisher shared by the bot and conversion workers."""

from celery import Celery

from docbot.config import settings

app = Celery("docbot", broker=settings().celery_broker_url or settings().redis_url)
app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    task_ignore_result=True,
    worker_prefetch_multiplier=1,
    task_acks_late=False,
    broker_connection_retry_on_startup=True,
    task_soft_time_limit=360,
    task_time_limit=390,
    task_default_queue="fast",
    task_publish_retry=False,
    beat_schedule={"cleanup": {"task": "docbot.cleanup", "schedule": 900}},
)

# Publishing must not import the PDF/image engines into the bot process.
conversion = app.signature("docbot.convert")
