import pytest
from unittest.mock import AsyncMock, patch, Mock
from datetime import datetime, timedelta
import json
import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastapi import status, HTTPException

from back.Pycomponent.Airport import ( 
    get_amadeus_auth_token, 
    amadeus_token_cache, 
    AIRPORT_API_URL, 
    FLIGHT_API_URL, 
    router,
    FlightSearchRequest,
    OriginDestination,
    DateTimeRange,
    Traveler,
    get_redis_from_pool
)
from back.Pycomponent.LogSign import get_current_user_id 

# ----------------------------------------------------------------------
# 픽스처 (Fixtures) 설정
# ----------------------------------------------------------------------

async def override_get_current_user_id():
    return "test_user"

async def async_iter(items):
    for item in items:
        yield item 

@pytest.fixture
def mock_redis():
    mock_r = AsyncMock()
    mock_r.hset.return_value = 1
    mock_r.expire.return_value = 1
    
    mock_r.hgetall.side_effect = [
        {"iataCode": "ICN", "name": "Incheon", "latitude": "37.47", "longitude": "126.45"}, 
        {"iataCode": "LAX", "name": "Los Angeles", "latitude": "33.94", "longitude": "-118.40"}
    ]
    
    mock_r.scan_iter = Mock(
        return_value=async_iter([
            "user:test_user:airport:origination", 
            "user:test_user:airport:destination", 
            "user:test_user:generated_path:temp"
        ])
    )
    mock_r.delete.return_value = 2
    return mock_r

@pytest.fixture
def fastapi_app(mock_redis):
    app = FastAPI()
    app.include_router(router)
    app.state.redis = mock_redis
    
    app.dependency_overrides[get_current_user_id] = override_get_current_user_id
    
    return app

@pytest.fixture
def client(fastapi_app):
    return TestClient(fastapi_app)

class MockResponse(httpx.Response):
    def __init__(self, status_code, json_data=None, text_data=None, url="http://test"):
        super().__init__(status_code=status_code, request=httpx.Request("GET", url=url))
        self._json_data = json_data
        if text_data is not None:
            self._content = text_data.encode('utf-8')
        elif json_data is not None:
            self._content = json.dumps(json_data).encode('utf-8')
        
    def json(self):
        return self._json_data

@pytest.fixture
def amadeus_auth_response():
    return MockResponse(
        status_code=200, 
        json_data={"access_token": "TEST_TOKEN_12345", "expires_in": 3600}
    )

@pytest.fixture
def amadeus_airport_response():
    return MockResponse(
        status_code=200, 
        json_data={
            "data": [
                {
                    "name": "Incheon Intl Airport",
                    "iataCode": "ICN",
                    "geoCode": {"latitude": 37.47, "longitude": 126.45}
                }
            ]
        }
    )

@pytest.fixture
def amadeus_flight_response():
    return MockResponse(
        status_code=200, 
        json_data={"data": [{"id": "flight1", "price": 500}]}
    )


# ----------------------------------------------------------------------
# 테스트 함수: Amadeus 인증 토큰 로직
# ----------------------------------------------------------------------

@pytest.fixture(autouse=True)
def reset_amadeus_cache():
    amadeus_token_cache["token"] = None
    amadeus_token_cache["expires_at"] = datetime.now() - timedelta(seconds=1)
    yield
    amadeus_token_cache["token"] = None
    amadeus_token_cache["expires_at"] = datetime.now() - timedelta(seconds=1)

@pytest.mark.asyncio
@patch('httpx.AsyncClient.post')
async def test_get_amadeus_auth_token_refresh(mock_post, amadeus_auth_response):
    mock_post.return_value = amadeus_auth_response
    
    token = await get_amadeus_auth_token()
    
    assert token == "TEST_TOKEN_12345"
    assert amadeus_token_cache["token"] == "TEST_TOKEN_12345"
    mock_post.assert_called_once()
    assert amadeus_token_cache["expires_at"] > datetime.now()

@pytest.mark.asyncio
@patch('httpx.AsyncClient.post')
async def test_get_amadeus_auth_token_cached_valid(mock_post):
    amadeus_token_cache["token"] = "FRESH_TOKEN_456"
    amadeus_token_cache["expires_at"] = datetime.now() + timedelta(minutes=5)
    
    token = await get_amadeus_auth_token()
    
    assert token == "FRESH_TOKEN_456"
    mock_post.assert_not_called()

# ----------------------------------------------------------------------
# 테스트 함수: /airports 엔드포인트 로직 (Amadeus API 폴백 테스트)
# ----------------------------------------------------------------------

@pytest.mark.asyncio
@patch('httpx.AsyncClient.get')
@patch('back.Pycomponent.Airport.get_amadeus_auth_token', new=AsyncMock(return_value="FAKE_TOKEN"))
@patch('back.Pycomponent.Airport.AIRPORTS_DF', new=None)
async def test_get_airports_route_fallback_to_amadeus(mock_get, amadeus_airport_response, client):
    mock_get.return_value = amadeus_airport_response
    
    response = client.get(f"/airports?keyword=Seoul&page=0")

    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert len(data["airports"]) > 0
    assert data["airports"][0]["iataCode"] == "ICN"
    mock_get.assert_called_once()
    
# ----------------------------------------------------------------------
# 테스트 함수: /save-airport-data 및 /get-airport-data (Redis 로직)
# ----------------------------------------------------------------------

@pytest.mark.asyncio
async def test_save_airport_data(client, mock_redis):
    airport_data = {
        "origination": "Incheon",
        "destination": "Los Angeles",
        "originiataCode": "ICN",
        "destinationiataCode": "LAX",
        "originLatitude": 37.47,
        "originLongitude": 126.45,
        "destinationLatitude": 33.94,
        "destinationLongitude": -118.40,
        "flightDuration": "10H30M"
    }

    response = client.post("/save-airport-data", json=airport_data)

    assert response.status_code == status.HTTP_200_OK
    assert response.json()["message"] == "공항 정보가 성공적으로 저장되었습니다."
    
    assert mock_redis.hset.call_count == 2
    
    origin_call_args = mock_redis.hset.call_args_list[0][1]['mapping']
    assert origin_call_args["iataCode"] == "ICN"
    assert origin_call_args["latitude"] == "37.47"
    assert origin_call_args["flightDuration"] == "10H30M"

@pytest.mark.asyncio
async def test_get_airport_data_success(client, mock_redis):
    response = client.get("/get-airport-data")

    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    
    assert data["origin"]["iataCode"] == "ICN"
    assert data["destination"]["name"] == "Los Angeles"

# ----------------------------------------------------------------------
# 테스트 함수: /search-flights 엔드포인트 로직
# ----------------------------------------------------------------------

@pytest.mark.asyncio
@patch('httpx.AsyncClient.post')
@patch('back.Pycomponent.Airport.get_amadeus_auth_token', new=AsyncMock(return_value="FLIGHT_TOKEN"))
async def test_search_flights_success(mock_post, amadeus_flight_response, client):
    mock_post.return_value = amadeus_flight_response
    
    request_body = FlightSearchRequest(
        originDestinations=[
            OriginDestination(
                id="1", 
                originLocationCode="ICN", 
                destinationLocationCode="LAX", 
                departureDateTimeRange=DateTimeRange(date="2025-12-25", time="15:00") 
            )
        ],
        travelers=[Traveler(id="1", travelerType="ADULT")],
        sources=["GDS"],
        maxConnections=1
    )

    response = client.post("/search-flights", json=request_body.model_dump(by_alias=True))

    assert response.status_code == status.HTTP_200_OK
    
    mock_post.assert_called_once()
    
    called_json_body = mock_post.call_args[1]['json']
    
    assert called_json_body["originDestinations"][0]["departureDateTimeRange"]["time"] == "15:00:00"
    
    conn_restriction = called_json_body["searchCriteria"]["flightFilters"]["connectionRestriction"]
    assert conn_restriction["maxNumberOfConnections"] == 1


# ----------------------------------------------------------------------
# 테스트 함수: /clear-session 엔드포인트 로직 (검증 강화)
# ----------------------------------------------------------------------

@pytest.mark.asyncio
async def test_clear_session_data(client, mock_redis):
    response = client.post("/clear-session")
    
    assert response.status_code == status.HTTP_200_OK
    assert "2개의 세션 데이터가 삭제되었습니다." in response.json()["message"]
    
    mock_redis.delete.assert_called_once() 
    
    deleted_keys = set(mock_redis.delete.call_args[0])
    expected_keys = {
        "user:test_user:airport:origination",
        "user:test_user:airport:destination"
    }
    
    assert deleted_keys == expected_keys
    
@pytest.mark.asyncio
async def test_clear_session_data_no_keys_to_delete(client, mock_redis):
    
    mock_redis.scan_iter.return_value = async_iter(["user:test_user:generated_path:temp"])
    
    response = client.post("/clear-session")
    
    assert response.status_code == status.HTTP_200_OK
    assert response.json()["message"] == "삭제할 세션 데이터가 없습니다."
    mock_redis.delete.assert_not_called()
