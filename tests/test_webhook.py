import subprocess
import sys
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram import Bot, Dispatcher
from aiohttp.test_utils import TestClient, TestServer
from pydantic import SecretStr

from docbot.config import Settings
from docbot.webhook import create_app, header_secret, webhook_url


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com",
        "https://user:pass@example.com",
        "https://example.com/path",
        "https://example.com?token=x",
        "",
    ],
)
def test_webhook_origin_requires_https_without_credentials_or_paths(url):
    with pytest.raises(ValueError):
        webhook_url(url)


def test_webhook_url_has_no_bot_token():
    assert webhook_url("https://example.onrender.com/") == (
        "https://example.onrender.com/telegram/webhook"
    )


def test_render_base64_secret_normalizes_to_telegram_allowed_characters():
    config = Settings(_env_file=None, webhook_secret=SecretStr("+//render-secret=" * 3))
    secret = header_secret(config)
    assert len(secret) == 64
    assert all(character in "0123456789abcdef" for character in secret)


async def test_authenticated_webhook_and_health():
    config = Settings(_env_file=None, webhook_secret=SecretStr("a" * 64))
    bot = Bot("123456:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghi")
    dispatcher = MagicMock(spec=Dispatcher)
    dispatcher.feed_webhook_update = AsyncMock(return_value=None)
    redis = AsyncMock()
    app = create_app(bot, dispatcher, redis, config)
    async with TestClient(TestServer(app)) as client:
        response = await client.get("/healthz")
        assert response.status == 200
        assert (await response.json())["status"] == "ok"
        response = await client.post("/telegram/webhook", json={"update_id": 1})
        assert response.status == 401
        dispatcher.feed_webhook_update.assert_not_awaited()
        response = await client.post(
            "/telegram/webhook",
            json={"update_id": 1},
            headers={"X-Telegram-Bot-Api-Secret-Token": header_secret(config)},
        )
        assert response.status == 200
        dispatcher.feed_webhook_update.assert_awaited_once()
        redis.ping.side_effect = ConnectionError("offline")
        assert (await client.get("/healthz")).status == 503


def test_webhook_secret_is_required():
    with pytest.raises(ValueError, match="WEBHOOK_SECRET"):
        create_app(MagicMock(), MagicMock(), MagicMock(), Settings(_env_file=None))


def test_bot_import_does_not_load_conversion_engines():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; import docbot.bot; "
            "assert 'docbot.converters' not in sys.modules; assert 'pymupdf' not in sys.modules",
        ],
        capture_output=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr.decode()


def test_worker_boot_does_not_load_telegram_or_conversion_engines():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; import docbot.worker; "
            "assert 'docbot.converters' not in sys.modules; assert 'aiogram' not in sys.modules",
        ],
        capture_output=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr.decode()
