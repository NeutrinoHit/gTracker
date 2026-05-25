#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gtracker.data import read_applications_table, read_normalized_csv  # noqa: E402
from gtracker.geocode import resolve_locations, save_city_cache  # noqa: E402
from gtracker.render import ensure_geojson, render_animation  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Render animated subscriber/application map.")
    parser.add_argument("--input", default="data/applications.csv")
    parser.add_argument("--raw", action="store_true", help="Treat input as raw sheet CSV/XLSX with spreadsheet columns.")
    parser.add_argument("--worksheet", help="Worksheet name for .xlsx raw input, e.g. 'Заявки'.")
    parser.add_argument("--city-column", default="C")
    parser.add_argument("--date-column", default="J")
    parser.add_argument("--city-cache", default="data/city_cache.csv")
    parser.add_argument("--geocode-missing", action="store_true")
    parser.add_argument("--country-bias", default="Russia")
    parser.add_argument("--scope", choices=["russia", "world", "europe"], default="russia")
    parser.add_argument("--geojson", default="data/ne_110m_admin_0_countries.geojson")
    parser.add_argument("--download-map", action="store_true")
    parser.add_argument("--frames", default="output/frames")
    parser.add_argument("--gif", default="output/subscribers_map.gif")
    parser.add_argument("--mp4", default="output/subscribers_map.mp4")
    parser.add_argument("--no-gif", action="store_true")
    parser.add_argument("--no-mp4", action="store_true")
    parser.add_argument("--date-mode", choices=["daily", "events"], default="events")
    parser.add_argument("--step-days", type=int, default=1)
    parser.add_argument("--gif-fps", type=int, default=1)
    parser.add_argument("--mp4-fps", type=int, default=2)
    parser.add_argument("--hold-first", type=int, default=2, help="Extra copies of the first frame.")
    parser.add_argument("--hold-last", type=int, default=10, help="Extra copies of the final frame.")
    parser.add_argument("--label-top", type=int, default=8, help="How many final top cities to label.")
    parser.add_argument("--network-neighbors", type=int, default=2, help="Nearest glowing links per city; use 0 to hide links.")
    parser.add_argument("--no-zero-frame", action="store_true", help="Start immediately from the first event.")
    parser.add_argument(
        "--title",
        default="Физика нейтрино и астрофизика: география заявок",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.raw:
        records = read_applications_table(
            args.input,
            worksheet_name=args.worksheet,
            city_column=args.city_column,
            date_column=args.date_column,
        )
    else:
        records = read_normalized_csv(args.input)
    if not records:
        print("no applications found", file=sys.stderr)
        return 1

    locations, missing = resolve_locations(
        [item.city for item in records],
        cache_path=args.city_cache,
        geocode_missing=args.geocode_missing,
        country_bias=args.country_bias,
    )
    save_city_cache(args.city_cache, locations)
    if missing:
        print("cities without coordinates:", ", ".join(missing), file=sys.stderr)

    geojson_path = ensure_geojson(args.geojson, download=args.download_map)
    frame_paths = render_animation(
        records=records,
        locations=locations,
        output_gif=None if args.no_gif else args.gif,
        output_mp4=None if args.no_mp4 else args.mp4,
        frame_dir=args.frames,
        scope=args.scope,
        geojson_path=geojson_path,
        title=args.title,
        date_mode=args.date_mode,
        step_days=args.step_days,
        gif_fps=args.gif_fps,
        mp4_fps=args.mp4_fps,
        hold_first=args.hold_first,
        hold_last=args.hold_last,
        label_top=args.label_top,
        include_zero_frame=not args.no_zero_frame,
        network_neighbors=args.network_neighbors,
    )
    print(f"frames: {len(frame_paths)} in {args.frames}")
    if not args.no_gif:
        print(f"gif: {args.gif}")
    if not args.no_mp4:
        print(f"mp4: {args.mp4}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
