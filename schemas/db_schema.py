from typing import List

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class UserCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(..., min_length=6, max_length=128)

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, value: object) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Name must not be empty.")
        return value.strip()

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value


class UserLogin(BaseModel):
    username: EmailStr
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("username", mode="before")
    @classmethod
    def normalize_username(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value


class NoteCreate(BaseModel):
    id: int
    youtube_link: str
    content: str
    owner_id: str

    model_config = ConfigDict(from_attributes=True)


class NoteResponse(BaseModel):
    """Schema for returning question data"""

    id: int
    youtube_link: str
    content: str
    owner_id: int

    model_config = ConfigDict(from_attributes=True)


class UserWithNotes(BaseModel):
    """Schema for user with their saved notes"""

    id: int
    email: EmailStr
    name: str
    notes: List[NoteResponse]

    model_config = ConfigDict(from_attributes=True)
