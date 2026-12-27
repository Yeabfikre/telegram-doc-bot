import os
import time
from unittest.mock import AsyncMock

import fakeredis.aioredis
import pytest
from aiogram.types import File

from docbot import worker
from docbot.models import Job, Source


@pytest.mark.parametrize("fails", [True, False])
async def test_worker_cleans_temporary_files_and_reservations(tmp_path, monkeypatch, fails):
    config = worker.config.model_copy(update={"job_temp_dir": tmp_path})
    monkeypatch.setattr(worker, "config", config)
    redis = fakeredis.aioredis.FakeRedis()
    monkeypatch.setattr(worker.Redis, "from_url", lambda *args: redis)
    bot = AsyncMock()
    bot.session = AsyncMock()
    bot.get_file.return_value = File(file_id="f", file_unique_id="u", file_path="docs/f.pdf")

    async def download(path, destination, timeout):
        destination.write_bytes(b"input")

    bot.download_file.side_effect = download
    monkeypatch.setattr(worker, "make_bot", lambda config: bot)
    monkeypatch.setattr(worker, "validate_source", lambda path: None)

    def convert(sources, action, options, directory, config):
        assert sources[0].exists()
        if fails:
            raise ValueError("Invalid test document")
        path = directory / "result.txt"
        path.write_text("converted")
        return path

    monkeypatch.setattr(worker, "convert", convert)
    job = Job(
        id="12345678",
        owner=42,
        chat=42,
        status_message=2,
        action="txt",
        sources=[Source(file_id="f", name="test.pdf", message_id=1)],
    )
    await worker.execute(job, "selection")
    assert not list(tmp_path.iterdir())
    assert bot.send_document.await_count == (0 if fails else 1)
    bot.session.close.assert_awaited_once()


def test_sweeper_only_removes_old_marked_workspaces(tmp_path, monkeypatch):
    monkeypatch.setattr(
        worker, "config", worker.config.model_copy(update={"job_temp_dir": tmp_path})
    )
    abandoned = tmp_path / "old-job"
    abandoned.mkdir()
    (abandoned / ".docbot-job").touch()
    unrelated = tmp_path / "unrelated"
    unrelated.mkdir()
    recent = tmp_path / "recent-job"
    recent.mkdir()
    (recent / ".docbot-job").touch()
    old = time.time() - 3600
    os.utime(abandoned, (old, old))
    os.utime(unrelated, (old, old))
    worker.cleanup.run()
    assert not abandoned.exists()
    assert unrelated.is_dir()
    assert recent.is_dir()
