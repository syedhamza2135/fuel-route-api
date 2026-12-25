import csv
from collections import defaultdict
from statistics import mean

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from planner.models import FuelStation
from planner.places import STATES, normalise, us_places


class Command(BaseCommand):
    help = "Load the fuel price list into the database. Safe to run again with a new file."

    def add_arguments(self, parser):
        parser.add_argument("csv_path", nargs="?", default=settings.FUEL_PRICES_CSV)

    def handle(self, csv_path, **options):
        rows_by_station = defaultdict(list)
        outside_usa = 0
        with open(csv_path, encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                if row["State"].strip() in STATES:
                    rows_by_station[int(row["OPIS Truckstop ID"])].append(row)
                else:
                    outside_usa += 1

        stations, no_location = [], []
        for opis_id, rows in rows_by_station.items():
            city = " ".join(rows[0]["City"].split())
            state = rows[0]["State"].strip()
            place = us_places().get((normalise(city), state))
            if place is None:
                no_location.append(f"{city}, {state}")
                continue
            stations.append(
                FuelStation(
                    opis_id=opis_id,
                    name=" ".join(rows[0]["Truckstop Name"].split()),
                    address=" ".join(rows[0]["Address"].split()),
                    city=city,
                    state=state,
                    # The file repeats some stations with different prices and no date,
                    # so there is no way to tell which one is current. Use the average.
                    price=round(mean(float(r["Retail Price"]) for r in rows), 3),
                    lat=place.lat,
                    lng=place.lng,
                )
            )

        with transaction.atomic():
            FuelStation.objects.all().delete()
            FuelStation.objects.bulk_create(stations, batch_size=500)

        self.stdout.write(self.style.SUCCESS(f"Loaded {len(stations)} stations."))
        self.stdout.write(f"Skipped {outside_usa} rows outside the USA.")
        if no_location:
            self.stdout.write(f"No coordinates for: {', '.join(sorted(set(no_location)))}")
