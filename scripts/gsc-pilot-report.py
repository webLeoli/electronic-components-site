#!/usr/bin/env python3
"""Measure the matched sitemap pilot from Search Console finalized data."""

import argparse
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import unquote, urlparse

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build


SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly"]


def fetch(service, site, start, end):
    rows, offset = [], 0
    while True:
        response = service.searchanalytics().query(siteUrl=site, body={
            "startDate": str(start), "endDate": str(end), "type": "web",
            "dataState": "final", "dimensions": ["date", "page"],
            "rowLimit": 25_000, "startRow": offset,
        }).execute()
        batch = response.get("rows", [])
        rows.extend(batch)
        if len(batch) < 25_000:
            return rows
        offset += len(batch)


def part(url):
    path = urlparse(url).path
    return unquote(path.rsplit("/", 1)[-1]) if "/product/" in path else None


def summarize(rows, members):
    selected = [row for row in rows if part(row["keys"][1]) in members]
    impressions = sum(row.get("impressions", 0) for row in selected)
    clicks = sum(row.get("clicks", 0) for row in selected)
    weighted_position = (
        sum(row.get("position", 0) * row.get("impressions", 0) for row in selected) / impressions
        if impressions else None
    )
    return {
        "clicks": clicks,
        "impressions": impressions,
        "ctr": clicks / impressions if impressions else 0,
        "weightedPosition": weighted_position,
        "visibleProducts": len({part(row["keys"][1]) for row in selected}),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--token", default=Path("output/gsc/token.json"), type=Path)
    parser.add_argument("--site", default="sc-domain:fpgacenter.com")
    parser.add_argument("--start")
    parser.add_argument("--output", default=Path("output/gsc/pilot-report.json"), type=Path)
    args = parser.parse_args()

    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    start = date.fromisoformat(args.start) if args.start else datetime.fromisoformat(plan["createdAt"].replace("Z", "+00:00")).date()
    final_end = date.today() - timedelta(days=3)
    before_end = start - timedelta(days=1)
    before_start = before_end - timedelta(days=27)
    treatment = {row["partNumber"] for row in plan["treatment"]}
    control = {row["partNumber"] for row in plan["control"]}

    creds = Credentials.from_authorized_user_file(args.token, SCOPES)
    service = build("searchconsole", "v1", credentials=creds, cache_discovery=False)
    before_rows = fetch(service, args.site, before_start, before_end)
    after_rows = fetch(service, args.site, start, final_end) if final_end >= start else []
    report = {
        "plan": str(args.plan),
        "before": {"start": str(before_start), "end": str(before_end)},
        "after": {"start": str(start), "end": str(final_end), "finalizedDays": max(0, (final_end - start).days + 1)},
        "treatment": {
            "before": summarize(before_rows, treatment),
            "after": summarize(after_rows, treatment),
        },
        "control": {
            "before": summarize(before_rows, control),
            "after": summarize(after_rows, control),
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
