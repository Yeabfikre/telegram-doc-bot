"""Authenticated HTTP ingress for managed hosts that wake on incoming requests."""

import asyncio
import hashlib
import logging
from urllib.parse import urlsplit

from aiogram import Bot, Dispatcher
from aiogram.webhook.aiohttp_server import SimpleRequestHandler
from aiohttp import web
from redis.asyncio import Redis

from docbot.config import Settings

WEBHOOK_PATH = "/telegram/webhook"
logger = logging.getLogger(__name__)


def webhook_url(base: str) -> str:
    parsed = urlsplit(base)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("WEBHOOK_BASE_URL must be the public HTTPS origin of this service")
    return base.rstrip("/") + WEBHOOK_PATH


def header_secret(config: Settings) -> str:
    secret = config.webhook_secret.get_secret_value()
    if not 32 <= len(secret) <= 256:
        raise ValueError("Set WEBHOOK_SECRET to a random secret of 32–256 characters")
    # Render generates base64 secrets, while Telegram only accepts [A-Za-z0-9_-].
    return hashlib.sha256(secret.encode()).hexdigest()


def create_app(bot: Bot, dispatcher: Dispatcher, redis: Redis, config: Settings) -> web.Application:
    secret = header_secret(config)

    @web.middleware
    async def request_status(request, handler):
        try:
            response = await handler(request)
        except web.HTTPException as exc:
            if request.path == WEBHOOK_PATH:
                logger.info("Webhook request returned HTTP %s", exc.status)
            raise
        if request.path == WEBHOOK_PATH:
            logger.info("Webhook request returned HTTP %s", response.status)
        return response

    app = web.Application(client_max_size=1024 * 1024, middlewares=[request_status])

    async def health(request: web.Request) -> web.Response:
        try:
            await asyncio.wait_for(redis.ping(), timeout=2)
        except Exception:
            return web.json_response({"status": "starting"}, status=503)
        return web.json_response({"status": "ok", "service": "Best_File_Converterbot"})

    app.router.add_get("/", health)
    app.router.add_get("/healthz", health)
    SimpleRequestHandler(
        dispatcher=dispatcher, bot=bot, secret_token=secret, handle_in_background=False
    ).register(app, path=WEBHOOK_PATH)
    return app


async def serve(app: web.Application, bot: Bot, base: str, config: Settings) -> None:
    url = webhook_url(base)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner, "0.0.0.0", config.port).start()
        await bot.set_webhook(
            url,
            secret_token=header_secret(config),
            allowed_updates=["message", "callback_query"],
            max_connections=1,
            drop_pending_updates=False,
        )
        # Keep the webhook registered through shutdown/sleep so Telegram can retry.
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()
