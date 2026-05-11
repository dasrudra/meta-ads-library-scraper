"""
Configuration handling for the Meta Ads Library scraper.

This module loads environment variables from the local .env file
and validates that required settings are available.
"""

from dataclasses import dataclass
import os

from dotenv import load_dotenv


class ConfigError(RuntimeError):
    """Raised when required configuration is missing or invalid."""


@dataclass(frozen=True)
class Settings:
    """
    Stores project configuration.
    """

    access_token: str
    api_version: str
    graph_base_url: str = "https://graph.facebook.com"

    @property
    def ads_archive_endpoint(self) -> str:
        """
        Full endpoint for Meta Ads Library API.
        """
        return f"{self.graph_base_url}/{self.api_version}/ads_archive"

    @property
    def graph_endpoint(self) -> str:
        """
        Base endpoint for other Graph API calls.
        """
        return f"{self.graph_base_url}/{self.api_version}"


def get_settings() -> Settings:
    """
    Load and validate settings from environment variables.
    """

    load_dotenv()

    access_token = os.getenv("META_ACCESS_TOKEN", "").strip()
    api_version = os.getenv("META_API_VERSION", "v25.0").strip()

    if not access_token:
        raise ConfigError(
            "META_ACCESS_TOKEN is missing. Add it to your .env file."
        )

    if access_token in {
        "paste_your_real_token_here",
        "your_meta_access_token_here",
    }:
        raise ConfigError(
            "META_ACCESS_TOKEN still contains a placeholder value. "
            "Replace it with your real Meta access token in .env."
        )

    if not api_version:
        raise ConfigError(
            "META_API_VERSION is missing. Add META_API_VERSION=v25.0 to your .env file."
        )

    return Settings(
        access_token=access_token,
        api_version=api_version,
    )
