from docbot.config import Settings
from docbot.presentation import SHORT_DESCRIPTION, description, help_text, welcome_text


def test_profile_fits_telegram_limits_and_explains_first_steps():
    config = Settings(_env_file=None, max_file_size_mb=5, max_pdf_pages=20, max_merge_files=5)
    text = description(config)
    assert len(text) <= 512
    assert len(SHORT_DESCRIPTION) <= 120
    assert "Press Start" in text
    assert "forward" in text
    assert "5 MB" in text and "20 PDF pages" in text


def test_welcome_and_help_describe_real_actions_and_configured_limits():
    config = Settings(_env_file=None, max_file_size_mb=5, max_pdf_pages=20, max_merge_files=3)
    text = welcome_text(config)
    assert "1. Send or forward" in text
    assert "2. Tap" in text
    assert "3. Receive" in text
    assert "up to 3 files" in text
    assert "5 MB" in text
    for command in ["/start", "/formats", "/merge", "/cancel", "/help"]:
        assert command in help_text(config)
