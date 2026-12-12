from fastapi import APIRouter, Depends, HTTPException, status

from app.schemas.auth import (
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
    SendRegisterOtpRequest,
)
from app.services.auth_service import (
    authenticate_user,
    create_access_token,
    create_user,
    get_current_user,
    get_user_by_email,
    update_user_password,
    validate_registration_fields,
)
from app.services.email_service import send_otp_email
from app.services.otp_service import generate_and_store_otp, verify_otp

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/send-register-otp")
async def send_register_otp(payload: SendRegisterOtpRequest):
    """Validate registration details and send a mandatory 6-digit verification OTP via Brevo."""
    try:
        clean_name, clean_email = validate_registration_fields(
            payload.name, payload.email, payload.password
        )
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err))

    if get_user_by_email(clean_email):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    try:
        otp_code = generate_and_store_otp(clean_email, purpose="register")
        send_otp_email(clean_email, otp_code, purpose="register", recipient_name=clean_name)
    except RuntimeError as email_err:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(email_err),
        )

    return {"status": "otp_sent", "message": "Verification OTP sent to your email."}


@router.post("/register")
async def register(payload: RegisterRequest):
    """Verify the mandatory email OTP, create a new user account, and return a JWT token."""
    try:
        clean_name, clean_email = validate_registration_fields(
            payload.name, payload.email, payload.password
        )
        if not verify_otp(clean_email, "register", payload.otp):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid or expired verification OTP.",
            )
        user = create_user(clean_name, clean_email, payload.password)
    except HTTPException:
        raise
    except ValueError as err:
        msg = str(err)
        code = status.HTTP_409_CONFLICT if "already exists" in msg.lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=msg)

    return {"access_token": create_access_token(user), "token_type": "bearer", "user": user}


@router.post("/forgot-password")
async def forgot_password(payload: ForgotPasswordRequest):
    """Send a mandatory 6-digit password reset OTP to an existing user's email via Brevo."""
    user = get_user_by_email(payload.email)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No account found with this email address.",
        )

    try:
        otp_code = generate_and_store_otp(user["email"], purpose="reset")
        send_otp_email(user["email"], otp_code, purpose="reset", recipient_name=user["name"])
    except RuntimeError as email_err:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(email_err),
        )

    return {"status": "otp_sent", "message": "Password reset OTP sent to your email."}


@router.post("/reset-password")
async def reset_password(payload: ResetPasswordRequest):
    """Verify the password reset OTP and update the user's password."""
    clean_email = (payload.email or "").strip().lower()
    if not clean_email or not payload.new_password or len(payload.new_password) < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be at least 8 characters.",
        )

    try:
        if not verify_otp(clean_email, "reset", payload.otp):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid or expired reset OTP.",
            )
        update_user_password(clean_email, payload.new_password)
    except HTTPException:
        raise
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err))

    return {"status": "success", "message": "Password updated successfully. Please sign in."}


@router.post("/login")
async def login(payload: LoginRequest):
    """Authenticate an existing user and return a JWT access token."""
    user = authenticate_user(payload.email, payload.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    return {"access_token": create_access_token(user), "token_type": "bearer", "user": user}


@router.post("/guest")
async def guest_login():
    """Issue a temporary guest access token."""
    guest_user = {"id": "guest", "name": "Guest", "email": "", "is_guest": True}
    return {"access_token": create_access_token(guest_user), "token_type": "bearer", "user": guest_user}


@router.get("/me")
async def get_me(current_user: dict = Depends(get_current_user)):
    """Return the currently authenticated user profile."""
    return {"user": current_user}
