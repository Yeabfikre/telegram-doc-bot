from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import fakeredis.aioredis
import pytest
from aiogram import Bot
from aiogram.types import CallbackQuery, Chat, Document, Message, User

from docbot import bot as handlers
from docbot.models import Selection, Source
from docbot.store import Store


@pytest.fixture
def telegram():
    client = Bot("123456:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghi")
    client.session = AsyncMock()
    return client


@pytest.fixture
async def state(monkeypatch):
    redis = fakeredis.aioredis.FakeRedis()
    monkeypatch.setattr(handlers, "redis", redis)
    monkeypatch.setattr(handlers, "store", Store(redis))
    yield redis
    await redis.aclose()


def message(client, user=42, message_id=10, **extra):
    return Message(
        message_id=message_id,
        date=datetime.now(UTC),
        chat=Chat(id=42, type="private"),
        from_user=User(id=user, is_bot=False, first_name="Tester"),
        **extra,
    ).as_(client)


async def test_forwarded_document_gets_menu_without_downloading(state, telegram):
    incoming = message(
        telegram,
        document=Document(
            file_id="file", file_unique_id="unique", file_name="report.docx", file_size=1024
        ),
    )
    await handlers.receive(incoming)
    request = telegram.session.call_args.args[1]
    assert request.text == "report.docx"
    assert request.reply_markup.inline_keyboard[0][0].text == "PDF"
    assert await state.dbsize() == 1


async def test_callback_rejects_other_owner(state, telegram):
    key = await handlers.store.save(
        Selection(owner=99, chat=42, sources=[Source(file_id="f", name="file.pdf", message_id=1)])
    )
    query = CallbackQuery(
        id="callback",
        from_user=User(id=42, is_bot=False, first_name="T"),
        chat_instance="test",
        message=message(telegram),
        data=f"cv:{key}:txt",
    ).as_(telegram)
    await handlers.callback(query)
    request = telegram.session.call_args.args[1]
    assert request.show_alert
    assert "belongs to someone else" in request.text


async def test_queue_failure_releases_reservation(state, telegram, monkeypatch):
    selection = Selection(
        owner=42, chat=42, sources=[Source(file_id="f", name="file.pdf", message_id=1)]
    )
    task = MagicMock()
    task.apply_async.side_effect = ConnectionError("offline")
    monkeypatch.setattr(handlers, "conversion", task)
    await handlers.enqueue(message(telegram), selection, "1234abcd", "txt")
    assert await state.zcard("active:42") == 0
    assert not await state.exists("selection-lock:1234abcd")
    assert "unavailable" in telegram.session.call_args.args[1].text


async def test_album_gets_one_ordered_selection(state, telegram, monkeypatch):
    key = "album:42:group"
    for number in [12, 10, 11]:
        source = Source(file_id=str(number), name="photo.jpg", message_id=number)
        await state.rpush(key, source.model_dump_json())
    show = AsyncMock()
    monkeypatch.setattr(handlers, "show_selection", show)
    monkeypatch.setattr(handlers.asyncio, "sleep", AsyncMock())
    await handlers.flush_album(message(telegram), key)
    show.assert_awaited_once()
    assert [source.message_id for source in show.call_args.args[1]] == [10, 11, 12]
    assert not await state.exists(key)


async def test_start_and_help_send_instructions_with_quick_actions(state, telegram):
    await handlers.welcome(message(telegram, text="/start"))
    response = telegram.session.call_args.args[1]
    assert "1. Send or forward" in response.text
    assert response.reply_markup
    callbacks = [
        button.callback_data for row in response.reply_markup.inline_keyboard for button in row
    ]
    assert {"ui:formats", "ui:help", "ui:merge"} == set(callbacks)
    await handlers.instructions(message(telegram, text="/help"))
    assert "/merge" in telegram.session.call_args.args[1].text
