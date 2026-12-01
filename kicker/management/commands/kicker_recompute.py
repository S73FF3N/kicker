from django.core.management.base import BaseCommand

from kicker.services.rating import recompute_ratings


class Command(BaseCommand):
    help = "Berechnet alle Ratings der Kickerliga aus der Spielhistorie neu."

    def handle(self, *args, **options):
        n = recompute_ratings()
        self.stdout.write(self.style.SUCCESS(f"{n} Rating-Stände neu berechnet."))
