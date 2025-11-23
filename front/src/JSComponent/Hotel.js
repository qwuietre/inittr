import React, { useState } from "react";
import axios from "axios";
import { useNavigate } from "react-router-dom";
import '../CSSComponent/Hotel.css';
import { FaHome, FaUndo } from "react-icons/fa";

const HotelSearch = () => {
    const [cityKeyword, setCityKeyword] = useState("");
    const [cities, setCities] = useState([]);
    const [selectedCityCode, setSelectedCityCode] = useState("");
    const [selectedCityName, setSelectedCityName] = useState("");
    const [checkIn, setCheckIn] = useState("");
    const [checkOut, setCheckOut] = useState("");
    const [adults, setAdults] = useState(1);
    const [rooms, setRooms] = useState(1);
    const [boardType, setBoardType] = useState("");
    const [beds, setBeds] = useState("");
    const [bedType, setBedType] = useState("");
    const [hotels, setHotels] = useState([]);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState("");
    const [hotelNameForLocation, setHotelNameForLocation] = useState("");
    const [cityNameForLocation, setCityNameForLocation] = useState("");
    const [checkInDateForLocation, setCheckInDateForLocation] = useState("");
    const [checkOutDateForLocation, setCheckOutDateForLocation] = useState("");
    const [locationSaveMessage, setLocationSaveMessage] = useState("");
    const [searchedHotelLocations, setSearchedHotelLocations] = useState([]);
    const [selectedLocationForMap, setSelectedLocationForMap] = useState(null);
    const [locationSearchLoading, setLocationSearchLoading] = useState(false);
    const [locationSearchError, setLocationSearchError] = useState("");
    const [searchMode, setSearchMode] = useState('hotelSearch');
    const navigate = useNavigate();

    const searchCities = async () => {
        if (!cityKeyword.trim()) {
            alert("도시 이름을 입력하세요.");
            return;
        }
        try {
            const res = await axios.get("http://127.0.0.1:8000/api/cities", {
                params: { keyword: cityKeyword },
            });
            setCities(res.data.cities || []);
        } catch (e) {
            setError("도시 검색 실패");
            setCities([]);
            console.error("도시 검색 에러:", e);
        }
    };

    const selectCity = (city) => {
        setSelectedCityCode(city.iataCode);
        setSelectedCityName(city.name);
        setCities([]);
        setCityKeyword(city.name);
    };

    const searchHotels = async () => {
        if (!selectedCityCode) {
            alert("도시를 선택하세요.");
            return;
        }
        if (!checkIn || !checkOut) {
            alert("체크인/체크아웃 날짜를 입력하세요.");
            return;
        }
        setLoading(true);
        setError("");
        setHotels([]);

        try {
            const params = {
                city_code: selectedCityCode,
                check_in_date: checkIn,
                check_out_date: checkOut,
                adults: parseInt(adults),
                rooms: parseInt(rooms),
                beds: beds ? parseInt(beds) : undefined,
                bedType: bedType || undefined,
            };

            const res = await axios.get("http://127.0.0.1:8000/api/hotel-offers", { params });

            if (res.data && res.data.data) {
                const fetchedHotels = res.data.data.map((offer) => ({
                    hotelId: offer?.hotelId,
                    name: offer?.hotelName,
                    price: offer?.basePrice ? parseFloat(offer.basePrice) : null,
                    currency: offer?.currency || "KRW",
                    roomDescription: offer?.roomDescription,
                    lat: offer?.latitude,
                    lng: offer?.longitude,
                    checkInDate: offer?.checkInDate,
                    checkOutDate: offer?.checkOutDate,
                    boardType: offer?.boardType,
                    beds: offer?.beds,
                    bedType: offer?.bedType,
                    offerId: offer?.offerId,
                }));

                const strictlyFilteredHotels = fetchedHotels.filter(hotel => {
                    if (!beds && !bedType) return true;

                    const userBeds = beds ? parseInt(beds) : null;
                    const userBedType = bedType ? bedType.toUpperCase() : null;
                    
                    if (hotel.beds !== undefined || hotel.bedType) {
                        const bedsMatch = userBeds ? hotel.beds === userBeds : true;
                        const bedTypeMatch = userBedType ? (typeof hotel.bedType === 'string' && hotel.bedType.toUpperCase() === userBedType) : true;
                        
                        if (bedsMatch && bedTypeMatch) {
                            return true;
                        }
                    }

                    if (hotel.roomDescription) {
                        const description = hotel.roomDescription.toUpperCase();
                        
                        let bedTypeKeywordMatch = true;
                        if (userBedType) {
                            bedTypeKeywordMatch = description.includes(userBedType);
                        }
                        
                        let bedsKeywordMatch = true;
                        if (userBeds) {
                            const bedCountKeywords = { 1: ["1", "ONE"], 2: ["2", "TWO"] };
                            const keywordsToFind = bedCountKeywords[userBeds] || [userBeds.toString()];
                            bedsKeywordMatch = keywordsToFind.some(k => description.includes(k));
                        }
                        
                        return bedTypeKeywordMatch && bedsKeywordMatch;
                    }

                    return false;
                });

                setHotels(strictlyFilteredHotels);
                if (strictlyFilteredHotels.length === 0) {
                    setError("요청하신 조건에 정확히 일치하는 호텔을 찾을 수 없습니다.");
                }

            } else {
                setHotels([]);
            }
        } catch (e) {
            setError("호텔 검색 중 오류가 발생했습니다.");
            console.error("호텔 검색 에러:", e.response || e);
        } finally {
            setLoading(false);
        }
    };

    const splitRoomDescription = (description) => {
        if (!description) return [];
        return description.split(",").map((part) => part.trim()).filter(Boolean);
    };

    const handleProceedToBooking = async (hotel) => {
        if (!hotel.hotelId || !hotel.offerId || !hotel.name || hotel.price === null || !hotel.checkInDate || !hotel.checkOutDate) {
            alert("예약을 진행할 호텔 정보가 불완전합니다.");
            return;
        }
        if (!selectedCityName) {
            alert("도시 정보가 선택되지 않았습니다.");
            return;
        }
        try {
            const payload = {
                hotelId: hotel.hotelId,
                offerId: hotel.offerId,
                name: hotel.name,
                cityName: selectedCityName,
                lat: hotel.lat,
                lng: hotel.lng,
                price: hotel.price,
                checkInDate: hotel.checkInDate,
                checkOutDate: hotel.checkOutDate,
                boardType: hotel.boardType || "N/A",
                currency: hotel.currency || "KRW",
                beds: hotel.beds,
                bedType: hotel.bedType,
            };
            const token = sessionStorage.getItem("access_token");
            if (!token) {
                alert("예약을 진행하려면 로그인이 필요합니다.");
                navigate("/login");
                return;
            }
            await axios.post("http://127.0.0.1:8000/api/save-hotel", payload, { headers: { Authorization: `Bearer ${token}` } });
            navigate(`/hotel-booking/${hotel.hotelId}/${hotel.offerId}`);
        } catch (e) {
            alert(`예약 페이지로 이동 중 오류가 발생했습니다.`);
        }
    };

    const SaveBooking = async (hotel) => {
        if (!hotel.hotelId || !hotel.offerId || !hotel.name || hotel.price === null || !hotel.checkInDate || !hotel.checkOutDate) {
            alert("예약을 진행할 호텔 정보가 불완전합니다.");
            return;
        }
        if (!selectedCityName) {
            alert("도시 정보가 선택되지 않았습니다.");
            return;
        }
        try {
            const payload = { 
                hotelId: hotel.hotelId,
                offerId: hotel.offerId,
                name: hotel.name,
                cityName: selectedCityName,
                lat: hotel.lat,
                lng: hotel.lng,
                price: hotel.price,
                checkInDate: hotel.checkInDate,
                checkOutDate: hotel.checkOutDate,
                boardType: hotel.boardType || "N/A",
                currency: hotel.currency || "KRW",
                beds: hotel.beds,
                bedType: hotel.bedType,
            };
            const token = sessionStorage.getItem("access_token");
            if (!token) {
                alert("예약을 진행하려면 로그인이 필요합니다.");
                navigate("/login");
                return;
            }
            await axios.post("http://127.0.0.1:8000/api/save-hotel", payload, { headers: { Authorization: `Bearer ${token}` } });
            alert("호텔 정보가 임시저장되었습니다.");
            navigate('/place');
        } catch (e) {
            console.error("저장 단계에서 오류 발생:", e);
        }
    };

    const handleSearchHotelLocation = async () => {
        setLocationSaveMessage("");
        setLocationSearchError("");
        setSearchedHotelLocations([]);
        setSelectedLocationForMap(null);

        if (!hotelNameForLocation.trim() || !cityNameForLocation.trim()) {
            setLocationSearchError("호텔 이름과 도시명을 모두 입력해주세요.");
            return;
        }

        const token = sessionStorage.getItem("access_token");
        if (!token) {
            setLocationSearchError("로그인이 필요합니다.");
            return;
        }

        setLocationSearchLoading(true);
        try {
            const params = {
                hotel_name: hotelNameForLocation,
                city_name: cityNameForLocation,
            };
            const res = await axios.get(
                "http://127.0.0.1:8000/api/search-hotel-location",
                { params, headers: { Authorization: `Bearer ${token}` } }
            );
            setSearchedHotelLocations(res.data);
            if (res.data.length > 0) {
                setLocationSaveMessage(`위치 검색 완료. ${res.data.length}개의 결과를 찾았습니다.`);
            } else {
                setLocationSaveMessage("검색된 호텔 위치 정보가 없습니다.");
            }
        } catch (e) {
            console.error("호텔 위치 검색 실패:", e);
            setLocationSearchError(`위치 검색 실패`);
        } finally {
            setLocationSearchLoading(false);
        }
    };

    const handleLocationClick = (location) => {
        if (selectedLocationForMap && selectedLocationForMap.place_id === location.place_id) {
            setSelectedLocationForMap(null);
        } else {
            setSelectedLocationForMap(location);
        }
    };

    const handleConfirmSaveHotelLocation = async () => {
        setLocationSaveMessage("");
        if (!selectedLocationForMap) {
            setLocationSaveMessage("먼저 목록에서 저장할 호텔 위치를 선택해주세요.");
            return;
        }

        const token = sessionStorage.getItem("access_token");
        if (!token) {
            setLocationSaveMessage("로그인이 필요합니다.");
            return;
        }

        try {
            const payload = {
                hotelName: selectedLocationForMap.name,
                cityName: cityNameForLocation,
                checkInDate: checkInDateForLocation,
                checkOutDate: checkOutDateForLocation,
                latitude: selectedLocationForMap.latitude,
                longitude: selectedLocationForMap.longitude,
            };

            await axios.post(
                "http://127.0.0.1:8000/api/save-hotel-location",
                payload,
                { headers: { Authorization: `Bearer ${token}` } }
            );
            setLocationSaveMessage(`'${selectedLocationForMap.name}' 위치 정보가 성공적으로 저장되었습니다!`);
            setSearchedHotelLocations([]);
            setSelectedLocationForMap(null);
            navigate('/place');
        } catch (e) {
            console.error("호텔 위치 정보 최종 저장 실패:", e);
            setLocationSaveMessage(`위치 정보 최종 저장 실패`);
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
      navigate('/basic');
    };

    return (
        <div className="hotel-search-container">
            <h2>호텔 검색 및 위치 관리</h2>
                <div className="Basic-top-right-buttons">
            <button 
                onClick={handleGoHome}
                className="Basic-nav-icon-button"
                aria-label="홈으로 돌아가기"
            >
                <FaHome size={26} color="#4682B4" />
            </button>

            <button 
                onClick={handleGoBack}
                className="Basic-nav-icon-button"
                aria-label="뒤로 가기"
            >
                <FaUndo size={22} color="#4682B4" />
            </button>
        </div>
            <div className="search-mode-toggle">
                <button
                    onClick={() => setSearchMode('hotelSearch')}
                    className={`hotel-btn hotel-btn-secondary ${searchMode === 'hotelSearch' ? 'active' : ''}`}
                >
                    조건으로 호텔 검색
                </button>
                <button
                    onClick={() => setSearchMode('locationSave')}
                    className={`hotel-btn hotel-btn-secondary ${searchMode === 'locationSave' ? 'active' : ''}`}
                >
                    이름으로 호텔 검색
                </button>
            </div>

            {searchMode === 'hotelSearch' && (
                <>
                    <h3>조건으로 호텔 검색</h3>
                    <div className="search-city-container">
                        <div className="city-input-group">
                            <input
                                type="text"
                                id="city-search"
                                value={cityKeyword}
                                onChange={(e) => setCityKeyword(e.target.value)}
                                onKeyDown={(e) => e.key === "Enter" && searchCities()}
                                placeholder="도시 이름 입력"
                            />
                            <button className="hotel-btn" onClick={searchCities}>검색</button>
                        </div>

                        {cities.length > 0 && (
                            <ul className="city-suggestions">
                                {cities.map((city) => (
                                    <li key={city.iataCode} onClick={() => selectCity(city)}>
                                        {city.name} ({city.iataCode})
                                    </li>
                                ))}
                            </ul>
                        )}
                    </div>

                    <div className="selected-city">
                        <p>
                            선택된 도시: <strong>{selectedCityName || "-"}</strong>
                        </p>
                    </div>

                    <div className="form-row">
                        <div className="input-pair">
                            <label htmlFor="check-in-date">체크인 날짜:</label>
                            <input type="date" id="check-in-date" value={checkIn} onChange={(e) => setCheckIn(e.target.value)} />
                        </div>
                        <div className="input-pair">
                            <label htmlFor="check-out-date">체크아웃 날짜:</label>
                            <input type="date" id="check-out-date" value={checkOut} onChange={(e) => setCheckOut(e.target.value)} />
                        </div>
                    </div>

                    <div className="form-row">
                        <div className="input-pair">
                            <label htmlFor="adults">성인 수:</label>
                            <input type="number" id="adults" min="1" value={adults} onChange={(e) => setAdults(e.target.value)} />
                        </div>
                        <div className="input-pair">
                            <label htmlFor="rooms">객실 수:</label>
                            <input type="number" id="rooms" min="1" value={rooms} onChange={(e) => setRooms(e.target.value)} />
                        </div>
                        <div className="input-pair">
                            <label htmlFor="beds">침대 수:</label>
                            <input type="number" id="beds" min="1" max="9" value={beds} onChange={(e) => setBeds(e.target.value)} />
                        </div>
                    </div>

                    <div className="form-row">
                        <div className="input-pair">
                            <label htmlFor="boardType">식사 유형:</label>
                            <select id="boardType" value={boardType} onChange={(e) => setBoardType(e.target.value)}>
                                <option value="">선택 안함</option>
                                <option value="ROOM_ONLY">룸 온리</option>
                                <option value="BREAKFAST">조식 포함</option>
                            </select>
                        </div>
                        <div className="input-pair">
                            <label htmlFor="bedType">침대 유형:</label>
                            <select id="bedType" value={bedType} onChange={(e) => setBedType(e.target.value)}>
                                <option value="">선택 안함</option>
                                <option value="QUEEN">QUEEN</option>
                                <option value="KING">KING</option>
                                <option value="SINGLE">SINGLE</option>
                                <option value="DOUBLE">DOUBLE</option>
                                <option value="TWIN">TWIN</option>
                                <option value="FULL">FULL</option>
                            </select>
                        </div>
                    </div>

                    <div className="search-button-container">
                        <button className="hotel-btn hotel-btn-xl" onClick={searchHotels} disabled={loading}>
                            {loading ? "호텔 검색 중..." : "호텔 검색"}
                        </button>
                    </div>

                    {error && <p className="error-message">{error}</p>}

                    {hotels.length > 0 && (
                        <div className="search-results">
                            <h3>검색 결과</h3>
                            <ul className="hotel-list">
                                {hotels.map((hotel, i) => (
                                    <li key={hotel.offerId || i} className="hotel-item">
                                        <h4>{hotel.name || "이름 없음"}</h4>
                                        <p className="hotel-details">
                                            {hotel.price && (<span>{hotel.price.toLocaleString(undefined, { style: "currency", currency: hotel.currency || "KRW" })}</span>)}
                                            {hotel.beds && <span> | 침대 수: {hotel.beds}</span>}
                                            {hotel.bedType && <span> | 침대 유형: {hotel.bedType}</span>}
                                        </p>
                                        {hotel.roomDescription && (
                                            <p>
                                                객실 정보:
                                                <span className="room-description">
                                                    {splitRoomDescription(hotel.roomDescription).map((part, index) => (<React.Fragment key={index}>{part}<br /></React.Fragment>))}
                                                </span>
                                            </p>
                                        )}
                                        <div style={{ display: 'flex', justifyContent: 'center', gap: '10px', marginTop: '15px' }}>
                                            <button className="hotel-btn" onClick={() => handleProceedToBooking(hotel)}>예약하기</button>
                                            <button className="hotel-btn hotel-btn-secondary" onClick={() => SaveBooking(hotel)}>임시저장</button>
                                        </div>
                                    </li>
                                ))}
                            </ul>
                        </div>
                    )}
                </>
            )}

            {searchMode === 'locationSave' && (
                <div className="hotel-location-save-container">
                    <h3>이름으로 호텔 위치 저장</h3>
                    <div className="input-group">
                        <label htmlFor="hotel-name-location">호텔 이름:</label>
                        <input type="text" id="hotel-name-location" value={hotelNameForLocation} onChange={(e) => setHotelNameForLocation(e.target.value)} placeholder="예: Hilton Seoul" />
                    </div>
                    <div className="input-group">
                        <label htmlFor="city-name-location">도시명:</label>
                        <input type="text" id="city-name-location" value={cityNameForLocation} onChange={(e) => setCityNameForLocation(e.target.value)} placeholder="예: 서울" />
                    </div>
                    <div className="input-group">
                        <label htmlFor="check-in-date-location">체크인 날짜:</label>
                        <input type="date" id="check-in-date-location" value={checkInDateForLocation} onChange={(e) => setCheckInDateForLocation(e.target.value)} />
                    </div>
                    <div className="input-group">
                        <label htmlFor="check-out-date-location">체크아웃 날짜:</label>
                        <input type="date" id="check-out-date-location" value={checkOutDateForLocation} onChange={(e) => setCheckOutDateForLocation(e.target.value)} />
                    </div>
                    <button className="hotel-btn" onClick={handleSearchHotelLocation} disabled={locationSearchLoading}>
                        {locationSearchLoading ? "위치 검색 중..." : "위치 검색"}
                    </button>

                    {locationSearchError && <p className="error-message">{locationSearchError}</p>}
                    {locationSaveMessage && <p className="save-message">{locationSaveMessage}</p>}

                    {searchedHotelLocations.length > 0 && (
                        <div className="location-search-results">
                            <h3>검색된 호텔 위치 목록</h3>
                            <ul className="hotel-location-list">
                                {searchedHotelLocations.map((location) => (
                                    <li
                                        key={location.place_id}
                                        className={`hotel-location-item ${selectedLocationForMap?.place_id === location.place_id ? 'selected' : ''}`}
                                        onClick={() => handleLocationClick(location)}
                                    >
                                        <div>
                                            <h4>{location.name}</h4>
                                            <p>{location.address || '주소 정보 없음'}</p>
                                        </div>
                                    </li>
                                ))}
                            </ul>

                            {selectedLocationForMap && (
                                <div className="map-and-save-section">
                                    <div className="map-container">
                                        <img
                                            width="100%"
                                            height="400"
                                            style={{ border: 0, borderRadius: '8px' }}
                                            src={`https://maps.googleapis.com/maps/api/staticmap?center=${selectedLocationForMap.latitude},${selectedLocationForMap.longitude}&zoom=15&size=600x400&markers=color:red%7C${selectedLocationForMap.latitude},${selectedLocationForMap.longitude}&key=AIzaSyC2JVSuEaBWnYC726yuhFk43QCt-WGfbd4`}
                                            alt="Hotel Location Map"
                                        />
                                    </div>
                                    <div className="save-button-wrapper-for-map">
                                        <button className="hotel-btn" onClick={handleConfirmSaveHotelLocation}>
                                            이 위치 저장
                                        </button>
                                    </div>
                                </div>
                            )}
                        </div>
                    )}
                </div>
            )}
        </div>
    );
};

export default HotelSearch;