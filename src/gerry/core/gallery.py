"""Pure helpers for client galleries."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta

SLUG_BYTES = 9  # ~12 url-safe chars; 72 bits of entropy


def make_slug(nbytes: int = SLUG_BYTES) -> str:
    """Unguessable, URL-safe gallery identifier.

    Galleries are public-by-link, so the slug IS the access control. It must
    not be derived from the shoot id, which appears in internal URLs.
    """
    return secrets.token_urlsafe(nbytes)


def expiry_from_now(days: int, *, now: datetime | None = None) -> datetime | None:
    """Expiry timestamp, or None for a gallery that never expires. Pure."""
    if days <= 0:
        return None
    return (now or datetime.now(UTC)) + timedelta(days=days)


def zip_filename(title: str, *, max_length: int = 60) -> str:
    """Safe filename for the ZIP download. Pure."""
    import re
    import unicodedata

    cleaned = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    cleaned = re.sub(r"[^A-Za-z0-9]+", "-", cleaned).strip("-").lower()
    return f"{cleaned[:max_length] or 'gallery'}.zip"
