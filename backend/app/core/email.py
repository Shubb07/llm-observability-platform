"""Transactional email via Resend's REST API.

httpx is already a dependency (used for alert webhooks), so this calls
Resend's HTTP API directly rather than pulling in its SDK as a new one.
"""

import httpx

from app.core.config import settings

RESEND_API_URL = "https://api.resend.com/emails"


def send_password_reset_email(to_email: str, reset_link: str) -> None:
    # No key configured means "don't send" (see config.py's resend_api_key
    # docstring), not an error - forgot-password still responds normally,
    # it just has no email to show for it in local/test environments.
    if not settings.resend_api_key:
        return

    try:
        httpx.post(
            RESEND_API_URL,
            headers={"Authorization": f"Bearer {settings.resend_api_key}"},
            json={
                "from": settings.resend_from_email,
                "to": [to_email],
                "subject": "Reset your password",
                "html": (
                    f"<p>Click the link below to reset your password. "
                    f"This link expires in 30 minutes.</p>"
                    f'<p><a href="{reset_link}">{reset_link}</a></p>'
                    f"<p>If you didn't request this, you can ignore this email.</p>"
                ),
            },
            timeout=10.0,
        ).raise_for_status()
    except httpx.HTTPError:
        # Resend being down/unreachable must never surface as a 500 on
        # forgot-password - same "never let one failure take down the
        # request" principle the alert webhook delivery already follows.
        # The reset token is already stored either way; the user just
        # doesn't get an email this time and can try again.
        pass
