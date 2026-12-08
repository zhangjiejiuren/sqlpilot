

from pydantic import BaseModel, ConfigDict, Field


class RegisterIn(BaseModel):

    username: str=Field(min_length=3,max_length=32)
    password: str=Field(min_length=6)


class LoginIn(BaseModel):

    username: str=Field(min_length=3,max_length=32)
    password: str=Field(min_length=6)


class UserOut(BaseModel):

    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    role: str
    


class TokenOut(BaseModel):

    access_token: str
    token_type: str="bearer"
    user: UserOut


class ChatIn(BaseModel):


    question: str = Field(min_length=1, max_length=500)
    session_id: str = Field(min_length=1, max_length=36)