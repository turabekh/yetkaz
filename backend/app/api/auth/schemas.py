from pydantic import BaseModel, Field


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class ImpersonatorOut(BaseModel):
    id: str
    username: str


class MeOut(BaseModel):
    id: str
    store_id: str
    username: str
    roles: list[str]
    locale: str
    impersonator: ImpersonatorOut | None = None
