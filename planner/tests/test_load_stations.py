from io import StringIO
from tempfile import NamedTemporaryFile

from django.core.management import call_command
from django.test import TestCase

from planner.models import FuelStation

HEADER = "OPIS Truckstop ID,Truckstop Name,Address,City,State,Rack ID,Retail Price\n"


class LoadStationsTests(TestCase):
    def load(self, *rows):
        with NamedTemporaryFile("w", suffix=".csv", delete_on_close=False) as f:
            f.write(HEADER + "\n".join(rows))
            f.close()
            out = StringIO()
            call_command("load_stations", f.name, stdout=out)
        return out.getvalue()

    def test_repeated_station_gets_the_average_price(self):
        self.load(
            '105,TA SAGINAW,"I-75, EXIT 144",Bridgeport,MI,260,3.20',
            '105,TA SAGINAW,"I-75, EXIT 144",Bridgeport,MI,261,3.30',
        )
        self.assertEqual(float(FuelStation.objects.get().price), 3.25)

    def test_leaves_out_canada_and_unknown_towns(self):
        out = self.load(
            "1,FLYING J,TCH-16,Edmonton,AB,80,4.40",
            "2,MYSTERY STOP,US-1,Nowhereville Heights,TX,80,3.10",
            "3,BIG CABIN,I-44,  Big Cabin   ,OK,307,3.007",
        )
        self.assertEqual(FuelStation.objects.get().city, "Big Cabin")
        self.assertIn("Skipped 1 rows outside the USA", out)
        self.assertIn("Nowhereville Heights, TX", out)

    def test_running_twice_replaces_the_old_prices(self):
        self.load("3,BIG CABIN,I-44,Big Cabin,OK,307,3.007")
        self.load("3,BIG CABIN,I-44,Big Cabin,OK,307,2.999")
        self.assertEqual(float(FuelStation.objects.get().price), 2.999)
