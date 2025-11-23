import { useState, useEffect } from "react";
import { useNavigate } from "react-router-dom";
import axios from "axios";
import '../CSSComponent/ViewSchedules.css';
import {FaHome} from "react-icons/fa";

export default function ViewSchedules() {
    const navigate = useNavigate();
    
    const [groupedSchedules, setGroupedSchedules] = useState({}); 
    const [selectedTripKey, setSelectedTripKey] = useState(null);
    const [selectedDailySchedule, setSelectedDailySchedule] = useState(null);
    
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState(null);

    useEffect(() => {
        const fetchSchedules = async () => {
            const token = sessionStorage.getItem("access_token");
            if (!token) {
                navigate("/Login");
                return;
            }
            try {
                const response = await axios.get("http://localhost:8000/api/my-schedules", {
                    headers: {
                        Authorization: `Bearer ${token}`
                    }
                });

                const data = response.data;
                if (data && data.length > 0) {
                    const groups = {};
                    let tripIndex = 0;
                    
                    data.forEach(schedule => {
                        if (schedule.day === 1) {
                            tripIndex++;
                        }
                        const tripKey = `여행 일정 ${tripIndex}`;
                        if (!groups[tripKey]) {
                            groups[tripKey] = [];
                        }
                        groups[tripKey].push(schedule);
                    });
                    setGroupedSchedules(groups);
                    const firstTripKey = Object.keys(groups)[0];
                    if (firstTripKey) {
                        setSelectedTripKey(firstTripKey);
                    }
                } else {
                    setError("생성된 여행 일정이 없습니다.");
                }

            } catch (err) {
                if (err.response && err.response.status === 204) {
                    setError("생성된 여행 일정이 없습니다.");
                } else {
                    setError("서버에서 일정을 가져오는 중 오류가 발생했습니다.");
                    console.error("Error fetching schedules:", err);
                }
            } finally {
                setLoading(false);
            }
        };
        fetchSchedules();
    }, [navigate]);

    const handleSelectTrip = (tripKey) => {
        setSelectedTripKey(tripKey);
        setSelectedDailySchedule(null);
    };

    const handleSelectDailySchedule = (schedule) => {
        setSelectedDailySchedule(schedule);
    };
    
    const renderScheduleDetail = () => {
        if (!selectedDailySchedule || !selectedDailySchedule.path || selectedDailySchedule.path.length === 0) {
            return <p className="view-schedules-placeholder">오른쪽에서 일차를 선택하여 상세 일정을 확인하세요.</p>;
        }
        return (
            <div className="view-schedules-detail">
                <h2>{selectedDailySchedule.day}일차 상세 일정</h2>
                {selectedDailySchedule.message && <p>{selectedDailySchedule.message}</p>}
                <div className="view-schedules-node-list">
                    {selectedDailySchedule.path.map((node, index) => (
                        <div key={index} className="view-schedules-node">
                            <div className="view-schedules-node-header">
                                <strong>{index + 1}. {node.name}</strong>
                                <span>({node.type})</span>
                            </div>
                            <div className="view-schedules-node-body">
                                <span>도착: {node.start_time}</span>
                                {node.departure_time && <span>출발: {node.departure_time}</span>}
                            </div>
                        </div>
                    ))}
                </div>
            </div>
        );
    };

    if (loading) {
        return <div className="view-schedules-loading">일정을 불러오는 중...</div>;
    }

    return (
        <div className="view-schedules-container">
            <div className="view-schedules-box">
                <button 
                    onClick={() => navigate("/")}
                    className="view-schedules-back-button"
                    aria-label="홈으로 돌아가기"
                >
                    <FaHome size={26} color="#4A90E2" />
                </button>
                <h1>내 여행 일정</h1>
                {error ? (
                    <p className="view-schedules-error-message">{error}</p>
                ) : (
                    <div className="view-schedules-layout">
                        <div className="view-schedules-trip-list">
                            <h3>생성된 여행 목록</h3>
                            {Object.keys(groupedSchedules).map((tripKey) => (
                                <button
                                    key={tripKey}
                                    className={`view-schedules-btn ${selectedTripKey === tripKey ? 'active' : ''}`}
                                    onClick={() => handleSelectTrip(tripKey)}
                                >
                                    {tripKey}
                                </button>
                            ))}
                        </div>
                        
                        {selectedTripKey && (
                            <div className="view-schedules-daily-section">
                                <div className="view-schedules-day-list">
                                    <h3>{selectedTripKey}</h3>
                                    {groupedSchedules[selectedTripKey].map((schedule, index) => (
                                        <button
                                            key={index}
                                            className={`view-schedules-btn secondary ${selectedDailySchedule === schedule ? 'active' : ''}`}
                                            onClick={() => handleSelectDailySchedule(schedule)}
                                        >
                                            {schedule.day}일차
                                        </button>
                                    ))}
                                </div>
                                <hr />
                                {renderScheduleDetail()}
                            </div>
                        )}
                    </div>
                )}
            </div>
        </div>
    );
}
