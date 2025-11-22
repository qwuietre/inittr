import os
from dotenv import load_dotenv
import httpx
import redis.asyncio as redis
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, status, Query
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime, timedelta

from back.Pycomponent.LogSign import get_current_user_id
from back.dependencies import get_redis_from_pool

load_dotenv()

CLIENT_ID = os.getenv("AMADEUS_CLIENT_ID")
CLIENT_SECRET = os.getenv("AMADEUS_CLIENT_SECRET")
TOKEN_URL = "https://api.amadeus.com/v1/security/oauth2/token"
FLIGHT_API_URL = "https://api.amadeus.com/v2/shopping/flight-offers"
AIRPORT_API_URL = "https://api.amadeus.com/v1/reference-data/locations"

if any(v is None for v in [CLIENT_ID, CLIENT_SECRET]):
    raise ValueError("API 관련 서버 파일(.env 파일)에 문제가 발생했습니다.")

class DateTimeRange(BaseModel):
    date: str = Field(..., example="2025-07-25", description="기준 날짜 (YYYY-MM-DD)")
    time: Optional[str] = Field(None, example="10:30", description="기준 시간 (HH:MM)")
    timeWindow: Optional[str] = Field(None, pattern=r"^([1-9]|10|11|12)H$", example="2H", description="시간 범위 확장 (1H-12H)")

class OriginDestination(BaseModel):
    id: str = Field(..., description="여정의 고유 ID")
    originLocationCode: str = Field(..., min_length=3, max_length=3, description="출발 공항 IATA 코드")
    destinationLocationCode: str = Field(..., min_length=3, max_length=3, description="도착 공항 IATA 코드")
    departureDateTimeRange: DateTimeRange = Field(..., description="출발 날짜 및 시간 범위")

class Traveler(BaseModel):
    id: str = Field(..., description="여행자의 고유 ID")
    travelerType: str = Field(..., example="ADULT", description="여행자 유형 (ADULT, CHILD)")

class CabinRestriction(BaseModel):
    cabin: str = Field(..., example="ECONOMY", description="좌석 등급 (ECONOMY, PREMIUM_ECONOMY, BUSINESS, FIRST)")
    coverage: str = Field(..., example="ALL_SEGMENTS", description="적용 범위 (MOST_SEGMENTS, AT_LEAST_ONE_SEGMENT, ALL_SEGMENTS)")
    originDestinationIds: List[str] = Field(..., description="이 제한이 적용될 여정 ID 목록")

class ConnectionRestriction(BaseModel):
    maxNumberOfConnections: Optional[int] = Field(
        None, 
        ge=0, 
        le=2, 
        description="각 여정의 최대 연결 횟수 (0:직항, 1:1회 경유, 2:2회 경유). None일 경우 제한 없음."
    )

class FlightFilters(BaseModel):
    cabinRestrictions: Optional[List[CabinRestriction]] = Field(None, description="좌석 등급 제한 목록")
    connectionRestriction: Optional[ConnectionRestriction] = Field(None, description="연결 제한 조건")

class SearchCriteria(BaseModel):
    flightFilters: Optional[FlightFilters] = Field(None, description="항공편 필터")
    maxFlightOffers: Optional[int] = Field(250, ge=1, le=250, description="반환될 최대 항공편 결과 수 (최대 250)")

class FlightSearchRequest(BaseModel):
    originDestinations: List[OriginDestination] = Field(..., min_items=1, description="출발지 및 도착지 여정 목록")
    travelers: List[Traveler] = Field(..., min_items=1, description="여행자 목록")
    sources: List[str] = Field(["GDS"], description="데이터 소스 목록 (예: GDS)")
    searchCriteria: Optional[SearchCriteria] = Field(None, description="추가 검색 조건")
    maxConnections: Optional[int] = Field(
        None, 
        ge=0, 
        le=2, 
        description="최대 연결 횟수 (0:직항, 1:1회 경유, 2:2회 경유). None이면 제한 없음."
    )

class AirportSearchResponse(BaseModel):
    name: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    iataCode: Optional[str] = None

class AirportData(BaseModel):
    origination: str
    destination: str
    originiataCode: str
    destinationiataCode: str
    originLatitude: float
    originLongitude: float
    destinationLatitude: float
    destinationLongitude: float
    flightDuration: Optional[str] = None
    saved_at: Optional[str] = None
    ttl_seconds: Optional[int] = None

router = APIRouter()

amadeus_token_cache = {
    "token": None,
    "expires_at": datetime.now()
}

async def get_amadeus_auth_token() -> str:

    if amadeus_token_cache["token"] and datetime.now() < amadeus_token_cache["expires_at"]:
        return amadeus_token_cache["token"]

    payload = {
        "grant_type": "client_credentials",
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
    }
    
    async with httpx.AsyncClient() as client:
        try:
            response = await client.post(TOKEN_URL, data=payload, timeout=10)
            response.raise_for_status()
            auth_response = response.json()
            
            token = auth_response.get("access_token")
            expires_in = auth_response.get("expires_in", 3600) 
            
            if not token:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Amadeus 인증 토큰 발급에 실패했습니다."
                )

            amadeus_token_cache["token"] = token
            amadeus_token_cache["expires_at"] = datetime.now() + timedelta(seconds=expires_in - 60)
            
            return token
            
        except httpx.HTTPStatusError as e:
            raise HTTPException(
                status_code=e.response.status_code,
                detail=f"Amadeus 인증 API 오류: {e.response.text}"
            )
        except httpx.RequestError as e:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Amadeus 인증 요청 중 네트워크 오류 발생: {e}"
            )

AIRPORTS_DF = None
try:
    csv_path = os.path.join("back", "통합된_공항정보.csv")
    AIRPORTS_DF = pd.read_csv(csv_path, encoding='UTF-8')
    print("공항 정보 CSV 파일 로딩 성공.")
except FileNotFoundError:
    print(f"{csv_path} 파일을 찾을 수 없습니다.")
except Exception as e:
    print(f"Amadeus API로 대체 검색 시도.")

@router.get(
    "/airports",
    summary="공항 정보 검색",
    response_model=Dict[str, List[AirportSearchResponse]]
)
async def get_airports_route(
    keyword: str = Query(..., min_length=2, description="검색할 도시 또는 공항 키워드"),
    page: int = Query(0, ge=0, description="페이지 오프셋 (10개 단위)"),
    redis_client: redis.Redis = Depends(get_redis_from_pool)
):
    if AIRPORTS_DF is not None:
        try:
            df_filtered = AIRPORTS_DF[
                AIRPORTS_DF['한글공항명'].str.contains(keyword, case=False, na=False) |
                AIRPORTS_DF['영문공항명'].str.contains(keyword, case=False, na=False) |
                AIRPORTS_DF['한글국가명'].str.contains(keyword, case=False, na=False) |
                AIRPORTS_DF['공항코드1(IATA)'].str.contains(keyword.upper(), case=False, na=False)
            ]

            csv_results = []
            for _, row in df_filtered.iterrows():
                csv_results.append({
                    "name": row.get('한글공항명') or row.get('영문공항명'),
                    "latitude": row.get('lat'),
                    "longitude": row.get('lon'),
                    "iataCode": row.get('공항코드1(IATA)')
                })
            
            if csv_results:
                for airport_data in csv_results:
                    redis_key = f"airport_data:{airport_data['iataCode']}"
                    redis_client.hset(redis_key, mapping=airport_data)
                    redis_client.expire(redis_key, timedelta(days=7))
                return {"airports": csv_results}

        except Exception as e:
            print(f"Amadeus API로 대체")

    token = await get_amadeus_auth_token()
    headers = {"Authorization": f"Bearer {token}"}
    params = {
        "keyword": keyword,
        "subType": "AIRPORT",
        "page[offset]": page * 10
    }

    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(AIRPORT_API_URL, headers=headers, params=params, timeout=10)
            response.raise_for_status()

            data = response.json()
            filtered_airports = [
                {
                    "name": airport.get("name"),
                    "latitude": airport.get("geoCode", {}).get("latitude"),
                    "longitude": airport.get("geoCode", {}).get("longitude"),
                    "iataCode": airport.get("iataCode"),
                }
                for airport in data.get("data", [])
                if airport.get("geoCode") and airport.get("iataCode")
            ]
            return {"airports": filtered_airports}
        except httpx.HTTPStatusError as e:
            raise HTTPException(
                status_code=e.response.status_code,
                detail=f"공항 검색 실패: Amadeus API 응답 오류 - {e.response.text}"
            )
        except httpx.RequestError as e:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"공항 검색 요청 중 네트워크 오류 발생: {e}"
            )

@router.post(
    "/save-airport-data",
    summary="사용자별 공항 정보 쌍 저장",
    response_model=Dict[str, str]
)
async def save_airport_data(
    data: AirportData,
    user_id: str = Depends(get_current_user_id),
    redis_client: redis.Redis = Depends(get_redis_from_pool)
):
    current_time = datetime.now().isoformat()
    data.saved_at = current_time

    origination_key = f"user:{user_id}:airport:origination"
    destination_key = f"user:{user_id}:airport:destination"

    origin_data = {
        "iataCode": data.originiataCode,
        "name": data.origination,
        "latitude": str(data.originLatitude),
        "longitude": str(data.originLongitude)
    }
    
    if data.flightDuration:
        origin_data["flightDuration"] = data.flightDuration
    
    destination_data = {
        "iataCode": data.destinationiataCode,
        "name": data.destination,
        "latitude": str(data.destinationLatitude),
        "longitude": str(data.destinationLongitude)
    }
    
    await redis_client.hset(origination_key, mapping=origin_data)

    await redis_client.hset(destination_key, mapping=destination_data)

    return {"message": "공항 정보가 성공적으로 저장되었습니다."}

@router.get(
    "/get-airport-data",
    summary="사용자별 공항 정보 쌍 조회",
    response_model=Dict[str, Any]
)
async def get_airport_data(
    user_id: str = Depends(get_current_user_id),
    redis_client: redis.Redis = Depends(get_redis_from_pool)
):
    origination_key = f"user:{user_id}:airport:origination"
    destination_key = f"user:{user_id}:airport:destination"
    
    origin_data = await redis_client.hgetall(origination_key)
    destination_data = await redis_client.hgetall(destination_key)

    if not origin_data and not destination_data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"사용자 '{user_id}'의 Redis에 저장된 공항 정보가 없습니다."
        )

    return {
        "origin": origin_data if origin_data else None,
        "destination": destination_data if destination_data else None,
    }

@router.post("/search-flights", summary="항공권 검색")
async def search_flights(
    request_body: FlightSearchRequest,
    user_id: str = Depends(get_current_user_id)
):
    token = await get_amadeus_auth_token()
    headers = {"Authorization": f"Bearer {token}"}

    amadeus_request_body = request_body.model_dump(by_alias=True, exclude_none=True, exclude={"maxConnections"})

    for od in amadeus_request_body.get("originDestinations", []):
        if od.get("departureDateTimeRange") and od["departureDateTimeRange"].get("time"):
            od["departureDateTimeRange"]["time"] += ":00"

    if request_body.maxConnections is not None:
        if "searchCriteria" not in amadeus_request_body:
            amadeus_request_body["searchCriteria"] = {}
        if "flightFilters" not in amadeus_request_body["searchCriteria"]:
            amadeus_request_body["searchCriteria"]["flightFilters"] = {}
        if "connectionRestriction" not in amadeus_request_body["searchCriteria"]["flightFilters"]:
            amadeus_request_body["searchCriteria"]["flightFilters"]["connectionRestriction"] = {}
        
        amadeus_request_body["searchCriteria"]["flightFilters"]["connectionRestriction"]["maxNumberOfConnections"] = \
            request_body.maxConnections

    async with httpx.AsyncClient() as client:
        try:
            response = await client.post(FLIGHT_API_URL, headers=headers, json=amadeus_request_body, timeout=30)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as e:
            raise HTTPException(
                status_code=e.response.status_code,
                detail=f"항공권 검색 실패: Amadeus API 응답 오류 - {e.response.text}"
            )
        except httpx.RequestError as e:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"항공권 검색 요청 중 네트워크 오류 발생: {e}"
            )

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