from django.db import models


class FuelStation(models.Model):
    """One truck stop from the price list, with the coordinates of its town."""

    opis_id = models.PositiveIntegerField(unique=True)
    name = models.CharField(max_length=120)
    address = models.CharField(max_length=160)
    city = models.CharField(max_length=80)
    state = models.CharField(max_length=2)
    price = models.DecimalField(max_digits=6, decimal_places=3, help_text="Dollars per gallon")
    lat = models.FloatField()
    lng = models.FloatField()

    def __str__(self):
        return f"{self.name}, {self.city}, {self.state}"
