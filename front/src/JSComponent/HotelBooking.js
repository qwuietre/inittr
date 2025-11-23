import { useState, useEffect } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import axios from 'axios';
import '../CSSComponent/HotelBooking.css';
import { FaHome, FaUndo } from "react-icons/fa";

const HotelBooking = () => {
    const { hotelId, offerId } = useParams();
    const navigate = useNavigate();

    const [hotelDetails, setHotelDetails] = useState(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState('');

    const [lastName, setLastName] = useState('');
    const [firstName, setFirstName] = useState('');
    const [customerEmail, setCustomerEmail] = useState('');
    const [customerPhone, setCustomerPhone] = useState('');
    
    const [isProcessing, setIsProcessing] = useState(false);

    useEffect(() => {
        const { IMP } = window;
        if (IMP) {
            IMP.init('imp77505320');
        }
    }, []);

    useEffect(() => {
        const fetchSavedHotelDetails = async () => {
            setLoading(true);
            setError('');
            try {
                const token = sessionStorage.getItem("access_token");
                if (!token) throw new Error("로그인이 필요합니다.");

                // API 주소 직접 입력
                const response = await axios.get(
                    `http://127.0.0.1:8000/api/get-saved-hotel/${hotelId}/${offerId}`,
                    { headers: { Authorization: `Bearer ${token}` } }
                );

                if (response.data && response.data.data) {
                    setHotelDetails(response.data.data);
                } else {
                    throw new Error("저장된 호텔 정보를 찾을 수 없습니다.");
                }
            } catch (err) {
                console.error("저장된 호텔 정보 불러오기 실패:", err.response?.data || err.message);
                let errorMessage = err.response?.data?.detail || err.message || '알 수 없는 오류';
                if (err.response?.status === 404) {
                    errorMessage = "예약 정보가 만료되었거나 유효하지 않습니다. 호텔을 다시 검색해주세요.";
                }
                setError(errorMessage);
            } finally {
                setLoading(false);
            }
        };

        if (hotelId && offerId) {
            fetchSavedHotelDetails();
        } else {
            setError("호텔 또는 상품 ID가 유효하지 않습니다.");
            setLoading(false);
        }
    }, [hotelId, offerId]);

    const handlePayment = async () => {
        if (!lastName || !firstName || !customerEmail || !customerPhone) {
            alert("모든 주문자 정보를 입력해주세요.");
            return;
        }
        if (!hotelDetails) {
            alert("호텔 정보가 없습니다. 새로고침 후 다시 시도해주세요.");
            return;
        }

        setIsProcessing(true);

        try {
            const token = sessionStorage.getItem("access_token");
            
            const prepResponse = await axios.post(
                'http://127.0.0.1:8000/api/bookings/prepare',
                {
                    hotel_id: hotelId,
                    offer_id: offerId,
                },
                { headers: { Authorization: `Bearer ${token}` } }
            );
            
            const { merchant_uid, amount, name, currency } = prepResponse.data;

            const { IMP } = window;
            const data = {
                pg: 'tosspayments',
                pay_method: 'card',
                merchant_uid: merchant_uid,
                name: name,
                amount: amount,
                currency: currency, 
                buyer_email: customerEmail,
                buyer_name: `${lastName}${firstName}`,
                buyer_tel: customerPhone,
            };

            IMP.request_pay(data, async (response) => {
                const { success, error_msg, imp_uid, merchant_uid: rsp_merchant_uid } = response;

                if (success) {
                    try {
                        const guests = [{
                            title: "Mr",
                            firstName: firstName,
                            lastName: lastName,
                            phone: customerPhone,
                            email: customerEmail
                        }];

                        const verificationPayload = {
                            imp_uid: imp_uid,
                            merchant_uid: rsp_merchant_uid,
                            guests: guests
                        };
                        
                        await axios.post(
                            'http://127.0.0.1:8000/api/bookings/complete', // API 주소 직접 입력
                            verificationPayload,
                            { headers: { Authorization: `Bearer ${token}` } }
                        );

                        alert('결제 및 예약이 성공적으로 완료되었습니다.');
                        navigate('/my-schedules');

                    } catch (serverError) {
                        console.error("서버 최종 처리 실패:", serverError.response?.data || serverError.message);
                        alert(serverError.response?.data?.detail || `예약 처리 중 오류가 발생했습니다. 고객센터로 문의해주세요. 결제 ID: ${imp_uid}`);
                    }
                } else {
                    alert(`결제에 실패하였습니다. 에러 내용: ${error_msg}`);
                }
            });
        } catch (prepError) {
            console.error("결제 준비 실패:", prepError.response?.data || prepError.message);
            alert(prepError.response?.data?.detail || "결제를 준비하는 중 오류가 발생했습니다.");
        } finally {
            setIsProcessing(false);
        }
    };

    const handleGoHome = async () => {
        const token = sessionStorage.getItem("access_token");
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

     const handleGoBack = () => {
        navigate('/hotel');
    };

    if (loading) {
        return <div className="status-message">호텔 정보를 불러오는 중...</div>;
    }

    if (error) {
        return <div className="status-message error-message">에러: {error}</div>;
    }

    return (
        <div className="booking-container">
            <h1 className="booking-title">결제 및 예약</h1>
                <div className="booking-top-right-buttons">
                    <button 
                        onClick={handleGoHome}
                        className="booking-nav-icon-button"
                        aria-label="홈으로 돌아가기"
                    >
                        <FaHome size={26} color="#4682B4" />
                    </button>

                    <button 
                        onClick={handleGoBack}
                        className="booking-nav-icon-button"
                        aria-label="뒤로 가기"
                    >
                        <FaUndo size={22} color="#4682B4" />
                    </button>
                </div>
            {hotelDetails && (
                <div className="details-section">
                    <h2 className="hotel-name">{hotelDetails.name}</h2>
                    <p className="price">
                        <strong>최종 결제 금액:</strong>
                        {` ${parseFloat(hotelDetails.price).toLocaleString()} ${hotelDetails.currency}`}
                    </p>
                </div>
            )}
            <hr className="divider" />
            <h2 className="booking-subtitle">주문자 정보</h2>
            <form onSubmit={(e) => e.preventDefault()} className="booking-form">
                <div className="form-group">
                    <label htmlFor="lastName" className="form-label">성 (Last Name)</label>
                    <input id="lastName" type="text" value={lastName}
                           onChange={(e) => setLastName(e.target.value)} required className="form-input"/>
                </div>
                <div className="form-group">
                    <label htmlFor="firstName" className="form-label">이름 (First Name)</label>
                    <input id="firstName" type="text" value={firstName}
                           onChange={(e) => setFirstName(e.target.value)} required className="form-input"/>
                </div>
                <div className="form-group">
                    <label htmlFor="customerEmail" className="form-label">이메일</label>
                    <input id="customerEmail" type="email" value={customerEmail}
                           onChange={(e) => setCustomerEmail(e.target.value)} required className="form-input"/>
                </div>
                <div className="form-group">
                    <label htmlFor="customerPhone" className="form-label">연락처</label>
                    <input id="customerPhone" type="tel" value={customerPhone}
                           onChange={(e) => setCustomerPhone(e.target.value)} required className="form-input"/>
                </div>

                <button type="button" onClick={handlePayment} disabled={!hotelDetails || isProcessing} className="booking-btn">
                    {isProcessing ? '결제 진행 중...' : '결제 및 예약하기'}
                </button>
            </form>
        </div>
    );
};

export default HotelBooking;