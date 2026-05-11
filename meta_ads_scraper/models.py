"""
Data models and normalization helpers for Meta Ads Library results.

The Meta Ads Library API returns raw JSON with many optional fields.
This module converts each raw ad dictionary into a consistent AdRecord.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
from typing import Any


def _join_list(value: Any) -> str:
    """
    Convert a list value into a readable string.

    Example:
        ["facebook", "instagram"] -> "facebook | instagram"

    If the value is not a list, it is converted safely to a string.
    """

    if value is None:
        return ""

    if isinstance(value, list):
        return " | ".join(str(item) for item in value if item is not None)

    return str(value)


def _json_string(value: Any) -> str:
    """
    Convert nested dictionaries/lists into a JSON string.

    This is useful for fields like demographic_distribution,
    region_distribution, impressions, and spend.
    """

    if value is None:
        return ""

    try:
        return json.dumps(value, ensure_ascii=False)
    except TypeError:
        return str(value)


@dataclass
class AdRecord:
    """
    Clean structured representation of one Meta ad.
    """

    ad_id: str = ""
    page_id: str = ""
    page_name: str = ""
    ad_creation_time: str = ""
    ad_delivery_start_time: str = ""
    ad_delivery_stop_time: str = ""
    ad_text: str = ""
    headline: str = ""
    description: str = ""
    link_url: str = ""
    snapshot_url: str = ""
    platforms: str = ""
    currency: str = ""
    spend: str = ""
    impressions: str = ""
    demographic_distribution: str = ""
    region_distribution: str = ""
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    def to_dict(self, include_raw: bool = False) -> dict[str, Any]:
        """
        Convert the ad record into a dictionary.

        Args:
            include_raw:
                If True, include the original raw Meta API response.

        Returns:
            Dictionary suitable for CSV or JSON export.
        """

        data = asdict(self)

        if not include_raw:
            data.pop("raw", None)

        return data


def normalize_ad(raw_ad: dict[str, Any]) -> AdRecord:
    """
    Convert a raw Meta API ad object into an AdRecord.

    Args:
        raw_ad:
            One ad dictionary returned by the Meta Ads Library API.

    Returns:
        AdRecord with safe, consistent fields.
    """

    return AdRecord(
        ad_id=str(raw_ad.get("id", "")),
        page_id=str(raw_ad.get("page_id", "")),
        page_name=str(raw_ad.get("page_name", "")),
        ad_creation_time=str(raw_ad.get("ad_creation_time", "")),
        ad_delivery_start_time=str(raw_ad.get("ad_delivery_start_time", "")),
        ad_delivery_stop_time=str(raw_ad.get("ad_delivery_stop_time", "")),
        ad_text=_join_list(raw_ad.get("ad_creative_bodies")),
        headline=_join_list(raw_ad.get("ad_creative_link_titles")),
        description=_join_list(raw_ad.get("ad_creative_link_descriptions")),
        link_url=_join_list(raw_ad.get("ad_creative_link_urls")),
        snapshot_url=str(raw_ad.get("ad_snapshot_url", "")),
        platforms=_join_list(raw_ad.get("publisher_platforms")),
        currency=str(raw_ad.get("currency", "")),
        spend=_json_string(raw_ad.get("spend")),
        impressions=_json_string(raw_ad.get("impressions")),
        demographic_distribution=_json_string(
            raw_ad.get("demographic_distribution")
        ),
        region_distribution=_json_string(
            raw_ad.get("region_distribution") or raw_ad.get("delivery_by_region")
        ),
        raw=raw_ad,
    )


def normalize_ads(raw_ads: list[dict[str, Any]]) -> list[AdRecord]:
    """
    Normalize multiple raw ads.

    Args:
        raw_ads:
            List of raw ad dictionaries.

    Returns:
        List of AdRecord objects.
    """

    return [normalize_ad(raw_ad) for raw_ad in raw_ads]