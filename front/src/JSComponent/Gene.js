import { useState, useRef, useCallback } from "react";
import axios from "axios";
import { useNavigate } from "react-router-dom";
import "../CSSComponent/Gene.css";
import { FaHome, FaMapMarkedAlt } from "react-icons/fa";

const POLLING_INTERVAL = 2000;
const MAX_POLLING_ATTEMPTS = 30;

function Gene() {
    const [schedules, setSchedules] = useState([]);
    const [loading, setLoading] = useState(false);
    const [saving, setSaving] = useState(false);
    const [message, setMessage] = useState("경로 생성 버튼을 눌러주세요");
    const navigate = useNavigate();

    const pollingTimeoutRef = useRef(null);

    // 토큰 가져오기
    const getAuthToken = () => {
        return sessionStorage.getItem("access_token"); 
    };

    // 지도 페이지 이동
    const handleGoToMap = () => {
        navigate('/map');
    };

    // 홈으로 이동 (세션 정리 포함)
    const handleGoHome = async () => {
        const token = getAuthToken();
        if (token) {
            try {
                await axios.post(
                    "http://127.0.0.1:8000/api/clear-session",
                    {},
                    {
                        headers: {
                            "Authorization": `Bearer ${token}`
                        }
                    }
                );
                console.log("세션 데이터가 정리되었습니다.");
            } catch (error) {
                console.error("세션 데이터 정리 실패:", error.response?.data?.detail || error.message);
            }
        }
        navigate('/');
    };

    // 결과 폴링 (상태 확인)
    const pollResult = useCallback(async (jobId, token, attempts = 0) => {
        if (attempts >= MAX_POLLING_ATTEMPTS) {
            setMessage("오류: 경로 생성 시간이 너무 오래 걸립니다. 잠시 후 다시 시도해주세요.");
            setLoading(false);
            return;
        }

        try {
            const resultResponse = await axios.get(
                `http://localhost:8000/api/generate-paths/result/${jobId}`,
                { headers: { Authorization: `Bearer ${token}` } }
            );

            const { status, data, message: resultMessage } = resultResponse.data;

            if (status === "complete") {
                if (Array.isArray(data) && data.some(day => day.path && day.path.length > 0)) {
                    setSchedules(data);
                    setMessage(`경로가 성공적으로 생성되었습니다.`);
                } else {
                    setSchedules([]);
                    setMessage(data[0]?.error || "데이터가 부족하거나 유효한 일정을 생성할 수 없습니다.");
                }
                setLoading(false);
                return;
            } 
            
            else if (status === "processing") {
                setMessage(resultMessage || "경로를 계산하는 중입니다...");
                pollingTimeoutRef.current = setTimeout(
                    () => pollResult(jobId, token, attempts + 1),
                    POLLING_INTERVAL
                );
            } 
            
            else {
                throw new Error(resultMessage || "알 수 없는 오류가 발생했습니다.");
            }
        } catch (error) {
            if (error.response && error.response.status === 404 && attempts < MAX_POLLING_ATTEMPTS - 1) {
                setMessage("경로 계산 중... (작업 대기)");
                pollingTimeoutRef.current = setTimeout(
                    () => pollResult(jobId, token, attempts + 1),
                    POLLING_INTERVAL
                );
            } else {
                console.error("폴링 중 오류 발생:", error);
                const errorDetail = error.response?.data?.detail || error.message || "결과를 가져오는 데 실패했습니다.";
                setMessage(`오류: ${errorDetail}`);
                setLoading(false);
            }
        }
    }, []);

    // 경로 생성 요청
    const generatePaths = async () => {
        if (pollingTimeoutRef.current) {
            clearTimeout(pollingTimeoutRef.current);
        }

        setLoading(true);
        setMessage(`경로 생성 요청 중...`);
        setSchedules([]);

        try {
            const token = getAuthToken();
            if (!token) {
                setMessage("로그인 정보가 없습니다. 다시 로그인 해주세요.");
                setLoading(false);
                return;
            }
            
            const optimizationPayload = {
                optimization_type: "balance_priority", 
            };

            const requestResponse = await axios.post(
                "http://localhost:8000/api/generate-paths/request",
                optimizationPayload,
                { headers: { Authorization: `Bearer ${token}` } }
            );

            const { job_id: jobId } = requestResponse.data;
            if (!jobId) {
                throw new Error("Job ID를 받지 못했습니다.");
            }
            
            setMessage(`경로 생성 시작됨 (Job ID: ${jobId}). 결과를 기다리는 중...`);
            pollingTimeoutRef.current = setTimeout(() => pollResult(jobId, token), POLLING_INTERVAL);

        } catch (error) {
            console.error("API 호출 중 오류 발생:", error);
            setSchedules([]);
            const errorDetail = error.response?.data?.detail || error.message || "일정 생성 중 알 수 없는 오류가 발생했습니다.";
            setMessage(`오류: ${errorDetail}`);
            setLoading(false);
        }
    };

    // 일정 저장 요청
    const savePaths = async () => {
        setSaving(true);
        setMessage("일정 저장 중...");
        try {
            const token = getAuthToken();
            if (!token) {
                setMessage("로그인 정보가 없습니다. 다시 로그인 해주세요.");
                setSaving(false);
                return;
            }

            const response = await axios.post(
                "http://localhost:8000/api/save-paths",
                schedules,
                { headers: { Authorization: `Bearer ${token}` } }
            );

            if (response.status === 200) {
                setMessage("여행 일정이 성공적으로 저장되었습니다!");
            } else {
                setMessage("저장 중 오류가 발생했습니다.");
            }
        } catch (error) {
            console.error("일정 저장 중 오류 발생:", error);
            const errorDetail = error.response?.data?.detail || "서버 상태를 확인하세요.";
            setMessage(`일정 저장 중 오류가 발생했습니다: ${errorDetail}`);
        } finally {
            setSaving(false);
        }
    };

    return (
        <div className="gene-container">
            <div className="gene-header">
                <h1 className="gene-title">여행 일정 생성기</h1>
                        <div className="gene-top-right-buttons">
                            <button 
                                onClick={handleGoHome}
                                className="gene-nav-icon-button"
                                aria-label="홈으로 돌아가기"
                            >
                                <FaHome size={26} color="#4682B4" />
                            </button>

                            <button 
                                onClick={handleGoToMap}
                                className="gene-nav-icon-button"
                                aria-label="뒤로 가기"
                            >
                                <FaMapMarkedAlt size={22} color="#4682B4" />
                            </button>
                        </div>
            </div>

            {/* 상태 메시지 표시 영역 */}
            <div className="gene-message-box">
                {message}
            </div>
            
            {/* 메인 액션 버튼 그룹 */}
            <div className="gene-action-group">
                <button className="gene-btn gene-btn-primary" onClick={generatePaths} disabled={loading || saving}>
                    {loading ? "경로 계산 중..." : "경로 생성"}
                </button>

                {!loading && schedules.length > 0 && schedules.some(day => day.path && day.path.length > 0) && (
                    <button className="gene-btn gene-btn-secondary" onClick={savePaths} disabled={saving}>
                        {saving ? "저장 중..." : "일정 저장"}
                    </button>
                )}
            </div>

            {/* 로딩 애니메이션 */}
            {loading && <div className="gene-loading-spinner"></div>}

            {/* 생성된 일정 리스트 */}
            {schedules.length > 0 && (
                <div className="gene-schedule-list">
                    <h2 className="gene-subtitle">생성된 여행 일정</h2>
                    {schedules.map((schedule, index) => (
                        <div key={index} className="gene-day-card">
                            <div className="gene-day-header">
                                <h3 className="gene-day-title">Day {schedule.day}</h3>
                                <span className="gene-score">
                                    종합 적합도:{" "}
                                    {schedule.fitness_score !== null && schedule.fitness_score !== undefined
                                        ? schedule.fitness_score.toFixed(2)
                                        : "N/A"}
                                </span>
                            </div>
                            
                            <div className="gene-path-nodes">
                                {Array.isArray(schedule.path) && schedule.path.length > 0 ? (
                                    schedule.path.map((node, idx) => (
                                        <div key={idx} className="gene-node-item">
                                            <div className="gene-node-top">
                                                <strong className="gene-node-name">{node.name}</strong>
                                                <span className="gene-node-type">({node.type})</span>
                                            </div>
                                            <div className="gene-node-times">
                                                {node.start_time && <span>도착: {node.start_time}</span>}
                                                {node.departure_time && <span>출발: {node.departure_time}</span>}
                                            </div>
                                        </div>
                                    ))
                                ) : (
                                    <p className="gene-empty-msg">{schedule.message || "해당 날짜의 경로를 찾을 수 없습니다."}</p>
                                )}
                            </div>
                        </div>
                    ))}
                </div>
            )}
        </div>
    );
}

export default Gene;