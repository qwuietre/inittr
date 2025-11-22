import { useState, useEffect } from "react";
import { useNavigate } from "react-router-dom";
import '../CSSComponent/Home.css';

export default function Home() {
  const navigate = useNavigate();
  const [isLoggedIn, setIsLoggedIn] = useState(false);

  useEffect(() => {
    const token = sessionStorage.getItem("access_token");
    if (token) {
      setIsLoggedIn(true);
    } else {
      setIsLoggedIn(false);
    }
    const handleStorageChange = () => {
      const updatedToken = sessionStorage.getItem("access_token");
      setIsLoggedIn(!!updatedToken);
    };
    window.addEventListener('storage', handleStorageChange);

    return () => {
      window.removeEventListener('storage', handleStorageChange);
    };
  }, []);

  const handleLogout = () => {
    sessionStorage.removeItem("access_token");
    setIsLoggedIn(false);
    navigate("/");
  };

  return (
    <div className="home-container">
      <div className="home-box">
        <h1>환영합니다!</h1>
        <div className="home-buttons">
          {!isLoggedIn ? (
            <>
              <button className="home-btn home-btn-primary" onClick={() => navigate("/Login")}>로그인</button>
              <button className="home-btn home-btn-secondary" onClick={() => navigate("/Signup")}>회원가입</button>
            </>
          ) : (
            <>
              <button className="home-btn home-btn-primary" onClick={() => navigate("/create-event")}>일정 생성</button>
              <button className="home-btn home-btn-secondary" onClick={() => navigate("/my-schedules")}>내 일정 보기</button>
              <button className="home-btn home-btn-secondary" onClick={handleLogout}>로그아웃</button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}