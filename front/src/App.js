import './App.css';
import { BrowserRouter as Router, Route, Routes } from 'react-router-dom';
import React, { useState } from 'react';
import Basic from "./JSComponent/Basic";
import Airport from "./JSComponent/Airport"
import Hotel from "./JSComponent/Hotel"; 
import Place from "./JSComponent/Place";
import Restaurant from "./JSComponent/Restaurant";
import Distance from "./JSComponent/Distance";
import Gene from "./JSComponent/Gene";
import Login from "./JSComponent/Login";
import Signup from "./JSComponent/Signup";
import Home from "./JSComponent/Home";
import ViewSchedules from './JSComponent/ViewSchedules';
import HotelBooking from "./JSComponent/HotelBooking";
import Map from "./JSComponent/Map";

function App() {

  return (
    <Router>
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/my-schedules" element={<ViewSchedules />} />
        <Route path="/signup" element={<Signup />} />
        <Route path="/login" element={<Login />} />
        <Route path="/create-event" element={<Airport />} />
        <Route path="/basic" element={<Basic />} />
        <Route path="/hotel" element={<Hotel />} />
        <Route path="/place" element={<Place />} />
        <Route path="/restaurant" element={<Restaurant />} />
        <Route path="/distance" element={<Distance />} />
        <Route path="/gene" element={<Gene />} />
        <Route path="/hotel-booking/:hotelId/:offerId" element={<HotelBooking />} />
        <Route path="/map" element={<Map />} /> {/* setAddress props 제거 */}
      </Routes>
    </Router>
  );
}

export default App;