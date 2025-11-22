import json
import os
import traceback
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
    # Redis 연결 및 작업 ID 설정
    redis_conn = ctx['redis']
    job_id = ctx['job_id']
    result_key = f'user:{user_id}:ga_result:{job_id}'
    
    # 작업 시작 로그
    print(f"[Start] User: {user_id}, Type: {optimization_type}")
    
    try:
        # 데이터 로드 및 거리 정보 매핑
        all_nodes, distances = await fetch_all_nodes_and_distances(user_id, redis_conn)
        day_time_limits = await fetch_day_time_limits(user_id, redis_conn)

        distances_dict = {}
        for r in distances:
            o_name = r.get('origin_name')
            d_name = r.get('destination_name')
            duration = r.get('duration')

            if o_name and d_name and duration is not None:
                distances_dict[(o_name, d_name)] = float(duration)
        
        print(f"  - Loaded: {len(all_nodes)} nodes, {len(distances_dict)} distances")

        # 필수 노드(숙소, 공항) 템플릿 확인
        hotel_template = next((node for node in all_nodes if node.get('type') == 'hotel'), None)
        airport_template = next((node for node in all_nodes if node.get('type') == 'airport'), None)

        if not hotel_template or not airport_template:
            error_msg = "Critical Error: Hotel or Airport node missing."
            print(f"  [Err] {error_msg}")
            await redis_conn.set(result_key, json.dumps([]), ex=600)
            raise Exception(error_msg)

        # 데이터 정합성 검사 (이름 매칭)
        print("\n[Debug] Name Check")
        print(f"  - Hotel: {hotel_template['name']}, Airport: {airport_template['name']}")
        
        hotel_starts = [d for o, d in distances_dict.keys() if o == hotel_template['name']]
        airport_starts = [d for o, d in distances_dict.keys() if o == airport_template['name']]
        
        print(f"  - Paths from Hotel: {len(hotel_starts)}, Airport: {len(airport_starts)}")

        if len(hotel_starts) == 0:
            print(f"  [Warn] No paths from Hotel '{hotel_template['name']}'")
        if len(airport_starts) == 0:
            print(f"  [Warn] No paths from Airport '{airport_template['name']}'")
        
        print("")

        final_results = []
        used_node_names_across_days = set() 
        num_days = len(day_time_limits)

        # 일자별 경로 최적화 수행
        for day_index, (start_dt, end_dt) in enumerate(day_time_limits):
            print(f"  > Day {day_index + 1}/{num_days} ({start_dt.strftime('%H:%M')}~{end_dt.strftime('%H:%M')})")
            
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
            
            # 중복 방문 방지를 위한 노드 필터링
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
                print(f"  [Fail] Day {day_index + 1}: Gen failed")
                fail_message = (
                )
            else:
                print(f"  [Ok] Day {day_index + 1}: Fit {best_final_fitness:.2f}")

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
        print(f"[End] User: {user_id}")
        return True

    except Exception as e:
        print(f"[Fail] User: {user_id}")
        traceback.print_exc()
        
        error_payload = json.dumps([{
            "error": "Unexpected error during path generation.", 
            "details": str(e)
        }])
        await redis_conn.set(result_key, error_payload, ex=600)
        
        raise

class WorkerSettings:
    functions = [run_genetic_algorithm_task, calculate_distances_task]

    async def on_startup(ctx):
        redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
        ctx['redis'] = redis.Redis.from_url(redis_url, decode_responses=True)
        print(f"Worker start: {redis_url}")

    async def on_shutdown(ctx):
        redis_conn = ctx.get('redis')
        if redis_conn:
            await redis_conn.close()
        print("Worker stop")