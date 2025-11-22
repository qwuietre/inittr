import json
import redis.asyncio as redis
from dotenv import load_dotenv
from typing import Optional, List
from fastapi import HTTPException, status, APIRouter, Depends
from pydantic import BaseModel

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
    summary="전체 일정 조회",
    description="저장된 모든 일차별 데이터 반환"
)
async def get_my_all_schedules(
    user_id: str = Depends(get_current_user_id),
    redis_conn: redis.Redis = Depends(get_redis_from_pool)
):
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, 
            detail="인증 필요"
        )

    scan_pattern = f'user:{user_id}:{PATH_PREFIX}:*:day:*'
    
    try:
        # Redis 키 스캔
        all_keys_str = [key async for key in redis_conn.scan_iter(match=scan_pattern)]
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, 
            detail=f"Redis 스캔 오류: {e}"
        )

    if not all_keys_str:
        raise HTTPException(
            status_code=status.HTTP_204_NO_CONTENT,
            detail="일정 없음"
        )

    sorted_keys_info = []
    for key_str in all_keys_str:
        try:
            # 키 파싱
            parts = key_str.split(':')
            
            save_id = int(parts[3]) 
            day_index = int(parts[5])
            
            sorted_keys_info.append((save_id, day_index, key_str))
        except (IndexError, ValueError, UnicodeDecodeError):
            print(f"키 파싱 오류: {key_str}")
            continue
            
    # 정렬 및 리스트 생성
    sorted_keys_info.sort(key=lambda x: (x[0], x[1]))
    sorted_keys = [key for _, _, key in sorted_keys_info]

    if not sorted_keys:
         raise HTTPException(
             status_code=status.HTTP_404_NOT_FOUND, 
             detail="유효 키 없음"
         )

    # 데이터 일괄 조회
    pipeline = redis_conn.pipeline()
    for key in sorted_keys:
        pipeline.get(key)
    
    all_data_values = await pipeline.execute()

    final_schedule_list: List[DailyScheduleResponse] = []
    
    for i, data_value in enumerate(all_data_values):
        if data_value:
            try:
                # 디코딩 및 검증
                if isinstance(data_value, bytes):
                    data_str = data_value.decode('utf-8')
                else:
                    data_str = str(data_value)
                    
                schedule_data_json = json.loads(data_str)
                
                validated_schedule = DailyScheduleResponse(**schedule_data_json)
                final_schedule_list.append(validated_schedule)
                
            except json.JSONDecodeError:
                print(f"JSON 오류: {sorted_keys[i]}")
            except Exception as e:
                print(f"검증 오류 ({sorted_keys[i]}): {e}")
            
    if not final_schedule_list:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, 
            detail="유효 데이터 없음"
        )

    return final_schedule_list