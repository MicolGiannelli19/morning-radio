"""Source identity: a Source is its normalised URL (ADR 0002)."""

import re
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
    may treat them as case-sensitive. Text that can't be parsed as a URL, or that
    isn't valid Unicode, names no page, so it has no normalised form and gives an
    empty string.
    """
    try:
        url.encode()  # Half of a UTF-16 pair, which JSON can hold, can't be encoded.
        parts = urlsplit(url.strip())
    except ValueError:
        return ""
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


MAX_HOST_CHARS = 253
_HOST = re.compile(r"[a-z0-9_-]+(\.[a-z0-9_-]+)*")


def domain_of(url: str) -> str:
    """The site a URL opens, without `www.`, or an empty string if that isn't certain.

    International names come back in their ASCII form, so one site has one
    spelling. Python and browsers read some hosts differently (a backslash, an
    `@`, an escaped character), and a link could use that to look like another
    site, so any host that isn't a plain name gives no domain.
    """
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").removesuffix(".")
        if len(host) > MAX_HOST_CHARS or "@" in parts.netloc:
            return ""
        host = host.encode("idna").decode("ascii").lower()
    except ValueError:  # Includes UnicodeError, from a name IDNA doesn't allow.
        return ""
    return host.removeprefix("www.") if _HOST.fullmatch(host) else ""
