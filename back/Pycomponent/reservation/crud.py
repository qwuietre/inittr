from sqlalchemy.orm import Session
from . import models
from datetime import date


# 예약 대기 상태 생성
def create_pending_booking(db: Session, user_id: str, merchant_uid: str, hotel_info: dict, amount: float):

    db_booking = models.HotelBooking(
        user_id=user_id,
        booking_id=merchant_uid,
        hotel_name=hotel_info.get("name"),
        city_name=hotel_info.get("cityName"),
        check_in_date=date.fromisoformat(hotel_info.get("checkInDate")),
        check_out_date=date.fromisoformat(hotel_info.get("checkOutDate")),
        total_price=amount,
        currency=hotel_info.get("currency", "KRW"),
        status="PENDING"
    )

    db.add(db_booking)
    db.commit()
    db.refresh(db_booking)
    return db_booking

# 주문 번호로 예약 조회
def get_booking_by_merchant_uid(db: Session, merchant_uid: str):
    return db.query(models.HotelBooking).filter(models.HotelBooking.booking_id == merchant_uid).first()

# 예약 완료 상태 변경
def update_booking_as_completed(db: Session, merchant_uid: str, imp_uid: str):

    db_booking = get_booking_by_merchant_uid(db, merchant_uid)
    
    if db_booking:
        db_booking.status = "COMPLETED"
        db_booking.provider_confirmation_id = imp_uid
        db.commit()
        db.refresh(db_booking)
    
    return db_booking