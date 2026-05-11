"""
Package entrypoint.

This allows the CLI to run with:

    python -m meta_ads_scraper
"""

from meta_ads_scraper.cli import app


app()