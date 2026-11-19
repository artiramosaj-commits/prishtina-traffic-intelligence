from __future__ import annotations

import hashlib
import hmac
from datetime import date


def derive_daily_contributor_token(client_token: str, secret: str, day: date) -> str:
    """Return a rotating pseudonym; never persist the client token itself."""
    if len(secret) < 32:
        raise ValueError("CONTRIBUTOR_HMAC_SECRET must contain at least 32 characters")
    message = f"contributor:{day.isoformat()}:{client_token}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def derive_trip_token(client_trip_token: str, secret: str) -> str:
    """Create a server-side trip pseudonym to correlate samples within one trip."""
    if len(secret) < 32:
        raise ValueError("CONTRIBUTOR_HMAC_SECRET must contain at least 32 characters")
    message = f"trip:{client_trip_token}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()

