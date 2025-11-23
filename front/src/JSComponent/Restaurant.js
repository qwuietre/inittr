import { useState } from 'react';
import axios from 'axios';
import { useNavigate } from 'react-router-dom';
import "../CSSComponent/Restaurant.css";
import { FaHome, FaUndo } from "react-icons/fa";

const Restaurant = () => {
    const [searchMode, setSearchMode] = useState('placeName');
    const [city, setCity] = useState('');
    const [specificLocationCity, setSpecificLocationCity] = useState('');
    const [specificLocationName, setSpecificLocationName] = useState('');
    const [category, setCategory] = useState('restaurant');
    const [subCategory, setSubCategory] = useState('');
    const [priceRange, setPriceRange] = useState('');
    const [results, setResults] = useState([]);
    const [selected, setSelected] = useState([]);

    const [loading, setLoading] = useState(false);
    const [showNextButton, setShowNextButton] = useState(false); 

    const navigate = useNavigate();

    const isSearchDisabled = () => {
        if (searchMode === 'placeName') {
            return !city.trim();
        } else {
            return !specificLocationCity.trim() || !specificLocationName.trim() || !category;
        }
    };

    const handleSearch = async () => {
        setLoading(true);
        setResults([]);
        setShowNextButton(false); 

        let requestPayload = {};

        if (searchMode === 'placeName') {
            if (!city.trim()) {
                alert('장소 이름을 입력해주세요.');
                setLoading(false);
                return;
            }
            requestPayload = {
                query: city,
                category: category,
                sub_category: subCategory === '' ? null : subCategory,
                price_range: priceRange === '' ? null : parseInt(priceRange, 10),
                search_mode: searchMode
            };
            if (requestPayload.category !== 'restaurant') {
                delete requestPayload.sub_category;
            }
        } else if (searchMode === 'specificLocation') {
            if (!specificLocationCity.trim() || !specificLocationName.trim()) {
                alert('도시 이름과 특정 장소 이름을 모두 입력해주세요.');
                setLoading(false);
                return;
            }
            if (!category) {
                alert('카테고리를 선택해주세요.');
                setLoading(false);
                return;
            }
            requestPayload = {
                query: `${specificLocationCity} ${specificLocationName}`,
                category: category,
                search_mode: searchMode
            };
        }

        try {
            const res = await axios.post('http://localhost:8000/api/search', requestPayload);
            setResults(res.data);
        } catch (err) {
            console.error("검색 중 오류 발생:", err.response ? err.response.data : err.message);
            alert('검색 중 오류가 발생했습니다. 개발자 도구 콘솔을 확인해주세요.');
        } finally {
            setLoading(false);
        }
    };

    const getInitialDuration = (selectedCategory) => {
        switch (selectedCategory) {
            case 'restaurant': return 60;
            case 'cafe': return 40;
            case 'bakery': return 40;
            case 'bar': return 120;
            case 'food_market': return 60;
            default: return 60;
        }
    };

    const toggleSelect = (place) => {
        const exists = selected.find(p => p.id === place.id);
        if (exists) {
            setSelected(selected.filter(p => p.id !== place.id));
            setShowNextButton(false); 
        } else {
            const initialDuration = getInitialDuration(category);
            setSelected([...selected, {
                ...place,
                selectedCategory: category,
                selectedPriceLevel: place.price_level,
                selectedDuration: initialDuration
            }]);
        }
    };

    const handleDurationChange = (placeId, newDuration) => {
        setSelected(prevSelected =>
            prevSelected.map(place =>
                place.id === placeId ? { ...place, selectedDuration: parseInt(newDuration, 10) || 0 } : place
            )
        );
    };

    const handleSave = async () => {
        const token = sessionStorage.getItem("access_token");
        if (!token) {
            alert("로그인이 필요합니다. 토큰이 없습니다.");
            return;
        }
        if (selected.length === 0) {
            alert("저장할 음식점을 선택해주세요.");
            return;
        }
        try {
            for (const place of selected) {
                const payload = {
                    name: place.name,
                    latitude: place.location.lat,
                    longitude: place.location.lng,
                    price_range: place.selectedPriceLevel || null,
                    category: place.selectedCategory,
                    duration: place.selectedDuration
                };
                await axios.post('http://localhost:8000/api/save-place', payload, {
                    headers: { Authorization: `Bearer ${token}` },
                });
            }
            alert(`선택된 ${selected.length}개 음식점 정보가 성공적으로 저장되었습니다!`);
            setSelected([]);
            setShowNextButton(true); 
        } catch (err) {
            console.error("저장 중 오류 발생:", err.response ? err.response.data : err.message);
            alert(`저장 중 오류가 발생했습니다: ${err.response ? err.response.data.detail : err.message}`);
            setShowNextButton(false); 
        }
    };

    const switchSearchMode = (mode) => {
        setSearchMode(mode);
        setShowNextButton(false); 
        if (mode === 'placeName') {
            setSpecificLocationCity('');
            setSpecificLocationName('');
        } else {
            setCity('');
        }
        setCategory('restaurant');
        setSubCategory('');
        setPriceRange('');
    };

    const handleGoToDistance = () => {
        navigate('/distance');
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
        navigate('/place');
    };


    return (
        <div className="restaurant-container">
            <h1 className="restaurant-heading">식당 검색</h1>
                <div className="restaurant-top-right-buttons">
                    <button 
                        onClick={handleGoHome}
                        className="restaurant-nav-icon-button"
                        aria-label="홈으로 돌아가기"
                    >
                        <FaHome size={26} color="#4682B4" />
                    </button>

                    <button 
                        onClick={handleGoBack}
                        className="restaurant-nav-icon-button"
                        aria-label="뒤로 가기"
                    >
                        <FaUndo size={22} color="#4682B4" />
                    </button>
                </div>
            <div className="restaurant-search-mode-buttons">
                <button
                    className={`restaurant-search-mode-button ${searchMode === 'placeName' ? 'active' : ''}`}
                    onClick={() => switchSearchMode('placeName')}
                >
                    추천 음식점 검색
                </button>
                <button
                    className={`restaurant-search-mode-button ${searchMode === 'specificLocation' ? 'active' : ''}`}
                    onClick={() => switchSearchMode('specificLocation')}
                >
                    음식점 선택
                </button>
            </div>

            <div className="restaurant-input-group">
                {searchMode === 'placeName' && (
                    <>
                        <input
                            type="text"
                            placeholder="장소 이름 (예: 서울역)"
                            value={city}
                            onChange={(e) => setCity(e.target.value)}
                            className="restaurant-input-field"
                        />
                        <select
                            value={category}
                            onChange={(e) => {
                                setCategory(e.target.value);
                                if (e.target.value !== 'restaurant') {
                                    setSubCategory('');
                                }
                            }}
                            className="restaurant-select-field"
                        >
                            <option value="restaurant">음식점</option>
                            <option value="cafe">카페</option>
                            <option value="bakery">빵집</option>
                            <option value="bar">바</option>
                            <option value="food_market">식료품점</option>
                        </select>
                        {category === 'restaurant' && (
                            <select
                                value={subCategory}
                                onChange={(e) => setSubCategory(e.target.value)}
                                className="restaurant-select-field"
                            >
                                <option value="">음식 종류 (상관없음)</option>
                                <option value="korean">한식</option>
                                <option value="chinese">중식</option>
                                <option value="japanese">일식</option>
                                <option value="western">양식</option>
                                <option value="asian">아시안</option>
                                <option value="dessert">디저트</option>
                                <option value="fast_food">패스트푸드</option>
                                <option value="seafood">해산물</option>
                                <option value="buffet">뷔페</option>
                            </select>
                        )}
                        <select
                            value={priceRange}
                            onChange={(e) => setPriceRange(e.target.value)}
                            className="restaurant-select-field"
                        >
                            <option value="">가격대 (상관없음)</option>
                            <option value="1">저렴</option>
                            <option value="2">중간</option>
                            <option value="3">비쌈</option>
                            <option value="4">매우 비쌈</option>
                        </select>
                    </>
                )}
                {searchMode === 'specificLocation' && (
                     <>
                        <input
                            type="text"
                            placeholder="도시 이름 (예: 서울)"
                            value={specificLocationCity}
                            onChange={(e) => setSpecificLocationCity(e.target.value)}
                            className="restaurant-input-field"
                        />
                        <input
                            type="text"
                            placeholder="특정 장소 이름 (예: 건국대학교)"
                            value={specificLocationName}
                            onChange={(e) => setSpecificLocationName(e.target.value)}
                            className="restaurant-input-field"
                        />
                        <select
                            value={category}
                            onChange={(e) => setCategory(e.target.value)}
                            className="restaurant-select-field"
                        >
                            <option value="restaurant">음식점</option>
                            <option value="cafe">카페</option>
                            <option value="bakery">빵집</option>
                            <option value="bar">바</option>
                            <option value="food_market">식료품점</option>
                        </select>
                    </>
                )}
            </div>

            <div className="restaurant-search-button-bar">
                <button
                    onClick={handleSearch}
                    className="restaurant-search-button"
                    disabled={loading || isSearchDisabled()}
                >
                    {loading ? '검색 중...' : '검색'}
                </button>
            </div>

            <div className="restaurant-results-grid">
                {!loading && results.length === 0 && <p className="restaurant-noResults">검색 결과가 없습니다.</p>}
                {results.map((place) => (
                    <div
                        key={place.id}
                        className={`restaurant-place-item ${selected.find(p => p.id === place.id) ? 'selected' : ''}`}
                    >
                        <label className="restaurant-place-label">
                            <input
                                type="checkbox"
                                checked={!!selected.find(p => p.id === place.id)}
                                onChange={() => toggleSelect(place)}
                                className="restaurant-place-checkbox"
                            />
                            <div className="restaurant-place-content">
                                <h2 className="restaurant-place-name">{place.name}</h2>
                                <p className="restaurant-place-details">{place.address}</p>
                                <p className="restaurant-place-details">평점: {place.rating ? place.rating : 'N/A'} / 가격대: {place.price_level ? place.price_level : 'N/A'}</p>
                                {place.photo && (
                                    <div className="restaurant-image-container"> 
                                        <img src={place.photo} alt={place.name} />
                                    </div>
                                )}
                            </div>
                        </label>
                    </div>
                ))}
            </div>

            <hr className="restaurant-divider" />

            {selected.length > 0 && (
                <div className="restaurant-selected-places-section">
                    <h2>선택된 음식점 ({selected.length}개)</h2>
                    <div className="restaurant-selected-places-grid">
                        {selected.map((place) => (
                            <div key={place.id} className="restaurant-selected-place-item">
                                <span className="restaurant-remove-button" onClick={() => toggleSelect(place)}>×</span>
                                <p><strong>{place.name}</strong></p>
                                <p>카테고리: {place.selectedCategory || 'N/A'}</p>
                                <p>가격대: {place.selectedPriceLevel || 'N/A'}</p>
                                <div className="restaurant-duration-input-group">
                                    <label htmlFor={`duration-${place.id}`}>예상 소요 시간 (분): </label>
                                    <input
                                        id={`duration-${place.id}`}
                                        type="number"
                                        value={place.selectedDuration}
                                        onChange={(e) => handleDurationChange(place.id, e.target.value)}
                                        min="1"
                                        className="restaurant-duration-input"
                                    />
                                </div>
                            </div>
                        ))}
                    </div>
                    <div className="restaurant-save-button-container">
                        <button
                            onClick={handleSave}
                            className="restaurant-save-button"
                            disabled={selected.length === 0}
                        >
                            선택된 {selected.length}개 저장하기
                        </button>
                    </div>
                </div>
            )}
            
            {showNextButton && (
                <div className="restaurant-next-button-container">
                    <button
                        onClick={handleGoToDistance}
                        className="restaurant-next-button"
                    >
                        다음으로 이동 (거리 계산)
                    </button>
                </div>
            )}
        </div>
    );
};

export default Restaurant;