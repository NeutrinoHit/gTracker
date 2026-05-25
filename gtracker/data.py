from __future__ import annotations

import csv
import datetime as dt
import html
import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence


@dataclass(frozen=True)
class Application:
    city: str
    added_at: dt.date


def column_index(column: str | int) -> int:
    if isinstance(column, int):
        return column
    text = str(column).strip()
    if not text:
        raise ValueError("empty column")
    if text.isdigit():
        return int(text) - 1
    value = 0
    for char in text.upper():
        if not ("A" <= char <= "Z"):
            raise ValueError(f"invalid spreadsheet column: {column!r}")
        value = value * 26 + (ord(char) - ord("A") + 1)
    return value - 1


def normalize_city(raw: str) -> str:
    city = html.unescape(str(raw or "")).strip()
    city = re.sub(r"\s+", " ", city)
    city = re.sub(r"^(г\.?|город)\s+", "", city, flags=re.IGNORECASE)
    city = city.strip(" ,.;")
    return city


def parse_date(raw: str) -> dt.date | None:
    text = str(raw or "").strip()
    if not text:
        return None
    text = text.replace("\u00a0", " ")
    text = text.split()[0]
    for fmt in ("%d.%m.%Y", "%d/%m/%Y", "%Y-%m-%d", "%m/%d/%Y"):
        try:
            return dt.datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        # Google Sheets serial date, day 1 = 1899-12-31 with the usual leap-year quirk.
        serial = int(float(text))
        return dt.date(1899, 12, 30) + dt.timedelta(days=serial)
    return None


def read_applications_csv(
    path: str | Path,
    *,
    city_column: str | int = "C",
    date_column: str | int = "J",
    delimiter: str = ",",
) -> list[Application]:
    city_idx = column_index(city_column)
    date_idx = column_index(date_column)
    records: list[Application] = []
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle, delimiter=delimiter)
        for row in reader:
            if len(row) <= max(city_idx, date_idx):
                continue
            city = normalize_city(row[city_idx])
            added_at = parse_date(row[date_idx])
            if not city or added_at is None:
                continue
            if city.lower() in {"город", "city"}:
                continue
            records.append(Application(city=city, added_at=added_at))
    return records


def read_applications_xlsx(
    path: str | Path,
    *,
    worksheet_name: str | None = None,
    city_column: str | int = "C",
    date_column: str | int = "J",
) -> list[Application]:
    try:
        import openpyxl  # type: ignore
    except ImportError as exc:
        raise RuntimeError("Reading .xlsx files needs: pip install openpyxl") from exc

    city_idx = column_index(city_column)
    date_idx = column_index(date_column)
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    if worksheet_name:
        if worksheet_name not in workbook.sheetnames:
            raise RuntimeError(f"worksheet {worksheet_name!r} not found; available: {workbook.sheetnames}")
        sheet = workbook[worksheet_name]
    else:
        sheet = workbook[workbook.sheetnames[0]]

    records: list[Application] = []
    for row in sheet.iter_rows(values_only=True):
        if row is None or len(row) <= max(city_idx, date_idx):
            continue
        city = normalize_city(row[city_idx])
        added_at = parse_date(row[date_idx])
        if not city or added_at is None:
            continue
        if city.lower() in {"город", "city"}:
            continue
        records.append(Application(city=city, added_at=added_at))
    workbook.close()
    return records


def read_applications_table(
    path: str | Path,
    *,
    worksheet_name: str | None = None,
    city_column: str | int = "C",
    date_column: str | int = "J",
    delimiter: str = ",",
) -> list[Application]:
    source = Path(path)
    suffix = source.suffix.lower()
    if suffix == ".gsheet":
        raise RuntimeError(
            "A .gsheet file is only a Google Drive shortcut, not spreadsheet data. "
            "Export the sheet as .xlsx/.csv, or use service-account/OAuth access."
        )
    if suffix in {".xlsx", ".xlsm"}:
        return read_applications_xlsx(
            source,
            worksheet_name=worksheet_name,
            city_column=city_column,
            date_column=date_column,
        )
    return read_applications_csv(
        source,
        city_column=city_column,
        date_column=date_column,
        delimiter=delimiter,
    )


def write_normalized_csv(records: Iterable[Application], path: str | Path) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["city", "date"])
        for item in records:
            writer.writerow([item.city, item.added_at.isoformat()])


def read_normalized_csv(path: str | Path) -> list[Application]:
    records: list[Application] = []
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            city = normalize_city(row.get("city", ""))
            added_at = parse_date(row.get("date", ""))
            if city and added_at:
                records.append(Application(city=city, added_at=added_at))
    return records


def fetch_public_sheet_csv(sheet_id: str, gid: str, output: str | Path) -> Path:
    url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={gid}"
    request = urllib.request.Request(url, headers={"User-Agent": "gTracker/0.1"})
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            content_type = response.headers.get("content-type", "")
            payload = response.read()
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Google Sheets CSV export failed: HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Google Sheets CSV export failed: {exc.reason}") from exc

    sample = payload[:300].decode("utf-8", errors="ignore").lower()
    if "text/html" in content_type or "<html" in sample or "accounts.google" in sample:
        raise RuntimeError(
            "Google returned an HTML login/access page, not CSV. "
            "Use a public/published sheet or a service-account workflow."
        )
    target.write_bytes(payload)
    return target


def fetch_private_sheet_with_service_account(
    *,
    spreadsheet_id: str,
    worksheet_name: str,
    service_account_json: str | Path,
    output: str | Path,
) -> Path:
    try:
        import gspread  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "Private Google Sheets access needs optional packages: "
            "pip install gspread google-auth"
        ) from exc

    client = gspread.service_account(filename=str(service_account_json))
    sheet = client.open_by_key(spreadsheet_id).worksheet(worksheet_name)
    rows: Sequence[Sequence[str]] = sheet.get_all_values()
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerows(rows)
    return target


def fetch_private_sheet_with_oauth(
    *,
    spreadsheet_id: str,
    worksheet_name: str,
    oauth_client_json: str | Path,
    token_json: str | Path,
    output: str | Path,
) -> Path:
    try:
        import gspread  # type: ignore
        from google.auth.transport.requests import Request  # type: ignore
        from google.oauth2.credentials import Credentials  # type: ignore
        from google_auth_oauthlib.flow import InstalledAppFlow  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "OAuth access needs optional packages: "
            "pip install gspread google-auth google-auth-oauthlib"
        ) from exc

    scopes = ["https://www.googleapis.com/auth/spreadsheets.readonly"]
    token_path = Path(token_json)
    credentials = None

    if token_path.exists():
        credentials = Credentials.from_authorized_user_file(str(token_path), scopes)
    if credentials and credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())
    if not credentials or not credentials.valid:
        flow = InstalledAppFlow.from_client_secrets_file(str(oauth_client_json), scopes)
        credentials = flow.run_local_server(port=0)

    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(credentials.to_json(), encoding="utf-8")

    client = gspread.authorize(credentials)
    sheet = client.open_by_key(spreadsheet_id).worksheet(worksheet_name)
    rows: Sequence[Sequence[str]] = sheet.get_all_values()
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerows(rows)
    return target


def applications_summary(records: Sequence[Application]) -> dict[str, object]:
    by_city: dict[str, int] = {}
    dates = []
    for item in records:
        by_city[item.city] = by_city.get(item.city, 0) + 1
        dates.append(item.added_at)
    return {
        "rows": len(records),
        "cities": len(by_city),
        "first_date": min(dates).isoformat() if dates else None,
        "last_date": max(dates).isoformat() if dates else None,
        "top_cities": sorted(by_city.items(), key=lambda pair: (-pair[1], pair[0]))[:10],
    }


def write_summary_json(records: Sequence[Application], path: str | Path) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(applications_summary(records), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
