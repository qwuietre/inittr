import json
import os
import traceback
from datetime import datetime
from dotenv import load_dotenv
import redis.asyncio as redis

# 프로젝트 구조에 맞춘 모듈 임포트
from back.Pycomponent.tasks import calculate_distances_task
from back.Pycomponent.Gene import (
    fetch_all_nodes_and_distances,
    fetch_day_time_limits,
    genetic_algorithm
)

load_dotenv()

async def run_genetic_algorithm_task(ctx, user_id: str, optimization_type: str):

    redis_conn = ctx['redis']
    job_id = ctx['job_id']
    result_key = f'user:{user_id}:ga_result:{job_id}'
    
    print(f"[{datetime.now()}] Job started for user: {user_id} - Running optimization type: {optimization_type}")
    
    try:
        all_nodes, distances = await fetch_all_nodes_and_distances(user_id, redis_conn)
        day_time_limits = await fetch_day_time_limits(user_id, redis_conn)

        distances_dict = {}
        for r in distances:
            o_name = r.get('origin_name')
            d_name = r.get('destination_name')
            duration = r.get('duration')

            if o_name and d_name and duration is not None:
                distances_dict[(o_name, d_name)] = float(duration)
        
        print(f"  - Data Loaded: {len(all_nodes)} nodes, {len(distances_dict)} distance pairs.")

        # 필수 템플릿 노드(숙소, 공항) 식별

        hotel_template = next((node for node in all_nodes if node.get('type') == 'hotel'), None)
        airport_template = next((node for node in all_nodes if node.get('type') == 'airport'), None)

        if not hotel_template or not airport_template:
            error_msg = "Critical Error: Hotel or Airport node not found in user data."
            print(f"  [ERROR] {error_msg}")
            await redis_conn.set(result_key, json.dumps([]), ex=600)
            raise Exception(error_msg)

        print("\n--- [DEBUG] 데이터 정합성 검사 (Name Mismatch Check) ---")
        print(f"1. Hotel Name (Node): '{hotel_template['name']}'")
        print(f"2. Airport Name (Node): '{airport_template['name']}'")
        
        hotel_starts = [d for o, d in distances_dict.keys() if o == hotel_template['name']]
        airport_starts = [d for o, d in distances_dict.keys() if o == airport_template['name']]
        
        print(f"3. 호텔('{hotel_template['name']}')에서 출발 가능한 경로 수: {len(hotel_starts)}")
        print(f"4. 공항('{airport_template['name']}')에서 출발 가능한 경로 수: {len(airport_starts)}")

        if len(hotel_starts) == 0:
            print(f"[WARNING] 거리 데이터에 호텔 이름 '{hotel_template['name']}'과 일치하는 출발지가 없습니다!")
            print("힌트: 띄어쓰기나 특수문자를 확인하세요. 거리 데이터 샘플:", list(distances_dict.keys())[:3])
        if len(airport_starts) == 0:
            print(f"   >>> [WARNING] 거리 데이터에 공항 이름 '{airport_template['name']}'과 일치하는 출발지가 없습니다!")
        
        print(" \n")

        final_results = []
        used_node_names_across_days = set() 
        num_days = len(day_time_limits)

        for day_index, (start_dt, end_dt) in enumerate(day_time_limits):
            print(f"  > Day {day_index + 1}/{num_days} calculation starting... ({start_dt.strftime('%H:%M')} ~ {end_dt.strftime('%H:%M')})")
            
            current_day_start_dt = start_dt
            current_day_end_dt = end_dt
            
            is_first_day = (day_index == 0)
            is_last_day = (day_index == num_days - 1)
            
            start_node = hotel_template
            destination_node = hotel_template
            
            if is_first_day:
                start_node = airport_template
            elif is_last_day:
                destination_node = airport_template
            
            others_for_ga = [
                n for n in all_nodes 
                if n.get('type') not in ['hotel', 'airport'] and n.get('name') not in used_node_names_across_days
            ]

            # 유전 알고리즘(GA) 실행
            formatted_path, best_final_fitness = genetic_algorithm(
                start_node, destination_node, others_for_ga, distances_dict, 
                current_day_start_dt, current_day_end_dt, optimization_type
            )

            fail_message = None
            if not formatted_path:
                print(f"  [FAIL] Day {day_index + 1}: Path generation failed (Population 0 or Fitness low).")
                fail_message = (
                )
            else:
                print(f"  [SUCCESS] Day {day_index + 1}: Path generated. Fitness: {best_final_fitness:.2f}")

            day_result = {
                "day": day_index + 1,
                "path": formatted_path if formatted_path else [],
                "fitness_score": best_final_fitness if best_final_fitness > -float('inf') else 0,
                "message": fail_message
            }

            if formatted_path:
                for node_data in formatted_path:
                    if node_data.get('type') not in ['hotel', 'airport']:
                        used_node_names_across_days.add(node_data.get('name'))
            
            final_results.append(day_result)
        
        # 최종 결과 Redis 저장
        await redis_conn.set(result_key, json.dumps(final_results), ex=600)
        print(f"[{datetime.now()}] Job finished for user: {user_id}. All results saved.")
        return True

    except Exception as e:
        print(f"[{datetime.now()}] Job FAILED for user: {user_id}.")
        traceback.print_exc()
        
        error_payload = json.dumps([{
            "error": "An unexpected error occurred during path generation.", 
            "details": str(e)
        }])
        await redis_conn.set(result_key, error_payload, ex=600)
        
        raise

class WorkerSettings:
    functions = [run_genetic_algorithm_task, calculate_distances_task]

    async def on_startup(ctx):
        redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
        ctx['redis'] = redis.Redis.from_url(redis_url, decode_responses=True)
        print(f"ARQ worker started. Connected to Redis at {redis_url}")

    async def on_shutdown(ctx):
        redis_conn = ctx.get('redis')
        if redis_conn:
            await redis_conn.close()
        print("ARQ worker stopped and Redis connection closed.")