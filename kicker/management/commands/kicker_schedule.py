from django.core.management.base import BaseCommand

from kicker.services import schedule


class Command(BaseCommand):
    help = (
        "Spieltagskalender: berechnet die vorläufigen Spiele der nächsten Spieltage. "
        f"Ohne --force nur, wenn es nach {schedule.RUN_HOUR} Uhr (Ortszeit) ist und heute noch nicht gerechnet wurde."
    )

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true", help="Sofort neu berechnen, auch wenn heute schon gerechnet wurde.")

    def handle(self, *args, force=False, **options):
        planned = schedule.run(force=True) if force else schedule.run_if_due()
        if planned is None:
            self.stdout.write("Nichts zu tun: noch nicht 10 Uhr oder heute schon berechnet.")
        else:
            self.stdout.write(self.style.SUCCESS(f"Spielplan berechnet: {planned} vorläufige Spiele."))
