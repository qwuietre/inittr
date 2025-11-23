import React, { useState, useEffect, useCallback, useRef } from "react";
import { useNavigate } from 'react-router-dom';
import "../CSSComponent/Map.css"; 
import { FaHome, FaUndo } from "react-icons/fa";

const Maps_API_KEY = process.env.REACT_APP_GOOGLE_API_KEY;
const MAP_ID = process.env.REACT_APP_MAP_ID;
const API_BASE_URL = "http://localhost:8000";
const SCRIPT_ID = 'google-maps-script';

const libraries = ["places"];

const DAY_COLORS = [
    '#FF4136', '#2ECC40', '#0074D9', '#FF851B',
    '#B10DC9', '#FFDC00', '#7FDBFF'
];

const defaultCenter = { lat: 37.5665, lng: 126.9780 };

// 구글 맵 스크립트 로더 훅
const useGoogleMapsLoader = ({ googleMapsApiKey, libraries }) => {
    const [isLoaded, setIsLoaded] = useState(false);

    useEffect(() => {
        if (isLoaded) return;
        if (!googleMapsApiKey || googleMapsApiKey === "YOUR_VALID_API_KEY_HERE") return;

        if (document.getElementById(SCRIPT_ID) && window.google) {
            setIsLoaded(true);
            return;
        }

        const script = document.createElement('script');
        script.id = SCRIPT_ID;
        const libs = libraries.length > 0 ? `&libraries=${libraries.join(',')}` : '';
        script.src = `https://maps.googleapis.com/maps/api/js?key=${googleMapsApiKey}&v=weekly&map_ids=${MAP_ID}${libs}`;
        script.async = true;

        script.onload = () => {
            console.log("구글 지도 스크립트 로드 완료");
            setIsLoaded(true);
        };

        script.onerror = () => {
            console.error("구글 지도 스크립트 로드 실패");
            setIsLoaded(false);
        };

        document.head.appendChild(script);

    }, [googleMapsApiKey, libraries, isLoaded]);

    return { isLoaded };
};

// 지도 컴포넌트 메인
export default function Map() {
    const mapContainerRef = useRef(null);
    const mapInstanceRef = useRef(null);
    
    const polylineInstancesRef = useRef([]);
    const directionsRenderersRef = useRef([]);
    const markersRef = useRef([]); 
    
    const infoWindowRef = useRef(null);
    const placesServiceRef = useRef(null);
    const directionsServiceRef = useRef(null);

    const navigate = useNavigate();

    const [pathsData, setPathsData] = useState({});
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState(null);
    const [authMessage, setAuthMessage] = useState(null);

    const isApiKeyInvalid = !Maps_API_KEY || Maps_API_KEY === "YOUR_VALID_API_KEY_HERE";

    const { isLoaded: isGoogleApiLoaded } = useGoogleMapsLoader({
        googleMapsApiKey: isApiKeyInvalid ? '' : Maps_API_KEY,
        libraries: libraries,
    });

    // gene.js 페이지 이동 핸들러
    const handleGoHome = () => {
        navigate('/gene');
    };

    // 지도 영역 자동 조정
    const adjustMapBounds = useCallback((data, map) => {
        if (!map || !window.google || Object.keys(data).length === 0) return;

        const bounds = new window.google.maps.LatLngBounds();
        let pointCount = 0;

        Object.values(data).forEach(dayPath => {
            if (Array.isArray(dayPath?.path)) {
                dayPath.path.forEach(point => {
                    if (typeof point.lat === 'number' && typeof point.lng === 'number') {
                        bounds.extend(new window.google.maps.LatLng(point.lat, point.lng));
                        pointCount++;
                    }
                });
            }
        });

        if (pointCount > 0) {
            map.fitBounds(bounds);
        } else {
            map.setCenter(defaultCenter);
            map.setZoom(12);
        }
    }, []);

    // 장소 상세 정보 조회 및 표시
    const fetchPlaceDetails = (location, map, marker, placeName) => {
        if (!placesServiceRef.current || !infoWindowRef.current) return;

        const processResult = (place) => {
             const photoUrl = place.photos && place.photos.length > 0 
                ? place.photos[0].getUrl({maxWidth: 250, maxHeight: 150}) 
                : null;

            const content = `
                <div class="info-window-wrapper">
                    <h3 class="info-title">${place.name}</h3>
                    <p class="info-address">${place.formatted_address || "주소 미확인"}</p>
                    ${place.rating ? `<div class="info-rating">★ ${place.rating} / 5.0</div>` : ''}
                    ${photoUrl ? `<img src="${photoUrl}" class="info-image" />` : ''}
                    <div class="info-link-box">
                        <a href="https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(place.name)}&query_place_id=${place.place_id}" target="_blank" class="info-link">
                            구글 지도 상세 보기
                        </a>
                    </div>
                </div>
            `;
            infoWindowRef.current.setContent(content);
            infoWindowRef.current.open(map, marker);
        };

        if (placeName) {
            const request = { query: placeName, location: location, radius: 500 };
            placesServiceRef.current.textSearch(request, (results, status) => {
                if (status === window.google.maps.places.PlacesServiceStatus.OK && results.length > 0) {
                    processResult(results[0]);
                } else {
                    showBasicInfoWindow(location, map, marker, placeName || "장소 정보 없음");
                }
            });
        } else {
             const request = { location: location, radius: 50 };
             placesServiceRef.current.nearbySearch(request, (results, status) => {
                if (status === window.google.maps.places.PlacesServiceStatus.OK && results.length > 0) {
                    processResult(results[0]);
                } else {
                    showBasicInfoWindow(location, map, marker, "장소 정보 없음");
                }
             });
        }
    };

    // 기본 정보창 표시
    const showBasicInfoWindow = (location, map, marker, title) => {
        infoWindowRef.current.setContent(`
            <div class="info-basic-wrapper">
                <h4 class="info-basic-title">${title}</h4>
                <p class="info-coord">Lat: ${location.lat().toFixed(5)}</p>
                <p class="info-coord">Lng: ${location.lng().toFixed(5)}</p>
            </div>
        `);
        infoWindowRef.current.open(map, marker);
    }

    // 지도 및 경로 렌더링
    const renderMapAndPaths = useCallback((data) => {
        if (!isGoogleApiLoaded || !mapContainerRef.current || !window.google || isApiKeyInvalid) {
            return;
        }

        const GoogleMaps = window.google.maps;

        if (!mapInstanceRef.current) {
            const map = new GoogleMaps.Map(mapContainerRef.current, {
                center: defaultCenter,
                zoom: 12,
                mapId: MAP_ID,
                fullscreenControl: false,
                mapTypeControl: false,
                streetViewControl: false,
                clickableIcons: false, 
            });
            mapInstanceRef.current = map;

            directionsServiceRef.current = new GoogleMaps.DirectionsService();
            placesServiceRef.current = new GoogleMaps.places.PlacesService(map);
            infoWindowRef.current = new GoogleMaps.InfoWindow();

            adjustMapBounds(data, map);
        }

        const map = mapInstanceRef.current;
        const directionsService = directionsServiceRef.current;

        polylineInstancesRef.current.forEach(p => p.setMap(null));
        polylineInstancesRef.current = [];
        directionsRenderersRef.current.forEach(r => r.setMap(null));
        directionsRenderersRef.current = [];
        markersRef.current.forEach(m => m.setMap(null));
        markersRef.current = [];

        Object.keys(data).forEach((dayKey) => {
            const dayData = data[dayKey];
            const dayIndex = parseInt(dayKey.split('_')[1], 10) - 1;
            const color = DAY_COLORS[dayIndex % DAY_COLORS.length];
            const pathPoints = dayData.path || [];

            pathPoints.forEach((point, idx) => {
                const position = new GoogleMaps.LatLng(point.lat, point.lng);
                const placeName = point.name || `Day ${dayIndex + 1} 지점 ${idx + 1}`;

                const marker = new GoogleMaps.Marker({
                    position: position,
                    map: map,
                    title: placeName,
                    icon: {
                        path: GoogleMaps.SymbolPath.CIRCLE,
                        scale: 6,
                        fillColor: color,
                        fillOpacity: 1,
                        strokeWeight: 2,
                        strokeColor: "#FFFFFF",
                    },
                });

                marker.addListener("click", () => {
                    infoWindowRef.current.setContent(`<div class="info-basic-wrapper" style="font-size:12px;">${placeName} 정보 로딩 중</div>`);
                    infoWindowRef.current.open(map, marker);
                    fetchPlaceDetails(position, map, marker, point.name); 
                });

                markersRef.current.push(marker);
            });

            if (pathPoints.length >= 2) {
                const origin = pathPoints[0];
                const destination = pathPoints[pathPoints.length - 1];
                const waypoints = pathPoints.slice(1, -1).map(p => ({
                    location: new GoogleMaps.LatLng(p.lat, p.lng),
                    stopover: true
                }));

                const request = {
                    origin: new GoogleMaps.LatLng(origin.lat, origin.lng),
                    destination: new GoogleMaps.LatLng(destination.lat, destination.lng),
                    waypoints: waypoints,
                    travelMode: GoogleMaps.TravelMode.DRIVING,
                };

                directionsService.route(request, (response, status) => {
                    if (status === GoogleMaps.DirectionsStatus.OK) {
                        const renderer = new GoogleMaps.DirectionsRenderer({
                            map: map,
                            directions: response,
                            suppressMarkers: true, 
                            preserveViewport: true,
                            polylineOptions: {
                                strokeColor: color,
                                strokeOpacity: 0.6,
                                strokeWeight: 5,
                            },
                        });
                        directionsRenderersRef.current.push(renderer);
                    } else {
                        const polylinePath = pathPoints.map(p => ({ lat: p.lat, lng: p.lng }));
                        const polyline = new GoogleMaps.Polyline({
                            path: polylinePath,
                            geodesic: true,
                            strokeColor: color,
                            strokeOpacity: 0.4,
                            strokeWeight: 3,
                            map: map,
                        });
                        polylineInstancesRef.current.push(polyline);
                    }
                });
            }
        });

        adjustMapBounds(data, map);
    }, [isGoogleApiLoaded, isApiKeyInvalid, adjustMapBounds]);

    // 경로 데이터 서버 요청
    const fetchPaths = async () => {
        const currentToken = sessionStorage.getItem('access_token');
        
        if (!currentToken) {
            setPathsData({});
            setAuthMessage("로그인 후 경로 확인 가능");
            setLoading(false);
            return;
        }
        
        setLoading(true);
        setError(null);
        setAuthMessage(null);

        try {
            const response = await fetch(`${API_BASE_URL}/api/user/all-generated-paths`, {
                headers: { 'Authorization': `Bearer ${currentToken}` }
            });

            if (!response.ok) {
                if (response.status === 401 || response.status === 403) {
                    setAuthMessage("인증 만료 재로그인 요망");
                } else if (response.status === 404) {
                    setAuthMessage("저장된 경로 데이터 없음");
                } else {
                    setError(`서버 응답 오류 ${response.status}`);
                }
                setPathsData({});
                return;
            }

            const data = await response.json();
            setPathsData(data);
            
        } catch (e) {
            console.error("경로 데이터 로드 실패", e);
            setError(`데이터 로드 오류 ${e.message}`);
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        if (isGoogleApiLoaded && !loading && !isApiKeyInvalid && window.google?.maps) {
            renderMapAndPaths(pathsData);
        }
    }, [isGoogleApiLoaded, isApiKeyInvalid, pathsData, loading, renderMapAndPaths]);

    useEffect(() => {
        if (isApiKeyInvalid) {
            setLoading(false);
            setError("구글 지도 API 키 미설정");
            return;
        }
        fetchPaths();
    }, [isApiKeyInvalid]);

    useEffect(() => {
        return () => {
            if (infoWindowRef.current) infoWindowRef.current.close();
            mapInstanceRef.current = null;
        };
    }, []);

    if (isApiKeyInvalid) {
        return (
            <div className="map-message-container">
                <p className="map-error-text">
                    API 키 오류 Map.js 확인 요망
                </p>
            </div>
        );
    }

    if (error) {
        return (
            <div className="map-message-container">
                <p className="text-red-600 text-lg">{error}</p>
                <button onClick={fetchPaths} className="map-retry-button">
                    재시도
                </button>
            </div>
        );
    }

    return (
        <div className="map_wrap">
            <div id="map" ref={mapContainerRef} />

            <button onClick={handleGoHome} className="home-button">
                gene.js 이동
            </button>

            {(loading || (!mapInstanceRef.current && isGoogleApiLoaded)) && (
                <div className="loading-overlay">
                    <div className="loading-text">
                        {loading ? "경로 데이터 로딩 중" : "구글 지도 로딩 중"}
                    </div>
                </div>
            )}

            <div className="side-panel">
                <h3 className="side-panel-title">일차별 경로</h3>
                
                <div className="day-list">
                    {Object.keys(pathsData).map((dayKey) => {
                        const dayIndex = parseInt(dayKey.split('_')[1], 10) - 1;
                        const color = DAY_COLORS[dayIndex % DAY_COLORS.length];
                        return (
                            <div key={dayKey} className="day-item">
                                <span 
                                    className="color-dot"
                                    style={{ backgroundColor: color }} 
                                ></span>
                                <span className="day-text">Day {dayIndex + 1}</span>
                            </div>
                        );
                    })}
                </div>

                {!loading && Object.keys(pathsData).length === 0 && (
                    <div className="auth-section">
                        {authMessage ? (
                            <div className="auth-container">
                                <p className="auth-message">{authMessage}</p>
                                <button onClick={() => navigate('/login')} className="login-button">
                                    로그인
                                </button>
                            </div>
                        ) : (
                            <p className="empty-text">경로 데이터 없음</p>
                        )}
                    </div>
                )}
            </div>
        </div>
    );
}