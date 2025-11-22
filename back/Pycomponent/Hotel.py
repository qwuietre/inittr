import os
from dotenv import load_dotenv
import httpx
import redis.asyncio as redis
from fastapi import APIRouter, Depends, HTTPException, status, Query, Request, Response
from pydantic import BaseModel
from typing import Optional, List, Dict
from datetime import date, timedelta
import uuid
import iamport
import time
import asyncio

from sqlalchemy.orm import Session
from ..Pycomponent.reservation import crud, models, schemas
from ..Pycomponent.reservation.database import engine, get_db

from back.Pycomponent.LogSign import get_current_user_id
from back.dependencies import get_redis_from_pool

load_dotenv()

router = APIRouter()

models.Base.metadata.create_all(bind=engine)

CLIENT_ID = os.getenv("AMADEUS_CLIENT_ID")
CLIENT_SECRET = os.getenv("AMADEUS_CLIENT_SECRET")
TOKEN_URL = "https://api.amadeus.com/v1/security/oauth2/token"
CITY_SEARCH_URL = "https://api.amadeus.com/v1/reference-data/locations"
HOTEL_LIST_URL = "https://api.amadeus.com/v1/reference-data/locations/hotels/by-city"
HOTEL_OFFERS_URL = "https://api.amadeus.com/v3/shopping/hotel-offers"
HOTEL_BOOKING_URL = "https://test.amadeus.com/v1/booking/hotel-bookings"

Maps_API_KEY = os.getenv("GOOGLE_API_KEY")
PLACES_API_TEXT_SEARCH_URL = "https://maps.googleapis.com/maps/api/place/textsearch/json"
PLACES_API_DETAILS_URL = "https://maps.googleapis.com/maps/api/place/details/json"

IAMPORT_API_KEY = os.getenv("IAMPORT_API_KEY")
IAMPORT_API_SECRET = os.getenv("IAMPORT_API_SECRET")

card_vendor = os.getenv("CORPORATE_CARD_VENDOR_CODE")
card_number = os.getenv("CORPORATE_CARD_NUMBER")
card_expiry = os.getenv("CORPORATE_CARD_EXPIRY_DATE")

amadeus_token_cache = {
    "access_token": None,
    "expires_at": 0
}

token_lock = asyncio.Lock()

# 아마데우스 인증 토큰 발급
async def get_auth_token():
    async with token_lock:
        if amadeus_token_cache["access_token"] and amadeus_token_cache["expires_at"] > time.time() + 60:
            return amadeus_token_cache["access_token"]

    payload = {
        "grant_type": "client_credentials",
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
    }
    async with httpx.AsyncClient() as client:
        try:
            response = await client.post(TOKEN_URL, data=payload, timeout=10.0)
            response.raise_for_status()
        except httpx.HTTPStatusError:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="인증 실패")
        except httpx.RequestError:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="인증 서비스 연결 불가")

    auth_response = response.json()
    access_token = auth_response.get("access_token")
    expires_in = auth_response.get("expires_in", 120)

    amadeus_token_cache["access_token"] = access_token
    amadeus_token_cache["expires_at"] = time.time() + expires_in

    return access_token

class HotelLocationDataResponse(BaseModel):
    hotelName: str
    cityName: str
    checkInDate: date
    checkOutDate: date
    latitude: float
    longitude: float
    placeId: Optional[str] = None
    address: Optional[str] = None

class HotelLocationSaveRequest(BaseModel):
    hotelName: str
    cityName: str
    checkInDate: date
    checkOutDate: date
    latitude: float
    longitude: float

class HotelData(BaseModel):
    hotelId: str
    offerId: str
    name: str
    cityName: str
    lat: float
    lng: float
    price: float
    boardType: Optional[str] = None
    currency: Optional[str] = None
    checkInDate: date
    checkOutDate: date
    beds: Optional[int] = None
    bedType: Optional[str] = None

class PlaceSearchResult(BaseModel):
    name: str
    address: Optional[str] = None
    place_id: str
    latitude: float
    longitude: float

class PaymentVerificationRequest(BaseModel):
    imp_uid: str
    merchant_uid: str
    hotel_name: str
    city_name: str
    check_in_date: date
    check_out_date: date
    total_price: float
    currency: str
    customer_name: str
    customer_email: str
    customer_phone: str

class BookingPreparationRequest(BaseModel):
    hotel_id: str
    offer_id: str

class BookingPreparationResponse(BaseModel):
    merchant_uid: str
    amount: float
    name: str
    currency: str

class GuestInfo(BaseModel):
    title: str
    firstName: str
    lastName: str
    phone: str
    email: str

class PaymentVerificationRequest(BaseModel):
    imp_uid: str
    merchant_uid: str
    guests: List[GuestInfo]

# 도시 검색
@router.get("/cities")
async def get_cities(keyword: str):
    token = await get_auth_token()
    headers = {"Authorization": f"Bearer {token}"}
    params = {"keyword": keyword, "subType": "CITY"}

    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(CITY_SEARCH_URL, headers=headers, params=params, timeout=10.0)
            response.raise_for_status()
        except httpx.HTTPStatusError as e:
            raise HTTPException(status_code=e.response.status_code, detail=f"도시 검색 실패 {e.response.text}")
        except httpx.RequestError:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="검색 서비스 연결 불가")

    data = response.json()
    filtered_cities = [
        {"name": city.get("name"), "iataCode": city.get("iataCode")}
        for city in data.get("data", [])
        if city.get("iataCode") and city.get("subType") == "CITY"
    ]
    return {"cities": filtered_cities}

# 호텔 오퍼 조회
@router.get("/hotel-offers")
async def get_hotel_offers(
    city_code: str = Query(..., description="IATA 도시 코드"),
    check_in_date: date = Query(..., description="체크인 날짜 YYYY-MM-DD"),
    check_out_date: date = Query(..., description="체크아웃 날짜 YYYY-MM-DD"),
    adults: int = Query(1, description="성인 수"),
    rooms: int = Query(1, description="객실 수"),
    price_range: Optional[str] = Query(None, alias="priceRange", description="가격 범위"),
    currency: Optional[str] = Query(None, description="통화 코드"),
    board_type: Optional[str] = Query(None, alias="boardType", description="식사 유형"),
    beds: Optional[int] = Query(None, description="침대 수"),
    bed_type: Optional[str] = Query(None, alias="bedType", description="침대 유형"),
    limit: int = Query(30, description="최대 결과 수", ge=1, le=30),
):
    token = await get_auth_token()
    headers = {"Authorization": f"Bearer {token}"}

    hotel_list_params = {"cityCode": city_code}

    async with httpx.AsyncClient() as client:
        hotel_response = await client.get(HOTEL_LIST_URL, headers=headers, params=hotel_list_params, timeout=30.0)
        hotel_response.raise_for_status()

    hotel_data = hotel_response.json()

    filtered_hotel_ids = []
    hotel_metadata = {}

    if hotel_data.get("data"):
        for hotel in hotel_data["data"]:
            hotel_id = hotel.get("hotelId")
            hotel_name = hotel.get("name")

            hotel_metadata[hotel_id] = {
                "name": hotel_name,
                "latitude": hotel.get("geoCode", {}).get("latitude"),
                "longitude": hotel.get("geoCode", {}).get("longitude"),
                "address": hotel.get("address"),
                "chainCode": hotel.get("chainCode")
            }
            filtered_hotel_ids.append(hotel_id)

    hotel_ids_to_fetch = filtered_hotel_ids[:limit]
    hotel_id_chunks = [hotel_ids_to_fetch[i:i + 15] for i in range(0, len(hotel_ids_to_fetch), 15)]

    all_processed_offers = []

    for chunk in hotel_id_chunks:
        offer_params = {
            "checkInDate": check_in_date.isoformat(),
            "checkOutDate": check_out_date.isoformat(),
            "adults": adults,
            "roomQuantity": rooms,
            "hotelIds": ",".join(chunk),
        }

        if board_type:
            offer_params["boardType"] = board_type
        if beds is not None:
            offer_params["beds"] = beds
        if bed_type:
            offer_params["bedType"] = bed_type
        if price_range:
            offer_params["priceRange"] = price_range
        if currency:
            offer_params["currency"] = currency

        async with httpx.AsyncClient() as client:
            offer_response = await client.get(HOTEL_OFFERS_URL, headers=headers, params=offer_params, timeout=30.0)
            offer_response.raise_for_status()

        offer_data = offer_response.json()

        if offer_data.get("data"):
            for hotel_offer in offer_data["data"]:
                hotel_id_from_offer = hotel_offer.get("hotel", {}).get("hotelId")
                hotel_info_from_metadata = hotel_metadata.get(hotel_id_from_offer, {})

                for offer in hotel_offer.get("offers", []):
                    if offer.get("price") and offer["price"].get("base") is not None:
                        base_price = float(offer["price"]["base"])
                        currency_from_offer = offer["price"].get("currency", "UNKNOWN")

                        room_details = offer.get("room", {}).get("roomDetails", [])
                        beds_info = None
                        bed_type_info = None
                        if room_details:
                            for detail in room_details:
                                if detail.get("beds"):
                                    beds_info = detail["beds"]
                                if detail.get("bedType"):
                                    bed_type_info = detail["bedType"]

                        offer_check_in_date = offer.get("checkInDate") or check_in_date.isoformat()
                        offer_check_out_date = offer.get("checkOutDate") or check_out_date.isoformat()


                        all_processed_offers.append({
                            "hotelId": hotel_id_from_offer,
                            "hotelName": hotel_info_from_metadata.get("name"),
                            "latitude": hotel_info_from_metadata.get("latitude"),
                            "longitude": hotel_info_from_metadata.get("longitude"),
                            "checkInDate": offer_check_in_date,
                            "checkOutDate": offer_check_out_date,
                            "basePrice": base_price,
                            "currency": currency_from_offer,
                            "roomDescription": offer.get("room", {}).get("description", {}).get("text"),
                            "boardType": offer.get("boardType"),
                            "totalPriceWithTax": float(offer["price"].get("total", base_price)),
                            "beds": beds_info,
                            "bedType": bed_type_info,
                            "offerId": offer.get("id")
                        })

    return {"data": all_processed_offers}

# 호텔 예약 및 DB 저장
@router.post("/book-hotel", response_model=schemas.HotelBookingResponse, summary="호텔 예약 및 DB 저장")
async def book_hotel(
    booking_request: schemas.HotelBookingRequest,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis_from_pool)
):

    redis_key = f"user:{user_id}:hotel_offer:{booking_request.hotelId}:{booking_request.offerId}"
    hotel_info_from_redis = await redis_conn.hgetall(redis_key)
    
    if not hotel_info_from_redis:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="호텔 정보 없음 또는 만료됨"
        )

    token = await get_auth_token()
    idempotency_key = str(uuid.uuid4())
    headers = {
        "Authorization": f"Bearer {token}",
        "Idempotency-Key": idempotency_key,
        "Content-Type": "application/json"
    }
    
    guests_payload = [guest.model_dump(exclude_none=True) for guest in booking_request.guests]
    payment_payload = booking_request.payment.model_dump()
    booking_payload = {
        "data": {
            "offerId": booking_request.offerId,
            "guests": guests_payload,
            "payments": [payment_payload]
        }
    }

    async with httpx.AsyncClient() as client:
        try:
            response = await client.post(HOTEL_BOOKING_URL, headers=headers, json=booking_payload, timeout=30.0)
            response.raise_for_status()
            booking_confirmation = response.json()
        except httpx.HTTPStatusError as e:
            error_detail = f"예약 실패 {e.response.text}"
            if e.response.status_code == 400:
                error_detail += " 오퍼 만료 또는 정보 오류"
            raise HTTPException(status_code=e.response.status_code, detail=error_detail)
        except httpx.RequestError:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="예약 서비스 연결 불가")

    try:
        db_booking = crud.create_hotel_booking(
            db=db,
            user_id=user_id,
            booking_data=booking_confirmation,
            hotel_info=hotel_info_from_redis
        )
    except Exception as e:
        print(f"DB 저장 실패 {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="예약 저장 실패 관리자 문의"
        )

# 호텔 정보 임시 저장
@router.post("/save-hotel")
async def save_hotel(
    data: HotelData,
    user_id: str = Depends(get_current_user_id),
    redis_conn: redis.Redis = Depends(get_redis_from_pool)
):

    new_check_in = data.checkInDate
    new_check_out = data.checkOutDate

    offer_keys_pattern = f"user:{user_id}:hotel_offer:*"
    location_keys_pattern = f"user:{user_id}:hotel_location:*"
    
    existing_keys = []
    for pattern in [offer_keys_pattern, location_keys_pattern]:
        cursor = '0'
        while cursor != 0:
            cursor, keys = await redis_conn.scan(cursor=cursor, match=pattern, count=100)
            existing_keys.extend(keys)

    for key in existing_keys:
        existing_data = await redis_conn.hgetall(key)
        old_check_in_str = existing_data.get("checkInDate")
        old_check_out_str = existing_data.get("checkOutDate")

        if old_check_in_str and old_check_out_str:
            old_check_in = date.fromisoformat(old_check_in_str)
            old_check_out = date.fromisoformat(old_check_out_str)

            if new_check_in < old_check_out and new_check_out > old_check_in:
                await redis_conn.delete(key)
                print(f"중복 기간 숙소 삭제 {key}")

    hotel_offer_key = f"user:{user_id}:hotel_offer:{data.hotelId}:{data.offerId}"

    hotel_data_for_redis = {
        "hotelId": data.hotelId,
        "offerId": data.offerId,
        "name": data.name,
        "cityName": data.cityName,
        "latitude": str(data.lat),
        "longitude": str(data.lng),
        "price": str(data.price),
        "boardType": data.boardType if data.boardType else "N/A",
        "currency": data.currency if data.currency else "KRW",
        "checkInDate": data.checkInDate.isoformat(),
        "checkOutDate": data.checkOutDate.isoformat(),
        "beds": str(data.beds) if data.beds is not None else "N/A",
        "bedType": data.bedType if data.bedType else "N/A"
    }

    await redis_conn.hset(hotel_offer_key, mapping=hotel_data_for_redis)

    return {
        "redis_key": hotel_offer_key
    }

# 저장된 호텔 정보 조회
@router.get("/get-saved-hotel/{hotel_id}/{offer_id}")
async def get_saved_hotel(
    hotel_id: str,
    offer_id: str,
    user_id: str = Depends(get_current_user_id),
    redis_conn: redis.Redis = Depends(get_redis_from_pool)
):
    hotel_offer_key = f"user:{user_id}:hotel_offer:{hotel_id}:{offer_id}"

    saved_data = await redis_conn.hgetall(hotel_offer_key)

    if saved_data:
        processed_data = {k: v for k, v in saved_data.items()}
        if 'price' in processed_data:
            processed_data['price'] = float(processed_data['price'])
        if 'latitude' in processed_data:
            processed_data['latitude'] = float(processed_data['latitude'])
        if 'longitude' in processed_data:
            processed_data['longitude'] = float(processed_data['longitude'])
        if 'beds' in processed_data and processed_data['beds'] != 'N/A':
            processed_data['beds'] = int(processed_data['beds'])

        return {"data": processed_data}
    else:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"저장된 호텔 오퍼 없음 {hotel_offer_key}"
        )

# 사용자 저장 오퍼 목록 조회
@router.get("/get-user-hotel-offers-redis")
async def get_user_hotel_offers_redis(
    user_id: str = Depends(get_current_user_id),
    redis_conn: redis.Redis = Depends(get_redis_from_pool)
):
    keys_pattern = f"user:{user_id}:hotel_offer:*"

    user_offer_keys = []
    cursor = '0'
    while cursor != 0:
        cursor, keys = await redis_conn.scan(cursor=cursor, match=keys_pattern, count=100)
        user_offer_keys.extend(keys)

    all_user_offers = []
    for key in user_offer_keys:
        saved_data = await redis_conn.hgetall(key)
        if saved_data:
            processed_data = {k: v for k, v in saved_data.items()}
            if 'price' in processed_data:
                processed_data['price'] = float(processed_data['price'])
            if 'latitude' in processed_data:
                processed_data['latitude'] = float(processed_data['latitude'])
            if 'longitude' in processed_data:
                processed_data['longitude'] = float(processed_data['longitude'])
            if 'beds' in processed_data and processed_data['beds'] != 'N/A':
                processed_data['beds'] = int(processed_data['beds'])
            all_user_offers.append(processed_data)

    return {"offers": all_user_offers}

# 호텔 위치 검색
@router.get("/search-hotel-location", response_model=List[PlaceSearchResult])
async def search_hotel_location(
    hotel_name: Optional[str] = Query(None, description="검색할 호텔명"),
    city_name: Optional[str] = Query(None, description="도시명"),
    check_in_date: Optional[date] = Query(None, description="체크인 YYYY-MM-DD", example="2025-08-01"),
    check_out_date: Optional[date] = Query(None, description="체크아웃 YYYY-MM-DD", example="2025-08-03"),
    place_id: Optional[str] = Query(None, description="Place ID 우선 사용"),
    user_id: str = Depends(get_current_user_id)
):
    if not Maps_API_KEY:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Google Maps API 키 설정 필요")

    async with httpx.AsyncClient() as client:
        if place_id:
            details_params = {
                "place_id": place_id,
                "key": Maps_API_KEY,
                "fields": "name,geometry,formatted_address"
            }
            try:
                details_response = await client.get(PLACES_API_DETAILS_URL, params=details_params, timeout=10.0)
                details_response.raise_for_status()
                details_data = details_response.json()

                if details_data.get("result") and "geometry" in details_data["result"] and "location" in details_data["result"]["geometry"]:
                    location = details_data["result"]["geometry"]["location"]
                    return [PlaceSearchResult(
                        name=details_data["result"].get("name", hotel_name),
                        address=details_data["result"].get("formatted_address"),
                        place_id=place_id,
                        latitude=location.get("lat"),
                        longitude=location.get("lng")
                    )]
                else:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Place ID 정보 없음 {place_id}")

            except httpx.HTTPStatusError as e:
                raise HTTPException(status_code=e.response.status_code, detail=f"API 오류 {e.response.text}")
            except httpx.RequestError as e:
                raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=f"서비스 연결 불가 {e}")

        elif hotel_name and city_name:
            places_params = {
                "query": f"{hotel_name}, {city_name}",
                "key": Maps_API_KEY,
                "type": "lodging"
            }
            try:
                places_response = await client.get(PLACES_API_TEXT_SEARCH_URL, params=places_params, timeout=10.0)
                places_response.raise_for_status()
                places_data = places_response.json()
            except httpx.HTTPStatusError as e:
                raise HTTPException(status_code=e.response.status_code, detail=f"API 오류 {e.response.text}")
            except httpx.RequestError as e:
                raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=f"서비스 연결 불가 {e}")

            if places_data.get("results"):
                results = []
                for result in places_data["results"]:
                    if "geometry" in result and "location" in result["geometry"]:
                        location = result["geometry"]["location"]
                        results.append(PlaceSearchResult(
                            name=result.get("name"),
                            address=result.get("formatted_address"),
                            place_id=result.get("place_id"),
                            latitude=location.get("lat"),
                            longitude=location.get("lng")
                        ))
                return results
            else:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="위치 정보 없음 구체적 검색 필요")
        else:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="호텔명과 도시 또는 Place ID 필수")

# 결제 준비 및 주문번호 생성
@router.post("/bookings/prepare", response_model=BookingPreparationResponse, summary="결제 준비 및 주문번호 생성")
async def prepare_payment(
    prep_request: BookingPreparationRequest,
    user_id: str = Depends(get_current_user_id),
    redis_conn: redis.Redis = Depends(get_redis_from_pool),
    db: Session = Depends(get_db)
):
    redis_key = f"user:{user_id}:hotel_offer:{prep_request.hotel_id}:{prep_request.offer_id}"
    
    hotel_info = await redis_conn.hgetall(redis_key)
    if not hotel_info:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="호텔 정보 만료 또는 무효"
        )

    amount_to_be_paid = float(hotel_info.get("price", 0))
    currency_to_be_paid = hotel_info.get("currency", "KRW")
    if amount_to_be_paid <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="결제 금액 오류"
        )

    merchant_uid = f"order_{uuid.uuid4()}"

    try:
        crud.create_pending_booking(
            db=db,
            user_id=user_id,
            merchant_uid=merchant_uid,
            hotel_info=hotel_info,
            amount=amount_to_be_paid
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"주문 생성 오류 {e}"
        )
    
    return BookingPreparationResponse(
        merchant_uid=merchant_uid,
        amount=amount_to_be_paid,
        name=hotel_info.get("name", "N/A"),
        currency=currency_to_be_paid
    )

# 아마데우스 예약 API 호출 내부 함수
async def _call_amadeus_booking_api(offer_id: str, guests: List[GuestInfo]) -> Dict:
    token = await get_auth_token()
    headers = {"Authorization": f"Bearer {token}", "Idempotency-Key": str(uuid.uuid4()), "Content-Type": "application/json"}
    guests_payload = [guest.model_dump() for guest in guests]
    
    if not all([card_vendor, card_number, card_expiry]):
        raise HTTPException(status_code=500, detail="법인 카드 정보 미설정")
    
    payment_payload = {"method": "creditCard", "card": {"vendorCode": card_vendor, "cardNumber": card_number, "expiryDate": card_expiry}}
    booking_payload = {"data": {"offerId": offer_id, "guests": guests_payload, "payments": [payment_payload]}}

    async with httpx.AsyncClient() as client:
        try:
            response = await client.post(HOTEL_BOOKING_URL, headers=headers, json=booking_payload, timeout=30.0)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as e:
            raise HTTPException(status_code=e.response.status_code, detail=f"예약 실패 {e.response.text}")
        except httpx.RequestError:
            raise HTTPException(status_code=503, detail="예약 서비스 연결 불가")

# 결제 검증 및 예약 확정
@router.post("/bookings/complete", summary="결제 검증 및 예약 확정")
async def verify_payment_and_complete_booking(
    request_data: PaymentVerificationRequest,
    request: Request,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    iamport_client = iamport.Iamport(imp_key=IAMPORT_API_KEY, imp_secret=IAMPORT_API_SECRET)

    booking_from_db = crud.get_booking_by_merchant_uid(db, merchant_uid=request_data.merchant_uid)
    if not booking_from_db:
        raise HTTPException(status_code=404, detail="주문 정보 없음")

    try:
        payment_data = await request.app.state.loop.run_in_executor(
            None, lambda: iamport_client.find_by_imp_uid(request_data.imp_uid)
        )
        
        if payment_data['amount'] != booking_from_db.total_price:
            await request.app.state.loop.run_in_executor(
                None, lambda: iamport_client.cancel(imp_uid=request_data.imp_uid, reason="금액 불일치")
            )
            crud.update_booking_status(db, request_data.merchant_uid, "CANCELLED_INVALID_AMOUNT")
            raise HTTPException(status_code=400, detail="금액 불일치 자동 취소")

        crud.update_booking_status(db, request_data.merchant_uid, "PAID_SUCCESS", imp_uid=request_data.imp_uid)

    except (iamport.ResponseError, Exception) as e:
        crud.update_booking_status(db, request_data.merchant_uid, "PAYMENT_VERIFY_FAILED")
        raise HTTPException(status_code=400, detail=f"결제 검증 실패 {getattr(e, 'message', str(e))}")

    try:
        amadeus_confirmation = await _call_amadeus_booking_api(
            offer_id=booking_from_db.offer_id, 
            guests=request_data.guests
        )
        amadeus_booking_id = amadeus_confirmation.get('data', [{}])[0].get('id')
        if not amadeus_booking_id:
            raise ValueError("예약 ID 누락")

        completed_booking = crud.update_booking_as_confirmed(
            db=db,
            merchant_uid=request_data.merchant_uid,
            amadeus_booking_id=amadeus_booking_id
        )
        return {"status": "success", "booking_id": completed_booking.booking_id}

    except (HTTPException, ValueError) as amadeus_error:
        print(f"예약 실패 결제 취소 시도 imp_uid {request_data.imp_uid}")
        try:
            await request.app.state.loop.run_in_executor(
                None, lambda: iamport_client.cancel(imp_uid=request_data.imp_uid, reason="예약 실패")
            )
            crud.update_booking_status(db, request_data.merchant_uid, "CANCELLED_BOOKING_FAILED")
            detail_message = f"예약 실패 결제 자동 취소 사유 {getattr(amadeus_error, 'detail', str(amadeus_error))}"
        except iamport.ResponseError as refund_error:
            crud.update_booking_status(db, request_data.merchant_uid, "REFUND_REQUIRED_MANUAL_ACTION")
            detail_message = f"예약 실패 후 환불 실패 관리자 문의 사유 {refund_error.message}"
        
        raise HTTPException(status_code=400, detail=detail_message)

# 호텔 위치 저장
@router.post("/save-hotel-location")
async def save_hotel_location_post(
    data: HotelLocationSaveRequest,
    user_id: str = Depends(get_current_user_id),
    redis_conn: redis.Redis = Depends(get_redis_from_pool)
):

    keys_pattern = f"user:{user_id}:hotel_location:*"
    existing_keys = []
    cursor = '0'
    while cursor != 0:
        cursor, keys = await redis_conn.scan(cursor=cursor, match=keys_pattern, count=100)
        existing_keys.extend(keys)
    
    new_check_in = data.checkInDate
    new_check_out = data.checkOutDate

    for key in existing_keys:
        existing_data = await redis_conn.hgetall(key)
        old_check_in_str = existing_data.get("checkInDate")
        old_check_out_str = existing_data.get("checkOutDate")

        if old_check_in_str and old_check_out_str:
            old_check_in = date.fromisoformat(old_check_in_str)
            old_check_out = date.fromisoformat(old_check_out_str)


            if new_check_in < old_check_out and new_check_out > old_check_in:

                await redis_conn.delete(key)
                print(f"중복 기간 호텔 삭제됨 {key}")

    unique_id = str(uuid.uuid4())
    
    hotel_name_for_key = data.hotelName.replace(' ', '_').replace('/', '_').replace('\\', '_')
    offer_id_for_key = f"{hotel_name_for_key}_{data.checkInDate.isoformat()}_{data.checkOutDate.isoformat()}_{unique_id}"
    hotel_location_key = f"user:{user_id}:hotel_location:{hotel_name_for_key}:{offer_id_for_key}"

    hotel_location_data_for_redis = {
        "hotelId": f"{hotel_name_for_key}_{unique_id}",
        "offerId": offer_id_for_key,
        "name": data.hotelName,
        "cityName": data.cityName,
        "latitude": str(data.latitude),
        "longitude": str(data.longitude),
        "price": str(0.0),
        "boardType": "N/A",
        "currency": "N/A",
        "checkInDate": data.checkInDate.isoformat(),
        "checkOutDate": data.checkOutDate.isoformat(),
        "beds": "N/A",
        "bedType": "N/A",
        "type": "hotel"
    }
    
    await redis_conn.hset(hotel_location_key, mapping=hotel_location_data_for_redis)

    return {
        "redis_key": hotel_location_key,
        "hotelName": data.hotelName,
        "latitude": data.latitude,
        "longitude": data.longitude
    }

# 세션 데이터 삭제 (경로 제외)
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
    
    return Response(status_code=status.HTTP_204_NO_CONTENT)