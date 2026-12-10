import json

from django.core.management.base import BaseCommand

from planner.services.trip import plan_trip


class Command(BaseCommand):
    help = "Time a route plan end to end: run 1 is uncached, later runs hit the route cache."

    def add_arguments(self, parser):
        parser.add_argument("start")
        parser.add_argument("finish")
        parser.add_argument("--runs", type=int, default=3)

    def handle(self, *args, **options):
        for run in range(1, options["runs"] + 1):
            result = plan_trip(options["start"], options["finish"])
            self.stdout.write(
                f"run {run}: {result.route.distance_miles:.1f} mi, {len(result.plan.stops)} stops, "
                f"${result.plan.total_cost:.2f}, external calls={result.external_api_calls}, "
                f"timings_ms={json.dumps(result.timings_ms)}"
            )
