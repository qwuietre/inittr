import os
import json
from dotenv import load_dotenv
from fastapi import APIRouter, Query, HTTPException, Depends, status
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
import redis.asyncio as redis
import httpx
import asyncio

from back.Pycomponent.LogSign import get_current_user_id
from back.dependencies import get_redis_from_pool

load_dotenv()

router = APIRouter()

GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")

PLACES_TEXT_SEARCH_API_URL = "https://places.googleapis.com/v1/places:searchText"
GEOCODING_API_URL = "https://maps.googleapis.com/maps/api/geocode/json"

ALLOWED_PLACE_TYPES = [
    "landmark", "tourist_attraction","museum", "art_gallery", "zoo", "aquarium", 
    "amusement_park", "theme_park", "park", "natural_feature", "beach",
    "campground", "hiking_area", "scenic_viewpoint", "church", "mosque",
    "synagogue", "historical_landmark", "cemetery", "library", 
    "archaeological_site", "stadium", "casino", "movie_theater", 
    "shopping_mall", "theater"
]

async def fetch_v2_places(
    query: str,
    location_bias: Optional[Dict[str, Any]] = None,
    included_type: Optional[str] = None,
    min_reviews: int = 0
) -> List[Dict[str, Any]]:

    FIELD_MASK = (
        "places.displayName,places.location,places.primaryType,places.rating,"
        "places.userRatingCount,places.formattedAddress,places.photos,places.id,places.types"
    )

    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": GOOGLE_API_KEY,
        "X-Goog-FieldMask": FIELD_MASK 
    }

    payload: Dict[str, Any] = {
        "textQuery": query,
        "languageCode": "ko",
    }

    if included_type:
        payload["includedType"] = included_type
    
    if location_bias:
        payload["locationBias"] = location_bias
    
    async with httpx.AsyncClient(timeout=10.0) as client:

        for attempt in range(3):
            try:
                response = await client.post(PLACES_TEXT_SEARCH_API_URL, headers=headers, json=payload)
                response.raise_for_status()
                data = response.json()
                break
            except httpx.HTTPStatusError as e:
                if e.response.status_code in (429, 500, 503) and attempt < 2:
                    await asyncio.sleep(2 ** attempt)
                    continue
                raise
            except Exception:
                if attempt < 2:
                    await asyncio.sleep(2 ** attempt)
                    continue
                raise

    raw_results = data.get("places", [])
    filtered_results = []
    
    for place in raw_results:

        place_id = place.get("id")

        place_types = place.get("types", [])
        if "restaurant" in place_types:
            continue

        user_ratings_total = place.get("userRatingCount", 0)
        if user_ratings_total < min_reviews:
            continue

        primary_category = place.get("primaryType", "tourist_attraction")

        if primary_category not in ALLOWED_PLACE_TYPES and primary_category != "tourist_attraction":

             primary_category = next((t for t in place_types if t in ALLOWED_PLACE_TYPES), "tourist_attraction")


        location_data = place.get("location")
        
        if location_data:
            photo_ref = place.get("photos", [{}])[0].get("name", "").split("/")[-1]

            filtered_results.append({
                "name": place["displayName"]["text"],
                "lat": location_data["latitude"],
                "lng": location_data["longitude"],
                "address": place.get("formattedAddress"),
                "rating": place.get("rating"),
                "user_ratings_total": user_ratings_total,
                "photo": photo_ref,
                "category": primary_category, 
                "place_id": place_id
            })

    filtered_results.sort(key=lambda x: (x.get("user_ratings_total", 0) * x.get("rating", 0)), reverse=True)
    return filtered_results

@router.get("/geocode")
async def get_coordinates_from_city_name(city_name: str = Query(..., description="도시 이름 (예: Seoul)")):
    try:
        params = {
            "address": city_name,
            "key": GOOGLE_API_KEY,
        }
        
        async with httpx.AsyncClient(timeout=10.0) as client:
             for attempt in range(3):
                try:
                    response = await client.get(GEOCODING_API_URL, params=params)
                    response.raise_for_status()
                    data = response.json()
                    break 
                except httpx.HTTPStatusError as e:
                    if e.response.status_code in (429, 500, 503) and attempt < 2:
                        await asyncio.sleep(2 ** attempt)
                        continue
                    raise
                except Exception:
                    if attempt < 2:
                        await asyncio.sleep(2 ** attempt)
                        continue
                    raise

        if not data.get("results"):
            raise HTTPException(status_code=404, detail="위치 변환 실패: 요청된 도시를 찾을 수 없습니다.")

        location = data["results"][0]["geometry"]["location"]
        return {"lat": location["lat"], "lng": location["lng"]}
    except httpx.HTTPStatusError as e:
        raise HTTPException(status_code=e.response.status_code, detail=f"Google Geocoding API 호출 오류: {e.response.text}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"서버 오류 발생: {str(e)}")

@router.get("/places-by-location")
async def get_places_by_location_route(
    location: str = Query(..., description="검색할 위치 (위도,경도 형식)"),
    type: str = Query("tourist_attraction", description="검색할 장소 유형 (V2 primaryType 기준)"),
    min_reviews: int = Query(200, description="최소 리뷰 개수")
):
    if type not in ALLOWED_PLACE_TYPES:
        raise HTTPException(status_code=400, detail=f"허용되지 않는 장소 유형입니다: {type}. 허용된 유형: {', '.join(ALLOWED_PLACE_TYPES)}")

    try:

        try:
            lat, lng = map(float, location.split(','))
        except ValueError:
            raise HTTPException(status_code=400, detail="location 파라미터 형식이 잘못되었습니다. '위도,경도' 형식이어야 합니다.")

        location_bias = {
             "circle": {
                "center": {"latitude": lat, "longitude": lng},
                "radius": 15000
            }
        }
        
        query_text = f"주변 {type} 명소"

        places = await fetch_v2_places(
            query=query_text, 
            location_bias=location_bias,
            included_type=type,
            min_reviews=min_reviews
        )
        
        result = [
            {
                "name": place["name"],
                "lat": place["lat"],
                "lng": place["lng"],
                "address": place.get("address"),
                "rating": place.get("rating"),
                "user_ratings_total": place.get("user_ratings_total"),
                "photo": place.get("photo"),
                "category": place.get("category")
            }
            for place in places
        ]
        return {"places": result}
    except httpx.HTTPStatusError as e:
        raise HTTPException(status_code=e.response.status_code, detail=f"Google Places API (V2) 호출 오류: {e.response.text}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"서버 오류 발생: {str(e)}")

@router.get("/places-by-name")
async def get_places_by_name_route(
    query: str = Query(..., description="검색할 장소 이름 또는 일반 검색어"),
    location: Optional[str] = Query(None, description="선택 사항: 검색할 위치 (위도,경도 형식)"),
    min_reviews: int = Query(100, description="최소 리뷰 개수")
):
    try:
        location_bias = None
        if location:
            try:
                lat, lng = map(float, location.split(','))
                location_bias = {
                    "circle": {
                        "center": {"latitude": lat, "longitude": lng},
                        "radius": 2000 # 2km 반경
                    }
                }
            except ValueError:
                print("Warning: location parameter format is invalid for bias.")


        places = await fetch_v2_places(
            query=query, 
            location_bias=location_bias, 
            min_reviews=min_reviews
        )
        
        return {"places": places} 
    except httpx.HTTPStatusError as e:
        raise HTTPException(status_code=e.response.status_code, detail=f"Google Places API (V2) 호출 오류: {e.response.text}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"서버 오류 발생: {str(e)}")

class PlaceData(BaseModel):
    name: str
    latitude: float
    longitude: float
    category: str
    duration: Optional[int] = None

@router.post("/save-attraction-place")
async def save_attraction_place(
    data: PlaceData,
    user_id: str = Depends(get_current_user_id),
    r: redis.Redis = Depends(get_redis_from_pool)
):
    try:
        redis_key = f"user:{user_id}:attraction:{data.name}"

        place_details = {
            "name": data.name,
            "latitude": str(data.latitude), 
            "longitude": str(data.longitude),
            "duration": str(data.duration) if data.duration is not None else "0",
            "category": data.category,
            "type": "attraction"
        }

        await r.hset(redis_key, mapping=place_details)

        return {"message": "장소가 성공적으로 저장되었습니다."} 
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