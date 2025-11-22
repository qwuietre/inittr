from sqlalchemy import Column, Integer, String, Float, Date, ForeignKey
from .database import Base

class HotelBooking(Base):
    __tablename__ = "hotel_bookings"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), index=True)
    booking_id = Column(String(50), unique=True, index=True)
    provider_confirmation_id = Column(String(50))
    status = Column(String(50), nullable=False, default="PENDING")

    hotel_name = Column(String(255))
    city_name = Column(String(100))
    check_in_date = Column(Date)
    check_out_date = Column(Date)
    total_price = Column(Float)
    currency = Column(String(10))