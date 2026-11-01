# gTracker

> **Archived.** This repository is no longer maintained here and is kept read-only for reference.


Python tools for building animated application maps from tabular data. The
default use case is a cumulative map of applications by city and date, exported
as GIF and MP4.

The input table may contain personal data, but the normalized working file keeps
only two fields:

- city, by default column `C`;
- application date, by default column `J`.

Names, emails, phone numbers and comments are not copied into
`data/applications.csv`.

## Installation

Use Python 3.10+.

```bash
cd gTracker
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

MP4 export requires `ffmpeg` in `PATH`. GIF export works with Python
dependencies only.

## Quick Test

Render the bundled anonymized sample:

```bash
python scripts/render_subscriber_map.py \
  --input examples/sample_applications.csv \
  --raw \
  --scope russia \
  --download-map \
  --no-mp4
```

Output:

- `output/subscribers_map.gif`
- `output/frames/frame_0001.png`, etc.

`--download-map` downloads a Natural Earth GeoJSON file into `data/`. After the
first run, it can be omitted.

## Input Formats

### Normalized CSV

Use this when you already have a file with columns `city,date`:

```bash
python scripts/render_subscriber_map.py \
  --input data/applications.csv \
  --scope russia
```

### Raw CSV Export

Use this when the source file is a direct spreadsheet export and city/date are
still in spreadsheet columns:

```bash
python scripts/render_subscriber_map.py \
  --input path/to/export.csv \
  --raw \
  --city-column C \
  --date-column J \
  --scope russia
```

### Excel Export

Use this for a manually exported `.xlsx` file:

```bash
python scripts/render_subscriber_map.py \
  --input path/to/applications.xlsx \
  --raw \
  --worksheet "Заявки" \
  --city-column C \
  --date-column J \
  --scope russia
```

A `.gsheet` file from a mounted Google Drive is only a shortcut and does not
contain spreadsheet cells. Export the sheet as `.xlsx` or `.csv`, or use Google
Sheets API access.

## Google Sheets

Google Sheets access requires a spreadsheet id:

```bash
export GTRACKER_SHEET_ID="your-spreadsheet-id"
export GTRACKER_GID="0"
export GTRACKER_WORKSHEET="Заявки"
```

You can also pass these values directly with `--sheet-id`, `--gid` and
`--worksheet`.

### Public or Published Sheet

For a public CSV export:

```bash
python scripts/fetch_google_sheet.py \
  --sheet-id "$GTRACKER_SHEET_ID" \
  --gid "$GTRACKER_GID" \
  --output data/applications.csv
```

Then render:

```bash
python scripts/render_subscriber_map.py \
  --input data/applications.csv \
  --scope russia \
  --download-map
```

### Private Sheet, Local OAuth

This is convenient for a personal workstation. Google opens a browser once,
then stores a refresh token in `credentials/token.json`.

1. In Google Cloud Console, enable Google Sheets API.
2. Create an OAuth client of type **Desktop app**.
3. Save the client JSON as `credentials/oauth-client.json`.
4. If the OAuth app is in testing mode, add your Google account as a test user.

Fetch and render in one command:

```bash
python scripts/build_from_google.py \
  --sheet-id "$GTRACKER_SHEET_ID" \
  --oauth-client credentials/oauth-client.json \
  --token credentials/token.json \
  --scope russia \
  --download-map \
  --geocode-missing
```

This is the recommended local workflow when the script runs on your own machine.

### Private Sheet, Service Account

This is better for a server or unattended worker.

1. Create a Google Cloud service account.
2. Download its JSON key.
3. Share the spreadsheet with the service account email.
4. Run:

```bash
python scripts/build_from_google.py \
  --sheet-id "$GTRACKER_SHEET_ID" \
  --service-account credentials/service-account.json \
  --scope russia \
  --download-map \
  --geocode-missing
```

Do not pass a Google account login/password. Google Sheets API does not support
that access pattern.

## Visual Options

The default style uses a light `#F5F7FD` background, glowing map outlines,
glowing city points and nearest-neighbor links.

Useful options:

```bash
--title "Custom title"
--scope russia          # russia, europe, world
--date-mode events      # one frame per date with at least one application
--date-mode daily       # regular timeline
--step-days 7           # useful with --date-mode daily
--gif-fps 1
--mp4-fps 2
--hold-first 2
--hold-last 10
--label-top 8
--network-neighbors 2   # 0 hides links, 1 is calmer, 2 is default
--no-zero-frame         # start from first application instead of counter 0
```

Example with a slower final pause:

```bash
python scripts/build_from_google.py \
  --sheet-id "$GTRACKER_SHEET_ID" \
  --oauth-client credentials/oauth-client.json \
  --token credentials/token.json \
  --scope russia \
  --download-map \
  --geocode-missing \
  --network-neighbors 1 \
  --hold-last 20
```

## Geocoding

The package includes seed coordinates for common cities. Missing cities can be
resolved through Nominatim:

```bash
--geocode-missing
```

Resolved coordinates are cached in `data/city_cache.csv`. Review this file if
the source table contains non-standard city strings such as free-form comments.

For repeated Nominatim use, set a descriptive User-Agent:

```bash
export GTRACKER_USER_AGENT="your-project-name/1.0"
```

For non-Russian data, change the geocoding bias:

```bash
--country-bias ""
```

or

```bash
--country-bias "Kazakhstan"
```

## Local Automation

For a local scheduled workflow:

1. Keep credentials in `credentials/`.
2. Keep `GTRACKER_SHEET_ID`, `GTRACKER_GID` and `GTRACKER_WORKSHEET` in your
   shell profile, launch agent, or private `.env` wrapper.
3. Run `scripts/build_from_google.py`.
4. Copy `output/subscribers_map.mp4` or `output/subscribers_map.gif` to the
   shared folder used by the publishing team.

On macOS, a `launchd` user agent is usually more reliable than `cron` for jobs
that depend on user-mounted drives and browser-created OAuth tokens.

## Files Safe for Git

Commit source code, documentation and anonymized examples:

- `gtracker/`
- `scripts/`
- `examples/`
- `requirements.txt`
- `README.md`
- `.gitignore`

Do not commit:

- `credentials/`
- `credentials/*.json`
- `data/raw_applications.csv`
- `data/applications.csv`
- `data/applications_summary.json`
- `data/city_cache.csv`
- `data/ne_110m_admin_0_countries.geojson`
- `output/`
- `.cache/`

These paths are ignored by `.gitignore`.
