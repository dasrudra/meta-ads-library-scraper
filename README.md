# Meta Ads Library Scraper

A clean Python command-line scraper for the Meta Ads Library API.

This project supports searching ads by:

- keyword
- Facebook Page URL
- Facebook Page slug
- numeric Facebook Page ID

It collects structured ad data, handles pagination, retries temporary API failures, and exports results to CSV or JSON.

## Features

- Search by keyword using Meta Ad Library search terms
- Search by Facebook Page URL, slug, or Page ID
- Normalize raw Meta API responses into consistent structured records
- Follow pagination through Meta's `paging.next`
- Retry temporary API or network errors
- Export results to CSV or JSON
- Command-line interface built with Typer
- Tests for normalization, exporting, parsing, pagination, and validation

## Live API access note

This project is implemented against the official Meta Ads Library API and requires a valid `META_ACCESS_TOKEN` in a local `.env` file for live API calls.

A real token is not committed for security reasons. The repository includes `.env.example` so reviewers can add their own token.

Meta identity/location confirmation can take several days, so this repository also includes unit tests and sample output files to demonstrate the scraper's pagination, normalization, and export behavior without exposing a personal token.

Sample output files are available in:

````text
sample_outputs/sample_ads.csv
sample_outputs/sample_ads.json

## Project structure

```text
meta-ads-library-scraper/
├── meta_ads_scraper/
│   ├── __init__.py
│   ├── __main__.py
│   ├── cli.py
│   ├── client.py
│   ├── config.py
│   ├── exporters.py
│   ├── models.py
│   └── page_resolver.py
├── tests/
│   └── test_helpers.py
├── .env.example
├── .gitignore
├── pytest.ini
├── pyproject.toml
├── README.md
└── requirements.txt
````
