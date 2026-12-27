"""Verify a saved bot token without dependencies or credential output."""

import json
import os
import urllib.parse
import urllib.request
from pathlib import Path


def main() -> None:
    token = os.environ.get("BOT_TOKEN", "")
    if not token and Path(".env").exists():
        for line in Path(".env").read_text(encoding="utf-8-sig").splitlines():
            name, separator, value = line.partition("=")
            if separator and name.strip() == "BOT_TOKEN":
                token = value.strip().strip("\"'")
    if not token:
        print("Bot token: missing. Set BOT_TOKEN in .env after using @BotFather /newbot.")
        return
    try:
        request = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/getMe",
            data=urllib.parse.urlencode({}).encode(),
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=20) as response:
            result = json.load(response)
        if result.get("ok"):
            print(f"Bot token: valid. Open https://t.me/{result['result']['username']}")
        else:
            print("Bot token: rejected by Telegram.")
    except Exception as exc:
        # HTTP exceptions may contain a URL with the token. Never print them.
        print(f"Bot check failed ({type(exc).__name__}); credentials were not displayed.")


if __name__ == "__main__":
    main()
