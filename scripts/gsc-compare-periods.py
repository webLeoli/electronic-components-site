#!/usr/bin/env python3
"""Export comparable Search Console slices around the July 2026 traffic cliff."""

import csv
import json
from pathlib import Path

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build


SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly"]
SITE = "sc-domain:fpgacenter.com"
TOKEN = Path("output/gsc/token.json")
OUT = Path("output/gsc/periods")
PERIODS = {
    "before_28d": ("2026-06-22", "2026-07-19"),
    "after_28d": ("2026-07-20", "2026-08-16"),
    "latest_final": ("2026-08-01", "2026-08-28"),
}
DIMENSIONS = {
    "pages": ["page"],
    "queries": ["query"],
    "page_query": ["page", "query"],
    "country_device": ["country", "device"],
    "appearance": ["searchAppearance"],
}


def fetch(service, body):
    rows, offset = [], 0
    while True:
        response = service.searchanalytics().query(
            siteUrl=SITE, body=dict(body, rowLimit=25_000, startRow=offset)
        ).execute()
        batch = response.get("rows", [])
        rows.extend(batch)
        if len(batch) < 25_000:
            return rows
        offset += len(batch)


def write(path, dimensions, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow([*dimensions, "clicks", "impressions", "ctr", "position"])
        for row in rows:
            writer.writerow([*row["keys"], row["clicks"], row["impressions"], row["ctr"], row["position"]])


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    creds = Credentials.from_authorized_user_file(TOKEN, SCOPES)
    service = build("searchconsole", "v1", credentials=creds, cache_discovery=False)
    manifest = {}
    for period, (start, end) in PERIODS.items():
        manifest[period] = {"start": start, "end": end, "exports": {}}
        for name, dimensions in DIMENSIONS.items():
            rows = fetch(service, {
                "startDate": start,
                "endDate": end,
                "type": "web",
                "dataState": "final",
                "dimensions": dimensions,
            })
            write(OUT / f"{period}-{name}.csv", dimensions, rows)
            manifest[period]["exports"][name] = len(rows)
            print(period, name, len(rows))
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
