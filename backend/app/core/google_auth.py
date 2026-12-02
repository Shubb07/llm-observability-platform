"""Verifies Google Identity Services ID tokens via Google's tokeninfo
endpoint, rather than fetching Google's JWKS and checking the JWT signature
locally. Same simplicity tradeoff as the in-memory rate limiter and the
pure-Python percentiles elsewhere in this codebase: Google's own docs call
tokeninfo fine for low-volume use but not recommended for high-QPS
production, which this project's scale doesn't need to plan for.
"""

import httpx

from app.core.config import settings

GOOGLE_TOKENINFO_URL = "https://oauth2.googleapis.com/tokeninfo"


def verify_google_id_token(id_token: str) -> dict:
    response = httpx.get(GOOGLE_TOKENINFO_URL, params={"id_token": id_token}, timeout=10.0)
    if response.status_code != 200:
        raise ValueError("Google rejected this ID token")

    claims = response.json()
    # "aud" is the OAuth client ID the token was issued for - without this
    # check, an ID token minted for a *different* app (anyone's) would
    # verify successfully here too, since tokeninfo only confirms the token
    # is a real, unexpired Google token, not that it was issued for us.
    if claims.get("aud") != settings.google_client_id:
        raise ValueError("ID token was not issued for this app")

    return claims
