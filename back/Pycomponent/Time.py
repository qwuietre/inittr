import os
from dotenv import load_dotenv
import redis.asyncio as redis
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel
from datetime import timedelta
from typing import List
from jose import JWTError, jwt
import json

from back.Pycomponent.LogSign import get_current_user_id 
from back.dependencies import get_redis_from_pool

load_dotenv()

SECRET_KEY = os.getenv("SECRET_KEY")
ALGORITHM = os.getenv("ALGORITHM")

if SECRET_KEY is None:
    raise ValueError("SECRET_KEY 관련으로 문제가 생겼습니다. env 파일을 확인하세요.")

router = APIRouter()

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

def decode_access_token(token: str):
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id: str = payload.get("sub")
        if user_id is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="인증 정보를 확인할 수 없습니다.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return user_id
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="인증 정보를 확인할 수 없습니다.",
            headers={"WWW-Authenticate": "Bearer"},
        )

async def get_current_user_id(token: str = Depends(oauth2_scheme)):
    return decode_access_token(token)

class ScheduleItem(BaseModel):
    startDateTime: str
    endDateTime: str

class ScheduleList(BaseModel):
    schedules: List[ScheduleItem]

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
        return {"message": "저장할 일정이 없습니다."}

    await r.hset(redis_key, mapping=schedule_map)
    
    return {"message": f"{len(schedule_list.schedules)}개의 일정이 임시 저장되었습니다 (사용자 ID: {user_id})."}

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