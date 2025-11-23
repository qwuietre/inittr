import { useState, useEffect } from "react";
import DatePicker from "react-datepicker";
import "react-datepicker/dist/react-datepicker.css";
import "../CSSComponent/Basic.css";
import axios from 'axios';
import { useNavigate } from "react-router-dom";
import { FaHome, FaUndo } from "react-icons/fa";

const Basic = () => {
  const [startDate, setStartDate] = useState(new Date());
  const [endDate, setEndDate] = useState(new Date());
  const [schedule, setSchedule] = useState([]);
  const navigate = useNavigate();

  useEffect(() => {
    if (startDate && endDate) {
      let current = new Date(startDate);
      let dates = [];
      let adjustedEndDate = new Date(endDate);
      adjustedEndDate.setDate(adjustedEndDate.getDate() + 1);

      while (current < adjustedEndDate) {
        dates.push({ date: new Date(current), startTime: "09:00", endTime: "21:00" });
        current.setDate(current.getDate() + 1);
      }
      setSchedule(dates);
    }
  }, [startDate, endDate]);

  const handleTimeChange = (index, field, newTime) => {
    const updatedSchedule = [...schedule];
    updatedSchedule[index][field] = newTime;
    setSchedule(updatedSchedule);
  };

  const handleSaveSchedule = async () => {
    const token = sessionStorage.getItem("access_token");
    if (!token) {
        alert("로그인이 필요합니다.");
        navigate("/login");
        return;
    }

    const formattedSchedule = schedule.map((entry) => {
      const startDateTime = `${entry.date.toISOString().split("T")[0]} ${entry.startTime}`;
      const endDateTime = `${entry.date.toISOString().split("T")[0]} ${entry.endTime}`;

      return {
        startDateTime,
        endDateTime
      };
    });

    try {
      const response = await axios.post("http://127.0.0.1:8000/api/save-schedule",
        { schedules: formattedSchedule },
        {
          headers: {
            "Content-Type": "application/json",
            "Authorization": `Bearer ${token}`
          }
        }
      );

      navigate("/hotel"); 
    } catch (error) {
      alert(error.response?.data?.detail || "일정 저장 실패");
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
      navigate('/create-event');
  };

  return (
    <div className="Basic-container">
      <h1 className="Basic-main-title">스케줄 관리</h1>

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

      <div className="date-pickers-wrapper main-content-max-width">
        <div className="date-picker-container">
          <div className="title">시작 날짜 선택:</div>
          <DatePicker selected={startDate} onChange={(date) => setStartDate(date)} dateFormat="yyyy-MM-dd" />
        </div>
        <div className="date-picker-container">
          <div className="title">종료 날짜 선택:</div>
          <DatePicker selected={endDate} onChange={(date) => setEndDate(date)} dateFormat="yyyy-MM-dd" />
        </div>
      </div>

      <div className="schedule-container main-content-max-width">
        {schedule.map((entry, index) => (
          <div key={index} className="schedule-item">
            <span className="date-label">{entry.date.toISOString().split("T")[0]}</span>
            <div className="time-inputs">
              <label>시작 시간:
                <input type="time" value={entry.startTime} onChange={(e) => handleTimeChange(index, "startTime", e.target.value)} />
              </label>
              <label>종료 시간:
                <input type="time" value={entry.endTime} onChange={(e) => handleTimeChange(index, "endTime", e.target.value)} />
              </label>
            </div>
          </div>
        ))}
        <p className="schedule-bottom-hint">
            <br/>
            시작 시간: 비행기 착륙, 아침 기상 기준<br/>
            종료 시간: 비행기 이륙, 호텔 도착 기준
        </p>
      </div>
      <button className="btn" onClick={handleSaveSchedule}>일정 저장</button>
    </div>
  );
};

export default Basic;