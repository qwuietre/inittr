    import { useState, useCallback, useMemo } from "react";
    import axios from "axios";
    import "../CSSComponent/Place.css";
    import { useNavigate } from "react-router-dom";
    import { FaHome, FaUndo } from "react-icons/fa";

    const API_BASE_URL = "http://localhost:8000/api";

    function Place() {
        const [searchMode, setSearchMode] = useState("name"); 
        const [city, setCity] = useState("");
        const [placeNameQuery, setPlaceNameQuery] = useState("");
        const [places, setPlaces] = useState([]);
        const [selected, setSelected] = useState([]);
        const [category, setCategory] = useState("tourist_attraction");
        const [isLoading, setIsLoading] = useState(false);
        const [showNextButton, setShowNextButton] = useState(false);

        const navigate = useNavigate();

        // 카테고리 목록
        const categories = useMemo(() => [
            { value: "tourist_attraction", label: "관광 명소"},
            { value: "landmark", label: "랜드마크"},
            { value: "museum", label: "박물관" },
            { value: "art_gallery", label: "미술관" },
            { value: "zoo", label: "동물원" },
            { value: "aquarium", label: "수족관" },
            { value: "amusement_park", label: "놀이공원" },
            { value: "theme_park", label: "테마파크" },
            { value: "park", label: "공원" },
            { value: "natural_feature", label: "자연 명소 (산, 호수, 폭포 등)" },
            { value: "beach", label: "해변" },
            { value: "campground", label: "캠핑장" },
            { value: "hiking_area", label: "하이킹 지역" },
            { value: "scenic_viewpoint", label: "전망대 또는 경치 좋은 장소" },
            { value: "church", label: "교회, 성당" },
            { value: "mosque", label: "모스크" },
            { value: "synagogue", "label": "유대교 회당" },
            { value: "historical_landmark", label: "역사적 랜드마크" },
            { value: "cemetery", label: "역사적 또는 유명한 묘지" },
            { value: "library", label: "역사적 도서관" },
            { value: "archaeological_site", label: "고고학 유적지" },
            { value: "stadium", label: "유명한 경기장" },
            { value: "casino", label: "카지노" },
            { value: "shopping_mall", label: "유명하거나 독특한 쇼핑몰 (예: 테마형)" },
            { value: "theater", label: "연극 공연장" },
        ], []);

        const getPlaceIdentifier = useCallback((place) => place.place_id || place.name, []);
        
        const isSelected = useCallback((place) => {
            const identifier = getPlaceIdentifier(place);
            return selected.some(item => getPlaceIdentifier(item) === identifier);
        }, [selected, getPlaceIdentifier]); 

        const getBaseDurationForAttraction = useCallback((attractionCategory) => {
            switch (attractionCategory) {
                case 'amusement_park': return 480;
                case 'casino': return 240;
                case 'hiking_area': return 240;
                case 'stadium': return 120;
                case 'zoo': return 210;
                case 'museum': return 180;
                case 'theme_park': return 270;
                case 'shopping_mall': return 180;
                case 'beach': return 150;
                case 'art_gallery': return 120;
                case 'aquarium': return 120;
                case 'historical_landmark': return 120;
                case 'archaeological_site': return 90;
                case 'theater': return 90;
                case 'library': return 90;
                case 'natural_feature': return 75;
                case 'scenic_viewpoint': return 45;
                case 'church': return 45;
                case 'mosque': return 45;
                case 'synagogue': return 45;
                case 'cemetery': return 60;
                case 'park': return 120;
                default: return 120;
            }
        }, []);

        const calculateScaledDuration = useCallback((place) => {
            const baseDuration = getBaseDurationForAttraction(place.category || 'tourist_attraction');
            const reviewCount = place.user_ratings_total || 0;
            let bonus = 1;

            if (reviewCount > 50000) { 
                bonus = 1.5; 
            } else if (reviewCount > 30000) {
                bonus = 1.4; 
            } else if (reviewCount > 10000) {
                bonus = 1.25;
            } else if (reviewCount > 5000) { 
                bonus = 1.2; 
            } else if (reviewCount > 2000) {
                bonus = 1.1;
            } else if (reviewCount > 1000) {
                bonus = 1;
            } else if (reviewCount > 500) {
                bonus = 0.8;
            } else if (reviewCount > 100) {
                bonus = 0.6;
            } else {
                bonus = 0.5;
            }

            const calculatedDuration = baseDuration * bonus;
            
            const roundedDuration = Math.ceil(calculatedDuration / 5) * 5;
            
            return Math.max(roundedDuration, 10);
        }, [getBaseDurationForAttraction]);

        const getCoordinates = useCallback(async (cityName) => {
            try {
                const res = await axios.get(`${API_BASE_URL}/geocode`, {
                    params: { city_name: cityName },
                });
                const { lat, lng } = res.data;
                if (!lat || !lng) {
                    alert("위치 변환 실패: 유효한 좌표를 받지 못했습니다. 도시 이름을 다시 확인해주세요.");
                    return null;
                }
                return `${lat},${lng}`;
            } catch (error) {
                console.error("좌표 변환 오류:", error);
                const detail = axios.isAxiosError(error) && error.response ? error.response.data.detail : error.message;
                alert(`도시 이름을 좌표로 변환하는 데 실패했습니다: ${detail}`);
                return null;
            }
        }, []);

        const handleSearch = useCallback(async () => {
            setPlaces([]);
            setIsLoading(true);
            setShowNextButton(false);

            try {
                let locationParam = null;
                let res;

                if (city) {
                    locationParam = await getCoordinates(city);
                    if (!locationParam) {
                        setIsLoading(false);
                        return;
                    }
                }

                if (searchMode === "recommended") {
                    if (!city || !locationParam) {
                        alert("도시 이름을 입력하고 유효한지 확인해주세요.");
                        setIsLoading(false);
                        return;
                    }
                    
                    res = await axios.get(`${API_BASE_URL}/places-by-location`, {
                        params: { location: locationParam, type: category },
                    });
                    setPlaces(res.data.places);
                } else {
                    if (!placeNameQuery) {
                        alert("검색할 장소 이름을 입력해주세요.");
                        setIsLoading(false);
                        return;
                    }
                    
                    res = await axios.get(`${API_BASE_URL}/places-by-name`, {
                        params: { query: placeNameQuery, location: locationParam },
                    });
                    setPlaces(res.data.places);
                }

                if (res.data.places.length === 0) {
                    alert("검색 결과가 없습니다. 다른 검색어/도시/카테고리를 시도해보세요.");
                }

            } catch (error) {
                console.error("검색 실패", error);
                const detail = axios.isAxiosError(error) && error.response ? 
                            `${error.response.status} - ${error.response.data.detail || error.message}` : 
                            error.message;
                alert(`검색 실패: ${detail}`);
            } finally {
                setIsLoading(false);
            }
        }, [searchMode, city, placeNameQuery, category, getCoordinates]);

        const toggleSelect = useCallback((place) => {
            setSelected((prev) => {
                const identifier = getPlaceIdentifier(place);
                const isPlaceSelected = isSelected(place);

                if (isPlaceSelected) {
                    setShowNextButton(false);
                    return prev.filter(item => getPlaceIdentifier(item) !== identifier);
                } else {
                    const isKnownCategory = categories.some(c => c.value === place.category);
                    const placeCategory = isKnownCategory
                                            ? place.category 
                                            : (searchMode === 'recommended' ? category : 'tourist_attraction');
                    
                    const initialDuration = calculateScaledDuration({
                        category: placeCategory, 
                        user_ratings_total: place.user_ratings_total
                    }); 
                    
                    const newSelectedPlace = { 
                        ...place, 
                        category: placeCategory,
                        selectedDuration: initialDuration,
                        place_id: place.place_id
                    };
                    
                    return [...prev, newSelectedPlace];
                }
            });
        }, [isSelected, categories, category, searchMode, calculateScaledDuration, getPlaceIdentifier]);

        const handleDurationChange = useCallback((placeIdentifier, newDurationString) => {
            const newDuration = parseInt(newDurationString, 10);
            
            if (isNaN(newDuration) || newDuration < 1) {
                console.warn("소요 시간은 1분 이상의 유효한 숫자여야 합니다.");
                return;
            }

            setSelected(prevSelected =>
                prevSelected.map(place => {
                    const currentIdentifier = getPlaceIdentifier(place);
                    return currentIdentifier === placeIdentifier ? { ...place, selectedDuration: newDuration } : place;
                })
            );
        }, [getPlaceIdentifier]);

        const handleSave = useCallback(async () => {
            if (selected.length === 0) {
                alert("저장할 관광지를 선택해주세요.");
                return;
            }

            const invalidDuration = selected.some(place => !place.selectedDuration || place.selectedDuration < 1);
            if (invalidDuration) {
                alert("모든 선택된 장소에 대해 1분 이상의 유효한 소요 시간을 설정해주세요.");
                return;
            }

            try {
                const token = sessionStorage.getItem('access_token');
                if (!token) {
                    console.error("인증 토큰이 없습니다. 로그인해주세요.");
                    alert("인증 토큰이 없습니다. 로그인 후 다시 시도해주세요.");
                    return;
                }

                await Promise.all(
                    selected.map((place) => {
                        return axios.post(`${API_BASE_URL}/save-attraction-place`, {
                            name: place.name,
                            latitude: place.lat,
                            longitude: place.lng,
                            category: place.category,
                            duration: place.selectedDuration
                        }, {
                            headers: { 'Authorization': `Bearer ${token}` }
                        });
                    })
                );
                setShowNextButton(true);
                alert("선택한 관광지가 성공적으로 저장되었습니다!");
            } catch (error) {
                console.error("저장 실패", error);
                const detail = axios.isAxiosError(error) && error.response ? 
                            `${error.response.status} - ${error.response.data.detail || error.message}` : 
                            error.message;
                alert(`저장 실패: ${detail}`);
            }
        }, [selected]);

        const handleNext = useCallback(() => {
            navigate('/restaurant');
        }, [navigate]);

        const handleGoHome = useCallback(async () => {
            const token = sessionStorage.getItem("access_token");
            if (token) {
                try {
                    await axios.post(
                        `${API_BASE_URL}/clear-session`,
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
        }, [navigate]);

        const handleGoBack = () => {
        navigate('/hotel');
        };

        return (
            <div className="place-container">
                <h1 className="place-heading">관광지 검색</h1>
                    <div className="Place-top-right-buttons">
                <button 
                    onClick={handleGoHome}
                    className="Place-nav-icon-button"
                    aria-label="홈으로 돌아가기"
                >
                    <FaHome size={26} color="#4682B4" />
                </button>

                <button 
                    onClick={handleGoBack}
                    className="Place-nav-icon-button"
                    aria-label="뒤로 가기"
                >
                    <FaUndo size={22} color="#4682B4" />
                </button>
            </div>

                <div className="place-searchModeButtons">
                    <button
                        onClick={() => {
                            setSearchMode("name");
                            setPlaces([]); // 모드 변경 시 검색 결과 초기화
                        }}
                        className={`place-searchModeButton ${searchMode === "name" ? "active" : ''}`}
                    >
                        장소 검색
                    </button>
                    <button
                        onClick={() => {
                            setSearchMode("recommended");
                            setPlaces([]); // 모드 변경 시 검색 결과 초기화
                        }}
                        className={`place-searchModeButton ${searchMode === "recommended" ? "active" : ''}`}
                    >
                        카테고리별 검색
                    </button>
                </div>

                {searchMode === "recommended" ? (
                    <>
                        <h3 className="place-sectionTitle">카테고리별 검색</h3>
                        <div className="place-inputGroup">
                            <input
                                type="text"
                                placeholder="도시명 입력 (예: Seoul)"
                                value={city}
                                onChange={(e) => setCity(e.target.value)}
                                className="place-inputField"
                            />
                            <select
                                value={category}
                                onChange={(e) => setCategory(e.target.value)}
                                className="place-selectField"
                            >
                                {categories.map((cat) => (
                                    <option key={cat.value} value={cat.value}>
                                        {cat.label}
                                    </option>
                                ))}
                            </select>
                        </div>
                    </>
                ) : (
                    <>
                        <h3 className="place-sectionTitle">장소 검색</h3>
                        <div className="place-inputGroup place-searchByNameGroup">
                            <input
                                type="text"
                                placeholder="장소명 (Ex: 서울 랜드마크, 경복궁)"
                                value={placeNameQuery}
                                onChange={(e) => setPlaceNameQuery(e.target.value)}
                                className="place-inputField"
                            />
                            <input
                                type="text"
                                placeholder="선택 사항: 특정 도시명 (예: 서울) - 검색 범위 지정"
                                value={city}
                                onChange={(e) => setCity(e.target.value)}
                                className="place-inputField place-optionalInput"
                            />
                        </div>
                    </>
                )}

                <button onClick={handleSearch} className="place-searchButton" disabled={isLoading}>
                    {isLoading ? '검색 중...' : '검색'}
                </button>

                <h2 className="place-sectionTitle">검색 결과:</h2>
                <div className="place-resultsSection">
                    {isLoading ? (
                        <p className="place-loadingMessage">검색 중입니다. 잠시만 기다려 주세요...</p>
                    ) : places.length === 0 ? (
                        <p className="place-noResults">검색 결과가 없습니다. 다른 검색어를 시도해보세요!</p>
                    ) : (
                        <ul className="place-resultsList">
                            {places.map((place, idx) => {
                                const identifier = getPlaceIdentifier(place);
                                return (
                                    <li
                                        key={identifier}
                                        className={`place-item ${isSelected(place) ? "selected" : ''}`}
                                        onClick={() => toggleSelect(place)}
                                    >
                                        <strong className="place-name">{place.name}</strong>
                                        <div className="place-details">
                                            {place.address && <span className="place-address">주소: {place.address}</span>}
                                            {place.rating && <span className="place-rating">평점: {place.rating} ({place.user_ratings_total} 리뷰)</span>}
                                            {place.category && <span className="place-category">카테고리: {categories.find(c => c.value === place.category)?.label || place.category}</span>}
                                        </div>
                                    </li>
                                );
                            })}
                        </ul>
                    )}
                </div>

                {selected.length > 0 && (
                    <div className="place-selectedPlacesContainer">
                        <h2 className="place-sectionTitle">선택한 관광지:</h2>
                        <ul className="place-selectedPlacesList">
                            {selected.map((place) => {
                                const identifier = getPlaceIdentifier(place);
                                const categoryLabel = categories.find(c => c.value === place.category)?.label || '기타';
                                return (
                                    <li key={`selected-${identifier}`} className="place-selectedPlaceItem">
                                        <span className="place-remove-x" onClick={(e) => {
                                            e.stopPropagation(); 
                                            toggleSelect(place);
                                        }}>×</span>
                                        <div className="place-selectedPlaceContent">
                                            <p>{place.name} ({categoryLabel})</p>
                                        </div>
                                        <div className="place-duration-input-group">
                                            <label htmlFor={`duration-${identifier}`}>소요 시간 (분):</label>
                                            <input
                                                id={`duration-${identifier}`}
                                                type="number"
                                                value={place.selectedDuration || ''}
                                                onChange={(e) => handleDurationChange(identifier, e.target.value)}
                                                min="1"
                                                className="place-duration-input"
                                                onClick={(e) => e.stopPropagation()}
                                            />
                                        </div>
                                    </li>
                                );
                            })}
                        </ul>
                        <button 
                            onClick={handleSave} 
                            className="place-saveButton" 
                            disabled={selected.some(place => !place.selectedDuration || place.selectedDuration < 1)}
                        >
                            선택 저장
                        </button>
                        {showNextButton && (
                            <div className="place-nextButtonContainer">
                                <button onClick={handleNext} className="place-nextButton">식당 선택</button>
                            </div>
                        )}
                    </div>
                )}
            </div>
        );
    }
        
    export default Place;