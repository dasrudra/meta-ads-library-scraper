"""
Tests for the Meta Ads Library scraper.

These tests avoid real Meta API calls. They validate our parsing,
normalization, exporting, parameter building, and pagination logic.
"""

import json

import pytest

from meta_ads_scraper.client import MetaAdsClient, SearchValidationError
from meta_ads_scraper.config import Settings
from meta_ads_scraper.exporters import export_records
from meta_ads_scraper.models import normalize_ad
from meta_ads_scraper.page_resolver import extract_page_identifier, resolve_page


def test_normalize_ad_converts_raw_meta_ad_to_clean_record():
    """
    Raw Meta API data should become a clean AdRecord.
    """

    raw_ad = {
        "id": "123",
        "page_id": "999",
        "page_name": "Nike",
        "ad_creative_bodies": ["Body one", "Body two"],
        "ad_creative_link_titles": ["Main headline"],
        "publisher_platforms": ["facebook", "instagram"],
        "spend": {"lower_bound": "100", "upper_bound": "499"},
        "impressions": {"lower_bound": "1000", "upper_bound": "4999"},
    }

    record = normalize_ad(raw_ad)

    assert record.ad_id == "123"
    assert record.page_id == "999"
    assert record.page_name == "Nike"
    assert record.ad_text == "Body one | Body two"
    assert record.headline == "Main headline"
    assert record.platforms == "facebook | instagram"
    assert "lower_bound" in record.spend
    assert "upper_bound" in record.impressions


def test_export_records_to_csv_and_json(tmp_path):
    """
    Exporter should write both CSV and JSON files.
    """

    records = [
        normalize_ad(
            {
                "id": "456",
                "page_name": "Adidas",
                "ad_creative_bodies": ["Hello export"],
                "publisher_platforms": ["instagram"],
            }
        )
    ]

    csv_path = export_records(
        records=records,
        output_file=tmp_path / "ads.csv",
        output_format="csv",
    )

    assert csv_path.exists()
    assert "Hello export" in csv_path.read_text(encoding="utf-8")

    json_path = export_records(
        records=records,
        output_file=tmp_path / "ads.json",
        output_format="json",
    )

    assert json_path.exists()

    data = json.loads(json_path.read_text(encoding="utf-8"))

    assert data[0]["ad_id"] == "456"
    assert data[0]["page_name"] == "Adidas"
    assert data[0]["platforms"] == "instagram"


def test_extract_page_identifier_from_slug_url_profile_and_ad_library_url():
    """
    Page resolver should extract useful identifiers from common inputs.
    """

    assert extract_page_identifier("nike") == "nike"
    assert extract_page_identifier("https://www.facebook.com/nike") == "nike"

    assert (
        extract_page_identifier(
            "https://www.facebook.com/profile.php?id=123456789"
        )
        == "123456789"
    )

    assert (
        extract_page_identifier(
            "https://www.facebook.com/ads/library/?view_all_page_id=987654321"
        )
        == "987654321"
    )


def test_resolve_numeric_page_id_does_not_require_api_token():
    """
    If the user already provides a numeric page ID, we do not need Meta API lookup.
    """

    page = resolve_page("123456789")

    assert page.page_id == "123456789"
    assert page.source == "input"


def test_client_builds_keyword_search_params():
    """
    Client should build valid params for a keyword search.
    """

    client = MetaAdsClient(Settings(access_token="token", api_version="v25.0"))

    params = client.build_params(
        keyword="nike",
        country="US",
        page_size=5,
    )

    assert params["search_terms"] == "nike"
    assert params["ad_reached_countries"] == '["US"]'
    assert params["limit"] == 5
    assert params["ad_active_status"] == "ALL"
    assert params["ad_type"] == "ALL"


def test_client_rejects_empty_search():
    """
    User must provide at least keyword or page_ids.
    """

    client = MetaAdsClient(Settings(access_token="token", api_version="v25.0"))

    with pytest.raises(SearchValidationError):
        client.build_params(country="US")


def test_client_follows_pagination_without_real_api(monkeypatch):
    """
    Simulate two Meta API pages and verify the client collects both.
    """

    fake_responses = [
        {
            "data": [
                {
                    "id": "1",
                    "page_name": "Page A",
                    "ad_creative_bodies": ["First ad"],
                }
            ],
            "paging": {"next": "PAGE_TWO_URL"},
        },
        {
            "data": [
                {
                    "id": "2",
                    "page_name": "Page B",
                    "ad_creative_bodies": ["Second ad"],
                }
            ]
        },
    ]

    client = MetaAdsClient(Settings(access_token="token", api_version="v25.0"))

    def fake_get_json(url, params=None):
        return fake_responses.pop(0)

    monkeypatch.setattr(client, "_get_json", fake_get_json)

    records = client.search_by_keyword(
        keyword="nike",
        country="US",
        limit=2,
        page_size=1,
    )

    assert [record.ad_id for record in records] == ["1", "2"]
    assert [record.page_name for record in records] == ["Page A", "Page B"]
    assert [record.ad_text for record in records] == ["First ad", "Second ad"]