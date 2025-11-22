import os
from dotenv import load_dotenv
from fastapi import APIRouter, HTTPException, Depends, status
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
import httpx
import redis

from back.Pycomponent.LogSign import get_current_user_id
from back.dependencies import get_redis_from_pool

load_dotenv()

router = APIRouter()

GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
PLACES_NEARBY_SEARCH_API_URL = "https://maps.googleapis.com/maps/api/place/nearbysearch/json"
PLACES_TEXT_SEARCH_API_URL = "https://maps.googleapis.com/maps/api/place/textsearch/json"
GEOCODING_API_URL = "https://maps.googleapis.com/maps/api/geocode/json"
PLACE_PHOTO_API_URL = "https://maps.googleapis.com/maps/api/place/photo"

async def get_coordinates_from_address(address: str) -> Optional[Dict[str, float]]:
    params = {
        "address": address,
        "key": GOOGLE_API_KEY
    }
    async with httpx.AsyncClient() as client:
        response = await client.get(GEOCODING_API_URL, params=params)
        response.raise_for_status()
        data = response.json()

        if data['status'] == 'OK' and data['results']:
            return data['results'][0]['geometry']['location']
        return None

async def get_google_places(
    api_url: str,
    params: Dict[str, Any]
):
    results = []
    token = None
    place_ids = set()

    while True:
        current_params = params.copy()
        if token:
            current_params["pagetoken"] = token

        async with httpx.AsyncClient() as client:
            response = await client.get(api_url, params=current_params)
            response.raise_for_status()
            data = response.json()

        for place in data.get("results", []):
            place_id = place.get("place_id")
            if place_id and place_id not in place_ids:
                photo_url = None
                if place.get("photos"):
                    photo_reference = place["photos"][0].get("photo_reference")
                    if photo_reference:
                        photo_url = (
                            f"{PLACE_PHOTO_API_URL}?"
                            f"maxwidth=400&"
                            f"photoreference={photo_reference}&"
                            f"key={GOOGLE_API_KEY}"
                        )

                results.append({
                    "id": place_id,
                    "name": place.get("name"),
                    "location": {
                        "lat": place["geometry"]["location"]["lat"],
                        "lng": place["geometry"]["location"]["lng"],
                    },
                    "address": place.get("vicinity"),
                    "rating": place.get("rating"),
                    "user_ratings_total": place.get("user_ratings_total", 0),
                    "price_level": place.get("price_level"),
                    "photo": photo_url
                })
                place_ids.add(place_id)

        token = data.get("next_page_token")
        if not token or len(results) >= 60:
            break

    return {"results": results}


class SearchRequest(BaseModel):
    query: str
    category: Optional[str] = None
    sub_category: Optional[str] = None
    price_range: Optional[int] = None
    search_mode: str

@router.post("/search")
async def search_restaurants(
    request: SearchRequest
):
    VALID_CATEGORIES = ["restaurant", "cafe", "bakery", "bar", "food_market"]

    if request.category is not None and request.category not in VALID_CATEGORIES:
            raise HTTPException(
                status_code=400,
                detail=f"유효하지 않은 카테고리입니다. 다음 중 하나를 선택해주세요: {', '.join(VALID_CATEGORIES)}"
            )
    
    place_type_param = request.category
    keyword_param = None
    
    if place_type_param == "restaurant" and request.sub_category:
        keyword_param = request.sub_category
    
    min_price_level = request.price_range
    max_price_level = request.price_range

    api_to_use = PLACES_NEARBY_SEARCH_API_URL

    search_params = {
        "key": GOOGLE_API_KEY
    }

    if request.search_mode == 'placeName':
        coords = await get_coordinates_from_address(request.query)
        if not coords:
            raise HTTPException(status_code=404, detail="입력하신 장소의 위치를 찾을 수 없습니다.")
        target_location_coords = f"{coords['lat']},{coords['lng']}"
        
        search_params["location"] = target_location_coords
        search_params["radius"] = 25000
        if place_type_param:
            search_params["type"] = place_type_param
        if keyword_param:
            search_params["keyword"] = keyword_param
        if min_price_level is not None:
            search_params["minprice"] = min_price_level
        if max_price_level is not None:
            search_params["maxprice"] = max_price_level
        api_to_use = PLACES_NEARBY_SEARCH_API_URL

    elif request.search_mode == 'specificLocation':
        search_params["query"] = request.query
        
        coords = await get_coordinates_from_address(request.query)
        if not coords:
            raise HTTPException(status_code=404, detail="입력하신 장소의 위치를 찾을 수 없습니다.")
        target_location_coords = f"{coords['lat']},{coords['lng']}"
        search_params["location"] = target_location_coords
        search_params["radius"] = 1000
        
        if place_type_param:
            search_params["type"] = place_type_param
        
        api_to_use = PLACES_TEXT_SEARCH_API_URL

    else:
        raise HTTPException(status_code=400, detail="유효하지 않은 검색 모드입니다.")

    try:
        data = await get_google_places(
            api_url=api_to_use,
            params=search_params
        )
        return data["results"]
    except httpx.HTTPStatusError as e:
        error_detail = e.response.json() if e.response.text else "Google Places API 호출 오류"
        raise HTTPException(status_code=e.response.status_code, detail=f"Google Places API 오류: {error_detail}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"서버 내부 오류 발생: {str(e)}")

class RestaurantData(BaseModel):
    name: str
    latitude: float
    longitude: float
    price_range: Optional[int] = None
    duration: Optional[int] = None

@router.post("/save") 
async def save_restaurants(data_list: List[RestaurantData]):
    raise HTTPException(status_code=501, detail="이 엔드포인트는 현재 구현되지 않았거나 더 이상 사용되지 않습니다.")


class PlaceData(BaseModel):
    name: str
    latitude: float
    longitude: float
    category: Optional[str] = None
    price_range: Optional[int] = None
    duration: Optional[int] = None

@router.post("/save-place")
async def save_place(
    data: PlaceData,
    user_id: str = Depends(get_current_user_id),
    r: redis.Redis = Depends(get_redis_from_pool)
):
    
    category = data.category.lower() if data.category else 'unknown'
    
    if category == "restaurant":
        redis_prefix = "restaurant"
        
    elif category in ["cafe", "bakery", "food_market"]:
        redis_prefix = "attraction"
        
    elif category == "bar":
        redis_prefix = "bar"
        
    else:
        redis_prefix = "attraction"
        
    try:
        redis_key = f"user:{user_id}:{redis_prefix}:{data.name}"

        place_details = {
            "name": data.name,
            "latitude": str(data.latitude), 
            "longitude": str(data.longitude),
            "price_range": str(data.price_range) if data.price_range is not None else "N/A",
            "category": category,
            "duration": str(data.duration) if data.duration is not None else "60",
            "type_hint": redis_prefix 
        }

        await r.hset(redis_key, mapping=place_details)

        return {
            "message": f"{data.name} 정보가 '{redis_prefix}' 타입으로 사용자별 Redis에 성공적으로 저장되었습니다."
        }
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"데이터 저장 오류: {str(e)}")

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