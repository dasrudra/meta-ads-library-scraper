"""
Facebook Page URL and slug resolver.

The Meta Ads Library API searches page-specific ads by Facebook Page ID.
This module converts user input such as a page URL, page slug, or numeric
page ID into a clean PageInfo object.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import requests
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from meta_ads_scraper.config import Settings, get_settings


class PageResolutionError(RuntimeError):
    """Raised when a Facebook Page cannot be resolved."""


class TemporaryPageResolutionError(PageResolutionError):
    """Raised for temporary errors that are safe to retry."""


@dataclass(frozen=True)
class PageInfo:
    """
    Resolved Facebook Page information.

    page_id:
        Numeric Facebook Page ID.

    page_name:
        Human-readable page name, when available.

    page_url:
        Facebook Page URL, when available.

    source:
        How we resolved the page. Useful for debugging.
    """

    page_id: str
    page_name: str = ""
    page_url: str = ""
    source: str = ""


def _looks_like_facebook_url(value: str) -> bool:
    """
    Check whether a value looks like a Facebook URL.
    """

    lowered = value.lower().strip()

    return (
        lowered.startswith("http://")
        or lowered.startswith("https://")
        or lowered.startswith("www.facebook.com")
        or lowered.startswith("facebook.com")
        or "facebook.com/" in lowered
    )


def _normalize_url(value: str) -> str:
    """
    Ensure a Facebook URL has a scheme so urlparse can read it correctly.
    """

    cleaned = value.strip()

    if cleaned.startswith("www."):
        return f"https://{cleaned}"

    if cleaned.startswith("facebook.com"):
        return f"https://{cleaned}"

    if "facebook.com/" in cleaned and not cleaned.startswith(("http://", "https://")):
        return f"https://{cleaned}"

    return cleaned


def _extract_from_ad_library_url(query_params: dict[str, list[str]]) -> str | None:
    """
    Extract a page ID from a Meta Ad Library URL if present.

    Example:
        https://www.facebook.com/ads/library/?view_all_page_id=123
    """

    page_id_values = query_params.get("view_all_page_id")

    if page_id_values and page_id_values[0].strip():
        return page_id_values[0].strip()

    return None


def _extract_from_profile_url(path: str, query_params: dict[str, list[str]]) -> str | None:
    """
    Extract a page ID from profile.php style URLs.

    Example:
        https://www.facebook.com/profile.php?id=123
    """

    if path.strip("/").lower() != "profile.php":
        return None

    id_values = query_params.get("id")

    if id_values and id_values[0].strip():
        return id_values[0].strip()

    return None


def _extract_from_path_segments(path: str) -> str | None:
    """
    Extract either a numeric page ID or slug from a Facebook URL path.

    Examples:
        /nike                  -> nike
        /pages/Nike/12345      -> 12345
        /people/Page/12345     -> 12345
    """

    segments = [
        unquote(segment).strip()
        for segment in path.split("/")
        if unquote(segment).strip()
    ]

    if not segments:
        return None

    # Many Facebook page URLs end with a numeric page ID.
    # If any segment is numeric, the last numeric segment is likely the page ID.
    for segment in reversed(segments):
        if segment.isdigit():
            return segment

    ignored_segments = {
        "ads",
        "business",
        "events",
        "groups",
        "marketplace",
        "pages",
        "people",
        "pg",
        "plugins",
        "profile.php",
        "reel",
        "stories",
        "watch",
    }

    for segment in segments:
        cleaned_segment = segment.strip()

        if cleaned_segment.lower() not in ignored_segments:
            return cleaned_segment

    return None


def extract_page_identifier(value: str) -> str:
    """
    Extract a useful page identifier from a slug, numeric ID, or Facebook URL.

    This function does not call the Meta API. It only parses the user's input.

    Args:
        value:
            Page slug, page ID, or Facebook Page URL.

    Returns:
        A page ID if one can be found, otherwise a page slug.

    Raises:
        PageResolutionError:
            If the value is empty or cannot be parsed.
    """

    cleaned = value.strip().strip("/").removeprefix("@")

    if not cleaned:
        raise PageResolutionError("Page value cannot be empty.")

    # Direct numeric page ID.
    if cleaned.isdigit():
        return cleaned

    # Plain slug.
    if not _looks_like_facebook_url(cleaned):
        return cleaned

    normalized_url = _normalize_url(cleaned)
    parsed = urlparse(normalized_url)
    query_params = parse_qs(parsed.query)

    ad_library_page_id = _extract_from_ad_library_url(query_params)

    if ad_library_page_id:
        return ad_library_page_id

    profile_page_id = _extract_from_profile_url(parsed.path, query_params)

    if profile_page_id:
        return profile_page_id

    path_identifier = _extract_from_path_segments(parsed.path)

    if path_identifier:
        return path_identifier

    raise PageResolutionError(f"Could not extract a page identifier from: {value}")


def _raise_for_graph_error(payload: dict[str, Any]) -> None:
    """
    Raise a helpful error if Meta returns a Graph API error payload.
    """

    error = payload.get("error")

    if not error:
        return

    message = error.get("message", "Unknown Graph API error")
    code = error.get("code")
    error_type = error.get("type")
    is_transient = error.get("is_transient", False)

    details = f"{message}"

    if error_type or code:
        details += f" [type={error_type}, code={code}]"

    if is_transient:
        raise TemporaryPageResolutionError(details)

    raise PageResolutionError(details)


@retry(
    retry=retry_if_exception_type(
        (
            requests.RequestException,
            TemporaryPageResolutionError,
        )
    ),
    wait=wait_exponential(multiplier=1, min=1, max=8),
    stop=stop_after_attempt(3),
    reraise=True,
)
def _fetch_page_info(identifier: str, settings: Settings) -> PageInfo:
    """
    Resolve a page slug through the Meta Graph API.

    Numeric IDs do not need this lookup, but slugs usually do.
    """

    url = f"{settings.graph_endpoint}/{identifier}"

    params = {
        "fields": "id,name,link",
        "access_token": settings.access_token,
    }

    try:
        response = requests.get(url, params=params, timeout=30)
    except requests.RequestException:
        raise

    if response.status_code == 429 or response.status_code >= 500:
        raise TemporaryPageResolutionError(
            f"Temporary Meta API error while resolving page: HTTP {response.status_code}"
        )

    try:
        payload = response.json()
    except ValueError as exc:
        raise PageResolutionError("Meta returned a non-JSON response.") from exc

    _raise_for_graph_error(payload)

    page_id = str(payload.get("id", "")).strip()

    if not page_id:
        raise PageResolutionError(
            f"Could not resolve page identifier '{identifier}' to a Page ID."
        )

    return PageInfo(
        page_id=page_id,
        page_name=str(payload.get("name", "")).strip(),
        page_url=str(payload.get("link", "")).strip(),
        source="graph_api",
    )


def resolve_page(value: str, settings: Settings | None = None) -> PageInfo:
    """
    Resolve a page URL, page slug, or page ID into PageInfo.

    Args:
        value:
            Facebook page URL, page slug, or numeric page ID.

        settings:
            Optional Settings object. If not provided, settings are loaded
            from the .env file.

    Returns:
        PageInfo containing the numeric page ID.
    """

    identifier = extract_page_identifier(value)

    # If the user already provided a numeric Page ID or a URL containing one,
    # we can use it directly for search_page_ids.
    if identifier.isdigit():
        return PageInfo(
            page_id=identifier,
            source="input",
        )

    active_settings = settings or get_settings()

    return _fetch_page_info(identifier=identifier, settings=active_settings)