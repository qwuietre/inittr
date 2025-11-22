from dotenv import load_dotenv
import redis.asyncio as redis
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from datetime import timedelta
from typing import List
import json
import uuid

from back.Pycomponent.LogSign import get_current_user_id
from back.dependencies import get_redis_from_pool

load_dotenv()

router = APIRouter()

class ScheduleItem(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    startDateTime: str
    endDateTime: str


@router.post("/schedule", status_code=status.HTTP_201_CREATED)
async def add_or_update_schedule(
    item: ScheduleItem,
    user_id: str = Depends(get_current_user_id),
    r: redis.Redis = Depends(get_redis_from_pool)
):
    redis_key = f"user:{user_id}:schedule"
    item_data = item.model_dump(exclude={'id'})

    await r.hset(redis_key, item.id, json.dumps(item_data))

    return {"message": f"일정(ID: {item.id})이 저장/업데이트되었습니다.", "schedule_id": item.id}

@router.get("/schedules", response_model=List[ScheduleItem])
async def get_all_schedules(
    user_id: str = Depends(get_current_user_id),
    r: redis.Redis = Depends(get_redis_from_pool)
):
    redis_key = f"user:{user_id}:schedule"
    schedule_hash = await r.hgetall(redis_key)
    
    if not schedule_hash:
        return []

    schedules = []
    for item_id, item_data in schedule_hash.items():
        data = json.loads(item_data)
        schedules.append(ScheduleItem(
            id=item_id.decode('utf-8'),
            **data
        ))
        
    return schedules

@router.delete("/schedule/{schedule_id}", status_code=status.HTTP_200_OK)
async def delete_schedule(
    schedule_id: str,
    user_id: str = Depends(get_current_user_id),
    r: redis.Redis = Depends(get_redis_from_pool)
):
    redis_key = f"user:{user_id}:schedule"
    
    result = await r.hdel(redis_key, schedule_id)
    
    if result == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"일정(ID: {schedule_id})을 찾을 수 없습니다."
        )
        
    return {"message": f"일정(ID: {schedule_id})이 삭제되었습니다."}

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