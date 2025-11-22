import { useState } from "react";
import axios from "axios";
import { useNavigate } from "react-router-dom";
import '../CSSComponent/Signup.css';

export default function Signup() {
    const [username, setUsername] = useState("");
    const [password, setPassword] = useState("");
    const [confirmPassword, setConfirmPassword] = useState("");
    const [message, setMessage] = useState("");
    const [isError, setIsError] = useState(false);

    const navigate = useNavigate();

    const onSubmit = async (e) => {
        e.preventDefault();

        if (password !== confirmPassword) {
            setMessage("비밀번호가 일치하지 않습니다.");
            setIsError(true);
            return;
        }

        try {
            const res = await axios.post("http://localhost:8000/auth/signup", { username, password });
            setMessage(res.data.message);
            setIsError(false);

            setUsername("");
            setPassword("");
            setConfirmPassword("");

            // 성공 시 로그인 페이지로 이동하여 다시 로그인하도록 유도
            alert("회원가입이 완료되었습니다. 로그인 페이지로 이동합니다.");
            navigate("/login");

        } catch (error) {
            setMessage(error.response?.data?.detail || "회원가입 실패");
            setIsError(true);
        }
    };

    return (
        <div className="signup-container">
            <div className="signup-box">
                <h2>회원가입</h2>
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
                    <input
                        type="password"
                        placeholder="비밀번호 확인"
                        value={confirmPassword}
                        onChange={(e) => setConfirmPassword(e.target.value)}
                        required
                    />
                    <button type="submit" className="signup-btn">회원가입</button>
                </form>
                {message && (
                    <p className={`signup-message ${isError ? 'error' : 'success'}`}>
                        {message}
                    </p>
                )}
            </div>
        </div>
    );
}
