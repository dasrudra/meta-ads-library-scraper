"""
Export helpers for Meta Ads Library scraper results.

This module writes normalized AdRecord objects to CSV or JSON.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Iterable

from meta_ads_scraper.models import AdRecord


class ExportError(RuntimeError):
    """Raised when exporting fails."""


def _ensure_parent_dir(output_path: Path) -> None:
    """
    Create the parent directory for an output file if it does not exist.

    Example:
        outputs/results.csv

    This will create:
        outputs/
    """

    output_path.parent.mkdir(parents=True, exist_ok=True)


def export_to_csv(
    records: Iterable[AdRecord],
    output_file: str | Path,
    include_raw: bool = False,
) -> Path:
    """
    Export ad records to a CSV file.

    Args:
        records:
            Iterable of AdRecord objects.

        output_file:
            Destination CSV file path.

        include_raw:
            Whether to include the original raw Meta API response.

    Returns:
        Path to the written CSV file.
    """

    output_path = Path(output_file)
    _ensure_parent_dir(output_path)

    rows = [record.to_dict(include_raw=include_raw) for record in records]

    if not rows:
        output_path.write_text("", encoding="utf-8")
        return output_path

    fieldnames = list(rows[0].keys())

    try:
        with output_path.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
    except OSError as exc:
        raise ExportError(f"Failed to write CSV file: {output_path}") from exc

    return output_path


def export_to_json(
    records: Iterable[AdRecord],
    output_file: str | Path,
    include_raw: bool = False,
) -> Path:
    """
    Export ad records to a JSON file.

    Args:
        records:
            Iterable of AdRecord objects.

        output_file:
            Destination JSON file path.

        include_raw:
            Whether to include the original raw Meta API response.

    Returns:
        Path to the written JSON file.
    """

    output_path = Path(output_file)
    _ensure_parent_dir(output_path)

    rows = [record.to_dict(include_raw=include_raw) for record in records]

    try:
        output_path.write_text(
            json.dumps(rows, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    except OSError as exc:
        raise ExportError(f"Failed to write JSON file: {output_path}") from exc

    return output_path


def export_records(
    records: Iterable[AdRecord],
    output_file: str | Path,
    output_format: str,
    include_raw: bool = False,
) -> Path:
    """
    Export records using the requested format.

    Args:
        records:
            Iterable of AdRecord objects.

        output_file:
            Destination file path.

        output_format:
            Either "csv" or "json".

        include_raw:
            Whether to include raw Meta API data.

    Returns:
        Path to the exported file.

    Raises:
        ExportError:
            If the output format is unsupported.
    """

    normalized_format = output_format.lower().strip()

    if normalized_format == "csv":
        return export_to_csv(
            records=records,
            output_file=output_file,
            include_raw=include_raw,
        )

    if normalized_format == "json":
        return export_to_json(
            records=records,
            output_file=output_file,
            include_raw=include_raw,
        )

    raise ExportError(
        f"Unsupported export format: {output_format}. Use 'csv' or 'json'."
    )