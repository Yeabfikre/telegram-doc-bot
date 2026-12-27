import asyncio
import logging
import shutil
import tempfile
import time
from contextlib import suppress
from pathlib import Path

from aiogram.exceptions import TelegramAPIError
from aiogram.types import FSInputFile, ReplyParameters
from celery import Celery
from redis.asyncio import Redis

from docbot.config import settings
from docbot.converters import convert
from docbot.files import local_path, safe_name
from docbot.formats import extension
from docbot.models import Job
from docbot.store import Store
from docbot.transport import make_bot

config = settings()
app = Celery("docbot", broker=config.redis_url)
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
logger = logging.getLogger(__name__)


def validate_source(path: Path) -> None:
    # magic is available in Linux containers. Parsers perform a second validation.
    try:
        import magic
    except ImportError:
        return
    mime = magic.from_file(str(path), mime=True)
    ext = extension(path.name)
    if ext == "pdf" and mime != "application/pdf":
        raise ValueError("The file contents do not match its PDF extension")
    if ext in {"jpg", "png", "webp", "tiff", "bmp", "heic", "heif"}:
        if not mime.startswith("image/"):
            raise ValueError("The file contents do not match its image extension")
    if mime in {"application/x-executable", "application/x-dosexec", "application/x-sharedlib"}:
        raise ValueError("Executable files are unsupported")


async def execute(job: Job, selection_key: str) -> None:
    redis = Redis.from_url(config.redis_url)
    store = Store(redis)
    bot = make_bot(config)
    started = time.monotonic()
    try:
        config.job_temp_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=f"{job.id}-", dir=config.job_temp_dir) as temp:
            directory = Path(temp)
            (directory / ".docbot-job").touch()
            await bot.edit_message_text(
                "Converting…", chat_id=job.chat, message_id=job.status_message
            )
            paths = []
            for index, source in enumerate(job.sources):
                file = await bot.get_file(source.file_id)
                if not file.file_path:
                    raise ValueError("Telegram could not locate this file. Please send it again.")
                input_dir = directory / f"input-{index}"
                input_dir.mkdir()
                path = input_dir / safe_name(source.name)
                if config.use_local_bot_api and Path(file.file_path).is_absolute():
                    original = local_path(file.file_path, config.telegram_local_files_dir)
                    if original.stat().st_size > config.max_file_size_mb * 1_000_000:
                        raise ValueError("This file exceeds the configured size limit")
                    shutil.copyfile(original, path)
                else:
                    await bot.download_file(file.file_path, destination=path, timeout=120)
                if path.stat().st_size > config.max_file_size_mb * 1_000_000:
                    raise ValueError("This file exceeds the configured size limit")
                validate_source(path)
                paths.append(path)
            # Runs only in a Celery child process; never in the bot's event loop.
            result = convert(paths, job.action, job.options, directory, config)
            limit = 2_000_000_000 if config.use_local_bot_api else 50_000_000
            if result.stat().st_size > limit:
                raise ValueError("The result exceeds Telegram's upload limit for this deployment")
            await bot.edit_message_text(
                "Uploading…", chat_id=job.chat, message_id=job.status_message
            )
            await bot.send_chat_action(job.chat, "upload_document")
            size = result.stat().st_size / 1_000_000
            elapsed = time.monotonic() - started
            original_size = sum(path.stat().st_size for path in paths) / 1_000_000
            caption = f"{original_size:.2f} → {size:.2f} MB · {elapsed:.1f}s"
            if job.action == "pptx":
                caption += "\nVisual slides: each PDF page is an image."
            elif job.action == "docx" and extension(paths[0].name) == "pdf":
                caption += "\nPlease review the layout before editing."
            await bot.send_document(
                job.chat,
                FSInputFile(result),
                caption=caption,
                reply_parameters=ReplyParameters(
                    message_id=job.sources[0].message_id, allow_sending_without_reply=True
                ),
            )
            with suppress(TelegramAPIError):
                await bot.delete_message(job.chat, job.status_message)
    except Exception as exc:
        # Never log Telegram request URLs, user passwords, or converter stderr.
        logger.warning("Job %s failed (%s)", job.id, type(exc).__name__)
        message = (
            str(exc)
            if isinstance(exc, ValueError)
            else (
                "Conversion failed. The document may be damaged or a service is unavailable. "
                "Please send it again and retry."
            )
        )
        with suppress(TelegramAPIError):
            await bot.edit_message_text(
                message[:1000], chat_id=job.chat, message_id=job.status_message
            )
    finally:
        await store.release(job, selection_key)
        await redis.aclose()
        await bot.session.close()


@app.task(name="docbot.convert")
def conversion(payload: dict, selection_key: str) -> None:
    asyncio.run(execute(Job.model_validate(payload), selection_key))


@app.task(name="docbot.cleanup")
def cleanup() -> None:
    root = config.job_temp_dir.resolve()
    if not root.exists():
        return
    for path in root.iterdir():
        if (
            path.is_dir()
            and not path.is_symlink()
            and (path / ".docbot-job").is_file()
            and time.time() - path.stat().st_mtime > 1800
        ):
            shutil.rmtree(path)
