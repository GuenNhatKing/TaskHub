import logging

from redis.asyncio import Redis, from_url

from taskhub.core.config import settings

logger = logging.getLogger(__name__)

redis_client: Redis = from_url(
    settings.REDIS_URL,
    encoding="utf-8",
    decode_responses=True,
    socket_timeout=1.0,
    socket_connect_timeout=1.0,
)


async def get_redis() -> Redis:
    return redis_client
