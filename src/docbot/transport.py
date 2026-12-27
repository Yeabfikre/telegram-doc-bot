from aiogram import Bot
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer

from docbot.config import Settings


def make_bot(config: Settings) -> Bot:
    session = None
    if config.use_local_bot_api:
        session = AiohttpSession(
            api=TelegramAPIServer.from_base(config.local_bot_api_url, is_local=True)
        )
    return Bot(config.bot_token.get_secret_value(), session=session)
