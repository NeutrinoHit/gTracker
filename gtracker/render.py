from __future__ import annotations

import datetime as dt
import json
import math
import os
import shutil
import subprocess
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path
from typing import Iterable

os.environ.setdefault("XDG_CACHE_HOME", str(Path(".cache").resolve()))
os.environ.setdefault("MPLCONFIGDIR", str(Path(".cache/matplotlib").resolve()))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patheffects as path_effects
from matplotlib.collections import LineCollection
from matplotlib.patches import FancyBboxPatch
from PIL import Image

from .data import Application
from .geocode import CityLocation, canonical_city


WORLD_GEOJSON_URL = (
    "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/"
    "geojson/ne_110m_admin_0_countries.geojson"
)


EXTENTS = {
    "russia": (19.0, 180.0, 40.0, 82.0),
    "world": (-180.0, 180.0, -58.0, 82.0),
    "europe": (-12.0, 45.0, 34.0, 72.0),
}


MAP_BACKGROUND = "#F5F7FD"
MAP_DARK_BLUE = "#0B2E59"
MAP_LINE_BLUE = "#113D73"
MAP_GLOW_BLUE = "#5CAEFF"
POINT_BLUE = "#1268B3"
POINT_GLOW = "#2EA7FF"
POINT_CORE = "#FFFFFF"
NETWORK_BLUE = "#48B8FF"


def ensure_geojson(path: str | Path, *, download: bool = False) -> Path | None:
    target = Path(path)
    if target.exists():
        return target
    if not download:
        return None
    target.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(WORLD_GEOJSON_URL, headers={"User-Agent": "gTracker/0.1"})
    with urllib.request.urlopen(request, timeout=60) as response:
        target.write_bytes(response.read())
    return target


def iter_geojson_polygons(path: str | Path) -> Iterable[list[tuple[float, float]]]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    for feature in data.get("features", []):
        geometry = feature.get("geometry") or {}
        kind = geometry.get("type")
        coords = geometry.get("coordinates") or []
        if kind == "Polygon":
            for ring in coords[:1]:
                yield [(float(lon), float(lat)) for lon, lat in ring]
        elif kind == "MultiPolygon":
            for polygon in coords:
                if polygon:
                    ring = polygon[0]
                    yield [(float(lon), float(lat)) for lon, lat in ring]


def iter_geojson_segments(path: str | Path) -> tuple[list[list[tuple[float, float]]], list[list[tuple[float, float]]]]:
    segments: dict[tuple[tuple[float, float], tuple[float, float]], list[tuple[float, float]]] = {}
    counts: Counter[tuple[tuple[float, float], tuple[float, float]]] = Counter()
    for ring in iter_geojson_polygons(path):
        for start, end in zip(ring, ring[1:]):
            if abs(start[0] - end[0]) > 180:
                continue
            first = (round(start[0], 4), round(start[1], 4))
            second = (round(end[0], 4), round(end[1], 4))
            key = tuple(sorted((first, second)))
            counts[key] += 1
            segments.setdefault(key, [start, end])

    internal = []
    external = []
    for key, segment in segments.items():
        if counts[key] > 1:
            internal.append(segment)
        else:
            external.append(segment)
    return internal, external


def date_range(start: dt.date, end: dt.date, step_days: int) -> list[dt.date]:
    days = []
    current = start
    while current <= end:
        days.append(current)
        current += dt.timedelta(days=step_days)
    if days and days[-1] != end:
        days.append(end)
    return days


def frame_dates(records: list[Application], *, mode: str = "daily", step_days: int = 1) -> list[dt.date]:
    if not records:
        return []
    if mode == "events":
        return sorted({item.added_at for item in records})
    return date_range(min(item.added_at for item in records), max(item.added_at for item in records), step_days)


def cumulative_counts(records: list[Application], until: dt.date) -> Counter[str]:
    counts: Counter[str] = Counter()
    for item in records:
        if item.added_at <= until:
            counts[canonical_city(item.city)] += 1
    return counts


def plural_ru(number: int, one: str, few: str, many: str) -> str:
    tail = number % 100
    if 11 <= tail <= 14:
        return many
    last = number % 10
    if last == 1:
        return one
    if 2 <= last <= 4:
        return few
    return many


def build_city_network(
    points: list[tuple[str, float, float, int]],
    *,
    neighbors: int = 2,
    max_edges: int = 42,
) -> list[list[tuple[float, float]]]:
    if len(points) < 2 or neighbors <= 0:
        return []

    mean_lat = sum(lat for _, _, lat, _ in points) / len(points)
    lon_scale = max(0.2, math.cos(math.radians(mean_lat)))
    candidates: list[tuple[float, int, int]] = []
    for left_index, (_, left_lon, left_lat, _) in enumerate(points):
        distances = []
        for right_index, (_, right_lon, right_lat, _) in enumerate(points):
            if left_index == right_index:
                continue
            distance = math.hypot((left_lon - right_lon) * lon_scale, left_lat - right_lat)
            distances.append((distance, right_index))
        for distance, right_index in sorted(distances)[:neighbors]:
            candidates.append((distance, left_index, right_index))

    edges = []
    seen = set()
    for distance, left_index, right_index in sorted(candidates):
        key = tuple(sorted((left_index, right_index)))
        if key in seen:
            continue
        seen.add(key)
        edges.append((distance, left_index, right_index))
        if len(edges) >= max_edges:
            break

    return [
        [(points[left_index][1], points[left_index][2]), (points[right_index][1], points[right_index][2])]
        for _, left_index, right_index in edges
    ]


def draw_background(ax, *, extent: tuple[float, float, float, float], geojson_path: Path | None) -> None:
    xmin, xmax, ymin, ymax = extent
    ax.set_xlim(xmin, xmax)
    ax.set_ylim(ymin, ymax)
    ax.figure.patch.set_facecolor(MAP_BACKGROUND)
    ax.set_facecolor(MAP_BACKGROUND)
    if geojson_path:
        internal, external = iter_geojson_segments(geojson_path)
        for linewidth, alpha in ((12.0, 0.08), (7.0, 0.14), (3.2, 0.24)):
            ax.add_collection(
                LineCollection(
                    external,
                    colors=MAP_GLOW_BLUE,
                    linewidths=linewidth,
                    alpha=alpha,
                    zorder=1,
                    capstyle="round",
                    joinstyle="round",
                )
            )
        ax.add_collection(
            LineCollection(
                internal,
                colors=NETWORK_BLUE,
                linewidths=0.42,
                alpha=0.38,
                zorder=2,
                capstyle="round",
                joinstyle="round",
            )
        )
        ax.add_collection(
            LineCollection(
                external,
                colors=MAP_GLOW_BLUE,
                linewidths=1.25,
                alpha=0.88,
                zorder=3,
                capstyle="round",
                joinstyle="round",
            )
        )
    else:
        ax.text(
            0.5,
            0.5,
            "map background not downloaded",
            transform=ax.transAxes,
            ha="center",
            va="center",
            color="#9aa5ad",
            fontsize=16,
        )
    ax.grid(color="#dce8f6", linewidth=0.65, alpha=0.72)
    ax.tick_params(left=False, bottom=False, labelleft=False, labelbottom=False)
    ax.set_xlabel("")
    ax.set_ylabel("")
    for spine in ax.spines.values():
        spine.set_color(MAP_DARK_BLUE)
        spine.set_linewidth(1.2)
        spine.set_alpha(0.32)
        spine.set_path_effects(
            [
                path_effects.Stroke(linewidth=4.0, foreground=MAP_GLOW_BLUE, alpha=0.14),
                path_effects.Normal(),
            ]
        )


def render_frame(
    *,
    records: list[Application],
    locations: dict[str, CityLocation],
    until: dt.date,
    frame_path: str | Path,
    title: str,
    scope: str,
    geojson_path: Path | None,
    dpi: int = 140,
    label_top: int = 8,
    scale_max_count: int | None = None,
    label_cities: list[str] | None = None,
    date_label: str | None = None,
    network_neighbors: int = 2,
) -> None:
    counts = cumulative_counts(records, until)
    extent = EXTENTS[scope]
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=dpi)
    draw_background(ax, extent=extent, geojson_path=geojson_path)

    points = []
    for city, count in counts.items():
        loc = locations.get(city)
        if not loc:
            continue
        lon, lat = loc.lon, loc.lat
        if extent[0] <= lon <= extent[1] and extent[2] <= lat <= extent[3]:
            points.append((city, lon, lat, count))

    if points:
        max_count = scale_max_count or max(count for _, _, _, count in points)
        max_count = max(1, max_count)
        weights = [math.sqrt(count / max_count) for _, _, _, count in points]
        sizes = [60 + 740 * weight for weight in weights]
        longitudes = [lon for _, lon, _, _ in points]
        latitudes = [lat for _, _, lat, _ in points]
        network = build_city_network(points, neighbors=network_neighbors)
        if network:
            for linewidth, alpha in ((9.0, 0.035), (4.8, 0.08), (2.2, 0.16)):
                ax.add_collection(
                    LineCollection(
                        network,
                        colors=NETWORK_BLUE,
                        linewidths=linewidth,
                        alpha=alpha,
                        zorder=4,
                        capstyle="round",
                    )
                )
            ax.add_collection(
                LineCollection(
                    network,
                    colors=NETWORK_BLUE,
                    linewidths=0.95,
                    alpha=0.72,
                    zorder=5,
                    capstyle="round",
                )
            )
            ax.add_collection(
                LineCollection(
                    network,
                    colors=POINT_CORE,
                    linewidths=0.32,
                    alpha=0.82,
                    zorder=5.2,
                    capstyle="round",
                )
            )
        for multiplier, alpha in ((8.0, 0.06), (4.8, 0.11), (2.35, 0.20)):
            ax.scatter(
                longitudes,
                latitudes,
                s=[size * multiplier for size in sizes],
                c=POINT_GLOW,
                alpha=alpha,
                edgecolors="none",
                zorder=6,
            )
        ax.scatter(
            longitudes,
            latitudes,
            s=sizes,
            c=POINT_BLUE,
            alpha=0.58,
            edgecolors=POINT_CORE,
            linewidths=1.15,
            zorder=7,
        )
        ax.scatter(
            longitudes,
            latitudes,
            s=[30 + 125 * weight for weight in weights],
            c=POINT_CORE,
            alpha=0.98,
            edgecolors="#DDF6FF",
            linewidths=0.9,
            zorder=8,
        )
        ax.scatter(
            longitudes,
            latitudes,
            s=[8 + 22 * weight for weight in weights],
            c="#E9FBFF",
            alpha=1.0,
            edgecolors="none",
            zorder=9,
        )
        if label_cities:
            label_set = set(label_cities[:label_top])
            labeled_points = [point for point in points if point[0] in label_set]
            labeled_points.sort(key=lambda item: label_cities.index(item[0]))
        else:
            labeled_points = sorted(points, key=lambda item: -item[3])[:label_top]
        for city, lon, lat, count in labeled_points:
            label = ax.text(
                lon,
                lat,
                f" {city} {count}",
                fontsize=8,
                fontweight="bold",
                color=MAP_DARK_BLUE,
                ha="left",
                va="center",
                zorder=8,
            )
            label.set_path_effects(
                [
                    path_effects.Stroke(linewidth=3.0, foreground=MAP_BACKGROUND, alpha=0.96),
                    path_effects.Normal(),
                ]
            )

    ax.set_title(title, loc="left", fontsize=18, fontweight="bold", color=MAP_DARK_BLUE, pad=12)
    total = sum(counts.values())
    city_count = len(counts)
    counter_box = FancyBboxPatch(
        (0.765, 0.775),
        0.215,
        0.185,
        boxstyle="round,pad=0.018,rounding_size=0.022",
        transform=ax.transAxes,
        linewidth=1.0,
        facecolor="#ffffff",
        edgecolor="#b7cbe4",
        alpha=0.88,
        zorder=10,
    )
    ax.add_patch(counter_box)
    ax.text(
        0.955,
        0.905,
        f"{total}",
        transform=ax.transAxes,
        fontsize=42,
        fontweight="bold",
        color=MAP_DARK_BLUE,
        ha="right",
        va="center",
        zorder=11,
    )
    ax.text(
        0.955,
        0.845,
        plural_ru(total, "заявка", "заявки", "заявок"),
        transform=ax.transAxes,
        fontsize=15,
        fontweight="bold",
        color=MAP_DARK_BLUE,
        ha="right",
        va="center",
        zorder=11,
    )
    ax.text(
        0.955,
        0.805,
        f"{date_label or until.strftime('%d.%m.%Y')} · {city_count} {plural_ru(city_count, 'город', 'города', 'городов')}",
        transform=ax.transAxes,
        fontsize=10,
        color="#59718F",
        ha="right",
        va="center",
        zorder=11,
    )
    fig.tight_layout()
    Path(frame_path).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(frame_path)
    plt.close(fig)


def write_gif(frame_paths: list[Path], output: str | Path, *, fps: int = 1) -> None:
    images = [Image.open(path).convert("P", palette=Image.Palette.ADAPTIVE) for path in frame_paths]
    if not images:
        raise RuntimeError("no frames to write")
    duration_ms = int(1000 / fps)
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    images[0].save(
        target,
        save_all=True,
        append_images=images[1:],
        optimize=True,
        duration=duration_ms,
        loop=0,
    )


def write_mp4(frame_dir: str | Path, output: str | Path, *, fps: int = 2) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found; install ffmpeg or use GIF output only")
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg,
        "-y",
        "-loglevel",
        "error",
        "-framerate",
        str(fps),
        "-i",
        str(Path(frame_dir) / "frame_%04d.png"),
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(target),
    ]
    subprocess.run(cmd, check=True)


def render_animation(
    *,
    records: list[Application],
    locations: dict[str, CityLocation],
    output_gif: str | Path | None,
    output_mp4: str | Path | None,
    frame_dir: str | Path,
    scope: str = "russia",
    geojson_path: Path | None = None,
    title: str = "Физика нейтрино и астрофизика: география заявок",
    date_mode: str = "daily",
    step_days: int = 1,
    gif_fps: int = 1,
    mp4_fps: int = 2,
    hold_first: int = 2,
    hold_last: int = 10,
    label_top: int = 8,
    include_zero_frame: bool = True,
    network_neighbors: int = 2,
) -> list[Path]:
    if scope not in EXTENTS:
        raise ValueError(f"unknown scope {scope!r}; choose one of {', '.join(EXTENTS)}")
    dates = frame_dates(records, mode=date_mode, step_days=step_days)
    frame_root = Path(frame_dir)
    frame_root.mkdir(parents=True, exist_ok=True)
    for old_frame in frame_root.glob("frame_*.png"):
        old_frame.unlink()
    final_day = max(item.added_at for item in records)
    final_counts = cumulative_counts(records, final_day)
    scale_max_count = max(final_counts.values(), default=1)
    label_cities = [city for city, _ in final_counts.most_common(label_top)]
    frame_paths = []
    if include_zero_frame:
        first_day = min(item.added_at for item in records)
        frame_path = frame_root / f"frame_{len(frame_paths) + 1:04d}.png"
        render_frame(
            records=records,
            locations=locations,
            until=first_day - dt.timedelta(days=1),
            frame_path=frame_path,
            title=title,
            scope=scope,
            geojson_path=geojson_path,
            label_top=label_top,
            scale_max_count=scale_max_count,
            label_cities=label_cities,
            date_label="старт",
            network_neighbors=network_neighbors,
        )
        frame_paths.append(frame_path)
        for _ in range(max(0, hold_first)):
            hold_path = frame_root / f"frame_{len(frame_paths) + 1:04d}.png"
            shutil.copyfile(frame_path, hold_path)
            frame_paths.append(hold_path)
    for day in dates:
        frame_path = frame_root / f"frame_{len(frame_paths) + 1:04d}.png"
        render_frame(
            records=records,
            locations=locations,
            until=day,
            frame_path=frame_path,
            title=title,
            scope=scope,
            geojson_path=geojson_path,
            label_top=label_top,
            scale_max_count=scale_max_count,
            label_cities=label_cities,
            network_neighbors=network_neighbors,
        )
        frame_paths.append(frame_path)
        if len(frame_paths) == 1:
            for _ in range(max(0, hold_first)):
                hold_path = frame_root / f"frame_{len(frame_paths) + 1:04d}.png"
                shutil.copyfile(frame_path, hold_path)
                frame_paths.append(hold_path)
    if frame_paths:
        last_frame = frame_paths[-1]
        for _ in range(max(0, hold_last)):
            hold_path = frame_root / f"frame_{len(frame_paths) + 1:04d}.png"
            shutil.copyfile(last_frame, hold_path)
            frame_paths.append(hold_path)
    if output_gif:
        write_gif(frame_paths, output_gif, fps=gif_fps)
    if output_mp4:
        write_mp4(frame_root, output_mp4, fps=mp4_fps)
    return frame_paths
