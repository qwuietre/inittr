from fastapi import Request
from arq.connections import ArqRedis

async def get_redis_from_pool(request: Request):
    return request.app.state.redis

async def get_arq_redis_pool(request: Request) -> ArqRedis:
    return request.app.state.arq_pool