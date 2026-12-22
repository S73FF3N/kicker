"""Copy the look of existing avatars and the bought outfit pieces into the shared app ``avatars``.

The look (face, hair, build, animal …) of players with a login goes to ``AvatarProfile``, so the
Buzzinga quiz shows the same face. ``Player.avatar`` stays as it is: it keeps the Kickerliga outfit
and, for players without a login, the whole avatar. Bought outfit pieces go to the shared wardrobe.
"""

from django.db import migrations

# Frozen copies of avatars.services.LOOK_KEYS and the outfit slots of kicker.shop at this point.
LOOK_KEYS = ("hair", "hair_color", "skin", "build", "headwear", "glasses", "face", "eye_color", "species")
OUTFIT_SLOTS = ("top", "bottom", "shoes", "acc_hand", "acc_neck", "acc_body", "acc_pet", "species")


def forwards(apps, schema_editor):
    from avatars.drawing import clean

    Player = apps.get_model("kicker", "Player")
    CoinTransaction = apps.get_model("kicker", "CoinTransaction")
    AvatarProfile = apps.get_model("avatars", "AvatarProfile")
    WardrobeItem = apps.get_model("avatars", "WardrobeItem")

    for player in Player.objects.exclude(user=None).exclude(avatar={}):
        config = clean(player.avatar)
        AvatarProfile.objects.get_or_create(user_id=player.user_id,
                                            defaults={"look": {k: config[k] for k in LOOK_KEYS}})

    bought = (CoinTransaction.objects.filter(kind="shop").exclude(player__user=None)
              .values_list("player__user_id", "item").distinct())
    for user_id, code in bought:
        if code.partition(":")[0] in OUTFIT_SLOTS:
            WardrobeItem.objects.get_or_create(user_id=user_id, code=code, defaults={"acquired_via": "kicker_shop"})


class Migration(migrations.Migration):

    dependencies = [
        ("kicker", "0017_scheduled_challenge"),
        ("avatars", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
