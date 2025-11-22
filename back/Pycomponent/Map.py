import os
import json
import redis.asyncio as redis
from dotenv import load_dotenv
from typing import Optional, Dict, Any
from fastapi import HTTPException, status, APIRouter, Depends, Path, Request, Query

from back.Pycomponent.LogSign import get_current_user_id
from back.dependencies import get_redis_from_pool

load_dotenv()

router = APIRouter()

PATH_PREFIX = 'generated_path'
LATEST_PATH_ID_KEY = 'latest_path_id'


async def get_all_generated_paths_from_redis(
    redis_conn: redis.Redis,
    user_id: str,
    save_id: int
) -> Dict[str, Any]:

    pipeline = redis_conn.pipeline()
    path_keys = []

    for day_index in range(1, 8):
        key = f'user:{user_id}:{PATH_PREFIX}:{save_id}:day:{day_index}'
        pipeline.get(key)
        path_keys.append(key)
        
    results = await pipeline.execute()
    
    all_paths = {}
    for i, data in enumerate(results):
        if data:
            try:
                data_str = data.decode('utf-8') if isinstance(data, bytes) else data
                day_data = json.loads(data_str)
                all_paths[f"day_{i+1}"] = day_data
            except json.JSONDecodeError as e:
                print(f"JSON 파싱 오류 ({path_keys[i]}): {e}")
            
    return all_paths


@router.get("/user/all-generated-paths", response_model=Dict[str, Any])
async def get_all_user_paths(
    save_id: Optional[int] = Query(None, description="조회할 경로 세트의 고유 ID (생략 시 최신 경로 조회)"),
    user_id: str = Depends(get_current_user_id),
    redis_conn: redis.Redis = Depends(get_redis_from_pool)
):

    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="인증 필요")

    current_save_id = save_id

    if current_save_id is None:
        latest_id_key = f'user:{user_id}:{LATEST_PATH_ID_KEY}'
        latest_id_bytes = await redis_conn.get(latest_id_key)
        
        if latest_id_bytes is None:
            return {} 
        
        try:
            latest_id_str = latest_id_bytes.decode('utf-8') if isinstance(latest_id_bytes, bytes) else str(latest_id_bytes)
            current_save_id = int(latest_id_str)
        except ValueError:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="최신 경로 ID 형식이 올바르지 않습니다.")

    all_paths_data = await get_all_generated_paths_from_redis(redis_conn, user_id, current_save_id)

    if not all_paths_data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"저장된 경로 데이터 없음 (Save ID: {current_save_id})")

    return all_paths_data


async def get_generated_path_from_redis(
    redis_conn: redis.Redis, 
    user_id: str, 
    save_id: int,
    day_index: int
) -> Optional[Dict[str, Any]]:
    key = f'user:{user_id}:{PATH_PREFIX}:{save_id}:day:{day_index}'
    
    try:
        data = await redis_conn.get(key) 

        if data:
            data_str = data.decode('utf-8') if isinstance(data, bytes) else str(data)
                
            return json.loads(data_str)
        else:
            return None
    except json.JSONDecodeError as e:
        print(f"JSON 파싱 오류 ({key}): {e}")
        return None 
    except Exception as e:
        print(f"Redis 데이터 로드 오류 ({key}): {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="서버 오류 (Redis)"
        )

@router.get("/user/generated-path/{day_index}", response_model=Optional[Dict[str, Any]])
async def get_user_day_path(
    day_index: int = Path(..., ge=1, description="일차 (1부터 시작)"),
    save_id: Optional[int] = Query(None, description="조회할 경로 세트의 고유 ID (생략 시 최신 경로 조회)"),
    user_id: str = Depends(get_current_user_id), 
    redis_conn: redis.Redis = Depends(get_redis_from_pool) 
):
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="인증 필요"
        )

    current_save_id = save_id

    if current_save_id is None:
        latest_id_key = f'user:{user_id}:{LATEST_PATH_ID_KEY}'
        latest_id_bytes = await redis_conn.get(latest_id_key)
        
        if latest_id_bytes is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, 
                detail="저장된 경로 데이터 세트가 없습니다."
            )
        
        try:
            latest_id_str = latest_id_bytes.decode('utf-8') if isinstance(latest_id_bytes, bytes) else str(latest_id_bytes)
            current_save_id = int(latest_id_str)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, 
                detail="최신 경로 ID 형식이 올바르지 않습니다."
            )
    
    day_result = await get_generated_path_from_redis(redis_conn, user_id, current_save_id, day_index)

    if day_result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"경로 데이터 없음 (Save ID: {current_save_id}, Day: {day_index})"
        )

    return day_result