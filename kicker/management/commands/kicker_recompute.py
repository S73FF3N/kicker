from django.core.management.base import BaseCommand

from kicker.services.recompute import recompute_all


class Command(BaseCommand):
    help = "Berechnet Ratings, XP und Badges der Kickerliga aus der Spielhistorie neu."

    def handle(self, *args, **options):
        r = recompute_all()
        self.stdout.write(
            self.style.SUCCESS(
                f"Neu berechnet: {r['ratings']} Rating-Stände, {r['xp_entries']} XP-Einträge, {r['badges']} Badges."
            )
        )
