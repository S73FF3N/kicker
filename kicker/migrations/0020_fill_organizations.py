"""Everything that exists so far belongs to noxt! (the only organisation using the Kickerliga)."""

from django.db import migrations

DIRECT = ["Player", "Match", "Season", "TableCare", "MatchDay", "ScheduledMatch", "ScheduleRun"]


def fill(apps, schema_editor):
    Organization = apps.get_model("organizations", "Organization")
    noxt, _ = Organization.objects.get_or_create(slug="noxt", defaults={"name": "noxt!"})
    for name in DIRECT:
        apps.get_model("kicker", name).objects.filter(organization__isnull=True).update(organization=noxt)


class Migration(migrations.Migration):
    dependencies = [("kicker", "0019_organizations")]

    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
