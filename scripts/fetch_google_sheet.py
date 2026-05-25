#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gtracker.data import (  # noqa: E402
    fetch_private_sheet_with_oauth,
    fetch_private_sheet_with_service_account,
    fetch_public_sheet_csv,
    read_applications_csv,
    write_normalized_csv,
    write_summary_json,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fetch Google Sheet applications and keep only city/date columns."
    )
    parser.add_argument("--sheet-id", default=os.environ.get("GTRACKER_SHEET_ID"))
    parser.add_argument("--gid", default=os.environ.get("GTRACKER_GID", "0"))
    parser.add_argument("--worksheet", default=os.environ.get("GTRACKER_WORKSHEET", "Заявки"))
    parser.add_argument("--service-account", help="Path to Google service account JSON.")
    parser.add_argument("--oauth-client", help="Path to OAuth desktop-client JSON.")
    parser.add_argument("--token", default="credentials/token.json", help="Path for saved OAuth token JSON.")
    parser.add_argument("--raw-csv", default="data/raw_applications.csv")
    parser.add_argument("--output", default="data/applications.csv")
    parser.add_argument("--summary", default="data/applications_summary.json")
    parser.add_argument("--city-column", default="C")
    parser.add_argument("--date-column", default="J")
    parser.add_argument("--username", help="Not used: Google Sheets API does not accept login/password auth.")
    parser.add_argument("--password", help="Not used: Google Sheets API does not accept login/password auth.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.username or args.password:
        print(
            "Google Sheets cannot be accessed by raw login/password from a script. "
            "Use --service-account for a private sheet, or make/export the sheet as CSV.",
            file=sys.stderr,
        )
        return 2
    if not args.sheet_id:
        print("missing Google Sheet id: pass --sheet-id or set GTRACKER_SHEET_ID", file=sys.stderr)
        return 2

    if args.service_account:
        raw_path = fetch_private_sheet_with_service_account(
            spreadsheet_id=args.sheet_id,
            worksheet_name=args.worksheet,
            service_account_json=args.service_account,
            output=args.raw_csv,
        )
    elif args.oauth_client:
        raw_path = fetch_private_sheet_with_oauth(
            spreadsheet_id=args.sheet_id,
            worksheet_name=args.worksheet,
            oauth_client_json=args.oauth_client,
            token_json=args.token,
            output=args.raw_csv,
        )
    else:
        raw_path = fetch_public_sheet_csv(args.sheet_id, args.gid, args.raw_csv)

    records = read_applications_csv(raw_path, city_column=args.city_column, date_column=args.date_column)
    write_normalized_csv(records, args.output)
    write_summary_json(records, args.summary)
    print(f"wrote {len(records)} normalized rows to {args.output}")
    print(f"summary: {args.summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
