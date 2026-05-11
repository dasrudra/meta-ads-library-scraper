"""
Command-line interface for the Meta Ads Library scraper.

Example commands:

    python -m meta_ads_scraper search --keyword "nike" --country US --limit 20

    python -m meta_ads_scraper search --page-url "https://www.facebook.com/nike" --country US

    python -m meta_ads_scraper search --page-slug nike --country US --format json
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
from typing import Optional

import typer

from meta_ads_scraper.client import (
    MetaAdsAPIError,
    MetaAdsClient,
    SearchValidationError,
)
from meta_ads_scraper.config import ConfigError
from meta_ads_scraper.exporters import ExportError, export_records
from meta_ads_scraper.page_resolver import PageResolutionError, resolve_page


app = typer.Typer(
    help="Scrape structured ad data from the Meta Ads Library API.",
    no_args_is_help=True,
)


def _safe_filename_part(value: str) -> str:
    """
    Convert user input into a safe filename part.

    Example:
        "Nike Shoes!" -> "nike-shoes"
    """

    cleaned = value.strip().lower()
    cleaned = re.sub(r"[^a-z0-9]+", "-", cleaned)
    cleaned = cleaned.strip("-")

    return cleaned or "meta-ads"


def _default_output_path(
    *,
    output_format: str,
    keyword: Optional[str],
    page_url: Optional[str],
    page_slug: Optional[str],
    page_id: Optional[str],
) -> Path:
    """
    Build a default output path when the user does not provide one.
    """

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    if keyword:
        search_label = _safe_filename_part(keyword)
    elif page_slug:
        search_label = _safe_filename_part(page_slug)
    elif page_id:
        search_label = f"page-{_safe_filename_part(page_id)}"
    elif page_url:
        search_label = "facebook-page"
    else:
        search_label = "meta-ads"

    extension = output_format.lower().strip()

    return Path("outputs") / f"{search_label}_{timestamp}.{extension}"


def _count_search_inputs(
    keyword: Optional[str],
    page_url: Optional[str],
    page_slug: Optional[str],
    page_id: Optional[str],
) -> int:
    """
    Count how many search modes the user provided.
    """

    return sum(
        bool(value and value.strip())
        for value in [keyword, page_url, page_slug, page_id]
    )


@app.command()
def search(
    keyword: Optional[str] = typer.Option(
        None,
        "--keyword",
        "-k",
        help="Search ads by keyword.",
    ),
    page_url: Optional[str] = typer.Option(
        None,
        "--page-url",
        help="Search ads by Facebook Page URL.",
    ),
    page_slug: Optional[str] = typer.Option(
        None,
        "--page-slug",
        help="Search ads by Facebook Page slug, for example nike.",
    ),
    page_id: Optional[str] = typer.Option(
        None,
        "--page-id",
        help="Search ads by numeric Facebook Page ID.",
    ),
    country: str = typer.Option(
        "US",
        "--country",
        "-c",
        help="Ad reached country code. Use comma-separated values for multiple countries, for example US,GB.",
    ),
    limit: int = typer.Option(
        100,
        "--limit",
        "-l",
        help="Maximum number of ads to collect.",
    ),
    page_size: int = typer.Option(
        100,
        "--page-size",
        help="Number of ads to request per API page. Maximum is capped in code.",
    ),
    output_format: str = typer.Option(
        "csv",
        "--format",
        "-f",
        help="Export format: csv or json.",
    ),
    output: Optional[Path] = typer.Option(
        None,
        "--output",
        "-o",
        help="Output file path. If omitted, a file is created in outputs/.",
    ),
    ad_type: str = typer.Option(
        "ALL",
        "--ad-type",
        help="Meta ad type, for example ALL or POLITICAL_AND_ISSUE_ADS.",
    ),
    active_status: str = typer.Option(
        "ALL",
        "--active-status",
        help="Ad status: ACTIVE, INACTIVE, or ALL.",
    ),
    search_type: str = typer.Option(
        "KEYWORD_UNORDERED",
        "--search-type",
        help="Keyword search type: KEYWORD_UNORDERED or KEYWORD_EXACT_PHRASE.",
    ),
    delivery_date_min: Optional[str] = typer.Option(
        None,
        "--delivery-date-min",
        help="Minimum delivery date in YYYY-MM-DD format.",
    ),
    delivery_date_max: Optional[str] = typer.Option(
        None,
        "--delivery-date-max",
        help="Maximum delivery date in YYYY-MM-DD format.",
    ),
    media_type: Optional[str] = typer.Option(
        None,
        "--media-type",
        help="Filter by media type: ALL, IMAGE, VIDEO, MEME, or NONE.",
    ),
    publisher_platforms: Optional[str] = typer.Option(
        None,
        "--publisher-platforms",
        help="Comma-separated platforms, for example FACEBOOK,INSTAGRAM.",
    ),
    include_raw: bool = typer.Option(
        False,
        "--include-raw",
        help="Include the raw Meta API response in exported output.",
    ),
) -> None:
    """
    Search Meta Ads Library and export results to CSV or JSON.
    """

    search_input_count = _count_search_inputs(
        keyword=keyword,
        page_url=page_url,
        page_slug=page_slug,
        page_id=page_id,
    )

    if search_input_count == 0:
        typer.echo(
            "Error: provide one search input: --keyword, --page-url, --page-slug, or --page-id."
        )
        raise typer.Exit(code=1)

    if search_input_count > 1:
        typer.echo(
            "Error: use only one search input at a time: --keyword, --page-url, --page-slug, or --page-id."
        )
        raise typer.Exit(code=1)

    normalized_format = output_format.strip().lower()

    if normalized_format not in {"csv", "json"}:
        typer.echo("Error: --format must be either csv or json.")
        raise typer.Exit(code=1)

    output_path = output or _default_output_path(
        output_format=normalized_format,
        keyword=keyword,
        page_url=page_url,
        page_slug=page_slug,
        page_id=page_id,
    )

    try:
        client = MetaAdsClient()

        resolved_page_id: Optional[str] = None

        if page_id:
            resolved_page_id = resolve_page(page_id).page_id

        if page_url:
            typer.echo("Resolving Facebook Page URL to Page ID...")
            page_info = resolve_page(page_url)
            resolved_page_id = page_info.page_id

            if page_info.page_name:
                typer.echo(f"Resolved page: {page_info.page_name} ({page_info.page_id})")
            else:
                typer.echo(f"Resolved page ID: {page_info.page_id}")

        if page_slug:
            typer.echo("Resolving Facebook Page slug to Page ID...")
            page_info = resolve_page(page_slug)
            resolved_page_id = page_info.page_id

            if page_info.page_name:
                typer.echo(f"Resolved page: {page_info.page_name} ({page_info.page_id})")
            else:
                typer.echo(f"Resolved page ID: {page_info.page_id}")

        typer.echo("Searching Meta Ads Library...")

        records = client.search_ads(
            keyword=keyword,
            page_ids=resolved_page_id,
            country=country,
            limit=limit,
            page_size=page_size,
            ad_type=ad_type,
            active_status=active_status,
            search_type=search_type,
            delivery_date_min=delivery_date_min,
            delivery_date_max=delivery_date_max,
            media_type=media_type,
            publisher_platforms=publisher_platforms,
        )

        written_path = export_records(
            records=records,
            output_file=output_path,
            output_format=normalized_format,
            include_raw=include_raw,
        )

    except ConfigError as exc:
        typer.echo(f"Configuration error: {exc}")
        raise typer.Exit(code=1) from exc

    except PageResolutionError as exc:
        typer.echo(f"Page resolution error: {exc}")
        raise typer.Exit(code=1) from exc

    except SearchValidationError as exc:
        typer.echo(f"Search validation error: {exc}")
        raise typer.Exit(code=1) from exc

    except MetaAdsAPIError as exc:
        typer.echo(f"Meta API error: {exc}")
        raise typer.Exit(code=1) from exc

    except ExportError as exc:
        typer.echo(f"Export error: {exc}")
        raise typer.Exit(code=1) from exc

    typer.echo(f"Collected {len(records)} ads.")
    typer.echo(f"Saved results to: {written_path}")


@app.command()
def version() -> None:
    """
    Show package version.
    """

    typer.echo("meta-ads-library-scraper 0.1.0")


if __name__ == "__main__":
    app()