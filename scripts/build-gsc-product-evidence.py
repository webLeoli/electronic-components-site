#!/usr/bin/env python3
"""Build a part-number evidence file from the full GSC page export."""

import argparse
import json
from pathlib import Path
from urllib.parse import unquote, urlparse

import pandas as pd


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pages", type=Path, default=Path("output/gsc/pages.csv"))
    parser.add_argument("--output", type=Path, default=Path("output/gsc/product-evidence.json"))
    args = parser.parse_args()

    data = pd.read_csv(args.pages)
    data = data[data["page"].str.contains("/product/", na=False)].copy()
    data["partNumber"] = data["page"].map(
        lambda url: unquote(urlparse(url).path.rsplit("/", 1)[-1])
    )
    grouped = data.groupby("partNumber", as_index=False).agg(
        clicks=("clicks", "sum"),
        impressions=("impressions", "sum"),
    )
    evidence = [
        {
            "partNumber": row.partNumber,
            "clicks": int(row.clicks),
            "impressions": int(row.impressions),
        }
        for row in grouped.itertuples(index=False)
    ]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(evidence, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({
        "products": len(evidence),
        "clicked": sum(item["clicks"] > 0 for item in evidence),
        "impressions5": sum(item["impressions"] >= 5 for item in evidence),
        "output": str(args.output),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
