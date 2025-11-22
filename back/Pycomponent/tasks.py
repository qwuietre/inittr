import os
import json
import time
import math
import httpx
import asyncio
import logging
from dotenv import load_dotenv
import random
from datetime import datetime

logger = logging.getLogger(__name__)
if not logger.handlers:
    logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

load_dotenv()
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")

MAX_CONCURRENT_API_CALLS = 30
api_semaphore = asyncio.Semaphore(MAX_CONCURRENT_API_CALLS)

DURATION_THRESHOLD_RATIO = 0.6

ALLOWED_PLACE_TYPES = [
    "landmark", "tourist_attraction", "museum", "art_gallery", "zoo", "aquarium",
    "amusement_park", "theme_park", "park", "natural_feature", "beach",
    "campground", "hiking_area", "scenic_viewpoint", "church", "mosque",
    "synagogue", "historical_landmark", "cemetery", "library",
    "archaeological_site", "stadium", "casino", "movie_theater",
    "shopping_mall", "theater"
]

def chunk_list(lst, n):
    for i in range(0, len(lst), n):
        yield lst[i:i + n]

async def get_total_available_time_from_schedule(user_id: str, redis_conn) -> int:
    total_minutes = 0
    try:
        schedule_hash = await redis_conn.hgetall(f"user:{user_id}:schedule")
        if not schedule_hash:
            logger.warning(f"[{user_id}] 스케줄 정보가 없습니다. 기본 9시간 (540분)으로 설정합니다.")
            return 540

        for day_data_str in schedule_hash.values():
            day_data = json.loads(day_data_str)
            start_dt_str = day_data.get('startDateTime')
            end_dt_str = day_data.get('endDateTime')
            
            if start_dt_str and end_dt_str:
                start_dt = datetime.strptime(start_dt_str, "%Y-%m-%d %H:%M")
                end_dt = datetime.strptime(end_dt_str, "%Y-%m-%d %H:%M")
                duration_delta = end_dt - start_dt
                total_minutes += max(0, duration_delta.total_seconds() / 60)
    
    except Exception as e:
        logger.error(f"[{user_id}] 스케줄 파싱 오류: {e}. 기본 540분으로 설정합니다.")
        return 540
    
    return total_minutes if total_minutes > 0 else 540

def get_backend_duration_for_node(categories: list) -> int:
    attraction_durations = {
        'amusement_park': 480, 'casino': 240, 'hiking_area': 240, 
        'stadium': 120, 'zoo': 210, 'museum': 180, 'theme_park': 270, 
        'shopping_mall': 180, 'beach': 150, 'art_gallery': 120, 
        'aquarium': 120, 'historical_landmark': 120, 'archaeological_site': 90, 
        'theater': 90, 'library': 90, 'natural_feature': 75, 
        'scenic_viewpoint': 45, 'church': 45, 'mosque': 45, 
        'synagogue': 45, 'cemetery': 60, 'park': 120,
        'tourist_attraction': 120
    }
    food_durations = {
        'bar': 120, 'restaurant': 60, 'cafe': 40, 'bakery': 40, 'food_market': 60
    }
    for category in categories:
        if category in attraction_durations:
            return attraction_durations[category]
        if category in food_durations:
            return food_durations[category]
    if 'restaurant' in categories or 'food' in categories:
        return 60
    if 'tourist_attraction' in categories:
        return 120
    return 60

async def fetch_places_by_review(session, seed_node):
    """
    Places API v2(searchText)를 호출하여 리뷰 수 기준 상위 5개 관광지를 반환합니다.
    """
    url = "https://places.googleapis.com/v1/places:searchText"
    
    FIELD_MASK = (
        "places.displayName,places.location,places.id,places.types,"
        "places.userRatingCount"
    )

    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": GOOGLE_API_KEY,
        "X-Goog-FieldMask": FIELD_MASK 
    }
    
    payload = {
        "textQuery": "tourist_attraction",
        "languageCode": "ko",
        "locationBias": {
            "circle": {
                "center": {"latitude": seed_node['latitude'], "longitude": seed_node['longitude']},
                "radius": 3000.0
            }
        }
    }
    
    try:
        async with api_semaphore:
            response = await session.post(url, headers=headers, json=payload)
            response.raise_for_status()
            data = response.json()
            
            results = data.get('places', [])

            results.sort(key=lambda x: x.get('userRatingCount', 0), reverse=True)

            return results[:5] 
            
    except httpx.HTTPStatusError as e:
        logger.error(f"Google Places v2 API 오류 (Seed: {seed_node['name']}): {e}")
        return None
    except Exception as e:
        logger.error(f"장소 탐색 중 오류 (Seed: {seed_node['name']}): {e}")
        return None

async def enrich_node_pool(user_id: str, places_list: list, redis_conn, time_deficit_minutes: float):
    
    if not places_list:
        logger.warning(f"[{user_id}] 보강을 위한 기준 장소가 없어 건너뜁니다.")
        return 0

    seed_candidates = [p for p in places_list if p.get('type') == 'attraction']
    if not seed_candidates:
        seed_candidates = places_list 
        
    num_seeds = min(len(seed_candidates), 3)
    seed_nodes = random.sample(seed_candidates, num_seeds)
    
    existing_node_names = {p['name'] for p in places_list}
    
    logger.info(f"[{user_id}] {num_seeds}개의 시드 노드로 '리뷰 수 상위 관광지' 탐색 시작... (목표 시간: {time_deficit_minutes:.0f}분)")

    # [수정] v2 API 헬퍼 함수 호출
    api_tasks = []
    async with httpx.AsyncClient(timeout=30.0) as client:
        for seed_node in seed_nodes:
            api_tasks.append(fetch_places_by_review(client, seed_node))
        
        all_results_lists = await asyncio.gather(*api_tasks)

    pipeline = redis_conn.pipeline()
    total_duration_added = 0
    new_places_added_count = 0

    all_potential_places = []
    for result_list in all_results_lists:
        if result_list:
            all_potential_places.extend(result_list) # 리뷰 수 상위 5개 * N
    
    random.shuffle(all_potential_places) 

    for place in all_potential_places:
        if total_duration_added >= time_deficit_minutes:
            logger.info(f"[{user_id}] 목표 보강 시간({time_deficit_minutes:.0f}분) 충족. 보강 중단.")
            break

        # [수정] v2 API 응답 형식 파싱
        place_name = place.get('displayName', {}).get('text')
        place_id = place.get('id')
            
        if not place_name or not place_id or place_name in existing_node_names:
            continue
                
        place_types = place.get('types', [])
        
        # [수정] 숙박 유형 제외 필터
        if any(ptype in {"lodging", "hotel", "motel", "hostel", "resort"} for ptype in place_types):
            continue
        
        is_allowed_attraction = any(ptype in ALLOWED_PLACE_TYPES for ptype in place_types)
        
        if not is_allowed_attraction:
            continue 
            
        node_type_str = 'attraction'
        redis_key = f"user:{user_id}:attraction:{place_name}"
        current_place_duration = get_backend_duration_for_node(place_types)

        # [수정] v2 API 응답 형식 파싱
        place_data = {
            "id": place_id,
            "name": place_name,
            "latitude": str(place.get('location', {}).get('latitude', 0.0)),
            "longitude": str(place.get('location', {}).get('longitude', 0.0)),
            "duration": str(current_place_duration),
            "type": node_type_str,
            "category": place_types[0] if place_types else node_type_str,
        }

        pipeline.hset(redis_key, mapping=place_data)
        existing_node_names.add(place_name)
        new_places_added_count += 1
        total_duration_added += current_place_duration

    if new_places_added_count > 0:
        await pipeline.execute()

    logger.info(f"[{user_id}] 사용자에게 {new_places_added_count}개의 새 장소를 자동 보강했습니다. (총 {total_duration_added}분 추가)")
    return new_places_added_count
# --- [수정됨] ---


async def fetch_all_user_places_from_redis(user_id: str, r):
    all_user_places = []
    cursor = 0
    keys_pattern = f"user:{user_id}:*:*"
    while True:
        cursor, current_keys = await r.scan(cursor, match=keys_pattern, count=100)
        for key in current_keys:
            key_type = await r.type(key)
            if key_type != "hash": continue

            key_parts = key.split(':')
            
            if len(key_parts) >= 4 and key_parts[2] == "airport" and key_parts[3] == "origination":
                continue
            if len(key_parts) >= 3 and key_parts[2] == "origination":
                continue
            if len(key_parts) >= 3 and key_parts[2] == "generated_path":
                continue
            if len(key_parts) >= 3 and key_parts[2] == "distance_records":
                continue
            if len(key_parts) >= 2 and key.endswith("processed_place_ids"):
                continue

            item_dict = await r.hgetall(key)

            place_name = item_dict.get("name")
            place_id = item_dict.get("id") or item_dict.get("hotelId") or place_name
            lat_str = item_dict.get("latitude") or item_dict.get("lat")
            lng_str = item_dict.get("longitude") or item_dict.get("lng")
            
            if not all([place_name, lat_str, lng_str, place_id]): continue
            
            try:
                latitude, longitude = float(lat_str), float(lng_str)
            except (ValueError, TypeError):
                continue

            try:
                duration = int(item_dict.get("duration", 60)) 
            except ValueError:
                duration = 60

            item_type = key_parts[2]
            if item_type not in ["attraction", "restaurant", "bar", "hotel_offer"]:
                 continue
                 
            display_type = "hotel" if item_type == "hotel_offer" else item_dict.get("type", item_dict.get("category", item_type))
            
            all_user_places.append({
                "id": place_id, "name": place_name, "longitude": longitude,
                "latitude": latitude, "type": display_type,
                "duration": duration
            })
    
        if cursor == 0: break
        
    logger.info(f"Loaded {len(all_user_places)} places for user {user_id} (excluding non-place keys).")
    return all_user_places


async def calculate_distance_matrix_data(origins, destinations, mode="transit"):
    url = "https://maps.googleapis.com/maps/api/distancematrix/json"
    if not GOOGLE_API_KEY:
        logger.error("GOOGLE_API_KEY is not set.")
        return None
        
    origins_str = "|".join([f"{o['latitude']},{o['longitude']}" for o in origins])
    destinations_str = "|".join([f"{d['latitude']},{d['longitude']}" for d in destinations])
    params = {
        "origins": origins_str, 
        "destinations": destinations_str, 
        "mode": mode, 
        "key": GOOGLE_API_KEY, 
        "departure_time": "now"
    }
    
    try:
        async with api_semaphore:
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.get(url, params=params)
                response.raise_for_status()
                data = response.json()
                if data.get("status") == "OK":
                    return data
                logger.warning(f"Google API Error: {data.get('status')} - {data.get('error_message')}")
                return None
    except Exception as e:
        logger.error(f"Error during Distance Matrix API call: {e}")
        return None

async def calculate_distances_task(ctx, user_id: str):
    redis_conn = ctx['redis']
    job_id = ctx['job_id']
    status_key = f"job_status:{job_id}"

    try:
        logger.info(f"Job '{job_id}' started for user: {user_id}")
        
        await redis_conn.set(status_key, json.dumps({"status": "processing", "message": "사용자 장소 목록 로드 중..."}), ex=600)

        total_available_minutes = await get_total_available_time_from_schedule(user_id, redis_conn)
        all_user_places = await fetch_all_user_places_from_redis(user_id, redis_conn)

        current_total_duration = sum(
            p.get('duration', 60) for p in all_user_places
            if p.get('type') == 'attraction'
        )
        threshold_minutes = total_available_minutes * DURATION_THRESHOLD_RATIO

        logger.info(f"[{user_id}] 총 여행 시간: {total_available_minutes:.0f}분. 현재 총 활동 시간: {current_total_duration}분. (보강 임계값: {threshold_minutes:.0f}분)")

        if 0 < current_total_duration < threshold_minutes:
            
            time_deficit_minutes = threshold_minutes - current_total_duration
            
            logger.info(f"[{user_id}] 현재 활동 시간({current_total_duration}분)이 임계값({threshold_minutes:.0f}분)보다 적어 자동 보강을 시작합니다. (부족한 시간: {time_deficit_minutes:.0f}분)")
            await redis_conn.set(status_key, json.dumps({"status": "processing", "message": f"활동 시간이 부족하여({current_total_duration}분) 주변 장소를 탐색(보강) 중입니다..."}), ex=600)
            
            try:
                await enrich_node_pool(user_id, all_user_places, redis_conn, time_deficit_minutes)
                all_user_places = await fetch_all_user_places_from_redis(user_id, redis_conn)
            except Exception as e:
                logger.error(f"[{user_id}] 장소 보강 중 오류 발생 (계속 진행): {e}", exc_info=True)
                await redis_conn.set(status_key, json.dumps({"status": "processing", "message": "장소 보강 중 오류가 발생했으나, 기존 장소로 계속 진행합니다..."}), ex=600)


        if not all_user_places:
            logger.warning(f"No places found for user {user_id}. Job '{job_id}' finished early.")
            await redis_conn.set(status_key, json.dumps({"status": "failed", "message": "처리할 장소가 없습니다."}), ex=600)
            return

        await redis_conn.set(status_key, json.dumps({"status": "processing", "message": f"{len(all_user_places)}개 장소 기준 거리 계산 시작..."}), ex=600)

        processed_places_key = f"user:{user_id}:processed_place_ids"
        processed_place_ids = await redis_conn.smembers(processed_places_key)
        
        all_place_ids = {p['id'] for p in all_user_places}
        new_place_ids = all_place_ids - processed_place_ids
        
        if not new_place_ids:
            logger.info(f"No new places to process for user {user_id}. Job '{job_id}' finished.")
            await redis_conn.set(status_key, json.dumps({"status": "completed", "message": "새로 처리할 장소가 없습니다. (이미 계산됨)", "records_count": 0}), ex=600)
            return

        new_places = [p for p in all_user_places if p['id'] in new_place_ids]
        existing_places = [p for p in all_user_places if p['id'] in processed_place_ids]
        
        logger.info(f"Processing {len(new_places)} new places against {len(existing_places)} existing places.")

        api_tasks_with_chunks = []
        chunk_size = 10 

        if existing_places:
            for o_chunk in chunk_list(new_places, chunk_size):
                for d_chunk in chunk_list(existing_places, chunk_size):
                    task = calculate_distance_matrix_data(o_chunk, d_chunk, "transit")
                    api_tasks_with_chunks.append((task, o_chunk, d_chunk))
            
            for o_chunk in chunk_list(existing_places, chunk_size):
                for d_chunk in chunk_list(new_places, chunk_size):
                    task = calculate_distance_matrix_data(o_chunk, d_chunk, "transit")
                    api_tasks_with_chunks.append((task, o_chunk, d_chunk))

        new_places_chunks = list(chunk_list(new_places, chunk_size))
        for o_chunk in new_places_chunks:
            for d_chunk in new_places_chunks:
                task = calculate_distance_matrix_data(o_chunk, d_chunk, "transit")
                api_tasks_with_chunks.append((task, o_chunk, d_chunk))

        if not api_tasks_with_chunks:
            logger.info(f"No API calls needed for user {user_id}. Finishing job.")
            await redis_conn.set(status_key, json.dumps({"status": "completed", "message": "No API calls were necessary", "records_count": 0}), ex=600)
            return

        start_time = time.time()
        tasks = [t[0] for t in api_tasks_with_chunks]
        
        total_tasks = len(tasks)
        logger.info(f"[{user_id}] 총 {total_tasks}개의 Distance Matrix API 호출 시작...")
        await redis_conn.set(status_key, json.dumps({"status": "processing", "message": f"총 {total_tasks}개 API 작업 실행 중..."}), ex=600)
        
        responses = await asyncio.gather(*tasks)
        logger.info(f"Google API calls for user {user_id} completed in {time.time() - start_time:.2f}s.")
        
        await redis_conn.set(status_key, json.dumps({"status": "processing", "message": "API 응답 처리 및 저장 중..."}), ex=600)
        
        final_records_to_save = []
        for i, response in enumerate(responses):
            if not response or response.get("status") != "OK":
                continue
            
            _, origins_chunk, destinations_chunk = api_tasks_with_chunks[i]
            
            for k, origin_row in enumerate(response["rows"]):
                origin_loc = origins_chunk[k]
                for l, element in enumerate(origin_row["elements"]):
                    dest_loc = destinations_chunk[l]
                    if origin_loc["id"] == dest_loc["id"]: continue
                    
                    if element.get("status") == "OK":
                        duration_5min_rounded = math.ceil(element["duration"]["value"] / 60 / 5) * 5
                        
                        final_records_to_save.append({
                            "origin_name": origin_loc["name"],
                            "destination_name": dest_loc["name"],
                            "origin_id": origin_loc["id"],
                            "destination_id": dest_loc["id"],
                            "origin_type": origin_loc["type"],
                            "destination_type": dest_loc["type"],
                            "duration": duration_5min_rounded,
                            "distance": element["distance"]["value"]
                        })

        output_key = f"user:{user_id}:distance_records"
        records_count = 0
        if final_records_to_save:
            pipe = redis_conn.pipeline()
            
            pipe.rpush(output_key, *[json.dumps(record) for record in final_records_to_save])
            pipe.sadd(processed_places_key, *new_place_ids)
            
            await pipe.execute()
            records_count = len(final_records_to_save)
            message = f"Job '{job_id}' finished. Appended {records_count} new distance records for user {user_id}."
        else:
            message = f"Job '{job_id}' finished. No valid new transit durations could be calculated for user {user_id}."
            await redis_conn.sadd(processed_places_key, *new_place_ids)

        logger.info(message)
        await redis_conn.set(status_key, json.dumps({"status": "completed", "message": message, "records_count": records_count}), ex=600)

    except Exception as e:
        logger.error(f"[{user_id}] Job '{job_id}' FAILED: {e}", exc_info=True)
        await redis_conn.set(status_key, json.dumps({
            "status": "failed", 
            "message": f"작업 중 심각한 오류가 발생했습니다: {str(e)}"
        }), ex=600)