import logging
import os
import smtplib
from email.message import EmailMessage

logger = logging.getLogger("mailer")


def send_password_reset_email(to_email: str, recipient_name: str, reset_link: str) -> bool:
    """
    Sends a password reset email using standard library smtplib.
    If SMTP_HOST is not configured, logs the reset link for development convenience.
    """
    smtp_host = os.getenv("SMTP_HOST", "").strip()
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_password = os.getenv("SMTP_PASSWORD", "").strip()
    smtp_from = os.getenv("SMTP_FROM", smtp_user or "BidTitans <noreply@bidtitans.com>").strip()
    smtp_tls = os.getenv("SMTP_TLS", "true").lower() in ("true", "1", "yes")

    if not smtp_host:
        print("\n" + "=" * 65)
        print(" [DEVELOPMENT / SMTP NOT CONFIGURED] PASSWORD RESET LINK:")
        print(f" To: {recipient_name} <{to_email}>")
        print(f" Link: {reset_link}")
        print("=" * 65 + "\n")
        logger.warning(
            "SMTP_HOST not set. Printed reset link to terminal for %s: %s",
            to_email,
            reset_link,
        )
        return True

    msg = EmailMessage()
    msg["Subject"] = "Reset Your BidTitans Password"
    msg["From"] = smtp_from
    msg["To"] = to_email

    # Plain text version
    msg.set_content(
        f"Hello {recipient_name},\n\n"
        f"You requested to reset your password for BidTitans.\n\n"
        f"Please click or copy the link below to set a new password:\n"
        f"{reset_link}\n\n"
        f"This link is valid for 30 minutes. If you did not request this, you can safely ignore this email.\n\n"
        f"Best regards,\nThe BidTitans Team"
    )

    # HTML version
    msg.add_alternative(
        f"""\
<!DOCTYPE html>
<html>
<body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background-color: #F3F5F9; margin: 0; padding: 40px 20px;">
  <div style="max-width: 520px; margin: 0 auto; background: #ffffff; border-radius: 12px; border: 1px solid #E3E6EC; padding: 36px; box-shadow: 0 4px 6px -1px rgba(0,0,0,0.05);">
    <div style="margin-bottom: 24px;">
      <span style="background: #111827; color: #ffffff; padding: 6px 12px; border-radius: 6px; font-size: 13px; font-weight: bold; letter-spacing: 0.1em;">BIDTITANS</span>
    </div>
    <h2 style="color: #111827; margin: 0 0 12px; font-size: 22px;">Reset your password</h2>
    <p style="color: #4B5565; line-height: 1.6; margin: 0 0 24px; font-size: 15px;">
      Hello <strong>{recipient_name}</strong>,<br>
      We received a request to reset the password for your BidTitans account. Click the button below to choose a new password.
    </p>
    <div style="text-align: center; margin: 30px 0;">
      <a href="{reset_link}" style="background-color: #111827; color: #ffffff; text-decoration: none; padding: 14px 28px; border-radius: 8px; font-weight: 600; font-size: 15px; display: inline-block;">Reset Password</a>
    </div>
    <p style="color: #6B7280; font-size: 13px; line-height: 1.5; margin: 24px 0 0;">
      Or copy and paste this URL into your browser:<br>
      <a href="{reset_link}" style="color: #2F5BEA; word-break: break-all;">{reset_link}</a>
    </p>
    <hr style="border: none; border-top: 1px solid #E3E6EC; margin: 28px 0;">
    <p style="color: #9CA3AF; font-size: 12px; margin: 0;">
      This reset link will expire in 30 minutes. If you did not request a password reset, you can safely ignore this email.
    </p>
  </div>
</body>
</html>
""",
        subtype="html",
    )

    try:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
            if smtp_tls:
                server.starttls()
            if smtp_user and smtp_password:
                server.login(smtp_user, smtp_password)
            server.send_message(msg)
        return True
    except Exception as exc:
        logger.error("Failed to send password reset email via SMTP: %s", exc)
        print(f"Error sending email via SMTP: {exc}")
        return False
