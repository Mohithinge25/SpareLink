from pydantic import BaseModel, ConfigDict, Field, EmailStr, field_validator

class RegisterIn(BaseModel):
    name: str; contact_person: str; email: EmailStr; password: str = Field(min_length=8); phone: str = ""
    organization_type: str; industry_category: str = Field(min_length=2, max_length=120); address: str = ""; city: str = "Nagpur"; industrial_area: str = ""
    gstin: str | None = None; business_registration: str = ""
    latitude: float = 21.1458; longitude: float = 79.0882
    @field_validator("gstin")
    @classmethod
    def normalize_gstin(cls, value):
        if value is None or not value.strip(): return None
        value=value.strip().upper()
        if len(value)!=15: raise ValueError("GSTIN must contain 15 characters")
        return value
class LoginIn(BaseModel): email: EmailStr; password: str
class InventoryIn(BaseModel):
    name: str; category: str; manufacturer: str = ""; part_number: str = ""; description: str = ""; specifications: str = ""
    quantity: int = Field(ge=0); unit: str = "piece"; condition: str = "New"; price: float = Field(ge=0); location: str = ""; image_url: str = ""; available: bool = True
class RequestIn(BaseModel):
    required_part: str; quantity: int = Field(gt=0); specifications: str = ""; urgency: str = "Normal"; max_budget: float | None = None; delivery_date: str = ""; description: str = ""; inventory_id: int | None = None; supplier_id: int | None = None
class StatusIn(BaseModel): status: str
class ChatIn(BaseModel): message: str
class VerificationReviewIn(BaseModel): status: str; notes: str = ""
class InventoryReportIn(BaseModel): reason: str = Field(min_length=5, max_length=1000)
class InventoryReportReviewIn(BaseModel): action: str; notes: str = ""
class IndustrialAreaIn(BaseModel): name: str = Field(min_length=2, max_length=120); city: str = "Nagpur"; latitude: float | None = None; longitude: float | None = None
