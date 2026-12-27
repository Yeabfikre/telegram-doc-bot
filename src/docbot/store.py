import secrets
import time

from redis.asyncio import Redis

from docbot.models import Job, Selection

# Reservations are expiring sorted-set members, so worker crashes cannot leak slots.
ADMIT = """
local now = tonumber(ARGV[1])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now)
if redis.call('EXISTS', KEYS[3]) == 1 then return 'duplicate' end
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[2]) then return 'busy' end
local count = tonumber(redis.call('GET', KEYS[2]) or '0')
if count >= 15 then return 'rate' end
redis.call('INCR', KEYS[2])
redis.call('EXPIRE', KEYS[2], 60)
redis.call('ZADD', KEYS[1], now + 900, ARGV[3])
redis.call('EXPIRE', KEYS[1], 960)
redis.call('SET', KEYS[3], ARGV[3], 'EX', 900)
return 'ok'
"""


class Store:
    def __init__(self, redis: Redis, ttl: int = 1800):
        self.redis = redis
        self.ttl = ttl

    async def save(self, selection: Selection) -> str:
        key = secrets.token_hex(4)
        await self.redis.set(f"selection:{key}", selection.model_dump_json(), ex=self.ttl)
        return key

    async def get(self, key: str) -> Selection | None:
        value = await self.redis.get(f"selection:{key}")
        return Selection.model_validate_json(value) if value else None

    async def admit(self, job: Job, selection_key: str, maximum: int) -> str:
        result = await self.redis.eval(
            ADMIT,
            3,
            f"active:{job.owner}",
            f"rate:{job.owner}",
            f"selection-lock:{selection_key}",
            time.time(),
            maximum,
            job.id,
        )
        return result.decode() if isinstance(result, bytes) else result

    async def release(self, job: Job, selection_key: str) -> None:
        await self.redis.zrem(f"active:{job.owner}", job.id)
        await self.redis.delete(f"selection-lock:{selection_key}")
