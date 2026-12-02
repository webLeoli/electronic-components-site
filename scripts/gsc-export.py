#!/usr/bin/env python3
"""Authorize and export Search Console performance data as CSV files."""

import argparse
import csv
import json
from datetime import date, timedelta
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build


SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly"]


def credentials(client_file: Path, token_file: Path, open_browser: bool) -> Credentials:
    creds = None
    if token_file.exists():
        creds = Credentials.from_authorized_user_file(token_file, SCOPES)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    if not creds or not creds.valid:
        flow = InstalledAppFlow.from_client_secrets_file(str(client_file), SCOPES)
        creds = flow.run_local_server(port=0, open_browser=open_browser)
    token_file.parent.mkdir(parents=True, exist_ok=True)
    token_file.write_text(creds.to_json(), encoding="utf-8")
    return creds


def fetch_all(service, site_url, body):
    rows = []
    start_row = 0
    while True:
        request = dict(body, startRow=start_row, rowLimit=25_000)
        response = service.searchanalytics().query(
            siteUrl=site_url, body=request
        ).execute()
        batch = response.get("rows", [])
        rows.extend(batch)
        if len(batch) < 25_000:
            break
        start_row += len(batch)
    return rows


def write_csv(path: Path, dimensions, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow([*dimensions, "clicks", "impressions", "ctr", "position"])
        for row in rows:
            writer.writerow([
                *row.get("keys", []),
                row.get("clicks", 0),
                row.get("impressions", 0),
                row.get("ctr", 0),
                row.get("position", 0),
            ])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--client", required=True, type=Path)
    parser.add_argument("--token", default=Path("output/gsc/token.json"), type=Path)
    parser.add_argument("--site")
    parser.add_argument("--days", type=int, default=480)
    parser.add_argument("--output", default=Path("output/gsc"), type=Path)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    creds = credentials(args.client, args.token, not args.no_browser)
    service = build("searchconsole", "v1", credentials=creds, cache_discovery=False)
    sites = service.sites().list().execute().get("siteEntry", [])
    print(json.dumps({"sites": sites}, ensure_ascii=False, indent=2))
    if not args.site:
        return
    if args.site not in {item["siteUrl"] for item in sites}:
        raise SystemExit(f"Property is not accessible: {args.site}")

    # Finalized GSC data normally trails the current date, so stop three days ago.
    end = date.today() - timedelta(days=3)
    start = end - timedelta(days=args.days - 1)
    base = {
        "startDate": start.isoformat(),
        "endDate": end.isoformat(),
        "type": "web",
        "dataState": "final",
    }
    exports = {
        "daily": ["date"],
        "pages": ["page"],
        "queries": ["query"],
        "page_query": ["page", "query"],
        "country_device": ["country", "device"],
    }
    manifest = {"site": args.site, "start": str(start), "end": str(end), "exports": {}}
    for name, dimensions in exports.items():
        rows = fetch_all(service, args.site, dict(base, dimensions=dimensions))
        path = args.output / f"{name}.csv"
        write_csv(path, dimensions, rows)
        manifest["exports"][name] = {"rows": len(rows), "file": str(path)}
        print(f"{name}: {len(rows)} rows")
    (args.output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
