from django.db import models


class Station(models.Model):
    """A truck stop."""

    class Located(models.TextChoices):
        """How its position was found, from best to worst."""

        STORE = "store", "the station itself"
        EXIT = "exit", "its highway exit"
        ROAD = "road", "its highway, near its town"
        TOWN = "town", "the middle of its town"
        ESTIMATE = "estimate", "a made-up stop, where the price list has no stations"

    opis_id = models.PositiveIntegerField(primary_key=True)
    name = models.CharField(max_length=120)
    address = models.CharField(max_length=160, help_text="As the price list has it")
    street = models.CharField(max_length=160, blank=True, help_text="From the chain's own list")
    city = models.CharField(max_length=80)
    state = models.CharField(max_length=2)
    lat = models.FloatField()
    lng = models.FloatField()
    located = models.CharField(max_length=8, choices=Located)
    price = models.FloatField(help_text="Dollars per gallon, the average of its prices")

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


class Town(models.Model):
    """A town, so that most trips can start and finish without an address lookup."""

    key = models.CharField(
        max_length=80, help_text="The name as planner.names.normalise() writes it"
    )
    state = models.CharField(max_length=2)
    name = models.CharField(max_length=100, help_text="With the state: Dallas, TX")
    lat = models.FloatField()
    lng = models.FloatField()
    population = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["key", "state"], name="one_town_per_name")]
        indexes = [models.Index(fields=["lat", "lng"])]

    def __str__(self):
        return self.name


class ZipCode(models.Model):
    code = models.CharField(max_length=5, primary_key=True)
    state = models.CharField(max_length=2)
    name = models.CharField(max_length=100, help_text="Dallas, TX 75201")
    lat = models.FloatField()
    lng = models.FloatField()

    def __str__(self):
        return self.name
