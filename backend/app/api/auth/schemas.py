from typing import Literal

from pydantic import BaseModel, Field


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class ImpersonatorOut(BaseModel):
    id: str
    username: str | None


class MeOut(BaseModel):
    id: str
    store_id: str
    username: str | None
    phone: str | None = None
    full_name: str | None = None
    roles: list[str]
    locale: str
    impersonator: ImpersonatorOut | None = None


class CustomerRegisterIn(BaseModel):
    phone: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=1, max_length=256)
    full_name: str = Field(min_length=1, max_length=200)
    locale: Literal["uz", "ru"] = "uz"


class CustomerLoginIn(BaseModel):
    phone: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=1, max_length=256)


class ProfileIn(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    locale: Literal["uz", "ru"] | None = None
