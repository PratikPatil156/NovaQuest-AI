import os
import requests

BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"


def send_otp_email(to_email: str, otp_code: str, purpose: str = "register", recipient_name: str = "") -> None:
    """Send a 6-digit verification or password-reset OTP email via Brevo REST API."""
    api_key = (os.getenv("BREVO_API_KEY") or "").strip()
    sender_email = (os.getenv("BREVO_SENDER_EMAIL") or "").strip()
    sender_name = (os.getenv("BREVO_SENDER_NAME") or "NovaQuest AI").strip()

    if not api_key or not sender_email:
        raise RuntimeError(
            "Email service is not configured. Please set BREVO_API_KEY and BREVO_SENDER_EMAIL."
        )

    is_reset = purpose == "reset"
    subject = "Reset your NovaQuest AI password" if is_reset else "Verify your NovaQuest AI account"
    heading = "Password Reset Code" if is_reset else "Verify Your Email"
    greeting = f"Hi {recipient_name}," if recipient_name else "Hi,"
    action_text = (
        "Use the following 6-digit code to reset your NovaQuest AI password."
        if is_reset
        else "Use the following 6-digit verification code to complete your NovaQuest AI registration."
    )

    html_content = f"""
    <div style="font-family: Arial, sans-serif; max-width: 480px; margin: 0 auto; padding: 24px; background: #0d121d; color: #f1f5f9; border-radius: 12px; border: 1px solid #1e293b;">
      <h2 style="margin: 0 0 12px 0; color: #14f1a2;">NovaQuest AI</h2>
      <h3 style="margin: 0 0 12px 0; color: #ffffff;">{heading}</h3>
      <p style="color: #cbd5e1; line-height: 1.5;">{greeting}</p>
      <p style="color: #cbd5e1; line-height: 1.5;">{action_text}</p>
      <div style="margin: 24px 0; padding: 16px; text-align: center; background: #07090e; border: 1px solid #14f1a2; border-radius: 10px; font-size: 28px; font-weight: bold; letter-spacing: 8px; color: #14f1a2;">
        {otp_code}
      </div>
      <p style="color: #94a3b8; font-size: 13px;">This code expires in 10 minutes. If you did not request this, you can safely ignore this email.</p>
    </div>
    """

    text_content = f"{greeting}\n\n{action_text}\n\nOTP Code: {otp_code}\n\nThis code expires in 10 minutes."

    payload = {
        "sender": {"name": sender_name, "email": sender_email},
        "to": [{"email": to_email, "name": recipient_name or to_email}],
        "subject": subject,
        "htmlContent": html_content,
        "textContent": text_content,
    }

    response = requests.post(
        BREVO_API_URL,
        headers={
            "accept": "application/json",
            "api-key": api_key,
            "content-type": "application/json",
        },
        json=payload,
        timeout=15,
    )
    if response.status_code >= 400:
        raise RuntimeError(f"Failed to send email via Brevo (status {response.status_code}).")
