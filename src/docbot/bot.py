import asyncio
import json
import logging
import os
import secrets
from contextlib import suppress

from aiogram import Dispatcher, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command
from aiogram.types import (
    CallbackQuery,
    ErrorEvent,
    ForceReply,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from redis.asyncio import Redis

from docbot.config import settings
from docbot.files import safe_name
from docbot.formats import IMAGES, actions, extension
from docbot.keyboards import keyboard
from docbot.models import Job, Selection, Source
from docbot.presentation import SHORT_DESCRIPTION, description, help_text, welcome_text
from docbot.queue import conversion
from docbot.store import Store
from docbot.transport import make_bot

router = Router()
config = settings()
redis = Redis.from_url(config.redis_url)
store = Store(redis, config.file_metadata_ttl_seconds)
album_tasks: set[asyncio.Task] = set()
PROMPTS = {
    "extract": "Reply with page numbers in order, for example 1-3,5,2.",
    "watermark": "Reply with the watermark text (up to 120 characters).",
    "protect": "Reply with a new password (8–64 characters). I’ll delete your reply.",
    "unlock": "Reply with this PDF’s password. I’ll delete your reply.",
}


def permitted(message: Message) -> bool:
    return bool(
        message.chat.type == "private"
        and message.from_user
        and config.permits(message.from_user.id)
    )


def quick_actions() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📋 Formats", callback_data="ui:formats"),
                InlineKeyboardButton(text="📘 Instructions", callback_data="ui:help"),
            ],
            [InlineKeyboardButton(text="📎 Merge files", callback_data="ui:merge")],
        ]
    )


@router.message(Command("start"))
async def welcome(message: Message) -> None:
    if not permitted(message):
        return
    await message.answer(welcome_text(config), reply_markup=quick_actions())


@router.message(Command("help"))
async def instructions(message: Message) -> None:
    if permitted(message):
        await message.answer(help_text(config), reply_markup=quick_actions())


@router.message(Command("formats"))
async def formats(message: Message) -> None:
    if permitted(message):
        optional = []
        if "ocr" in actions("document.pdf"):
            optional.append("OCR")
        if "pdfa" in actions("document.pdf"):
            optional.append("PDF/A-2")
        extra = (
            "Additional tools: " + ", ".join(optional) + ".\n\n"
            if optional
            else ("OCR and PDF/A are unavailable on this deployment.\n\n")
        )
        await message.answer(
            "To PDF: Word, Excel, PowerPoint, OpenDocument, RTF, images, HTML, Markdown, "
            "TXT and EPUB.\n\nFrom PDF: Word, JPG/PNG, text, plain Markdown, table Excel/CSV "
            "and visual PowerPoint slides.\n\nAlso: document interchange, spreadsheet exports, "
            "image formats, merge, split, reorder, compress, rotate, page numbers, watermark, "
            "password protection and password-based unlock.\n\n"
            + extra
            + "PDF exports can lose layout. Scans need OCR; slides contain page images. "
            "Webpage URLs and SVG are not supported yet."
        )


@router.message(Command("merge", "cancel"))
async def merge_mode(message: Message) -> None:
    if not permitted(message):
        return
    key = f"merge:{message.from_user.id}"
    if message.text.split()[0].split("@")[0] == "/cancel":
        await redis.delete(key, f"merge-mode:{message.from_user.id}")
        await message.answer("Merge mode closed. Send a file to convert it.")
    else:
        await redis.set(f"merge-mode:{message.from_user.id}", "1", ex=1800)
        await message.answer(
            "Merge mode is on. Send files in the order you want. Use /cancel to exit."
        )


async def show_selection(message: Message, sources: list[Source]) -> None:
    if len(sources) > config.max_merge_files:
        await message.answer(f"Please send at most {config.max_merge_files} files at a time.")
        return
    selection = Selection(owner=message.from_user.id, chat=message.chat.id, sources=sources)
    key = await store.save(selection)
    label = sources[0].name if len(sources) == 1 else f"{len(sources)} files · choose an output"
    if config.pdf_render_engine == "libreoffice" and any(
        extension(source.name) == "html" for source in sources
    ):
        label += "\nPDF keeps document contents and basic formatting; browser CSS is simplified."
    await message.answer(label, reply_markup=keyboard(key, [source.name for source in sources]))


async def show_merge(message: Message, sources: list[Source]) -> None:
    owner = message.from_user.id
    queue_key = f"merge:{owner}"
    # One atomic append keeps overlapping updates in Telegram order.
    if sources:
        await redis.rpush(queue_key, *(source.model_dump_json() for source in sources))
    await redis.expire(queue_key, 1800)
    values = await redis.lrange(queue_key, 0, -1)
    if len(values) > config.max_merge_files:
        await redis.ltrim(queue_key, 0, config.max_merge_files - 1)
        values = values[: config.max_merge_files]
        await message.answer(f"Merge queue is limited to {config.max_merge_files} files.")
    queued = [Source.model_validate_json(value) for value in values]
    key = await store.save(Selection(owner=owner, chat=message.chat.id, sources=queued))
    markup = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"Merge {len(queued)} files", callback_data=f"cv:{key}:merge"
                ),
                InlineKeyboardButton(text="Remove last", callback_data=f"pop:{key}:0"),
            ],
            [InlineKeyboardButton(text="Clear", callback_data=f"clear:{key}:0")],
        ]
    )
    text = "Merge queue\n" + "\n".join(
        f"{index}. {source.name[:70]}" for index, source in enumerate(queued, 1)
    )
    status = await redis.get(f"merge-status:{owner}")
    if status:
        try:
            await message.bot.edit_message_text(
                text, chat_id=message.chat.id, message_id=int(status), reply_markup=markup
            )
            return
        except TelegramAPIError:
            pass
    reply = await message.answer(text, reply_markup=markup)
    await redis.set(f"merge-status:{owner}", reply.message_id, ex=1800)


async def flush_album(message: Message, album_key: str) -> None:
    try:
        # Extend the quiet window for each incoming member, capped at 10 seconds.
        for _ in range(8):
            count = await redis.llen(album_key)
            await asyncio.sleep(1.2)
            if await redis.llen(album_key) == count:
                break
        values = await redis.lrange(album_key, 0, -1)
        await redis.delete(album_key)
        if values:
            sources = sorted(
                [Source.model_validate_json(value) for value in values],
                key=lambda source: source.message_id,
            )
            if await redis.exists(f"merge-mode:{message.from_user.id}"):
                await show_merge(message, sources)
            else:
                await show_selection(message, sources)
    except Exception as exc:
        logging.getLogger(__name__).warning("Album failed (%s)", type(exc).__name__)
        with suppress(TelegramAPIError):
            await message.answer("I couldn’t group those files. Please send them again.")
    finally:
        await redis.delete(f"{album_key}:lock")


@router.message(F.document | F.photo)
async def receive(message: Message) -> None:
    if not permitted(message):
        return
    attachment = message.document or message.photo[-1]
    name = (
        safe_name(message.document.file_name or "document")
        if message.document
        else (f"photo-{message.message_id}.jpg")
    )
    if not actions(name):
        await message.answer("This format isn’t supported yet. Use /formats to see the options.")
        return
    limit = min(
        config.max_file_size_mb * 1_000_000,
        2_000_000_000 if config.use_local_bot_api else 20_000_000,
    )
    if (attachment.file_size or 0) > limit:
        await message.answer(f"This deployment accepts files up to {limit // 1_000_000} MB.")
        return
    source = Source(
        file_id=attachment.file_id,
        name=name,
        size=attachment.file_size or 0,
        message_id=message.message_id,
    )
    if message.media_group_id:
        key = f"album:{message.chat.id}:{message.media_group_id}"
        await redis.rpush(key, source.model_dump_json())
        await redis.expire(key, 60)
        if await redis.set(f"{key}:lock", "1", nx=True, ex=60):
            task = asyncio.create_task(flush_album(message, key))
            album_tasks.add(task)
            task.add_done_callback(album_tasks.discard)
    elif await redis.exists(f"merge-mode:{message.from_user.id}"):
        await show_merge(message, [source])
    else:
        await show_selection(message, [source])


async def enqueue(
    message: Message, selection: Selection, key: str, action: str, options: dict | None = None
) -> None:
    job = Job(
        id=secrets.token_hex(8),
        owner=selection.owner,
        chat=selection.chat,
        status_message=message.message_id,
        sources=selection.sources,
        action=action,
        options=options or {},
    )
    admitted = await store.admit(job, key, config.max_concurrent_jobs_per_user)
    if admitted != "ok":
        await message.answer(
            {
                "busy": f"You already have {config.max_concurrent_jobs_per_user} active "
                "job(s). Please wait.",
                "rate": "Please wait a minute before starting more conversions.",
                "duplicate": "This selection is already being converted.",
            }[admitted]
        )
        return
    try:
        await message.edit_text("Queued…")
        await asyncio.to_thread(
            conversion.apply_async,
            args=[job.model_dump(), key],
            queue="heavy_ocr" if action in {"ocr", "pdfa"} else "fast",
            expires=600,
            argsrepr=f"[job={job.id}, action={job.action}]",
        )
        if action == "merge":
            await redis.delete(
                f"merge:{selection.owner}",
                f"merge-mode:{selection.owner}",
                f"merge-status:{selection.owner}",
            )
    except Exception:
        await store.release(job, key)
        await message.edit_text("The conversion queue is unavailable. Please send your file again.")


@router.callback_query()
async def callback(query: CallbackQuery) -> None:
    if not query.message or not config.permits(query.from_user.id):
        await query.answer("Unavailable")
        return
    if query.data in {"ui:help", "ui:formats", "ui:merge"}:
        await query.answer()
        message = query.message.model_copy(update={"from_user": query.from_user})
        if query.data == "ui:help":
            await instructions(message)
        elif query.data == "ui:formats":
            await formats(message)
        elif permitted(message):
            await redis.set(f"merge-mode:{query.from_user.id}", "1", ex=1800)
            await message.answer("Send files in order, then tap Merge. Use /cancel to exit.")
        return
    parts = (query.data or "").split(":")
    if len(parts) != 3:
        await query.answer("Invalid action")
        return
    command, key, action = parts
    selection = await store.get(key)
    if (
        not selection
        or selection.owner != query.from_user.id
        or selection.chat != query.message.chat.id
    ):
        await query.answer("This menu has expired or belongs to someone else.", show_alert=True)
        return
    await query.answer()
    if command == "dismiss":
        await query.message.delete()
    elif command == "pg":
        page = int(action) if action.isdigit() else 0
        await query.message.edit_reply_markup(
            reply_markup=keyboard(key, [source.name for source in selection.sources], min(page, 3))
        )
    elif command == "clear":
        await redis.delete(
            f"merge:{selection.owner}",
            f"merge-status:{selection.owner}",
            f"merge-mode:{selection.owner}",
        )
        await query.message.edit_text("Merge queue cleared.")
    elif command == "add":
        # Callback messages are authored by the bot; retain the real owner explicitly.
        incoming = query.message.model_copy(update={"from_user": query.from_user})
        await show_merge(incoming, selection.sources)
    elif command == "pop":
        await redis.rpop(f"merge:{selection.owner}")
        if await redis.llen(f"merge:{selection.owner}"):
            incoming = query.message.model_copy(update={"from_user": query.from_user})
            await show_merge(incoming, [])
        else:
            await redis.delete(f"merge-status:{selection.owner}")
            await query.message.edit_text("Merge queue is empty. Send more files or use /cancel.")
    elif command == "cm":
        if action not in {"printer", "ebook", "screen"} or any(
            extension(source.name) != "pdf" for source in selection.sources
        ):
            return
        await enqueue(query.message, selection, key, "compress", {"preset": action})
    elif command == "cv":
        if action != "merge" and any(
            action not in actions(source.name)
            and not (
                len(selection.sources) > 1
                and extension(source.name) in IMAGES | {"pdf"}
                and action == extension(source.name)
            )
            for source in selection.sources
        ):
            await query.message.answer("That conversion isn’t available for these files.")
            return
        if action == "compress":
            await query.message.edit_reply_markup(
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[
                        [
                            InlineKeyboardButton(text=label, callback_data=f"cm:{key}:{preset}")
                            for label, preset in [
                                ("Light", "printer"),
                                ("Balanced", "ebook"),
                                ("Smallest", "screen"),
                            ]
                        ],
                        [InlineKeyboardButton(text="‹ Back", callback_data=f"pg:{key}:0")],
                    ]
                )
            )
        elif action in PROMPTS:
            prompt = await query.message.answer(PROMPTS[action], reply_markup=ForceReply())
            await redis.set(
                f"prompt:{selection.owner}:{prompt.message_id}",
                json.dumps({"key": key, "action": action, "status": query.message.message_id}),
                ex=300,
            )
        else:
            await enqueue(query.message, selection, key, action)


@router.message(F.text)
async def text_reply(message: Message) -> None:
    if not permitted(message):
        return
    prompt = message.reply_to_message
    value = (
        await redis.getdel(f"prompt:{message.from_user.id}:{prompt.message_id}") if prompt else None
    )
    if not value:
        await message.answer("Send a document or photo to get started. Use /help for more.")
        return
    data = json.loads(value)
    action = data["action"]
    if action in {"protect", "unlock"}:
        with suppress(TelegramAPIError):
            await message.delete()
        if not 1 <= len(message.text) <= 64 or action == "protect" and len(message.text) < 8:
            await message.answer("Password length is invalid. Choose the tool again.")
            return
    selection = await store.get(data["key"])
    if not selection or selection.owner != message.from_user.id:
        await message.answer("That file selection has expired. Please send it again.")
        return
    option = {"extract": "pages", "watermark": "text"}.get(action, "password")
    status = message.model_copy(update={"message_id": data["status"]})
    await enqueue(status, selection, data["key"], action, {option: message.text})
    with suppress(TelegramAPIError):
        await prompt.delete()


@router.errors()
async def handle_error(event: ErrorEvent) -> bool:
    logging.getLogger(__name__).warning("Update failed (%s)", type(event.exception).__name__)
    message = event.update.message
    if message and permitted(message):
        with suppress(TelegramAPIError):
            await message.answer("Something went wrong. Please try again in a moment.")
    return True


async def main() -> None:
    if not config.bot_token.get_secret_value():
        raise SystemExit("Set BOT_TOKEN in .env before starting the bot")
    logging.basicConfig(level=config.log_level)
    bot = make_bot(config)
    dispatcher = Dispatcher()
    dispatcher.include_router(router)
    try:
        await redis.ping()
        await bot.set_my_description(description(config))
        await bot.set_my_short_description(SHORT_DESCRIPTION)
        await bot.set_my_commands(
            [
                {"command": "start", "description": "Convert a document"},
                {"command": "merge", "description": "Combine files into one PDF"},
                {"command": "formats", "description": "Supported conversions"},
                {"command": "cancel", "description": "Exit merge mode"},
                {"command": "help", "description": "How it works"},
            ]
        )
        if config.bot_mode == "webhook":
            from docbot.webhook import create_app, serve

            base_url = config.webhook_base_url or os.environ.get("RENDER_EXTERNAL_URL", "")
            application = create_app(bot, dispatcher, redis, config)
            await serve(application, bot, base_url, config)
        else:
            await dispatcher.start_polling(bot)
    finally:
        for task in album_tasks:
            task.cancel()
        if album_tasks:
            await asyncio.gather(*album_tasks, return_exceptions=True)
        await redis.aclose()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
