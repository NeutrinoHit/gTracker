from __future__ import annotations

import csv
import json
import os
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .data import normalize_city


@dataclass(frozen=True)
class CityLocation:
    city: str
    lat: float
    lon: float
    source: str = "cache"


ALIASES = {
    "мск": "Москва",
    "москва": "Москва",
    "санкт-петербург": "Санкт-Петербург",
    "спб": "Санкт-Петербург",
    "питер": "Санкт-Петербург",
    "нижний новгород": "Нижний Новгород",
    "н. новгород": "Нижний Новгород",
    "ростов-на-дону": "Ростов-на-Дону",
    "екатеринбург": "Екатеринбург",
    "казань": "Казань",
    "дубна": "Дубна",
    "софия": "София",
}


SEED_LOCATIONS = {
    "Москва": (55.7558, 37.6173),
    "Дубна": (56.7418, 37.1757),
    "Казань": (55.7961, 49.1064),
    "Санкт-Петербург": (59.9386, 30.3141),
    "Долгопрудный": (55.9385, 37.5101),
    "Троицк": (55.48498, 37.30736),
    "Пущино": (54.8324, 37.6216),
    "Протвино": (54.8706, 37.2183),
    "Нижний Новгород": (56.3269, 44.0059),
    "Новосибирск": (55.0084, 82.9357),
    "Томск": (56.4846, 84.9482),
    "Екатеринбург": (56.8389, 60.6057),
    "Самара": (53.1959, 50.1002),
    "Саратов": (51.5336, 46.0343),
    "Уфа": (54.7351, 55.9587),
    "Пермь": (58.0105, 56.2502),
    "Краснодар": (45.0355, 38.9753),
    "Ростов-на-Дону": (47.2357, 39.7015),
    "Воронеж": (51.6608, 39.2003),
    "Иркутск": (52.2864, 104.2807),
    "Владивосток": (43.1155, 131.8855),
    "Калининград": (54.7104, 20.4522),
    "Сочи": (43.5853, 39.7203),
    "Волгоград": (48.7080, 44.5133),
    "Челябинск": (55.1644, 61.4368),
    "Омск": (54.9885, 73.3242),
    "Красноярск": (56.0153, 92.8932),
    "Астрахань": (46.3497, 48.0408),
    "Владимир": (56.1290, 40.4066),
    "Тверь": (56.8587, 35.9176),
    "Ярославль": (57.6261, 39.8845),
    "София": (42.6977, 23.3219),
}


def canonical_city(city: str) -> str:
    clean = normalize_city(city)
    return ALIASES.get(clean.lower(), clean)


def seed_locations() -> dict[str, CityLocation]:
    return {
        city: CityLocation(city=city, lat=lat, lon=lon, source="seed")
        for city, (lat, lon) in SEED_LOCATIONS.items()
    }


def load_city_cache(path: str | Path) -> dict[str, CityLocation]:
    locations = seed_locations()
    cache = Path(path)
    if not cache.exists():
        return locations
    with cache.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            city = canonical_city(row.get("city", ""))
            if not city:
                continue
            try:
                lat = float(row["lat"])
                lon = float(row["lon"])
            except (KeyError, TypeError, ValueError):
                continue
            locations[city] = CityLocation(
                city=city,
                lat=lat,
                lon=lon,
                source=row.get("source", "cache") or "cache",
            )
    return locations


def save_city_cache(path: str | Path, locations: dict[str, CityLocation]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["city", "lat", "lon", "source"])
        for city in sorted(locations):
            loc = locations[city]
            writer.writerow([loc.city, f"{loc.lat:.7f}", f"{loc.lon:.7f}", loc.source])


def geocode_nominatim(city: str, *, country_bias: str = "Russia") -> CityLocation | None:
    query = f"{city}, {country_bias}" if country_bias else city
    params = urllib.parse.urlencode({"format": "json", "limit": 1, "q": query})
    url = f"https://nominatim.openstreetmap.org/search?{params}"
    request = urllib.request.Request(
        url,
        headers={"User-Agent": os.environ.get("GTRACKER_USER_AGENT", "gTracker/0.1")},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not payload:
        return None
    item = payload[0]
    return CityLocation(
        city=city,
        lat=float(item["lat"]),
        lon=float(item["lon"]),
        source="nominatim",
    )


def resolve_locations(
    cities: list[str],
    *,
    cache_path: str | Path,
    geocode_missing: bool = False,
    country_bias: str = "Russia",
    sleep_seconds: float = 1.0,
) -> tuple[dict[str, CityLocation], list[str]]:
    locations = load_city_cache(cache_path)
    missing: list[str] = []
    changed = False
    for raw_city in sorted({canonical_city(city) for city in cities if canonical_city(city)}):
        if raw_city in locations:
            continue
        if geocode_missing:
            found = geocode_nominatim(raw_city, country_bias=country_bias)
            time.sleep(sleep_seconds)
            if found:
                locations[raw_city] = found
                changed = True
                continue
        missing.append(raw_city)
    if changed:
        save_city_cache(cache_path, locations)
    return locations, missing
