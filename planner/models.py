from django.db import models


class Station(models.Model):
    """A truck stop."""

    class Located(models.TextChoices):
        """How its position was found, from best to worst."""

        STORE = "store", "the station itself"
        EXIT = "exit", "its highway exit"
        ROAD = "road", "its highway, near its town"
        TOWN = "town", "the middle of its town"

    opis_id = models.PositiveIntegerField(primary_key=True)
    name = models.CharField(max_length=120)
    address = models.CharField(max_length=160)
    city = models.CharField(max_length=80)
    state = models.CharField(max_length=2)
    lat = models.FloatField()
    lng = models.FloatField()
    located = models.CharField(max_length=5, choices=Located)

    def __str__(self):
        return f"{self.name}, {self.city}, {self.state}"


class Price(models.Model):
    """One row of the price list.

    Some stations are on it more than once, with different prices and no dates, so there is no
    telling which is current. Every row is kept, and a trip uses their average.
    """

    station = models.ForeignKey(Station, on_delete=models.CASCADE, related_name="prices")
    dollars = models.DecimalField(max_digits=6, decimal_places=3, help_text="Per gallon")

    def __str__(self):
        return f"${self.dollars}"


class Place(models.Model):
    """A town or a ZIP code, so that most trips can start and finish without an address lookup."""

    key = models.CharField(max_length=80, help_text="The name in capitals, or the ZIP code")
    state = models.CharField(max_length=2)
    name = models.CharField(max_length=100)
    lat = models.FloatField()
    lng = models.FloatField()
    population = models.PositiveIntegerField(default=0)

    class Meta:
        indexes = [
            models.Index(fields=["key", "state"]),
            models.Index(fields=["lat", "lng"]),
        ]

    def __str__(self):
        return self.name
