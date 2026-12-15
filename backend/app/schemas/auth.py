"""Pydantic v2 schemas for authentication, user profiles, and role-based access control."""

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field


# Only these three roles are permitted in the application.
UserRole = Literal["Doctor", "Receptionist", "Admin"]


class UserBase(BaseModel):
    """Common fields shared by user creation and public user profiles."""

    email: EmailStr
    full_name: str = Field(..., min_length=1, max_length=255)
    role: UserRole = Field(
        default="Doctor",
        description="Permitted roles: Doctor, Receptionist, or Admin.",
    )
    department: str = Field(
        default="General Medicine",
        min_length=1,
        max_length=100,
        description="Staff department. Defaults to General Medicine.",
    )


class UserCreate(UserBase):
    """Request body used by an administrator to create a staff account."""

    password: str = Field(..., min_length=6, max_length=128)


class UserLogin(BaseModel):
    """Credentials submitted when a user logs in."""

    email: EmailStr
    password: str


class UserResponse(UserBase):
    """Public user profile returned by authentication endpoints."""

    user_id: str = Field(
        ...,
        description="Unique identifier assigned to the user account.",
    )
    is_active: bool = True
    created_at: str

    model_config = ConfigDict(from_attributes=True)


class Token(BaseModel):
    """Bearer access token and authenticated user's public profile."""

    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class TokenData(BaseModel):
    """Claims extracted from an access token."""

    email: Optional[str] = None
    role: Optional[UserRole] = None
    user_id: Optional[str] = None
