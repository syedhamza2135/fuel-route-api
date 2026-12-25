"""Fill the database: the price list, where each station is, and the towns and ZIP codes."""

import csv
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction

from planner.models import Place, Price, Station
from planner.names import STATES, normalise


class Command(BaseCommand):
    help = "Load the fuel prices, stations, towns and ZIP codes. Safe to run again."

    def add_arguments(self, parser):
        parser.add_argument("--prices", type=Path, default=settings.DATA_DIR / "fuel-prices.csv")

    def handle(self, prices, **options):
        call_command("migrate", verbosity=0)
        towns = {
            (normalise(row["city"]), row["state"]): row
            for row in read(settings.DATA_DIR / "us_places.csv")
        }
        stations, listed, lost = station_rows(prices, towns)
        rows: dict[type[Place] | type[Station] | type[Price], list] = {
            Place: [*town_rows(towns), *zip_rows()],
            Station: stations,
            Price: listed,
        }
        with transaction.atomic():
            for model in reversed(rows):
                model.objects.all().delete()
            for model, found in rows.items():
                model.objects.bulk_create(found, batch_size=1000)
        counts = ", ".join(f"{len(found)} {model.__name__}" for model, found in rows.items())
        self.stdout.write(self.style.SUCCESS(f"Loaded {counts}."))
        if lost:
            self.stdout.write(f"No position for: {', '.join(sorted(lost))}")


def town_rows(towns):
    for (key, state), town in towns.items():
        yield Place(
            key=key,
            state=state,
            name=f"{town['city']}, {state}",
            lat=town["lat"],
            lng=town["lng"],
            population=town["population"] or 0,
        )


def zip_rows():
    for row in read(settings.DATA_DIR / "us_zips.csv"):
        yield Place(
            key=row["zip"],
            state=row["state"],
            name=f"{row['city']}, {row['state']} {row['zip']}",
            lat=row["lat"],
            lng=row["lng"],
        )


def station_rows(prices, towns):
    """One Station for each ID in the price list, and one Price for each of its rows."""
    rows_by_id = defaultdict(list)
    for row in read(prices):
        if row["State"].strip() in STATES:  # the others are in Canada
            rows_by_id[int(row["OPIS Truckstop ID"])].append(row)
    positions = {
        int(row["opis_id"]): row for row in read(settings.DATA_DIR / "station_positions.csv")
    }

    stations, listed, lost = [], [], set()
    for opis_id, rows in rows_by_id.items():
        name, address, city, state = (
            " ".join(rows[0][column].split())
            for column in ("Truckstop Name", "Address", "City", "State")
        )
        spot = positions.get(opis_id) or towns.get((normalise(city), state))
        if spot is None:
            lost.add(f"{city}, {state}")
            continue
        stations.append(
            Station(
                opis_id=opis_id,
                name=name,
                address=address,
                city=city,
                state=state,
                lat=spot["lat"],
                lng=spot["lng"],
                located=spot.get("located", Station.Located.TOWN),
            )
        )
        listed += [
            Price(station_id=opis_id, dollars=round(Decimal(row["Retail Price"]), 3))
            for row in rows
        ]
    return stations, listed, lost


def read(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)
