import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import "../CSSComponent/Distance.css";

function Distance() {
    const [message, setMessage] = useState('장소 간 이동 시간 계산을 시작합니다...');
    const [statusType, setStatusType] = useState('');
    const [isLoading, setIsLoading] = useState(true);
    const navigate = useNavigate();

    const API_BASE_URL = 'http://localhost:8000/api';

    const pollJobStatus = async (jobId, token) => {
        try {
            const response = await fetch(`${API_BASE_URL}/calculate-transit-distances/status/${jobId}`, {
                method: 'GET',
                headers: { 'Authorization': `Bearer ${token}` },
            });

            if (!response.ok) {
                if (response.status === 404) {
                    return null;
                }
                throw new Error('상태 조회 실패');
            }
            
            const data = await response.json();
            return data;

        } catch (error) {
            console.error('폴링 오류:', error);
            throw error;
        }
    };

    useEffect(() => {
        const token = sessionStorage.getItem('access_token');
        let intervalId = null;

        if (!token) {
            setMessage('인증 토큰을 찾을 수 없습니다. 로그인 후 다시 시도해 주세요.');
            setStatusType('error');
            setIsLoading(false);
            return;
        }

        const handleCalculateClick = async () => {
            setIsLoading(true);
            setStatusType('');
            setMessage('경로 계산 작업 등록 중...');

            try {
                const postResponse = await fetch(`${API_BASE_URL}/calculate-transit-distances/`, {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'Authorization': `Bearer ${token}`,
                    },
                });

                const postData = await postResponse.json();

                if (!postResponse.ok) {
                     if (postResponse.status === 401) {
                        setMessage('인증 실패: 토큰이 유효하지 않거나 만료되었습니다.');
                     } else {
                        setMessage(`작업 등록 실패: ${postData.detail || '알 수 없는 오류'}`);
                     }
                    setStatusType('error');
                    setIsLoading(false);
                    return;
                }
                
                const { job_id } = postData;
                if (!job_id) {
                     setMessage('작업 ID를 받지 못했습니다.');
                     setStatusType('error');
                     setIsLoading(false);
                     return;
                }

                setMessage('작업 등록 완료. 계산 상태를 확인합니다...');

                intervalId = setInterval(async () => {
                    try {
                        const statusData = await pollJobStatus(job_id, token);

                        if (!statusData) {
                            return; 
                        }

                        if (statusData.message) {
                            setMessage(statusData.message);
                        }

                        if (statusData.status === 'completed') {
                            clearInterval(intervalId);
                            setStatusType('success');
                            setMessage('잠시 후 다음 페이지로 이동합니다.');
                            setIsLoading(false);
                            setTimeout(() => navigate('/gene'), 2000);

                        } else if (statusData.status === 'failed') {
                            clearInterval(intervalId);
                            setStatusType('error');
                            setMessage(`작업 실패: ${statusData.message || '알 수 없는 오류'}`);
                            setIsLoading(false);

                        } else if (statusData.status === 'processing') {
                            setStatusType(''); 
                        }

                    } catch (pollError) {
                        clearInterval(intervalId);
                        setStatusType('error');
                        setMessage('상태 확인 중 오류가 발생했습니다.');
                        setIsLoading(false);
                    }
                }, 3000);

            } catch (error) {
                console.error('API 호출 중 오류 발생:', error);
                setMessage(`네트워크 오류: API 호출 중 문제가 발생했습니다.`);
                setStatusType('error');
                setIsLoading(false);
                if (intervalId) clearInterval(intervalId);
            }
        };

        handleCalculateClick();

        return () => {
            if (intervalId) {
                clearInterval(intervalId);
            }
        };
    }, [navigate]);

    return (
        <div className="distance-container">
            <h1>이동 시간 계산</h1>
            <div className="distance-status-box">
                {isLoading && <div className="distance-loading-spinner"></div>}
                <p className={`distance-message ${statusType}`}>{message}</p>
            </div>
        </div>
    );
}

export default Distance;