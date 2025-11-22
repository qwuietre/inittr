import os
import json
import redis.asyncio as redis
from dotenv import load_dotenv
from fastapi import APIRouter, Depends, HTTPException, status, Response
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel
from typing import List
from jose import JWTError, jwt

from back.Pycomponent.LogSign import get_current_user_id 
from back.dependencies import get_redis_from_pool

load_dotenv()

SECRET_KEY = os.getenv("SECRET_KEY")
ALGORITHM = os.getenv("ALGORITHM")

if SECRET_KEY is None:
    raise ValueError("SECRET_KEY 오류")

router = APIRouter()

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

# 토큰 디코딩 및 사용자 ID 추출
def decode_access_token(token: str):
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id: str = payload.get("sub")
        if user_id is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="인증 실패",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return user_id
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="인증 실패",
            headers={"WWW-Authenticate": "Bearer"},
        )

async def get_current_user_id(token: str = Depends(oauth2_scheme)):
    return decode_access_token(token)

class ScheduleItem(BaseModel):
    startDateTime: str
    endDateTime: str

class ScheduleList(BaseModel):
    schedules: List[ScheduleItem]

# 일정 Redis 저장
@router.post("/save-schedule")
async def save_schedule(
    schedule_list: ScheduleList,
    user_id: str = Depends(get_current_user_id),
    r: redis.Redis = Depends(get_redis_from_pool)
):
    redis_key = f"user:{user_id}:schedule"
    
    schedule_map = {
        str(i): json.dumps({"startDateTime": s.startDateTime, "endDateTime": s.endDateTime})
        for i, s in enumerate(schedule_list.schedules)
    }
    
    if not schedule_map:
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    await r.hset(redis_key, mapping=schedule_map)
    
    return Response(status_code=status.HTTP_200_OK)

# 저장된 일정 조회
@router.get("/get-schedule")
async def get_schedule(
    user_id: str = Depends(get_current_user_id),
    r: redis.Redis = Depends(get_redis_from_pool)
):
    redis_key = f"user:{user_id}:schedule"
    
    schedule_hash = await r.hgetall(redis_key)
    
    if schedule_hash:
        sorted_items = sorted(schedule_hash.items(), key=lambda item: int(item[0]))
        schedule_data = [json.loads(value) for key, value in sorted_items]
        return schedule_data
    else:
        raise HTTPException(status_code=status.HTTP_204_NO_CONTENT)

# 세션 데이터 삭제 (생성된 경로 제외)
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
    
    return Response(status_code=status.HTTP_200_OK)