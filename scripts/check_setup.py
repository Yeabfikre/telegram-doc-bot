"""Check local configuration without displaying credentials."""

import asyncio
import shutil
import subprocess

from docbot.config import settings
from docbot.transport import make_bot


async def main():
    config = settings()
    print(f"Docker CLI: {'installed' if shutil.which('docker') else 'missing'}")
    if shutil.which("docker"):
        try:
            result = subprocess.run(
                ["docker", "info", "--format", "{{.ServerVersion}}"],
                capture_output=True,
                timeout=15,
            )
            print(f"Docker engine: {'ready' if result.returncode == 0 else 'unavailable'}")
        except subprocess.TimeoutExpired:
            print("Docker engine: not responding")
    if not config.bot_token.get_secret_value():
        print("Bot token: missing. Set BOT_TOKEN in .env after using @BotFather /newbot.")
        return
    bot = None
    try:
        bot = make_bot(config)
        identity = await bot.get_me()
        print(f"Bot token: valid. Open https://t.me/{identity.username}")
    except Exception as exc:
        print(f"Bot token check failed ({type(exc).__name__}); credentials were not displayed.")
    finally:
        if bot:
            await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
