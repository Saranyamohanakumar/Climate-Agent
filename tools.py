"""Tools the agent can use. Python does all the maths here, not the AI model."""

import calendar
import csv
import datetime as dt
import io
import json
import re
import statistics
from pathlib import Path

import requests

# SMHI is the Swedish weather service. Its open data needs no key, licence CC BY 4.0.
# Parameter 2 is the average temperature of a day.
SMHI = "https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/2/station"
FIRST_YEAR = 1950
NORMAL_YEARS = range(1991, 2021)  # 1991 to 2020, the usual 30 years for "normal" weather
UNUSUAL = 27  # out of 30 normal years, so the most extreme 10 percent

# SMHI station numbers. Some places have an old station that was replaced by a new one.
PLACES = {
    "Uppsala": [97520, 97510],
    "Stockholm": [98210, 98230],
    "Linköping": [85240],
    "Luleå": [162860],
}


def _download(station):
    """All daily temperatures of one station. Returns {"2026-12-01": 3.4, ...}."""
    days = {}
    # The archive has checked data, but not the last 3 months.
    response = requests.get(f"{SMHI}/{station}/period/corrected-archive/data.csv", timeout=120)
    response.raise_for_status()
    for row in csv.reader(io.StringIO(response.content.decode("utf-8-sig")), delimiter=";"):
        # A data row looks like: from; to; date; temperature; quality
        if len(row) > 4 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", row[2]):
            days[row[2]] = float(row[3])
    # The last 4 months. A closed station does not have this file and answers 404.
    response = requests.get(f"{SMHI}/{station}/period/latest-months/data.json", timeout=60)
    if response.status_code != 404:
        response.raise_for_status()
        for item in response.json()["value"]:
            days.setdefault(item["ref"], float(item["value"]))
    return days


def load_temperatures(place):
    """Average temperature of every day since 1950. Returns {date: temperature}."""
    if place not in PLACES:
        raise ValueError(f"Unknown place {place}. Choose one of {list(PLACES)}")
    # Keep a copy for the rest of the day, so the big download happens only once.
    saved = Path("data") / f"{place}_{dt.date.today()}.json"
    if saved.exists():
        days = json.loads(saved.read_text(encoding="utf-8"))
    else:
        print(f"  downloading measurements for {place}...")
        days = {}
        for station in PLACES[place]:
            days.update(_download(station))
        saved.parent.mkdir(exist_ok=True)
        saved.write_text(json.dumps(days), encoding="utf-8")
    dates = {dt.date.fromisoformat(day): value for day, value in days.items()}
    return {day: dates[day] for day in sorted(dates) if day.year >= FIRST_YEAR}


def month_averages(place, month, last_day=31):
    """Average temperature of one month in every year, using only days 1 to last_day.

    Years with too many missing days are left out.
    """
    years = {}
    for day, value in load_temperatures(place).items():
        if day.month == month and day.day <= last_day:
            years.setdefault(day.year, []).append(value)
    enough = 0.9 * min(last_day, calendar.monthrange(2023, month)[1])
    return {year: statistics.mean(values) for year, values in years.items() if len(values) >= enough}


def days_with_data(place, year, month):
    """The last day of the month that has data. It is less than the full month if the month is not over."""
    if not 1 <= month <= 12:
        raise ValueError("month must be between 1 and 12")
    days = [d for d in load_temperatures(place) if (d.year, d.month) == (year, month)]
    if not days:
        raise ValueError(f"No data for {place} in {year}-{month:02d}. Data runs from {FIRST_YEAR} to about yesterday.")
    return max(days).day


def compare_month_with_normal(place, year, month):
    """Compare one month with the same month in 1991 to 2020."""
    year, month = int(year), int(month)
    last_day = days_with_data(place, year, month)
    # If the month is not over, the normal years use the same days. Otherwise it would not be fair.
    averages = month_averages(place, month, last_day)
    if year not in averages:
        raise ValueError(f"Too many missing days for {place} in {year}-{month:02d}")
    this_month = averages[year]
    normal_years = [averages[y] for y in NORMAL_YEARS]
    normal = statistics.mean(normal_years)
    warmer_than = sum(this_month > value for value in normal_years)
    colder_than = sum(this_month < value for value in normal_years)
    if warmer_than >= UNUSUAL:
        verdict = "unusually warm"
    elif colder_than >= UNUSUAL:
        verdict = "unusually cold"
    else:
        verdict = "within the normal range"
    full_month = calendar.monthrange(year, month)[1]
    return {
        "place": place,
        "month": f"{calendar.month_name[month]} {year}",
        "days_used": f"1 to {last_day}",
        "month_is_complete": last_day == full_month,
        "unit": "degrees C",
        "average_temperature": round(this_month, 1),
        "normal_period": "1991 to 2020",
        "normal_temperature": round(normal, 1),
        "difference": round(round(this_month, 1) - round(normal, 1), 1),  # so it matches the two numbers above
        "warmer_than": f"{warmer_than} of the 30 normal years",
        "colder_than": f"{colder_than} of the 30 normal years",
        "verdict": verdict,
    }


def get_long_term_trend(place, month):
    """How the temperature of one month has changed since 1950. Uses complete months only."""
    month = int(month)
    if not 1 <= month <= 12:
        raise ValueError("month must be between 1 and 12")
    averages = month_averages(place, month)
    # Leave out the newest year if its month is not over yet.
    last_year = max(averages)
    if days_with_data(place, last_year, month) < calendar.monthrange(last_year, month)[1]:
        del averages[last_year]
    old = statistics.mean(averages[y] for y in range(1951, 1981))
    new = statistics.mean(averages[y] for y in NORMAL_YEARS)
    slope = statistics.linear_regression(list(averages), list(averages.values())).slope
    return {
        "place": place,
        "month": calendar.month_name[month],
        "unit": "degrees C",
        "years_used": f"{min(averages)} to {max(averages)}",
        "earlier_period": "1951 to 1980",
        "earlier_average": round(old, 1),
        "recent_period": "1991 to 2020",
        "recent_average": round(new, 1),
        "change_between_periods": round(round(new, 1) - round(old, 1), 1),
        "trend": f"{slope * 10:.2f} degrees C per 10 years",
    }


def get_warmest_years(place, month, count=5):
    """Find the warmest years for one month since 1950."""
    month, count = int(month), int(count)
    if not 1 <= month <= 12:
        raise ValueError("month must be between 1 and 12")
    if not 1 <= count <= 20:
        raise ValueError("count must be between 1 and 20")
    averages = month_averages(place, month)
    # Leave out the newest year if its month is not over yet.
    last_year = max(averages)
    if days_with_data(place, last_year, month) < calendar.monthrange(last_year, month)[1]:
        del averages[last_year]

    ranked = sorted(averages, key=averages.get, reverse=True)

    return {
        "place": place,
        "month": calendar.month_name[month],
        "unit": "degrees C",
        "years_used": f"{min(averages)} to {max(averages)}",
        "warmest_years": [f"{year}: {averages[year]:.1f}" for year in ranked[:count]],
    }


# The model never sees the code above. It only sees these descriptions.
_PLACE = {"type": "string", "enum": list(PLACES)}
_MONTH = {"type": "integer", "description": "1 for January to 12 for December"}


def _describe(function, description, properties):
    return {"type": "function", "function": {
        "name": function.__name__, "description": description,
        "parameters": {"type": "object", "properties": properties, "required": list(properties)}}}


TOOLS = {f.__name__: f for f in [compare_month_with_normal, get_long_term_trend, get_warmest_years]}

TOOL_DESCRIPTIONS = [
    _describe(compare_month_with_normal,
              "Compare the temperature of one month with the same month in 1991 to 2020, and say if it was unusual.",
              {"place": _PLACE, "year": {"type": "integer"}, "month": _MONTH}),
    _describe(get_long_term_trend,
              "How the temperature of one month, for example every December, has changed since 1950.",
              {"place": _PLACE, "month": _MONTH}),
    _describe(get_warmest_years,
              "Find the warmest years for one month since 1950, warmest first.",
              {"place": _PLACE, "month": _MONTH, "count": {"type": "integer", "description": "1 to 20, normally 5"}}),
]
