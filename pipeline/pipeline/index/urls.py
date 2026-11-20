"""Source identity: a Source is its normalised URL (ADR 0002)."""

import uuid
from urllib.parse import unquote, urlsplit, urlunsplit

# Query parameters that only say how a reader arrived, never which page it is.
TRACKING_PARAMS = frozenset(
    {
        "fbclid",
        "gclid",
        "dclid",
        "msclkid",
        "yclid",
        "igshid",
        "mc_cid",
        "mc_eid",
        "_ga",
    }
)


def _is_tracking(name: str) -> bool:
    return name.lower().startswith("utm_") or name.lower() in TRACKING_PARAMS


def normalise_url(url: str) -> str:
    """Lowercase scheme and host, no tracking parameters, no fragment, no trailing slash.

    The path and the remaining query keep their case and order, because servers
    may treat them as case-sensitive.
    """
    parts = urlsplit(url.strip())
    # Filter the raw `name=value` pairs, so the ones kept stay byte-for-byte.
    query = "&".join(
        pair
        for pair in parts.query.split("&")
        if pair and not _is_tracking(unquote(pair.partition("=")[0]))
    )
    return urlunsplit(
        (
            parts.scheme.lower(),
            parts.netloc.lower(),
            parts.path.rstrip("/"),
            query,
            "",
        )
    )


def source_id_for(url: str) -> str:
    """A stable id from the normalised URL, so the same page always has the same id."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, url))
