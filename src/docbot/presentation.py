"""Telegram profile and onboarding copy shared by setup and runtime."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from docbot.config import Settings

SHORT_DESCRIPTION = (
    "Convert documents and images to PDF. Export, merge and organize PDFs in Telegram."
)


def description(config: Settings) -> str:
    limit = min(config.max_file_size_mb, 2000 if config.use_local_bot_api else 20)
    return (
        "Your document converter, right here in Telegram.\n\n"
        "1. Press Start.\n"
        "2. Send or forward a Word, Excel, PowerPoint, PDF or image file.\n"
        "3. Tap an output format and receive your converted file.\n\n"
        "Send several files to convert them separately or merge them into one PDF.\n"
        f"Limits: {limit} MB per file and {config.max_pdf_pages} PDF pages.\n"
        "Free hosting may need a minute or two to wake up."
    )


def welcome_text(config: Settings) -> str:
    limit = min(config.max_file_size_mb, 2000 if config.use_local_bot_api else 20)
    return (
        "📄 Welcome to PaperShift\n"
        "Documents converted without leaving Telegram.\n\n"
        "HOW TO CONVERT\n"
        "1. Send or forward a file to this chat.\n"
        "2. Tap PDF or another output format.\n"
        "3. Receive your converted file here.\n\n"
        "Word · Excel · PowerPoint · PDF · Images\n"
        "For original image quality, send photos as files.\n\n"
        "MORE THAN ONE FILE?\n"
        f"Send up to {config.max_merge_files} files together, then choose separate PDFs "
        "or one merged PDF.\n"
        "Use /merge to collect files sent at different times.\n\n"
        f"CURRENT LIMITS\n{limit} MB per file · {config.max_pdf_pages} PDF pages\n\n"
        "First reply after idle can take a minute or two.\n"
        "Working copies are deleted after conversion. Telegram retains its own copies."
    )


def help_text(config: Settings) -> str:
    return (
        "📘 How to use PaperShift\n\n"
        "Single file: send or forward it, then tap an output format.\n"
        "Several files: send them together for separate PDFs or a merged PDF.\n"
        "Merge over time: use /merge, send files in order, then tap Merge.\n"
        "PDF tools: send a PDF and choose a tool; More tools shows the rest.\n\n"
        "/start — welcome and quick actions\n"
        "/formats — supported inputs and outputs\n"
        "/merge — collect files into one PDF\n"
        "/cancel — leave merge mode\n"
        "/help — these instructions\n\n"
        f"Up to {config.max_merge_files} files per batch and {config.max_pdf_pages} PDF pages.\n"
        "If an old menu expires after the host sleeps, send the file again.\n"
        "Free hosting can delay the first reply."
    )
