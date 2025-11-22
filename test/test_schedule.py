import pytest
from unittest.mock import AsyncMock, Mock, patch
from fastapi import FastAPI, status
from fastapi.testclient import TestClient
from typing import List, Dict, Any
import json
from datetime import timedelta

# 원본 라우터 파일의 경로를 가정합니다.
# NOTE: 'back.Pycomponent.Schedules' 모듈이 해당 라우터 코드를 포함하고 있다고 가정합니다.
from back.Pycomponent.Schedules import (
    router, ScheduleItem, get_current_user_id, get_redis_from_pool
)

# ----------------------------------------------------------------------
# Constants and Dependencies Overrides
# ----------------------------------------------------------------------

TEST_USER_ID = "test_schedule_user"
TEST_SCHEDULE_ID = "a1b2c3d4-e5f6-7890-abcd-1234567890ab"
TEST_SCHEDULE_KEY = f"user:{TEST_USER_ID}:schedule"
TEST_EXCLUDE_KEY = f"user:{TEST_USER_ID}:generated_path:temp"

async def override_get_current_user_id():
    """FastAPI get_current_user_id 의존성을 대체합니다."""
    return TEST_USER_ID

# clear_session_data 테스트를 위한 비동기 이터레이터 Mock 함수 정의
async def async_iter(items: List[str]):
    """Async Generator를 모방하여 값을 yield합니다."""
    for item in items:
        yield item

# ----------------------------------------------------------------------
# Fixtures
# ----------------------------------------------------------------------

@pytest.fixture
def mock_redis():
    """Redis 클라이언트 Mock 및 scan_iter 설정"""
    mock_r = AsyncMock()

    # Schedule Data for GET tests
    mock_schedule_data = {
        TEST_SCHEDULE_ID.encode('utf-8'): json.dumps({
            "startDateTime": "2025-10-25T10:00:00Z",
            "endDateTime": "2025-10-25T11:00:00Z"
        }).encode('utf-8'),
    }

    # hgetall side effect setup (for test_get_all_schedules_success)
    mock_r.hgetall.return_value = mock_schedule_data

    # scan_iter setup for clear session tests
    mock_r.scan_iter = Mock(
        return_value=async_iter([
            TEST_SCHEDULE_KEY,
            "user:test_schedule_user:other_data",
            TEST_EXCLUDE_KEY
        ])
    )
    
    # hdel side effect setup (for delete tests)
    mock_r.hdel.return_value = 1 # Assume successful deletion by default
    
    # hset side effect setup
    mock_r.hset.return_value = 1
    mock_r.expire.return_value = 1
    mock_r.delete.return_value = 2

    return mock_r

@pytest.fixture
def fastapi_app(mock_redis):
    """FastAPI 앱 및 의존성 재정의 설정"""
    app = FastAPI()
    app.include_router(router)

    # Redis와 User ID 의존성 재정의
    app.dependency_overrides[get_current_user_id] = override_get_current_user_id
    app.dependency_overrides[get_redis_from_pool] = lambda: mock_redis
    
    return app

@pytest.fixture
def client(fastapi_app):
    """TestClient 인스턴스"""
    return TestClient(fastapi_app)

# ----------------------------------------------------------------------
# Endpoint Tests
# ----------------------------------------------------------------------

@pytest.mark.asyncio
async def test_add_or_update_schedule_success(client, mock_redis):
    """POST /schedule 성공 테스트: Redis HSET 호출 검증"""
    schedule_data = {
        "id": TEST_SCHEDULE_ID,
        "startDateTime": "2025-11-01T09:00:00Z",
        "endDateTime": "2025-11-01T10:30:00Z"
    }
    
    response = client.post("/schedule", json=schedule_data)
    
    assert response.status_code == status.HTTP_201_CREATED
    data = response.json()
    assert "저장/업데이트되었습니다" in data["message"]
    assert data["schedule_id"] == TEST_SCHEDULE_ID

    # hset 호출 검증
    # item_data = item.model_dump(exclude={'id'}) -> {'startDateTime': '...', 'endDateTime': '...'}
    expected_value = json.dumps({k: v for k, v in schedule_data.items() if k != 'id'})
    mock_redis.hset.assert_called_once()
    
    # 호출 인자 검증 (위치 인수 사용)
    hset_call_args = mock_redis.hset.call_args_list[0][0] # [0]은 args (위치 인수 튜플)
    
    # --- 수정 시작: 위치 인수를 사용하여 검증 ---
    assert hset_call_args[0] == TEST_SCHEDULE_KEY # key
    assert hset_call_args[1] == TEST_SCHEDULE_ID # field
    assert hset_call_args[2] == expected_value # value
    # --- 수정 종료 ---

    # expire 호출 검증 (2시간)
    mock_redis.expire.assert_called_once_with(TEST_SCHEDULE_KEY, timedelta(hours=2))

@pytest.mark.asyncio
async def test_get_all_schedules_success(client, mock_redis):
    """GET /schedules 성공 테스트: Redis HGETALL 후 역직렬화 검증"""
    # mock_redis fixture에서 hgetall 결과를 이미 설정했습니다.
    response = client.get("/schedules")
    
    assert response.status_code == status.HTTP_200_OK
    data: List[Dict[str, Any]] = response.json()
    
    assert len(data) == 1
    item = data[0]
    assert item["id"] == TEST_SCHEDULE_ID
    assert item["startDateTime"] == "2025-10-25T10:00:00Z"
    assert item["endDateTime"] == "2025-10-25T11:00:00Z"
    
    mock_redis.hgetall.assert_called_once_with(TEST_SCHEDULE_KEY)

@pytest.mark.asyncio
async def test_get_all_schedules_empty(client, mock_redis):
    """GET /schedules 데이터 없음 테스트"""
    mock_redis.hgetall.return_value = {} # 빈 딕셔너리 반환 설정
    
    response = client.get("/schedules")
    
    assert response.status_code == status.HTTP_200_OK
    assert response.json() == []
    
    mock_redis.hgetall.assert_called_once_with(TEST_SCHEDULE_KEY)


@pytest.mark.asyncio
async def test_delete_schedule_success(client, mock_redis):
    """DELETE /schedule/{schedule_id} 성공 테스트"""
    schedule_id_to_delete = "id_to_delete"
    mock_redis.hdel.return_value = 1 # 1개의 필드가 삭제됨
    
    response = client.delete(f"/schedule/{schedule_id_to_delete}")
    
    assert response.status_code == status.HTTP_200_OK
    assert f"일정(ID: {schedule_id_to_delete})이 삭제되었습니다." in response.json()["message"]
    
    mock_redis.hdel.assert_called_once_with(TEST_SCHEDULE_KEY, schedule_id_to_delete)

@pytest.mark.asyncio
async def test_delete_schedule_not_found(client, mock_redis):
    """DELETE /schedule/{schedule_id} 일정 없음 테스트"""
    schedule_id_to_delete = "nonexistent_id"
    mock_redis.hdel.return_value = 0 # 0개의 필드가 삭제됨
    
    response = client.delete(f"/schedule/{schedule_id_to_delete}")
    
    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert "을 찾을 수 없습니다." in response.json()["detail"]
    
    mock_redis.hdel.assert_called_once_with(TEST_SCHEDULE_KEY, schedule_id_to_delete)

@pytest.mark.asyncio
async def test_clear_session_data_success(client, mock_redis):
    """POST /clear-session 성공 테스트: 제외 로직 포함"""
    # mock_redis fixture에서 scan_iter는 3개 키를 반환하며, 2개만 삭제 대상입니다.
    # scan_iter를 다시 설정하여 테스트 간 격리를 유지합니다.
    mock_redis.scan_iter.return_value = async_iter([
        TEST_SCHEDULE_KEY,
        "user:test_schedule_user:other_data",
        TEST_EXCLUDE_KEY
    ])
    mock_redis.delete.reset_mock() # delete 호출 카운트 초기화
    
    response = client.post("/clear-session")
    
    assert response.status_code == status.HTTP_200_OK
    assert "2개의 세션 데이터가 삭제되었습니다." in response.json()["message"]
    
    mock_redis.delete.assert_called_once()
    
    deleted_keys = set(mock_redis.delete.call_args[0])
    expected_keys = {TEST_SCHEDULE_KEY, "user:test_schedule_user:other_data"}
    
    assert deleted_keys == expected_keys

@pytest.mark.asyncio
async def test_clear_session_data_no_keys_to_delete(client, mock_redis):
    """POST /clear-session 삭제할 키 없음 테스트"""
    # scan_iter가 제외해야 할 키만 반환하도록 설정
    mock_redis.scan_iter.return_value = async_iter([TEST_EXCLUDE_KEY])
    mock_redis.delete.reset_mock()
    
    response = client.post("/clear-session")
    
    assert response.status_code == status.HTTP_200_OK
    assert response.json()["message"] == "삭제할 세션 데이터가 없습니다."
    
    mock_redis.delete.assert_not_called()