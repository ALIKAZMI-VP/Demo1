from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


class TenantCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    slug: str = Field(pattern=r"^[a-z0-9-]+$", min_length=2, max_length=100)
    country_code: str = Field(pattern=r"^[A-Z]{2}$")
    currency_code: str = Field(pattern=r"^[A-Z]{3}$")
    timezone_id: str = Field(min_length=2, max_length=100)
    owner_email: EmailStr
    owner_name: str = Field(min_length=2, max_length=200)
    owner_password: str = Field(min_length=12, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    tenant_slug: str


class AdminLogin(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserResponse(BaseModel):
    id: UUID
    email: str
    full_name: str
    tenant_id: UUID

    model_config = {"from_attributes": True}


class GlobalConfigResponse(BaseModel):
    country_code: str
    currency_code: str
    timezone_id: str


class SessionResponse(BaseModel):
    user_name: str
    email: str
    salon_name: str
    slug: str
    roles: list[str]
    permissions: list[str]
    country_code: str
    currency_code: str
    currency_decimals: int
    timezone_id: str
    staff_id: UUID | None  # the staff member this login belongs to
    whatsapp: bool
