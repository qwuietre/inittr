from fastapi import APIRouter, Depends, HTTPException, status, Body
import redis.asyncio as redis
import random
from datetime import datetime, timedelta
import json
import asyncio
import numpy as np
import numba
from arq.jobs import Job
from arq.connections import ArqRedis

from back.Pycomponent.LogSign import get_current_user_id
from back.dependencies import get_redis_from_pool, get_arq_redis_pool

router = APIRouter()

# --- 상수 정의 ---
KST_OFFSET_NS = 9 * 3600 * 1_000_000_000
NANOSECONDS_PER_MINUTE = 60 * 1_000_000_000
DAY_NS = 24 * 3600 * 1_000_000_000

HOTEL_TYPE = 0
RESTAURANT_TYPE = 1
ATTRACTION_TYPE = 2
AIRPORT_TYPE = 3
BAR_TYPE = 4
UNKNOWN_TYPE = -1

LATEST_PATH_ID_KEY = 'latest_path_id'

async def fetch_all_nodes_and_distances(user_id: str, redis_conn: redis.Redis):
    try:
        pipeline = redis_conn.pipeline()
        
        patterns = [
            f'user:{user_id}:hotel_offer:*',
            f'user:{user_id}:hotel_location:*',
            f'user:{user_id}:restaurant:*',
            f'user:{user_id}:attraction*',
            f'user:{user_id}:bar:*',
            f'user:{user_id}:airport:orgination',
            f'user:{user_id}:airport:destination'
        ]
        
        async def get_keys_for_pattern(pattern):
            return [key async for key in redis_conn.scan_iter(match=pattern)]

        key_lists = await asyncio.gather(*(get_keys_for_pattern(p) for p in patterns))
        all_keys = [key for sublist in key_lists for key in sublist]

        if not all_keys:
            return [], []

        pipeline = redis_conn.pipeline()
        for key in all_keys:
            pipeline.hgetall(key)
        pipeline.lrange(f'user:{user_id}:distance_records', 0, -1)

        results = await pipeline.execute()

        node_data_results = results[:-1]
        distances_data = results[-1]

        all_nodes = []
        for key, node_data in zip(all_keys, node_data_results):
            if not node_data:
                continue

            key_str = key.decode('utf-8') if isinstance(key, bytes) else key
            
            node_name = node_data.get('name', key_str) 

            # Redis 타입/카테고리 파싱
            node_type = 'unknown'
            redis_type = node_data.get('type')
            redis_category = node_data.get('category')

            if redis_type in ['hotel', 'restaurant', 'attraction', 'airport']:
                node_type = redis_type
            elif redis_category in ['hotel', 'restaurant', 'attraction', 'airport', 'tourist_attraction']:
                node_type = 'attraction' if redis_category == 'tourist_attraction' else redis_category
            else:
                if 'hotel_offer' in key_str or 'hotel_location' in key_str: node_type = 'hotel'
                elif 'restaurant' in key_str: node_type = 'restaurant'
                elif 'bar' in key_str: node_type = 'bar'
                elif 'attraction' in key_str: node_type = 'attraction'
                elif 'airport' in key_str: node_type = 'airport'
            
            all_nodes.append({
                'id': node_name,    # ID = Name
                'name': node_name,  # Name = Name
                'lng': float(node_data.get('longitude', 0.0)),
                'lat': float(node_data.get('latitude', 0.0)),
                'duration': int(node_data.get('duration', 60)),
                'type': node_type
            })

        distances = [json.loads(d) for d in distances_data]

        return all_nodes, distances
    except Exception as e:
        print(f"Error fetching data from Redis: {e}")
        return [], []

# --- 거리 조회 헬퍼 함수 (Name 기반) ---
def get_duration_from_dict(origin, destination, distances_dict):
    key = (origin.get('name'), destination.get('name'))

    if key not in distances_dict:
         key_reverse = (destination.get('name'), origin.get('name'))
         if key_reverse in distances_dict:
             return distances_dict[key_reverse]

    return distances_dict.get(key, float('inf'))

async def fetch_day_time_limits(user_id: str, redis_conn: redis.Redis):
    try:
        schedule_hash = await redis_conn.hgetall(f'user:{user_id}:schedule')
        time_limits = []
        if schedule_hash:
            sorted_items = sorted(schedule_hash.items(), key=lambda item: int(item[0]))
            for _, item_data_json in sorted_items:
                row = json.loads(item_data_json)
                if 'startDateTime' in row and 'endDateTime' in row:
                    start_str = row['startDateTime']
                    end_str = row['endDateTime']
                    
                    start_datetime_obj = datetime.strptime(start_str, "%Y-%m-%d %H:%M")
                    end_datetime_obj = datetime.strptime(end_str, "%Y-%m-%d %H:%M")
                    
                    time_limits.append((start_datetime_obj, end_datetime_obj))

        if not time_limits:
            today = datetime.now().date()
            start_default = datetime.combine(today, datetime.strptime('10:00', "%H:%M").time())
            end_default = datetime.combine(today, datetime.strptime('19:00', "%H:%M").time())
            return [(start_default, end_default)]
            
        return time_limits
        
    except Exception as e:
        print(f"Error fetching time limits from Redis: {e}")
        today = datetime.now().date()
        start_default = datetime.combine(today, datetime.strptime('08:30', "%H:%M").time())
        end_default = datetime.combine(today, datetime.strptime('20:30', "%H:%M").time())
        return [(start_default, end_default)]

# --- 초기 개체군 생성 ---
def initialize_population(start_node, destination_node, others, distances_dict, start_time, end_time, allowed_meals_arr, population_size=100):
    population = []
    
    # 1. 점심 시간: 11:00 ~ 14:00
    lunch_start = datetime.strptime("11:00", "%H:%M").time()
    lunch_end = datetime.strptime("14:00", "%H:%M").time()
    
    # 2. 저녁 시간: 17:00 ~ 19:30
    dinner_start = datetime.strptime("17:00", "%H:%M").time()
    dinner_end = datetime.strptime("19:30", "%H:%M").time()

    max_restaurants = int(np.sum(allowed_meals_arr))
    allowed_meals = []
    if allowed_meals_arr[0] == 1: allowed_meals.append('lunch')
    if allowed_meals_arr[1] == 1: allowed_meals.append('dinner')

    debug_fail_counts = {"connection_fail": 0, "time_over": 0, "meal_fail": 0}

    for _ in range(population_size):
        available_nodes = list(others)
        path = [start_node]
        current_daily_time = start_time + timedelta(minutes=start_node.get('duration', 0))

        meals_added_today = set()
        restaurant_count_today = 0
        
        while available_nodes:
            last_node = path[-1]
            available_nodes.sort(key=lambda node: get_duration_from_dict(last_node, node, distances_dict))
            
            found_next_node = False
            for i, next_node in enumerate(available_nodes):
                travel_time = get_duration_from_dict(last_node, next_node, distances_dict)
                
                # 1. 연결 끊김 체크
                if travel_time == float('inf'): 
                    debug_fail_counts["connection_fail"] += 1
                    continue

                return_time = get_duration_from_dict(next_node, destination_node, distances_dict)
                if return_time == float('inf'): 
                    debug_fail_counts["connection_fail"] += 1
                    continue
                
                node_total_duration = travel_time + next_node.get('duration', 0)
                
                # 2. 시간 초과 체크
                if (current_daily_time + timedelta(minutes=node_total_duration + return_time)) > end_time:
                    debug_fail_counts["time_over"] += 1
                    continue

                is_valid_node = True
                meal_type = None
                
                # 식사/Bar 로직
                if next_node['type'] == 'bar':
                    if len(available_nodes) > 1: is_valid_node = False
                elif next_node['type'] == 'restaurant':
                    if restaurant_count_today >= max_restaurants:
                        is_valid_node = False
                    else:
                        arrival_time_only = (current_daily_time + timedelta(minutes=travel_time)).time()
                        
                        # 19:30 이전에 도착해야만 저녁으로 인정
                        if lunch_start <= arrival_time_only < lunch_end and 'lunch' in allowed_meals and 'lunch' not in meals_added_today:
                            meal_type = 'lunch'
                        elif dinner_start <= arrival_time_only < dinner_end and 'dinner' in allowed_meals and 'dinner' not in meals_added_today:
                            meal_type = 'dinner'
                        else:
                            is_valid_node = False 

                if not is_valid_node:
                    debug_fail_counts["meal_fail"] += 1
                    continue

                path.append(next_node)
                current_daily_time += timedelta(minutes=node_total_duration)
                if meal_type:
                    meals_added_today.add(meal_type)
                    restaurant_count_today += 1
                
                available_nodes.pop(i)
                found_next_node = True
                break
            
            if not found_next_node:
                break

        last_visited_node = path[-1]
        travel_to_dest = get_duration_from_dict(last_visited_node, destination_node, distances_dict)
        
        if travel_to_dest == float('inf'):
            debug_fail_counts["connection_fail"] += 1
            continue
            
        if (current_daily_time + timedelta(minutes=travel_to_dest)) > end_time:
            debug_fail_counts["time_over"] += 1
            continue

        path.append(destination_node)
        
        if len(path) > 2 or (start_node.get('type') == 'airport' and len(path) >= 2):
            population.append(path)
            
    if not population:
        print(f"   >>> [Gene.py] 생성 실패! 원인분석: {debug_fail_counts}")

    return population

NODE_TYPE_MAP = {
    'hotel': HOTEL_TYPE,
    'restaurant': RESTAURANT_TYPE,
    'attraction': ATTRACTION_TYPE,
    'airport': AIRPORT_TYPE,
    'bar': BAR_TYPE,
    'unknown': UNKNOWN_TYPE
}

# --- Numba Fitness Function (중복 식당 과식 페널티 적용) ---
@numba.njit(cache=True, parallel=True)
def _calculate_fitness_numba(
    path_indices: np.ndarray,
    distance_matrix: np.ndarray,
    attributes_matrix: np.ndarray,
    start_time_ns: np.int64, 
    end_time_ns: np.int64, 
    allowed_meals_arr: np.ndarray
) -> np.float64:
    
    INVALID_SCORE = -9999.0
    if len(path_indices) < 2:
        return INVALID_SCORE

    # [시간 상수 정의]
    PERFECT_LUNCH_NS = 12.5 * 3600 * 1_000_000_000
    LUNCH_MAX_DEVIATION_NS = 1.5 * 3600 * 1_000_000_000
    
    PERFECT_DINNER_NS = 18.25 * 3600 * 1_000_000_000
    DINNER_MAX_DEVIATION_NS = 1.3 * 3600 * 1_000_000_000 
    
    LUNCH_DINNER_SPLIT_NS = 16 * 3600 * 1_000_000_000 

    total_travel_minutes = 0.0
    total_attraction_duration = 0.0
    attraction_count = 0
    restaurant_count = 0
    lunch_time_match_score = 0.0
    dinner_time_match_score = 0.0
    bar_bonus_score = 0.0

    # [추가] 페널티 점수 누적 변수 (중복 식당 방지)
    penalty_score = 0.0

    current_time_ns = start_time_ns
    meals_eaten_today = np.zeros(2, dtype=np.int8)

    start_node_idx = path_indices[0]
    start_node_type = attributes_matrix[start_node_idx, 0]
    start_node_duration_min = attributes_matrix[start_node_idx, 1]
    
    if start_node_type != HOTEL_TYPE:
        total_attraction_duration += start_node_duration_min
    
    current_time_ns += start_node_duration_min * NANOSECONDS_PER_MINUTE

    for i in range(len(path_indices) - 1):
        from_node_idx = path_indices[i]
        to_node_idx = path_indices[i+1]
        
        to_node_type = attributes_matrix[to_node_idx, 0]
        to_node_duration_min = attributes_matrix[to_node_idx, 1]

        travel_time_min = distance_matrix[from_node_idx, to_node_idx]
        if travel_time_min == np.inf:
            return INVALID_SCORE

        total_travel_minutes += travel_time_min
        arrival_time_ns = current_time_ns + (travel_time_min * NANOSECONDS_PER_MINUTE)
        time_of_day_ns = (arrival_time_ns + KST_OFFSET_NS) % DAY_NS
        
        if to_node_type == RESTAURANT_TYPE:
            is_lunch_time = (time_of_day_ns < LUNCH_DINNER_SPLIT_NS)
            
            if is_lunch_time:
                # 1. 점심 허용됨 & 아직 안 먹음 -> 정상 점수 로직
                if allowed_meals_arr[0] == 1 and meals_eaten_today[0] == 0:
                    meals_eaten_today[0] = 1
                    restaurant_count += 1
                    dist_from_center = np.abs(time_of_day_ns - PERFECT_LUNCH_NS)
                    if dist_from_center > LUNCH_MAX_DEVIATION_NS:
                        lunch_time_match_score = -15.0 
                    else:
                        quality_ratio = 1.0 - (dist_from_center / LUNCH_MAX_DEVIATION_NS)
                        lunch_time_match_score = 15.0 * (quality_ratio ** 2)
                else:
                    # [핵심] 이미 먹었거나 허용 안 됐는데 또 감 -> 과식 페널티 100점
                    penalty_score += 100.0

            else: 
                # 1. 저녁 허용됨 & 아직 안 먹음 -> 정상 점수 로직
                if allowed_meals_arr[1] == 1 and meals_eaten_today[1] == 0:
                    meals_eaten_today[1] = 1
                    restaurant_count += 1
                    dist_from_center = np.abs(time_of_day_ns - PERFECT_DINNER_NS)
                    if dist_from_center > DINNER_MAX_DEVIATION_NS:
                        dinner_time_match_score = -15.0
                    else:
                        quality_ratio = 1.0 - (dist_from_center / DINNER_MAX_DEVIATION_NS)
                        dinner_time_match_score = 15.0 * (quality_ratio ** 2)
                else:
                    # [핵심] 이미 먹었거나 허용 안 됐는데 또 감 -> 과식 페널티 100점
                    penalty_score += 100.0

        elif to_node_type == BAR_TYPE:
            if i != len(path_indices) - 2:
                return INVALID_SCORE
            bar_bonus_score = 20.0
            
        if to_node_type == ATTRACTION_TYPE:
            attraction_count += 1
            
        duration_ns = 0
        if i < len(path_indices) - 2: 
            total_attraction_duration += to_node_duration_min
            duration_ns = to_node_duration_min * NANOSECONDS_PER_MINUTE
        
        current_time_ns = arrival_time_ns + duration_ns
    
    if current_time_ns > end_time_ns:
        return INVALID_SCORE

    activity_base = float(attraction_count * 20 + restaurant_count * 10)
    activity_duration_bonus = total_attraction_duration / 10.0
    activity_score = activity_base + activity_duration_bonus + bar_bonus_score
    
    total_available_time_ns = end_time_ns - start_time_ns
    total_used_time_ns = current_time_ns - start_time_ns
    
    travel_penalty = total_travel_minutes * 0.1
    time_utilization_ratio = total_used_time_ns / total_available_time_ns if total_available_time_ns > 0 else 0
    utilization_bonus = 30.0 * time_utilization_ratio
    efficiency_score = utilization_bonus - travel_penalty
    
    meal_omission_penalty = 0.0
    if allowed_meals_arr[0] == 1 and meals_eaten_today[0] == 0:
        meal_omission_penalty += 50.0
    if allowed_meals_arr[1] == 1 and meals_eaten_today[1] == 0:
        meal_omission_penalty += 50.0
        
    balance_score = (lunch_time_match_score + dinner_time_match_score) - meal_omission_penalty

    # [최종] 페널티 차감 적용
    final_fitness = activity_score + efficiency_score + balance_score - penalty_score
    
    if len(path_indices) <= 2:
        final_fitness -= 50.0

    return final_fitness

def calculate_fitness(
    path: list, 
    master_node_to_idx: dict, 
    master_distance_matrix: np.ndarray, 
    master_attributes_arr: np.ndarray,
    end_time: datetime, 
    start_time: datetime, 
    allowed_meals_arr: np.ndarray, 
    optimization_type: str
) -> float:
    if not path or len(path) < 2:
        return -9999.0

    path_indices = np.array([master_node_to_idx[node['name']] for node in path], dtype=np.int32)

    start_time_ns = np.int64(start_time.timestamp() * 1_000_000_000)
    end_time_ns = np.int64(end_time.timestamp() * 1_000_000_000)

    final_fitness_score = _calculate_fitness_numba(
        path_indices, 
        master_distance_matrix, 
        master_attributes_arr,
        start_time_ns, 
        end_time_ns, 
        allowed_meals_arr
    )
    return final_fitness_score

def crossover(parent1, parent2, destination):
    if len(parent1) < 3 or len(parent2) < 3:
        return random.choice([parent1, parent2])
    
    p1_middle = parent1[1:-1] if len(parent1) > 2 else []
    p2_middle = parent2[1:-1] if len(parent2) > 2 else []

    if not p1_middle or not p2_middle:
        return random.choice([parent1, parent2])

    start = random.randint(0, len(p1_middle) - 1)
    end = random.randint(start, len(p1_middle) - 1)
    
    slice_ = p1_middle[start:end+1]
    slice_identifiers = {n.get('name') for n in slice_}
    
    child_middle = [n for n in p2_middle if n.get('name') not in slice_identifiers]
    
    crossover_point = random.randint(0, len(child_middle))
    final_middle = child_middle[:crossover_point] + slice_ + child_middle[crossover_point:]

    child = [parent1[0]] + final_middle + [parent1[-1]]
    return child

def _tournament_selection(population, fitness_scores, k=5):
    best = None
    for _ in range(k):
        idx = random.randint(0, len(population) - 1)
        ind = population[idx]
        if best is None or fitness_scores[idx] > fitness_scores[population.index(best)]:
            best = ind
    return best

def mutate(path, other_nodes, distances_dict, destination_node, end_time, start_time):
    if len(path) < 3:
        return path

    path_middle = path[1:-1]
    if not path_middle:
        return path
    
    if random.random() < 0.5:
        if len(path_middle) >= 2:
            i, j = random.sample(range(len(path_middle)), 2)
            path_middle[i], path_middle[j] = path_middle[j], path_middle[i]
    else:
        available_to_insert = [node for node in other_nodes if node not in path]
        if available_to_insert:
            node_to_insert = random.choice(available_to_insert)
            insert_pos = random.randint(0, len(path_middle))
            path_middle.insert(insert_pos, node_to_insert)

    return [path[0]] + path_middle + [path[-1]]

def _format_path_with_schedule(path, start_time, distances_dict):
    if not path:
        return []

    formatted_path = []
    current_time = start_time
    
    start_node = path[0]
    arrival_at_start = current_time
    duration_at_start = start_node.get('duration', 0)
    departure_from_start = arrival_at_start + timedelta(minutes=duration_at_start)
    
    formatted_path.append({
        "name": start_node.get('name', 'N/A'),
        "type": start_node.get('type', 'N/A'),
        "start_time": arrival_at_start.strftime("%H:%M"),
        "departure_time": departure_from_start.strftime("%H:%M"),
        "lat": start_node.get('lat', 0.0),
        "lng": start_node.get('lng', 0.0)
    })
    
    current_time = departure_from_start
    
    for i in range(1, len(path)):
        prev_node = path[i - 1]
        node = path[i]
        
        travel_time = get_duration_from_dict(prev_node, node, distances_dict)
        if travel_time == float('inf'):
            print(f"Error: Impossible travel from {prev_node['name']} to {node['name']}")
            return [] 

        arrival_time = current_time + timedelta(minutes=travel_time)
        
        duration_at_node = node.get('duration', 0) if i < len(path) - 1 else 0
        departure_time = arrival_time + timedelta(minutes=duration_at_node)
        
        formatted_path.append({
            "name": node.get('name', 'N/A'),
            "type": node.get('type', 'N/A'),
            "start_time": arrival_time.strftime("%H:%M"),
            "departure_time": departure_time.strftime("%H:%M"),
            "lat": node.get('lat', 0.0),
            "lng": node.get('lng', 0.0)
        })

        current_time = departure_time

    return formatted_path

# --- GA 메인 함수 ---
def genetic_algorithm(
    start_node, destination_node, others, distances_dict, start_time, end_time, optimization_type, generations=100, population_size=150
):
    # 1. 시간 및 식사 제약 조건 설정
    start_hour_only = start_time.time()
    end_hour_only = end_time.time()
    
    LUNCH_DINNER_SPLIT_TIME = datetime.strptime("16:00", "%H:%M").time()
    LUNCH_START_TIME = datetime.strptime("10:00", "%H:%M").time()
    
    # 저녁 식사 가능한 마지막 시간: 19:30 (요청 반영)
    DINNER_END_TIME = datetime.strptime("19:30", "%H:%M").time()

    can_have_lunch = 1 if start_hour_only < LUNCH_DINNER_SPLIT_TIME and end_hour_only > LUNCH_START_TIME else 0
    can_have_dinner = 1 if start_hour_only < DINNER_END_TIME and end_hour_only > LUNCH_DINNER_SPLIT_TIME else 0
    allowed_meals_arr = np.array([can_have_lunch, can_have_dinner], dtype=np.int8)

    # 2. 전체 노드 리스트 구성
    all_ga_nodes = [start_node] + list(others) + [destination_node]
    num_master_nodes = len(all_ga_nodes)
    
    master_node_to_idx = {node['name']: i for i, node in enumerate(all_ga_nodes)}
    
    # 3. 거리 행렬(Matrix) 생성 (Numba용)
    master_distance_matrix = np.full((num_master_nodes, num_master_nodes), np.inf, dtype=np.float64)
    
    for i in range(num_master_nodes):
        for j in range(num_master_nodes):
            if i == j:
                master_distance_matrix[i, j] = 0
            else:
                node_i = all_ga_nodes[i]
                node_j = all_ga_nodes[j]
                
                key = (node_i.get('name'), node_j.get('name'))
                master_distance_matrix[i, j] = distances_dict.get(key, np.inf)

    # 4. 속성 행렬(Attribute Matrix) 생성
    master_attributes_arr = np.zeros((num_master_nodes, 2), dtype=np.int32)
    for i, node in enumerate(all_ga_nodes):
        master_attributes_arr[i, 0] = NODE_TYPE_MAP.get(node['type'], UNKNOWN_TYPE)
        master_attributes_arr[i, 1] = node.get('duration', 60)
    
    # 5. 초기 개체군 생성 (19:30 기준 적용됨)
    population = initialize_population(start_node, destination_node, others, distances_dict, start_time, end_time, allowed_meals_arr, population_size)
    
    print(f"초기 생성된 유효 경로(Population) 개수: {len(population)}")
    if not population:
        return [], -float('inf')

    # 6. 피트니스 캐싱
    fitness_cache = {} 

    def get_cached_fitness(path):
        path_tuple = tuple(id(node) for node in path)
        if path_tuple in fitness_cache:
            return fitness_cache[path_tuple]
        
        scores = calculate_fitness(
            path, master_node_to_idx, master_distance_matrix, master_attributes_arr, 
            end_time, start_time, allowed_meals_arr, optimization_type
        )
        fitness_cache[path_tuple] = scores
        return scores

    # 7. 유전 알고리즘 메인 루프
    for generation in range(generations):
        all_fitness_scores = [get_cached_fitness(p) for p in population]
        sorted_population_with_scores = sorted(zip(all_fitness_scores, population), 
                                               key=lambda pair: pair[0], reverse=True)
                                               
        final_fitness_scores = [s[0] for s in sorted_population_with_scores] 
        population = [p for _, p in sorted_population_with_scores]
        
        if generation % 20 == 0:
            print(f">>> Generation {generation}: [{optimization_type}] 현재 최고 점수 = {final_fitness_scores[0]:.2f}")

        next_gen = []
        elite_size = int(population_size * 0.1)
        next_gen.extend(population[:elite_size])

        while len(next_gen) < population_size:
            parent1 = _tournament_selection(population, final_fitness_scores) 
            parent2 = _tournament_selection(population, final_fitness_scores)
            
            child = crossover(parent1, parent2, destination_node)
            
            if random.random() < 0.2:
                child = mutate(child, others, distances_dict, destination_node, end_time, start_time)
            
            next_gen.append(child)
            
        population = next_gen

    # 8. 최종 결과
    final_fitness_scores_last_gen = [get_cached_fitness(p) for p in population]
    best_idx = np.argmax(final_fitness_scores_last_gen)
    best_final_fitness = final_fitness_scores_last_gen[best_idx]
    best_path_raw_nodes = population[best_idx]
    
    print(f"최종 선택된 Best Path: {[node['name'] for node in best_path_raw_nodes]}")
    print(f"최종 Best Fitness: {best_final_fitness:.2f}")
    
    if best_final_fitness <= -9999.0:
        return [], -float('inf')

    formatted_path = _format_path_with_schedule(best_path_raw_nodes, start_time, distances_dict)

    return formatted_path, best_final_fitness

# --- FastAPI 엔드포인트 ---
@router.post("/save-paths")
async def save_generated_paths(
    paths_to_save: list = Body(...),
    user_id: str = Depends(get_current_user_id),
    redis_conn: redis.Redis = Depends(get_redis_from_pool)
):
    if not paths_to_save:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="저장할 경로 데이터가 없습니다.")
    try:
        save_id = await redis_conn.incr(f'user:{user_id}:generated_path:counter')
        pipeline = redis_conn.pipeline()

        for day_index, day_data in enumerate(paths_to_save):
            day_key = f'user:{user_id}:generated_path:{save_id}:day:{day_index + 1}'
            pipeline.set(day_key, json.dumps(day_data), ex=timedelta(days=30))

        latest_id_key = f'user:{user_id}:{LATEST_PATH_ID_KEY}'
        pipeline.set(latest_id_key, str(save_id))
        
        await pipeline.execute()
        return {"message": "일정이 성공적으로 저장되었습니다.", "save_id": save_id}
    except Exception as e:
        print(f"Error saving paths to Redis: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="일정 저장 중 서버 오류가 발생했습니다.")

@router.post("/generate-paths/request", status_code=status.HTTP_202_ACCEPTED)
async def request_generate_routes(
    user_id: str = Depends(get_current_user_id),
    arq_pool: ArqRedis = Depends(get_arq_redis_pool),
    payload: dict = Body(..., example={"optimization_type": "balance_priority"})
):
    optimization_type = payload.get("optimization_type", "balance_priority")
    job = await arq_pool.enqueue_job('run_genetic_algorithm_task', user_id, optimization_type)
    return {"message": f"'{optimization_type}' 경로 생성을 시작했습니다. 잠시 후 결과를 확인해주세요.", "job_id": job.job_id}

@router.get("/generate-paths/result/{job_id}")
async def get_generated_routes_result(
    job_id: str, 
    user_id: str = Depends(get_current_user_id),
    redis_conn: redis.Redis = Depends(get_redis_from_pool),
    arq_pool: ArqRedis = Depends(get_arq_redis_pool)
):
    result_key = f'user:{user_id}:ga_result:{job_id}'
    result_data = await redis_conn.get(result_key)

    if result_data:
        await redis_conn.expire(result_key, 600)
        return {"status": "complete", "data": json.loads(result_data)}

    job = Job(job_id, redis=arq_pool)
    job_info = await job.result_info()
    
    if not job_info:
        raise HTTPException(status_code=404, detail="Job not found in ARQ system.")
    
    if job_info.finish_time:
        raise HTTPException(status_code=500, detail="Job finished but result is missing. Server side error.") 
        
    if not job_info.success:
        raise HTTPException(status_code=500, detail="경로 생성 중 오류가 발생했습니다.")
        
    return {"status": "processing", "message": "3가지 경로가 아직 생성 중입니다."}

@router.post("/clear-session")
async def clear_session_data(
    user_id: str = Depends(get_current_user_id),
    r: redis.Redis = Depends(get_redis_from_pool)
):
    user_pattern = f"user:{user_id}:*"
    exclude_prefixes = (
        f"user:{user_id}:generated_path:".encode('utf-8'),
        f"user:{user_id}:ga_result:".encode('utf-8')
    )
    
    user_keys = [key async for key in r.scan_iter(match=user_pattern)]
    
    keys_to_delete = [
        key for key in user_keys if not key.startswith(exclude_prefixes)
    ] 
    
    if keys_to_delete:
        await r.delete(*keys_to_delete)
        return {"message": f"{len(keys_to_delete)}개의 세션 데이터가 삭제되었습니다."}
    
    return {"message": "삭제할 세션 데이터가 없습니다."}