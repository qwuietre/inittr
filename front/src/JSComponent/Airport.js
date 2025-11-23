import { useState } from "react";
import axios from "axios";
import { useNavigate } from "react-router-dom";
import '../CSSComponent/Airport.css';
import { FaHome} from "react-icons/fa";
    
const AirportSearch = () => {
    const navigate = useNavigate();

    const [keyword, setKeyword] = useState("");
    const [searchResults, setSearchResults] = useState([]);
    const [originAirport, setOriginAirport] = useState(null);
    const [destinationAirport, setDestinationAirport] = useState(null);
    const [message, setMessage] = useState("");
    const [showCreateEventButton, setShowCreateEventButton] = useState(false);

    const [flightHours, setFlightHours] = useState("");
    const [flightMinutes, setFlightMinutes] = useState("");

    const [departureDate, setDepartureDate] = useState("");
    const [returnDate, setReturnDate] = useState("");
    
    const [departureTime, setDepartureTime] = useState("08:00");
    const [departureTimeWindow, setDepartureTimeWindow] = useState("");

    const [returnTime, setReturnTime] = useState("17:00");
    const [returnTimeWindow, setReturnTimeWindow] = useState("");

    const [travelClass, setTravelClass] = useState("ECONOMY");
    const [maxConnections, setMaxConnections] = useState("");
    
    const [adults, setAdults] = useState(1);
    const [children, setChildren] = useState(0);

    const [flightResults, setFlightResults] = useState([]);

    const getAirports = async (params) => {
        try {
            const response = await axios.get(`http://localhost:8000/api/airports`, {
                params: { keyword: params.keyword, page: params.page },
            });
            console.log("API Response (Airports):", response.data);
            return response.data;
        } catch (error) {
            console.error("Error fetching airports:", error.response?.data || error.message);
            setMessage(`공항 검색 실패: ${error.response?.data?.detail || error.message}`);
            return { airports: [] };
        }
    };

    const saveAirportData = async (airportData) => {
        const token = sessionStorage.getItem('access_token');
        if (!token) {
            setMessage("공항 정보 저장: 로그인이 필요합니다.");
            setShowCreateEventButton(false);
            return false;
        }

        try {
            const response = await axios.post(`http://localhost:8000/api/save-airport-data`, airportData, {
                headers: {
                    Authorization: `Bearer ${token}`
                }
            });
            console.log("Save Airport Data Success:", response.data);
            setMessage(response.data.message); 
            setShowCreateEventButton(true);
            return true;
        } catch (error) {
            console.error("Save Airport Data Error:", error.response?.data || error.message);
            setMessage(`저장 실패: ${error.response?.data?.detail || error.message}`);
            setShowCreateEventButton(false);
            return false;
        }
    };

    const searchFlights = async (requestBody) => {
        const token = sessionStorage.getItem('access_token');
        const headers = {
            'Content-Type': 'application/json',
            ...(token && { Authorization: `Bearer ${token}` })
        };

        try {
            console.log("POST Request Body for Flights:", requestBody);

            const response = await axios.post(`http://localhost:8000/api/search-flights`, requestBody, { headers });
            
            console.log("API Response (Flights):", response.data);
            setFlightResults(response.data.data || response.data?.flightOffers || []); 
            setMessage("항공편 검색 완료.");
        } catch (error) {
            console.error("항공편 검색 중 오류 발생:", error.response?.data || error.message);
            setMessage(`항공편 검색에 실패했습니다: ${error.response?.data?.detail || error.message}`);
            setFlightResults([]);
        }
    };

    const handleSearchAirports = async () => {
        setMessage("");
        setShowCreateEventButton(false);
        if (keyword.trim() === "") {
            setMessage("검색할 공항명 또는 도시명을 입력해주세요.");
            setSearchResults([]);
            return;
        }
        const data = await getAirports({ keyword, page: 0 });
        if (Array.isArray(data?.airports) && data.airports.length > 0) {
            setSearchResults(data.airports);
        } else {
            setSearchResults([]);
            setMessage("검색 결과가 없습니다.");
        }
    };

    const handleSelectAirport = (airport) => {
        setShowCreateEventButton(false);
        if (!originAirport) {
            setOriginAirport(airport);
        } else if (!destinationAirport && airport.iataCode !== originAirport.iataCode) {
            setDestinationAirport(airport);
        }
    };

    const resetAirportSelection = () => {
        setOriginAirport(null);
        setDestinationAirport(null);
        setKeyword("");
        setSearchResults([]);
        setFlightResults([]);
        setMessage("공항 선택이 초기화되었습니다.");
        setShowCreateEventButton(false);
        
        setFlightHours("");
        setFlightMinutes("");
        setDepartureDate("");
        setReturnDate("");
        setDepartureTime("");
        setDepartureTimeWindow("");
        setReturnTime("");
        setReturnTimeWindow("");
        setTravelClass("ECONOMY");
        setMaxConnections(""); 
        setAdults(1);
        setChildren(0);
    };

    const handleSaveAirportData = async () => {
        setMessage("");
        setShowCreateEventButton(false);
        if (!originAirport || !destinationAirport) {
            setMessage("출발 공항과 도착 공항을 모두 선택해야 저장할 수 있습니다.");
            return;
        }

        const hours = parseInt(flightHours, 10) || 0;
        const minutes = parseInt(flightMinutes, 10) || 0;

        let flightDurationString = "";
        if (hours > 0) {
            flightDurationString += `${hours}시간`;
        }
        if (minutes > 0) {
            flightDurationString += `${hours > 0 ? ' ' : ''}${minutes}분`;
        }
        if (flightDurationString === "") {
            flightDurationString = "정보 없음"; 
        }

        const airportData = {
            origination: originAirport.name,
            destination: destinationAirport.name,
            originiataCode: originAirport.iataCode,
            destinationiataCode: destinationAirport.iataCode,
            originLatitude: originAirport.latitude,
            originLongitude: originAirport.longitude,
            destinationLatitude: destinationAirport.latitude,
            destinationLongitude: destinationAirport.longitude,
            flightDuration: flightDurationString,
        };
        await saveAirportData(airportData);
    };

    const handleFlightSearch = async () => {
        setMessage("");
        if (!originAirport || !destinationAirport || !departureDate) {
            setMessage("출발지, 도착지, 출발일을 모두 선택해 주세요.");
            return;
        }

        const travelers = [];
        for (let i = 0; i < adults; i++) {
            travelers.push({ id: `${travelers.length + 1}`, travelerType: "ADULT" });
        }

        for (let i = 0; i < children; i++) {
            travelers.push({ 
                id: `${travelers.length + 1}`, 
                travelerType: "CHILD",
            });
        }
    
        const originDestinations = [
            {
                id: "1",
                originLocationCode: originAirport.iataCode,
                destinationLocationCode: destinationAirport.iataCode,
                departureDateTimeRange: {
                    date: departureDate,
                    ...(departureTime && { time: departureTime }), 
                    ...(departureTimeWindow && { timeWindow: departureTimeWindow }),
                },
            },
        ];

        if (returnDate) {
            originDestinations.push({
                id: "2",
                originLocationCode: destinationAirport.iataCode,
                destinationLocationCode: originAirport.iataCode,
                departureDateTimeRange: {
                    date: returnDate,
                    ...(returnTime && { time: returnTime }), 
                    ...(returnTimeWindow && { timeWindow: returnTimeWindow }),
                },
            });
        }

        const searchCriteria = {
            flightFilters: {
                cabinRestrictions: [
                    {
                        cabin: travelClass,
                        coverage: "MOST_SEGMENTS",
                        originDestinationIds: originDestinations.map(od => od.id),
                    },
                ],
            },
        };

        const requestBody = {
            originDestinations,
            travelers,
            sources: ["GDS"],
            searchCriteria,
            ...(maxConnections !== "" && { maxConnections: Number(maxConnections) }),
        };
        
        await searchFlights(requestBody);
    };


    const handleCreateEvent = () => {
        navigate('/basic');
    };

    const handleSwapAirports = () => {
        const tempOrigin = originAirport;
        setOriginAirport(destinationAirport);
        setDestinationAirport(tempOrigin);
        setMessage("출발지와 도착지가 교체되었습니다.");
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

    return (
        <div className="airport-search-container">
            <button 
                onClick={handleGoHome}
                className="airport-back-button"
                aria-label="홈으로 돌아가기"
            >
                <FaHome size={26} color="#4A90E2" />
            </button>
            <h2>항공편 검색 및 관리</h2>
            {message && <p className={message.includes("실패") ? "airport-error-message" : "airport-success-message"}>{message}</p>}
            <div className="airport-search-input-group">
                <input
                    type="text"
                    value={keyword}
                    onChange={(e) => setKeyword(e.target.value)}
                    placeholder="공항명 또는 도시명 입력"
                    className="airport-text-input"
                />
                <button onClick={handleSearchAirports} className="airport-button"> 검색</button>
            </div>

            <div className="airport-search-results-box">
                {searchResults.length > 0 ? (
                    <ul className="airport-list">
                        {searchResults.map((airport, index) => (
                            <li
                                key={index}
                                onClick={() => handleSelectAirport(airport)}
                                className={`airport-item ${airport.iataCode === originAirport?.iataCode ? "airport-selected-origin" : ""} ${airport.iataCode === destinationAirport?.iataCode ? "airport-selected-destination" : ""}`}
                            >
                                <strong>{airport.name}</strong> ({airport.iataCode})
                            </li>
                        ))}
                    </ul>
                ) : (
                    <p className="airport-no-results">검색 결과가 없습니다.</p>
                )}
            </div>

            <div className="airport-selection-summary">
                <div className="airport-display-info">
                    <p>
                        <strong>출발지:</strong> {originAirport ? `${originAirport.name} (${originAirport.iataCode})` : "선택 안됨"} |
                        <strong> 도착지:</strong> {destinationAirport ? `${destinationAirport.name} (${destinationAirport.iataCode})` : "선택 안됨"}
                    </p>
                    <div className="airport-flight-duration-input-group">
                        <label><strong>예상 비행 시간:</strong></label>
                        <input
                            type="number"
                            value={flightHours}
                            onChange={(e) => setFlightHours(e.target.value)}
                            min="0"
                            className="airport-text-input airport-duration" 
                        />
                        <span className="airport-duration-label">시간</span>
                        <input
                            type="number"
                            value={flightMinutes}
                            onChange={(e) => setFlightMinutes(e.target.value)}
                            min="0"
                            max="59"
                            step="5"
                            className="airport-text-input airport-duration"
                        />
                        <span className="airport-duration-label">분</span>
                    </div>
                </div>
                <div className="airport-bottom-button-group">
                    <div className="airport-left-buttons">
                        <button onClick={handleSaveAirportData} className="airport-button airport-small airport-success">
                            저장
                        </button>
                        {(originAirport || destinationAirport) && (
                            <button onClick={resetAirportSelection} className="airport-button airport-small airport-danger">
                                초기화
                            </button>
                        )}
                        {originAirport && destinationAirport && (
                            <button onClick={handleSwapAirports} className="airport-button airport-small airport-swap-button">
                                 교체
                            </button>
                        )}
                    </div>
                    {showCreateEventButton && (
                        <button onClick={handleCreateEvent} className="airport-button airport-small airport-primary">
                            일정 생성
                        </button>
                    )}
                </div>
            </div>

            {originAirport && destinationAirport && (
                <>
                    <hr />
                    <h3>항공편 검색 조건</h3>
                    <div className="airport-flight-search-conditions">
                        <label>
                            출발일:
                            <input type="date" value={departureDate} onChange={(e) => setDepartureDate(e.target.value)} className="airport-text-input" />
                        </label>
                        
                        <label>
                            출발 시간 (HH:MM):
                            <input type="time" value={departureTime} onChange={(e) => setDepartureTime(e.target.value)} className="airport-text-input" />
                        </label>
                        <label>
                            출발 시간 범위:
                            <select value={departureTimeWindow} onChange={(e) => setDepartureTimeWindow(e.target.value)} className="airport-text-input">
                                <option value="">선택 안함</option>
                                {[...Array(12).keys()].map(i => (
                                    <option key={i + 1} value={`${i + 1}H`}>{i + 1}시간</option>
                                ))}
                            </select>
                        </label>

                        <label>
                            복귀일:
                            <input type="date" value={returnDate} onChange={(e) => setReturnDate(e.target.value)} className="airport-text-input" />
                        </label>
                        {returnDate && ( 
                            <>
                                <label>
                                    복귀 시간 (HH:MM):
                                    <input type="time" value={returnTime} onChange={(e) => setReturnTime(e.target.value)} className="airport-text-input" />
                                </label>
                                <label>
                                    복귀 시간 범위:
                                    <select value={returnTimeWindow} onChange={(e) => setReturnTimeWindow(e.target.value)} className="airport-text-input">
                                        <option value="">선택 안함</option>
                                        {[...Array(12).keys()].map(i => (
                                            <option key={i + 1} value={`${i + 1}H`}>{i + 1}시간</option>
                                        ))}
                                    </select>
                                </label>
                            </>
                        )}

                        <label>
                            좌석 등급:
                            <select value={travelClass} onChange={(e) => setTravelClass(e.target.value)} className="airport-text-input">
                                <option value="ECONOMY">Economy</option>
                                <option value="PREMIUM_ECONOMY">Premium Economy</option>
                                <option value="BUSINESS">Business</option>
                                <option value="FIRST">First</option>
                            </select>
                        </label>
                        <label>
                            경유 횟수 (직항=0):
                            <select value={maxConnections} onChange={(e) => setMaxConnections(e.target.value)} className="airport-text-input">
                                <option value="">전체</option>
                                <option value="0">직항 (0회 경유)</option>
                                <option value="1">1회 경유</option>
                                <option value="2">2회 경유</option>
                            </select>
                        </label>
                        <label>
                            성인:
                            <input type="number" min="1" value={adults} onChange={(e) => setAdults(Number(e.target.value))} className="airport-text-input" />
                        </label>
                        <label>
                            어린이:
                            <input type="number" min="0" value={children} onChange={(e) => setChildren(Number(e.target.value))} className="airport-text-input" />
                        </label>
                    </div>
                    <button onClick={handleFlightSearch} className="airport-button airport-primary airport-full-width">
                        항공편 검색
                    </button>
                </>
            )}

            {flightResults.length > 0 && (
                <>
                    <hr />
                    <h3>항공편 검색 결과</h3>
                    <div className="airport-flight-results-box">
                        {flightResults.map((flight, index) => (
                            <div key={index} className="airport-flight-item">
                                <h4>항공편 {index + 1}</h4>
                                <p><strong>총 가격:</strong> {flight.price?.total || 'N/A'} {flight.price?.currency || ''}</p>
                                <p><strong>직항 여부:</strong> {flight.itineraries?.[0]?.segments?.length === 1 ? "예 (직항)" : "아니오 (경유)"}</p>
                                
                                {flight.itineraries?.map((itinerary, itIndex) => (
                                    <div key={`it-${itIndex}`} className="airport-flight-itinerary">
                                        <h5>여정 {itIndex + 1} (총 비행 시간: {itinerary.duration || 'N/A'})</h5>
                                        {itinerary.segments?.map((segment, segIndex) => (
                                            <div key={`seg-${segIndex}`} className="airport-flight-segment">
                                                <h6>구간 {segIndex + 1}</h6>
                                                <p>항공사: {segment.carrierCode || 'N/A'}</p>
                                                <p>항공편 번호: {segment.number || 'N/A'}</p>
                                                <p>출발: {segment.departure?.iataCode || 'N/A'} ({new Date(segment.departure?.at).toLocaleString()})</p>
                                                <p>도착: {segment.arrival?.iataCode || 'N/A'} ({new Date(segment.arrival?.at).toLocaleString()})</p>
                                                <p>항공기: {segment.aircraft?.code || 'N/A'}</p>
                                                <p>비행 시간: {segment.duration || 'N/A'}</p>
                                            </div>
                                        ))}
                                    </div>
                                ))}
                            </div>
                        ))}
                    </div>
                </>
            )}
        </div>
    );
};

export default AirportSearch;