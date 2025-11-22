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
    """
    유전 알고리즘을 실행하여 여행 경로를 생성하는 ARQ 작업 함수.
    
    [주요 변경 사항]
    1. ID 대신 Name을 기준으로 거리 데이터를 매핑합니다. (데이터 불일치 해결)
    2. 경로 생성 실패 시 원인을 파악할 수 있는 상세 디버깅 로그를 출력합니다.
    """
    redis_conn = ctx['redis']
    job_id = ctx['job_id']
    result_key = f'user:{user_id}:ga_result:{job_id}'
    
    print(f"[{datetime.now()}] Job started for user: {user_id} - Running optimization type: {optimization_type}")
    
    try:
        # 1. Redis에서 노드 및 거리 데이터 조회
        all_nodes, distances = await fetch_all_nodes_and_distances(user_id, redis_conn)
        day_time_limits = await fetch_day_time_limits(user_id, redis_conn)
        
        # ---------------------------------------------------------------------------
        # [핵심 수정] 거리 딕셔너리 생성 (Name 기반)
        # Gene.py 알고리즘이 (StartName, EndName) 키를 사용하여 거리를 조회하므로,
        # 여기서도 반드시 '이름'을 키로 설정해야 합니다.
        # ---------------------------------------------------------------------------
        distances_dict = {}
        for r in distances:
            o_name = r.get('origin_name')
            d_name = r.get('destination_name')
            duration = r.get('duration')
            
            # 이름과 소요 시간 데이터가 모두 유효한 경우에만 딕셔너리에 추가
            if o_name and d_name and duration is not None:
                distances_dict[(o_name, d_name)] = float(duration)
        
        print(f"  - Data Loaded: {len(all_nodes)} nodes, {len(distances_dict)} distance pairs.")

        # 2. 필수 템플릿 노드(숙소, 공항) 식별
        # fetch_all_nodes_and_distances 함수는 'type' 필드를 포함하여 반환합니다.
        hotel_template = next((node for node in all_nodes if node.get('type') == 'hotel'), None)
        airport_template = next((node for node in all_nodes if node.get('type') == 'airport'), None)

        if not hotel_template or not airport_template:
            error_msg = "Critical Error: Hotel or Airport node not found in user data."
            print(f"  [ERROR] {error_msg}")
            await redis_conn.set(result_key, json.dumps([]), ex=600)
            raise Exception(error_msg)

        # ---------------------------------------------------------------------------
        # [디버깅] 데이터 정합성 검사 (Population 0 원인 분석용)
        # ---------------------------------------------------------------------------
        print("\n--- [DEBUG] 데이터 정합성 검사 (Name Mismatch Check) ---")
        print(f"1. Hotel Name (Node): '{hotel_template['name']}'")
        print(f"2. Airport Name (Node): '{airport_template['name']}'")
        
        # 거리 데이터 딕셔너리에 해당 이름이 출발지로 존재하는지 확인
        hotel_starts = [d for o, d in distances_dict.keys() if o == hotel_template['name']]
        airport_starts = [d for o, d in distances_dict.keys() if o == airport_template['name']]
        
        print(f"3. 호텔('{hotel_template['name']}')에서 출발 가능한 경로 수: {len(hotel_starts)}")
        print(f"4. 공항('{airport_template['name']}')에서 출발 가능한 경로 수: {len(airport_starts)}")

        if len(hotel_starts) == 0:
            print(f"   >>> [WARNING] 거리 데이터에 호텔 이름 '{hotel_template['name']}'과 일치하는 출발지가 없습니다!")
            print("   >>> 힌트: 띄어쓰기나 특수문자를 확인하세요. 거리 데이터 샘플:", list(distances_dict.keys())[:3])
        if len(airport_starts) == 0:
            print(f"   >>> [WARNING] 거리 데이터에 공항 이름 '{airport_template['name']}'과 일치하는 출발지가 없습니다!")
        
        print("------------------------------------------------------------\n")
        # ---------------------------------------------------------------------------

        final_results = []
        used_node_names_across_days = set() 
        num_days = len(day_time_limits)

        # 3. 날짜별 경로 생성 루프
        for day_index, (start_dt, end_dt) in enumerate(day_time_limits):
            print(f"  > Day {day_index + 1}/{num_days} calculation starting... ({start_dt.strftime('%H:%M')} ~ {end_dt.strftime('%H:%M')})")
            
            current_day_start_dt = start_dt
            current_day_end_dt = end_dt
            
            is_first_day = (day_index == 0)
            is_last_day = (day_index == num_days - 1)
            
            # 기본 출발/도착지는 숙소
            start_node = hotel_template
            destination_node = hotel_template
            
            # 첫날은 공항 출발, 마지막 날은 공항 도착
            if is_first_day:
                start_node = airport_template
            elif is_last_day:
                destination_node = airport_template
            
            # GA 후보군 선정: 이미 방문한 곳 제외, 숙소/공항 제외, 이름 기준 중복 체크
            others_for_ga = [
                n for n in all_nodes 
                if n.get('type') not in ['hotel', 'airport'] and n.get('name') not in used_node_names_across_days
            ]

            # 4. 유전 알고리즘(GA) 실행
            # distances_dict는 위에서 Name 기반으로 생성했으므로, Gene.py와 호환됩니다.
            formatted_path, best_final_fitness = genetic_algorithm(
                start_node, destination_node, others_for_ga, distances_dict, 
                current_day_start_dt, current_day_end_dt, optimization_type
            )

            # 5. 결과 처리 및 실패 메시지 구성
            fail_message = None
            if not formatted_path:
                print(f"  [FAIL] Day {day_index + 1}: Path generation failed (Population 0 or Fitness low).")
                fail_message = (
                    "경로를 생성할 수 없습니다. 다음 원인을 확인해주세요: "
                    "1) 장소 간 거리 데이터 연결 끊김 (이름 불일치), "
                    "2) 일정이 너무 짧아 이동 불가능, "
                    "3) 식당/관광지 영업시간 불일치."
                )
            else:
                print(f"  [SUCCESS] Day {day_index + 1}: Path generated. Fitness: {best_final_fitness:.2f}")

            day_result = {
                "day": day_index + 1,
                "path": formatted_path if formatted_path else [],
                "fitness_score": best_final_fitness if best_final_fitness > -float('inf') else 0,
                "message": fail_message
            }

            # 경로에 포함된 장소는 '방문함' 처리 (중복 추천 방지)
            if formatted_path:
                for node_data in formatted_path:
                    # 숙소와 공항은 여러 번 방문 가능하므로 제외하고 체크
                    if node_data.get('type') not in ['hotel', 'airport']:
                        used_node_names_across_days.add(node_data.get('name'))
            
            final_results.append(day_result)
        
        # 6. 최종 결과 Redis 저장
        await redis_conn.set(result_key, json.dumps(final_results), ex=600)
        print(f"[{datetime.now()}] Job finished for user: {user_id}. All results saved.")
        return True

    except Exception as e:
        # 예외 발생 시 상세 로그 출력 및 Redis에 에러 정보 저장
        print(f"[{datetime.now()}] Job FAILED for user: {user_id}.")
        traceback.print_exc()
        
        error_payload = json.dumps([{
            "error": "An unexpected error occurred during path generation.", 
            "details": str(e)
        }])
        await redis_conn.set(result_key, error_payload, ex=600)
        
        # ARQ가 작업을 'Failed'로 인식하고 재시도 정책을 따르도록 예외를 다시 발생시킵니다.
        raise

class WorkerSettings:
    """
    ARQ 워커 설정 클래스
    """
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