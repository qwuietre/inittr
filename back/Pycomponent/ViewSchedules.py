import os
import json
import redis.asyncio as redis
from dotenv import load_dotenv
from typing import Optional, Dict, Any, List
from fastapi import HTTPException, status, APIRouter, Depends
from pydantic import BaseModel, Field

from back.Pycomponent.LogSign import get_current_user_id 
from back.dependencies import get_redis_from_pool 

load_dotenv()

router = APIRouter()

PATH_PREFIX = 'generated_path'

class PathNode(BaseModel):
    name: str
    type: str
    start_time: str
    departure_time: Optional[str] = None

class DailyScheduleResponse(BaseModel):
    day: int
    path: List[PathNode]
    message: Optional[str] = None

@router.get(
    "/my-schedules", 
    response_model=List[DailyScheduleResponse],
    summary="모든 여행 일정 조회 (ViewSchedules용)",
    description="사용자가 저장한 모든 여행의 모든 일차 데이터를 React가 기대하는 평평한 배열 형태로 반환합니다."
)
async def get_my_all_schedules(
    user_id: str = Depends(get_current_user_id),
    redis_conn: redis.Redis = Depends(get_redis_from_pool)
):
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, 
            detail="인증이 필요합니다."
        )

    scan_pattern = f'user:{user_id}:{PATH_PREFIX}:*:day:*'
    
    try:
        all_keys_str = [key async for key in redis_conn.scan_iter(match=scan_pattern)]
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, 
            detail=f"Redis 스캔 중 오류 발생: {e}"
        )

    if not all_keys_str:
        raise HTTPException(
            status_code=status.HTTP_204_NO_CONTENT,
            detail="생성된 여행 일정이 없습니다."
        )

    sorted_keys_info = []
    for key_str in all_keys_str:
        try:
            parts = key_str.split(':')
            
            save_id = int(parts[3]) 
            day_index = int(parts[5])
            
            sorted_keys_info.append((save_id, day_index, key_str))
        except (IndexError, ValueError, UnicodeDecodeError):
            print(f"경고: Redis 키 파싱 실패 - {key_str}")
            continue
            
    sorted_keys_info.sort(key=lambda x: (x[0], x[1]))
    
    sorted_keys = [key for _, _, key in sorted_keys_info]

    if not sorted_keys:
         raise HTTPException(
             status_code=status.HTTP_404_NOT_FOUND, 
             detail="유효한 일정 키를 찾을 수 없습니다."
         )

    pipeline = redis_conn.pipeline()
    for key in sorted_keys:
        pipeline.get(key)
    
    all_data_values = await pipeline.execute()

    final_schedule_list: List[DailyScheduleResponse] = []
    
    for i, data_value in enumerate(all_data_values):
        if data_value:
            try:
                # data_value가 이미 str일 수 있으므로(decode_responses=True),
                # bytes인 경우에만 decode를 수행합니다.
                if isinstance(data_value, bytes):
                    data_str = data_value.decode('utf-8')
                else:
                    data_str = str(data_value) # str 또는 다른 타입일 경우 문자열로 변환
                    
                schedule_data_json = json.loads(data_str)
                
                validated_schedule = DailyScheduleResponse(**schedule_data_json)
                final_schedule_list.append(validated_schedule)
                
            except json.JSONDecodeError:
                print(f"경고: JSON 파싱 오류 - 키 {sorted_keys[i]}")
            except Exception as e:
                print(f"경고: 데이터 검증 오류 ({sorted_keys[i]}): {e}")
            
    if not final_schedule_list:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, 
            detail="일정 데이터를 찾았으나, 처리 가능한 유효한 데이터가 없습니다."
        )

    return final_schedule_list