import redis.asyncio as redis
import json
from fastapi import APIRouter, Depends, status, HTTPException
from arq.connections import ArqRedis

from back.dependencies import get_redis_from_pool, get_arq_redis_pool
from back.Pycomponent.LogSign import get_current_user_id

router = APIRouter()

@router.post("/calculate-transit-distances/", status_code=status.HTTP_202_ACCEPTED)
async def trigger_transit_distance_calculation(
    user_id: str = Depends(get_current_user_id),
    arq_redis: ArqRedis = Depends(get_arq_redis_pool)
):

    job = await arq_redis.enqueue_job('calculate_distances_task', user_id)
    
    return {
        "message": "Distance calculation task has been queued.",
        "job_id": job.job_id
    }


@router.get("/calculate-transit-distances/status/{job_id}", status_code=status.HTTP_200_OK)
async def get_distance_calculation_status(
    job_id: str,
    user_id: str = Depends(get_current_user_id),
    r: redis.Redis = Depends(get_redis_from_pool)
):

    status_key = f"job_status:{job_id}"
    data = await r.get(status_key)
    
    if data:
        status_data = json.loads(data)

        return status_data

    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job status not found or expired.")

@router.post("/clear-session")
async def clear_session_data(
    user_id: str = Depends(get_current_user_id),
    r: redis.Redis = Depends(get_redis_from_pool)
):

    user_pattern = f"user:{user_id}:*"
    exclude_prefix = f"user:{user_id}:generated_path:"
    
    user_keys = [key async for key in r.scan_iter(match=user_pattern)]
    
    keys_to_delete = []
    for key in user_keys:
        if not key.startswith(exclude_prefix):
            keys_to_delete.append(key)
    
    if keys_to_delete:
        await r.delete(*keys_to_delete)
        return {"message": f"{len(keys_to_delete)}개의 세션 데이터가 삭제되었습니다."}
    
    return {"message": "삭제할 세션 데이터가 없습니다."}