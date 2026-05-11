"""
Main API client for the Meta Ads Library scraper.

This module handles:
- request parameter building
- API calls
- retries for temporary failures
- pagination through paging.next
- normalization into AdRecord objects
"""

from __future__ import annotations

import json
from typing import Any, Iterable

import requests
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from meta_ads_scraper.config import Settings, get_settings
from meta_ads_scraper.models import AdRecord, normalize_ads


DEFAULT_FIELDS: tuple[str, ...] = (
    "id",
    "page_id",
    "page_name",
    "ad_creation_time",
    "ad_delivery_start_time",
    "ad_delivery_stop_time",
    "ad_creative_bodies",
    "ad_creative_link_captions",
    "ad_creative_link_descriptions",
    "ad_creative_link_titles",
    "ad_snapshot_url",
    "publisher_platforms",
    "currency",
    "spend",
    "impressions",
    "demographic_distribution",
    "delivery_by_region",
)

VALID_ACTIVE_STATUSES = {"ACTIVE", "INACTIVE", "ALL"}

VALID_SEARCH_TYPES = {
    "KEYWORD_UNORDERED",
    "KEYWORD_EXACT_PHRASE",
}

VALID_AD_TYPES = {
    "ALL",
    "EMPLOYMENT_ADS",
    "FINANCIAL_PRODUCTS_AND_SERVICES_ADS",
    "HOUSING_ADS",
    "POLITICAL_AND_ISSUE_ADS",
    # Kept for backwards compatibility. Meta now maps this to
    # FINANCIAL_PRODUCTS_AND_SERVICES_ADS.
    "CREDIT_ADS",
}

VALID_MEDIA_TYPES = {
    "ALL",
    "IMAGE",
    "MEME",
    "VIDEO",
    "NONE",
}


class SearchValidationError(ValueError):
    """Raised when search input is invalid before calling Meta."""


class MetaAdsAPIError(RuntimeError):
    """Raised for non-retryable Meta Ads Library API errors."""


class TemporaryMetaAdsAPIError(MetaAdsAPIError):
    """Raised for temporary Meta API errors that are safe to retry."""


def _clean_list(value: str | Iterable[str] | None) -> list[str]:
    """
    Convert a string or iterable into a clean list of strings.

    Examples:
        "US,GB" -> ["US", "GB"]
        ["US", "GB"] -> ["US", "GB"]
    """

    if value is None:
        return []

    if isinstance(value, str):
        raw_items = value.split(",")
    else:
        raw_items = list(value)

    return [str(item).strip() for item in raw_items if str(item).strip()]


def _json_array_param(value: str | Iterable[str]) -> str:
    """
    Format Graph API array parameters as a JSON array string.

    Example:
        ["US"] -> '["US"]'
    """

    return json.dumps(_clean_list(value), ensure_ascii=False)


def _validate_enum(name: str, value: str, allowed_values: set[str]) -> str:
    """
    Normalize and validate enum-style API parameters.
    """

    normalized = value.strip().upper()

    if normalized not in allowed_values:
        allowed = ", ".join(sorted(allowed_values))
        raise SearchValidationError(
            f"Invalid {name}: {value}. Allowed values: {allowed}"
        )

    return normalized


def _extract_graph_error_message(payload: dict[str, Any]) -> str:
    """
    Create a readable error message from a Meta Graph API error payload.
    """

    error = payload.get("error")

    if not isinstance(error, dict):
        return str(payload)

    message = str(error.get("message", "Unknown Meta Graph API error"))

    metadata = []

    if error.get("type"):
        metadata.append(f"type={error['type']}")

    if error.get("code") is not None:
        metadata.append(f"code={error['code']}")

    if error.get("error_subcode") is not None:
        metadata.append(f"subcode={error['error_subcode']}")

    if metadata:
        return f"{message} [{', '.join(metadata)}]"

    return message


class MetaAdsClient:
    """
    Client for the Meta Ads Library API.
    """

    def __init__(
        self,
        settings: Settings | None = None,
        session: requests.Session | None = None,
        timeout: int = 30,
    ) -> None:
        """
        Create the API client.

        Args:
            settings:
                Optional Settings object. If omitted, settings are loaded
                from the .env file.

            session:
                Optional requests session, useful for testing.

            timeout:
                HTTP timeout in seconds.
        """

        self.settings = settings or get_settings()
        self.session = session or requests.Session()
        self.timeout = timeout

    def build_params(
        self,
        *,
        keyword: str | None = None,
        page_ids: str | Iterable[str] | None = None,
        country: str | Iterable[str] = "US",
        ad_type: str = "ALL",
        active_status: str = "ALL",
        search_type: str = "KEYWORD_UNORDERED",
        page_size: int = 100,
        fields: str | Iterable[str] | None = None,
        delivery_date_min: str | None = None,
        delivery_date_max: str | None = None,
        media_type: str | None = None,
        publisher_platforms: str | Iterable[str] | None = None,
    ) -> dict[str, Any]:
        """
        Build request parameters for the ads_archive endpoint.

        At least one of keyword or page_ids is required.
        """

        cleaned_keyword = (keyword or "").strip()
        cleaned_page_ids = _clean_list(page_ids)
        countries = [item.upper() for item in _clean_list(country)]

        if not cleaned_keyword and not cleaned_page_ids:
            raise SearchValidationError(
                "Provide at least one search input: keyword or page_ids."
            )

        if cleaned_keyword and len(cleaned_keyword) > 100:
            raise SearchValidationError(
                "Keyword is too long. Meta allows search_terms of 100 characters or less."
            )

        if not countries:
            raise SearchValidationError(
                "At least one country is required. Example: country='US'."
            )

        if len(cleaned_page_ids) > 10:
            raise SearchValidationError(
                "Meta allows up to 10 page IDs in search_page_ids."
            )

        invalid_page_ids = [
            page_id for page_id in cleaned_page_ids if not page_id.isdigit()
        ]

        if invalid_page_ids:
            raise SearchValidationError(
                "search_page_ids must be numeric Facebook Page IDs. "
                f"Invalid values: {', '.join(invalid_page_ids)}"
            )

        normalized_ad_type = _validate_enum("ad_type", ad_type, VALID_AD_TYPES)
        normalized_status = _validate_enum(
            "active_status",
            active_status,
            VALID_ACTIVE_STATUSES,
        )
        normalized_search_type = _validate_enum(
            "search_type",
            search_type,
            VALID_SEARCH_TYPES,
        )

        try:
            normalized_page_size = int(page_size)
        except (TypeError, ValueError) as exc:
            raise SearchValidationError("page_size must be an integer.") from exc

        normalized_page_size = max(1, min(normalized_page_size, 1000))

        requested_fields = _clean_list(fields) if fields else list(DEFAULT_FIELDS)

        params: dict[str, Any] = {
            "access_token": self.settings.access_token,
            "fields": ",".join(requested_fields),
            "ad_reached_countries": _json_array_param(countries),
            "ad_type": normalized_ad_type,
            "ad_active_status": normalized_status,
            "limit": normalized_page_size,
        }

        if cleaned_keyword:
            params["search_terms"] = cleaned_keyword
            params["search_type"] = normalized_search_type

        if cleaned_page_ids:
            params["search_page_ids"] = ",".join(cleaned_page_ids)

        if delivery_date_min:
            params["ad_delivery_date_min"] = delivery_date_min

        if delivery_date_max:
            params["ad_delivery_date_max"] = delivery_date_max

        if media_type:
            params["media_type"] = _validate_enum(
                "media_type",
                media_type,
                VALID_MEDIA_TYPES,
            )

        if publisher_platforms:
            platforms = [
                platform.upper() for platform in _clean_list(publisher_platforms)
            ]
            params["publisher_platforms"] = ",".join(platforms)

        return params

    @retry(
        retry=retry_if_exception_type(
            (
                requests.RequestException,
                TemporaryMetaAdsAPIError,
            )
        ),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        stop=stop_after_attempt(3),
        reraise=True,
    )
    def _get_json(
        self,
        url: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Send one GET request and return parsed JSON.

        Temporary failures are retried automatically.
        """

        response = self.session.get(
            url,
            params=params,
            timeout=self.timeout,
        )

        if response.status_code == 429 or response.status_code >= 500:
            raise TemporaryMetaAdsAPIError(
                f"Temporary Meta API failure: HTTP {response.status_code}"
            )

        try:
            payload = response.json()
        except ValueError as exc:
            raise MetaAdsAPIError("Meta returned a non-JSON response.") from exc

        self._raise_for_graph_error(payload)

        if not response.ok:
            raise MetaAdsAPIError(
                f"Meta API request failed with HTTP {response.status_code}."
            )

        return payload

    def _raise_for_graph_error(self, payload: dict[str, Any]) -> None:
        """
        Raise a helpful Python exception for Graph API error payloads.
        """

        error = payload.get("error")

        if not isinstance(error, dict):
            return

        message = _extract_graph_error_message(payload)
        code = error.get("code")
        transient_codes = {1, 2, 4, 17, 32, 613}

        if error.get("is_transient") or code in transient_codes:
            raise TemporaryMetaAdsAPIError(message)

        raise MetaAdsAPIError(message)

    def search_ads(
        self,
        *,
        keyword: str | None = None,
        page_ids: str | Iterable[str] | None = None,
        country: str | Iterable[str] = "US",
        limit: int = 100,
        page_size: int = 100,
        ad_type: str = "ALL",
        active_status: str = "ALL",
        search_type: str = "KEYWORD_UNORDERED",
        fields: str | Iterable[str] | None = None,
        delivery_date_min: str | None = None,
        delivery_date_max: str | None = None,
        media_type: str | None = None,
        publisher_platforms: str | Iterable[str] | None = None,
    ) -> list[AdRecord]:
        """
        Search ads and return normalized AdRecord objects.

        This method follows pagination through the response's paging.next URL
        until the requested limit is reached or no next page exists.
        """

        try:
            total_limit = int(limit)
        except (TypeError, ValueError) as exc:
            raise SearchValidationError("limit must be an integer.") from exc

        if total_limit <= 0:
            return []

        params = self.build_params(
            keyword=keyword,
            page_ids=page_ids,
            country=country,
            ad_type=ad_type,
            active_status=active_status,
            search_type=search_type,
            page_size=min(page_size, total_limit),
            fields=fields,
            delivery_date_min=delivery_date_min,
            delivery_date_max=delivery_date_max,
            media_type=media_type,
            publisher_platforms=publisher_platforms,
        )

        records: list[AdRecord] = []
        next_url: str | None = self.settings.ads_archive_endpoint
        current_params: dict[str, Any] | None = params
        seen_next_urls: set[str] = set()

        while next_url and len(records) < total_limit:
            payload = self._get_json(next_url, params=current_params)
            current_params = None

            raw_ads = payload.get("data", [])

            if not isinstance(raw_ads, list):
                raise MetaAdsAPIError("Meta response contained invalid data format.")

            normalized_records = normalize_ads(raw_ads)

            for record in normalized_records:
                if len(records) >= total_limit:
                    break

                records.append(record)

            paging = payload.get("paging", {})

            if not isinstance(paging, dict):
                break

            next_url = paging.get("next")

            if not next_url:
                break

            if next_url in seen_next_urls:
                break

            seen_next_urls.add(next_url)

        return records

    def search_by_keyword(
        self,
        keyword: str,
        *,
        country: str | Iterable[str] = "US",
        limit: int = 100,
        **kwargs: Any,
    ) -> list[AdRecord]:
        """
        Search ads by keyword.
        """

        return self.search_ads(
            keyword=keyword,
            country=country,
            limit=limit,
            **kwargs,
        )

    def search_by_page_ids(
        self,
        page_ids: str | Iterable[str],
        *,
        country: str | Iterable[str] = "US",
        limit: int = 100,
        **kwargs: Any,
    ) -> list[AdRecord]:
        """
        Search ads by one or more Facebook Page IDs.
        """

        return self.search_ads(
            page_ids=page_ids,
            country=country,
            limit=limit,
            **kwargs,
        )