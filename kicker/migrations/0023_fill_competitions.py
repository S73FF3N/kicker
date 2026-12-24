"""Every organisation with Kickerliga data gets the competition "Kickerliga".

Its participants are the accounts of the organisation's players (players without an account cannot
take part in competitions). All matches, seasons, match days, availabilities and the schedule move
into it.
"""

from django.db import migrations

MODELS = ["Match", "Season", "MatchDay", "Availability", "ScheduledMatch", "ScheduleRun"]


def forwards(apps, schema_editor):
    Player = apps.get_model("kicker", "Player")
    Competition = apps.get_model("organizations", "Competition")
    CompetitionMember = apps.get_model("organizations", "CompetitionMember")
    Membership = apps.get_model("organizations", "Membership")

    for org_id in sorted(set(Player.objects.values_list("organization_id", flat=True))):
        name, number = "Kickerliga", 2
        while Competition.objects.filter(organization_id=org_id, app="kicker", name=name).exists():
            name, number = f"Kickerliga ({number})", number + 1
        competition = Competition.objects.create(organization_id=org_id, app="kicker", name=name)
        members = set(Membership.objects.filter(organization_id=org_id, left_at__isnull=True)
                      .values_list("user_id", flat=True))
        users = set(Player.objects.filter(organization_id=org_id, user__isnull=False).values_list("user_id", flat=True))
        CompetitionMember.objects.bulk_create(
            [CompetitionMember(competition=competition, user_id=uid) for uid in sorted(users & members)])
        for model in MODELS:
            Model = apps.get_model("kicker", model)
            path = "player__organization_id" if model == "Availability" else "organization_id"
            Model.objects.filter(**{path: org_id}, competition__isnull=True).update(competition=competition)


class Migration(migrations.Migration):
    dependencies = [("kicker", "0022_competitions")]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
