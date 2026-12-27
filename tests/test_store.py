import asyncio

import fakeredis.aioredis
import pytest

from docbot.models import Job, Selection, Source
from docbot.store import Store


@pytest.fixture
def source():
    return Source(file_id="telegram-file", name="test.pdf", message_id=1)


async def test_metadata_roundtrip_and_expiry(source):
    async with fakeredis.aioredis.FakeRedis() as redis:
        store = Store(redis)
        selection = Selection(owner=1, chat=1, sources=[source])
        key = await store.save(selection)
        assert len(key) == 8
        assert await store.get(key) == selection
        assert 0 < await redis.ttl(f"selection:{key}") <= 1800
        await redis.delete(f"selection:{key}")
        assert await store.get(key) is None


async def test_atomic_concurrency_admission_and_release(source):
    async with fakeredis.aioredis.FakeRedis() as redis:
        store = Store(redis)
        jobs = [
            Job(id=str(index), owner=1, chat=1, sources=[source], status_message=2, action="png")
            for index in range(10)
        ]
        results = await asyncio.gather(*(store.admit(job, job.id, 2) for job in jobs))
        assert results.count("ok") == 2
        assert results.count("busy") == 8
        assert await store.admit(jobs[0], "0", 2) == "duplicate"
        await store.release(jobs[0], "0")
        assert await store.admit(jobs[2], "2", 2) == "ok"


async def test_expired_reservations_do_not_block(source):
    async with fakeredis.aioredis.FakeRedis() as redis:
        await redis.zadd("active:1", {"crashed": 1})
        job = Job(id="new", owner=1, chat=1, sources=[source], status_message=2, action="txt")
        assert await Store(redis).admit(job, "new", 1) == "ok"


async def test_rate_limit(source):
    async with fakeredis.aioredis.FakeRedis() as redis:
        store = Store(redis)
        for index in range(15):
            job = Job(
                id=str(index), owner=1, chat=1, sources=[source], status_message=2, action="txt"
            )
            assert await store.admit(job, str(index), 2) == "ok"
            await store.release(job, str(index))
        assert await store.admit(job, "last", 2) == "rate"
