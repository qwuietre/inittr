import { useState } from "react";
import axios from "axios";
import { useNavigate } from "react-router-dom";
import '../CSSComponent/Signup.css';

export default function Login() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [message, setMessage] = useState("");
  const [token, setToken] = useState("");
  const [isError, setIsError] = useState(false);

  const navigate = useNavigate();

  const onSubmit = async (e) => {
    e.preventDefault();
    try {
      const params = new URLSearchParams();
      params.append("username", username);
      params.append("password", password);

      const res = await axios.post("http://localhost:8000/auth/login", params);
      setToken(res.data.access_token);
      setMessage("로그인 성공!");
      setIsError(false);
      sessionStorage.setItem("access_token", res.data.access_token);

      // 성공 시 입력 필드 초기화
      setUsername("");
      setPassword("");

      navigate("/");

    } catch (error) {
      setMessage(error.response?.data?.detail || "로그인 실패");
      setIsError(true);
    }
  };

  return (
    <div className="signup-container">
      <div className="signup-box">
        <h2>로그인</h2>
        <form onSubmit={onSubmit}>
          <input
            placeholder="아이디"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            required
            type="text"
          />
          <input
            type="password"
            placeholder="비밀번호"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
          <button type="submit" className="signup-btn">로그인</button>
        </form>
        {message && (
          <p className={`signup-message ${isError ? 'error' : 'success'}`}>
            {message}
          </p>
        )}
        {token && (
          <p>
            **Access Token:** {token.substring(0, 20)}...
          </p>
        )}
      </div>
    </div>
  );
}