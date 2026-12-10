"""Database models for the planner app."""

from django.db import models


class FuelStation(models.Model):
    """A truck stop from the OPIS price file, geocoded offline to its city centroid."""

    opis_id = models.IntegerField(unique=True)
    name = models.CharField(max_length=255)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=2, db_index=True)
    rack_id = models.IntegerField()
    retail_price = models.DecimalField(max_digits=10, decimal_places=6)
    lat = models.FloatField()
    lon = models.FloatField()

    class Meta:
        ordering = ["opis_id"]

    def __str__(self) -> str:
        return f"{self.name} ({self.city}, {self.state}) ${self.retail_price}"
