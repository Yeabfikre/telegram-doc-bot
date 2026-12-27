"""Apply or inspect the bot's public profile without printing its token."""

import argparse
import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from docbot.presentation import SHORT_DESCRIPTION, description  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--max-file-size-mb", type=int, default=5)
    parser.add_argument("--max-pdf-pages", type=int, default=20)
    args = parser.parse_args()
    token = ""
    for line in (ROOT / ".env").read_text(encoding="utf-8-sig").splitlines():
        key, separator, value = line.partition("=")
        if separator and key.strip() == "BOT_TOKEN":
            token = value.strip().strip("\"'")
    if not token:
        raise SystemExit("BOT_TOKEN is missing from .env")

    def call(method, **values):
        request = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/{method}",
            data=urllib.parse.urlencode(values).encode(),
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            result = json.load(response)
        if not result.get("ok"):
            raise ValueError(f"Telegram rejected {method}")
        return result["result"]

    try:
        profile = SimpleNamespace(
            max_file_size_mb=args.max_file_size_mb,
            max_pdf_pages=args.max_pdf_pages,
            use_local_bot_api=False,
        )
        text = description(profile)
        if len(text) > 512 or len(SHORT_DESCRIPTION) > 120:
            raise ValueError("Profile text exceeds Telegram's length limits")
        if args.apply:
            call("setMyDescription", description=text)
            call("setMyShortDescription", short_description=SHORT_DESCRIPTION)
        print(
            json.dumps(
                {"description": call("getMyDescription"), "about": call("getMyShortDescription")}
            ),
            flush=True,
        )
    except Exception as exc:
        # HTTP exceptions may include the token-bearing URL; never print them.
        raise SystemExit(f"Profile operation failed ({type(exc).__name__})") from None


if __name__ == "__main__":
    main()
