from pydantic import BaseModel, Field
from typing import List, Optional
from datetime import date

class Name(BaseModel):
    firstName: str
    lastName: str

class Contact(BaseModel):
    phone: str
    email: str

class Guest(BaseModel):
    id: Optional[str] = None
    name: Name
    contact: Contact

class Card(BaseModel):
    vendorCode: str = Field(..., description="카드사 코드 (예: VI for Visa, CA for MasterCard)")
    cardNumber: str = Field(..., description="카드 번호")
    expiryDate: str = Field(..., description="만료일 (YYYY-MM 형식)")

class Payment(BaseModel):
    method: str = Field(default="creditCard", description="결제 수단")
    card: Card

class HotelBookingRequest(BaseModel):
    hotelId: str
    offerId: str
    guests: List[Guest]
    payment: Payment

class HotelBookingResponse(BaseModel):
    status: str = "success"
    booking_id: str
    provider_confirmation_id: Optional[str] = None
    message: str = "호텔 예약이 성공적으로 완료되었습니다."
