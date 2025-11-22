import React, { useState, useEffect, useCallback, useRef } from "react";
import { useNavigate } from 'react-router-dom';

// --- 설정 상수 ---
const Maps_API_KEY = process.env.REACT_APP_GOOGLE_API_KEY;
const MAP_ID = process.env.REACT_APP_MAP_ID;
const API_BASE_URL = "http://localhost:8000";
const SCRIPT_ID = 'google-maps-script';

// Places API 및 Drawing 등 필요한 라이브러리 로드
const libraries = ["places"];

// 요일별 경로 색상
const DAY_COLORS = [
    '#FF4136', '#2ECC40', '#0074D9', '#FF851B',
    '#B10DC9', '#FFDC00', '#7FDBFF'
];

const defaultCenter = { lat: 37.5665, lng: 126.9780 };

// --- Google Maps 스크립트 로더 훅 ---
const useGoogleMapsLoader = ({ googleMapsApiKey, libraries }) => {
    const [isLoaded, setIsLoaded] = useState(false);

    useEffect(() => {
        if (isLoaded) return;
        // API 키가 유효하지 않으면 중단
        if (!googleMapsApiKey || googleMapsApiKey === "YOUR_VALID_API_KEY_HERE") return;

        // 이미 스크립트가 로드되어 있다면 바로 true 설정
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
            console.log("Google Maps API script loaded successfully.");
            setIsLoaded(true);
        };

        script.onerror = () => {
            console.error("Google Maps Script failed to load.");
            setIsLoaded(false);
        };

        document.head.appendChild(script);

    }, [googleMapsApiKey, libraries, isLoaded]);

    return { isLoaded };
};

export default function Map() {
    // --- Refs (DOM 및 지도 객체 관리) ---
    const mapContainerRef = useRef(null);
    const mapInstanceRef = useRef(null);
    
    // 지도 위에 그려진 객체들을 추적하여 삭제 시 사용
    const polylineInstancesRef = useRef([]);
    const directionsRenderersRef = useRef([]);
    const markersRef = useRef([]); 
    
    // Google API 서비스 인스턴스
    const infoWindowRef = useRef(null);
    const placesServiceRef = useRef(null);
    const directionsServiceRef = useRef(null);

    const navigate = useNavigate();

    // --- State ---
    const [pathsData, setPathsData] = useState({});
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState(null);
    const [authMessage, setAuthMessage] = useState(null);

    const isApiKeyInvalid = !Maps_API_KEY || Maps_API_KEY === "YOUR_VALID_API_KEY_HERE";

    // 스크립트 로드 호출
    const { isLoaded: isGoogleApiLoaded } = useGoogleMapsLoader({
        googleMapsApiKey: isApiKeyInvalid ? '' : Maps_API_KEY,
        libraries: libraries,
    });

    // 맵의 보여지는 영역(Bounds)을 데이터에 맞춰 자동 조정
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

    // --- [핵심 수정] 장소 정보 가져오기 (Text Search 활용) ---
    const fetchPlaceDetails = (location, map, marker, placeName) => {
        if (!placesServiceRef.current || !infoWindowRef.current) return;

        // 검색 결과를 처리하고 InfoWindow를 띄우는 내부 함수
        const processResult = (place) => {
             const photoUrl = place.photos && place.photos.length > 0 
                ? place.photos[0].getUrl({maxWidth: 250, maxHeight: 150}) 
                : null;

            // InfoWindow 내용 구성 (HTML)
            const content = `
                <div style="padding: 5px; max-width: 220px; font-family: sans-serif;">
                    <h3 style="font-weight: bold; font-size: 16px; margin: 0 0 5px 0;">${place.name}</h3>
                    <p style="font-size: 12px; color: #666; margin-bottom: 5px;">${place.formatted_address || "주소 정보 없음"}</p>
                    ${place.rating ? `<div style="color: #f59e0b; font-size: 13px; margin-bottom: 5px;">★ ${place.rating} / 5.0</div>` : ''}
                    ${photoUrl ? `<img src="${photoUrl}" style="width:100%; height:auto; border-radius:6px; margin-top:5px; object-fit: cover;" />` : ''}
                    <div style="margin-top:8px;">
                        <a href="https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(place.name)}&query_place_id=${place.place_id}" target="_blank" style="font-size:12px; color:#3b82f6; text-decoration:none; font-weight:bold;">
                            Google 지도에서 자세히 보기 →
                        </a>
                    </div>
                </div>
            `;
            infoWindowRef.current.setContent(content);
            infoWindowRef.current.open(map, marker);
        };

        // 장소 이름이 있으면 textSearch 수행 (정확도 높음)
        if (placeName) {
            const request = {
                query: placeName,
                location: location,
                radius: 500 // 좌표 기준 500m 반경 내에서 이름 검색
            };

            placesServiceRef.current.textSearch(request, (results, status) => {
                if (status === window.google.maps.places.PlacesServiceStatus.OK && results.length > 0) {
                    processResult(results[0]);
                } else {
                    // 이름 검색 실패 시 좌표 정보 표시
                    showBasicInfoWindow(location, map, marker, placeName || "장소 정보 없음");
                }
            });
        } else {
            // 이름이 없으면 좌표 기반 nearbySearch 수행 (Fallback)
             const request = {
                location: location,
                radius: 50,
             };
             placesServiceRef.current.nearbySearch(request, (results, status) => {
                if (status === window.google.maps.places.PlacesServiceStatus.OK && results.length > 0) {
                    processResult(results[0]);
                } else {
                    showBasicInfoWindow(location, map, marker, "알 수 없는 장소");
                }
             });
        }
    };

    // 기본 정보창 (상세 정보 실패 시)
    const showBasicInfoWindow = (location, map, marker, title) => {
        infoWindowRef.current.setContent(`
            <div style="padding: 8px;">
                <h4 style="font-weight:bold; margin-bottom:4px;">${title}</h4>
                <p style="font-size:12px; color:#555;">Lat: ${location.lat().toFixed(5)}</p>
                <p style="font-size:12px; color:#555;">Lng: ${location.lng().toFixed(5)}</p>
            </div>
        `);
        infoWindowRef.current.open(map, marker);
    }

    // --- 지도 렌더링 및 경로 그리기 메인 로직 ---
    const renderMapAndPaths = useCallback((data) => {
        if (!isGoogleApiLoaded || !mapContainerRef.current || !window.google || isApiKeyInvalid) {
            return;
        }

        const GoogleMaps = window.google.maps;

        // 1. 지도 객체 초기화 (최초 1회만)
        if (!mapInstanceRef.current) {
            const map = new GoogleMaps.Map(mapContainerRef.current, {
                center: defaultCenter,
                zoom: 12,
                mapId: MAP_ID,
                fullscreenControl: false,
                mapTypeControl: false,
                streetViewControl: false,
                clickableIcons: false, // 기본 POI 클릭 비활성화
            });
            mapInstanceRef.current = map;

            // 서비스 객체들 초기화
            directionsServiceRef.current = new GoogleMaps.DirectionsService();
            placesServiceRef.current = new GoogleMaps.places.PlacesService(map);
            infoWindowRef.current = new GoogleMaps.InfoWindow();

            adjustMapBounds(data, map);
        }

        const map = mapInstanceRef.current;
        const directionsService = directionsServiceRef.current;

        // 2. 기존 마커 및 경로 제거 (Clean up)
        polylineInstancesRef.current.forEach(p => p.setMap(null));
        polylineInstancesRef.current = [];
        directionsRenderersRef.current.forEach(r => r.setMap(null));
        directionsRenderersRef.current = [];
        markersRef.current.forEach(m => m.setMap(null));
        markersRef.current = [];

        // 3. 데이터 순회 및 그리기
        Object.keys(data).forEach((dayKey) => {
            const dayData = data[dayKey];
            const dayIndex = parseInt(dayKey.split('_')[1], 10) - 1;
            const color = DAY_COLORS[dayIndex % DAY_COLORS.length];
            const pathPoints = dayData.path || [];

            // A. 마커 생성 (노드)
            pathPoints.forEach((point, idx) => {
                const position = new GoogleMaps.LatLng(point.lat, point.lng);
                // 데이터에 있는 장소 이름을 사용, 없으면 기본 이름
                const placeName = point.name || `Day ${dayIndex + 1} - Point ${idx + 1}`;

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

                // 클릭 이벤트 리스너
                marker.addListener("click", () => {
                    // 로딩 표시
                    infoWindowRef.current.setContent(`<div style="padding:10px; font-size:12px;">'${placeName}' 정보 불러오는 중...</div>`);
                    infoWindowRef.current.open(map, marker);
                    
                    // 상세 정보 요청 (이름 전달)
                    fetchPlaceDetails(position, map, marker, point.name); 
                });

                markersRef.current.push(marker);
            });

            // B. 경로(선) 그리기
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
                            suppressMarkers: true, // 기본 마커 숨김
                            preserveViewport: true,
                            polylineOptions: {
                                strokeColor: color,
                                strokeOpacity: 0.6,
                                strokeWeight: 5,
                            },
                        });
                        directionsRenderersRef.current.push(renderer);
                    } else {
                        // 실패 시 직선(Polyline) Fallback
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

    // --- 서버에서 경로 데이터 가져오기 ---
    const fetchPaths = async () => {
        const currentToken = sessionStorage.getItem('access_token');
        
        if (!currentToken) {
            setPathsData({});
            setAuthMessage("로그인하시면 저장된 경로를 지도에 표시할 수 있습니다.");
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
                    setAuthMessage("인증 토큰이 만료되었거나 유효하지 않습니다. 다시 로그인해주세요.");
                } else if (response.status === 404) {
                    setAuthMessage("저장된 경로 데이터가 없습니다.");
                } else {
                    setError(`서버 응답 오류: HTTP ${response.status}`);
                }
                setPathsData({});
                return;
            }

            const data = await response.json();
            setPathsData(data);
            
        } catch (e) {
            console.error("경로 데이터 가져오기 실패:", e);
            setError(`데이터 가져오기 오류: ${e.message}`);
        } finally {
            setLoading(false);
        }
    };

    // --- useEffect 모음 ---

    // 데이터 변경 시 지도 업데이트
    useEffect(() => {
        if (isGoogleApiLoaded && !loading && !isApiKeyInvalid && window.google?.maps) {
            renderMapAndPaths(pathsData);
        }
    }, [isGoogleApiLoaded, isApiKeyInvalid, pathsData, loading, renderMapAndPaths]);

    // 초기 데이터 로드
    useEffect(() => {
        if (isApiKeyInvalid) {
            setLoading(false);
            setError("Google Maps API 키가 설정되지 않았습니다.");
            return;
        }
        fetchPaths();
    }, [isApiKeyInvalid]);

    // 컴포넌트 언마운트 시 정리
    useEffect(() => {
        return () => {
            if (infoWindowRef.current) infoWindowRef.current.close();
            mapInstanceRef.current = null;
        };
    }, []);

    // --- Render (조건부 렌더링) ---

    if (isApiKeyInvalid) {
        return (
            <div className="flex justify-center items-center h-screen w-screen bg-gray-100">
                <p className="text-red-600 font-bold border p-4 bg-white rounded shadow">
                    API 키 오류: Map.js에서 Maps_API_KEY를 확인하세요.
                </p>
            </div>
        );
    }

    if (error) {
        return (
            <div className="flex flex-col justify-center items-center h-screen w-screen bg-gray-100 gap-4">
                <p className="text-red-600 text-lg">{error}</p>
                <button 
                    onClick={fetchPaths} 
                    className="px-4 py-2 bg-blue-500 text-white rounded hover:bg-blue-600 transition"
                >
                    재시도
                </button>
            </div>
        );
    }

    return (
        <div className="relative w-screen h-screen">
            {/* [중요] 지도 컨테이너
                React 자식 요소를 절대 넣지 마십시오 (removeChild 에러 원인).
                로딩 창 등은 형제 요소(Sibling)로 배치해야 합니다.
            */}
            <div 
                ref={mapContainerRef} 
                className="w-full h-full"
                style={{ width: '100vw', height: '100vh' }}
            />

            {/* 로딩 인디케이터 (오버레이) */}
            {(loading || (!mapInstanceRef.current && isGoogleApiLoaded)) && (
                <div className="absolute inset-0 flex justify-center items-center bg-white bg-opacity-80 z-20">
                    <div className="text-xl font-semibold text-gray-700 animate-pulse">
                        {loading ? "여행 경로 데이터 로딩 중..." : "Google 지도 불러오는 중..."}
                    </div>
                </div>
            )}

            {/* 범례 및 상태 패널 */}
            <div className="absolute top-4 right-4 bg-white p-4 rounded-xl shadow-2xl z-10 w-64 max-h-[80vh] overflow-y-auto">
                <h3 className="text-lg font-extrabold mb-3 text-gray-800 border-b pb-2">일차별 경로</h3>
                
                <div className="space-y-2">
                    {Object.keys(pathsData).map((dayKey) => {
                        const dayIndex = parseInt(dayKey.split('_')[1], 10) - 1;
                        const color = DAY_COLORS[dayIndex % DAY_COLORS.length];
                        return (
                            <div key={dayKey} className="flex items-center text-sm">
                                <span 
                                    style={{ backgroundColor: color }} 
                                    className="w-4 h-4 rounded-full mr-3 shadow-sm"
                                ></span>
                                <span className="font-medium text-gray-700">Day {dayIndex + 1}</span>
                            </div>
                        );
                    })}
                </div>
                
                {/* 데이터가 없을 때 메시지 */}
                {!loading && Object.keys(pathsData).length === 0 && (
                    <div className="mt-4 pt-2 border-t border-gray-100">
                        {authMessage ? (
                            <div className="text-sm text-center space-y-2">
                                <p className="text-red-500">{authMessage}</p>
                                <button 
                                    onClick={() => navigate('/login')} 
                                    className="w-full px-3 py-1.5 bg-indigo-600 text-white text-xs rounded hover:bg-indigo-700 transition"
                                >
                                    로그인하기
                                </button>
                            </div>
                        ) : (
                            <p className="text-sm text-gray-500 text-center">표시할 경로 데이터가 없습니다.</p>
                        )}
                    </div>
                )}
            </div>
        </div>
    );
}