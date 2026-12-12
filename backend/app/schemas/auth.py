from pydantic import BaseModel


class SendRegisterOtpRequest(BaseModel):
    name: str
    email: str
    password: str


class RegisterRequest(BaseModel):
    name: str
    email: str
    password: str
    otp: str


class LoginRequest(BaseModel):
    email: str
    password: str


class ForgotPasswordRequest(BaseModel):
    email: str


class ResetPasswordRequest(BaseModel):
    email: str
    otp: str
    new_password: str
