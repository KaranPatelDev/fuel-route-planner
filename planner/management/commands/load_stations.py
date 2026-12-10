import csv
import sys
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from planner.geo.places import get_place_lookup
from planner.models import FuelStation
from planner.stations_index import reset_station_index
from planner.stations_loader import parse_station_rows


class Command(BaseCommand):
    help = "Load the OPIS fuel price CSV into FuelStation, geocoding each station offline."

    def add_arguments(self, parser):
        parser.add_argument(
            "--csv",
            default=str(Path(settings.BASE_DIR) / "data" / "fuel-prices-for-be-assessment.csv"),
        )

    def handle(self, *args, **options):
        with open(options["csv"], newline="", encoding="utf-8") as fh:
            result = parse_station_rows(csv.DictReader(fh), get_place_lookup())

        with transaction.atomic():
            FuelStation.objects.all().delete()
            FuelStation.objects.bulk_create(result.stations, batch_size=1000)
        reset_station_index()

        self.stdout.write(
            self.style.SUCCESS(
                f"Loaded {len(result.stations)} stations from {result.rows_read} rows "
                f"({result.duplicates_merged} duplicates merged, "
                f"{result.non_us_skipped} non-US rows skipped, "
                f"{len(result.unmatched)} unmatched cities, match rate {result.match_rate:.1%})"
            )
        )
        for city, state in result.unmatched[:20]:
            sys.stderr.write(f"  unmatched: {city}, {state}\n")
