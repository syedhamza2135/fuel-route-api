"""Fill the database: the price list, where each station is, and the towns and ZIP codes."""

import csv
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from statistics import mean

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import OperationalError, transaction

from planner.models import Price, Station, Town, ZipCode
from planner.names import STATES, normalise


class Command(BaseCommand):
    help = "Load the fuel prices, stations, towns and ZIP codes. Safe to run again."

    def add_arguments(self, parser):
        parser.add_argument("--prices", type=Path, default=settings.DATA_DIR / "fuel-prices.csv")

    def handle(self, prices, **options):
        towns = list(town_rows())
        stations, listed, lost = station_rows(prices, towns)
        rows: dict = {Town: towns, ZipCode: list(zip_rows()), Station: stations, Price: listed}
        try:
            with transaction.atomic():
                for model in reversed(rows):
                    model.objects.all().delete()
                for model, found in rows.items():
                    model.objects.bulk_create(found, batch_size=1000)
        except OperationalError as error:
            raise CommandError(f"{error}. Run this first: python manage.py migrate") from error
        counts = ", ".join(
            f"{len(found):,} {model._meta.verbose_name_plural}" for model, found in rows.items()
        )
        self.stdout.write(self.style.SUCCESS(f"Loaded {counts}."))
        if lost:
            self.stdout.write(f"No position for: {', '.join(sorted(lost))}")


def town_rows():
    for row in read(settings.DATA_DIR / "us_places.csv"):
        yield Town(
            key=normalise(row["city"]),
            state=row["state"],
            name=f"{row['city']}, {row['state']}",
            lat=float(row["lat"]),
            lng=float(row["lng"]),
            population=int(row["population"] or 0),
        )


def zip_rows():
    for row in read(settings.DATA_DIR / "us_zips.csv"):
        yield ZipCode(
            code=row["zip"],
            state=row["state"],
            name=f"{row['city']}, {row['state']} {row['zip']}",
            lat=float(row["lat"]),
            lng=float(row["lng"]),
        )


def station_rows(prices: Path, towns: list[Town]):
    """One Station for each ID in the price list, and one Price for each of its rows."""
    rows_by_id = defaultdict(list)
    for row in read(prices):
        if row["State"].strip() in STATES:  # the others are in Canada
            rows_by_id[int(row["OPIS Truckstop ID"])].append(row)
    positions = {
        int(row["opis_id"]): row for row in read(settings.DATA_DIR / "station_positions.csv")
    }
    middles = {(town.key, town.state): town for town in towns}

    stations, listed, lost = [], [], set()
    for opis_id, rows in rows_by_id.items():
        name, address, city, state = (
            " ".join(rows[0][column].split())
            for column in ("Truckstop Name", "Address", "City", "State")
        )
        if spot := positions.get(opis_id):
            lat, lng = float(spot["lat"]), float(spot["lng"])
        elif town := middles.get((normalise(city), state)):
            lat, lng = town.lat, town.lng
        else:
            lost.add(f"{city}, {state}")
            continue
        dollars = [Decimal(row["Retail Price"]) for row in rows]
        stations.append(
            Station(
                opis_id=opis_id,
                name=name,
                address=address,
                street=spot["street"] if spot else "",
                city=city,
                state=state,
                lat=lat,
                lng=lng,
                located=spot["located"] if spot else Station.Located.TOWN,
                price=float(round(mean(dollars), 3)),
            )
        )
        listed += [Price(station_id=opis_id, dollars=round(price, 3)) for price in dollars]
    return stations, listed, lost


def read(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)
