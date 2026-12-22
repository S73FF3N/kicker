"""The look is shared with the other noxt! apps (``avatars``) unless the player picks one of the
Kickerliga's own; the outfit stays in the Kickerliga."""

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from avatars import services as shared
from avatars.models import AvatarProfile, WardrobeItem
from kicker.models import CoinTransaction, Player
from kicker.services import unlocks, wallet

from .test_api import make_member


LOOK = {"hair": "afro", "hair_color": "pink", "skin": "s3", "build": "belly", "headwear": "none", "glasses": "none",
        "eye_color": "green", "species": "human"}


class SharedLookTests(TestCase):
    def setUp(self):
        self.user = make_member("anna")
        self.client.force_login(self.user)
        self.me = Player.objects.create(name="Anna", user=self.user)
        wallet.book(self.me, 1000, CoinTransaction.SHOP, "Startguthaben (Test)")

    def test_saving_in_the_editor_shares_the_look_only(self):
        self.client.post(reverse("kicker:avatar_edit"), {**LOOK, "top": "noxt_shirt", "number": 7, "share_look": "1"})
        look = AvatarProfile.objects.get(user=self.user).look
        self.assertEqual(look["hair"], "afro")
        self.assertNotIn("top", look)
        self.assertEqual(Player.objects.get(pk=self.me.pk).avatar["number"], 7)

    def test_look_built_elsewhere_shows_in_the_kickerliga(self):
        shared.save_look(self.user, {"hair": "mohawk"})
        me = Player.objects.get(pk=self.me.pk)
        self.assertTrue(me.has_avatar)
        self.assertEqual(me.avatar_config["hair"], "mohawk")
        self.assertIn("<svg", me.avatar_svg)

    def test_shared_look_wins_over_the_old_copy(self):
        self.me.avatar = {"hair": "bald", "top": "noxt_shirt"}
        self.me.save()
        shared.save_look(self.user, {"hair": "bun"})
        self.assertEqual(Player.objects.get(pk=self.me.pk).avatar_config["hair"], "bun")

    def test_own_look_leaves_the_quiz_alone(self):
        shared.save_look(self.user, {"hair": "mohawk"})
        url = reverse("kicker:avatar_edit")
        self.assertContains(self.client.get(url), 'id="shareLook" checked')
        self.client.post(url, {**LOOK, "top": "noxt_shirt", "number": 7})  # switch off
        self.assertEqual(Player.objects.get(pk=self.me.pk).avatar_config["hair"], "afro")
        self.assertEqual(shared.look_of(self.user, "buzzinga")["hair"], "mohawk")
        self.assertNotContains(self.client.get(url), 'id="shareLook" checked')
        shared.save_look(self.user, {"hair": "bun"}, "buzzinga")  # changed in the quiz
        self.assertEqual(Player.objects.get(pk=self.me.pk).avatar_config["hair"], "afro")

    def test_remove_only_in_the_kickerliga(self):
        shared.save_look(self.user, {"hair": "bun"})
        self.client.post(reverse("kicker:avatar_edit"), {"remove": "1"})
        self.assertFalse(Player.objects.get(pk=self.me.pk).has_avatar)
        self.assertEqual(shared.look_of(self.user, "buzzinga")["hair"], "bun")

    def test_buying_fills_the_shared_wardrobe(self):
        wallet.buy(self.me, "top", "hoodie")
        self.assertEqual(shared.wardrobe(self.user), {"top:hoodie"})
        self.assertEqual(WardrobeItem.objects.get().acquired_via, "kicker_shop")

    def test_pieces_from_another_app_are_wearable_and_not_sold_twice(self):
        shared.add_to_wardrobe(self.user, "top:tux", "buzzinga_shop")
        self.assertIn("top:tux", unlocks.unlocked(self.me))
        wallet.wear(self.me, "top", "tux")
        with self.assertRaisesMessage(Exception, "Den hast du schon."):
            wallet.buy(self.me, "top", "tux")

    def test_players_without_login_keep_their_own_avatar(self):
        ghost = Player.objects.create(name="Gast", avatar={"hair": "afro"})
        self.assertEqual(ghost.avatar_config, {"hair": "afro"})
        self.assertTrue(ghost.has_avatar)


class MigrationTests(TestCase):
    def test_migration_copies_look_and_purchases(self):
        from importlib import import_module

        from django.apps import apps

        migration = import_module("kicker.migrations.0018_shared_avatars")
        user = User.objects.create(username="ben")
        me = Player.objects.create(name="Ben", user=user, avatar={"hair": "afro", "top": "hoodie"})
        Player.objects.create(name="Gast", avatar={"hair": "bun"})
        CoinTransaction.objects.create(player=me, amount=-150, kind="shop", item="top:hoodie", reason="x")
        CoinTransaction.objects.create(player=me, amount=-100, kind="shop", item="frame:bronze", reason="x")
        migration.forwards(apps, None)
        self.assertEqual(AvatarProfile.objects.get(user=user).look["hair"], "afro")
        self.assertEqual(AvatarProfile.objects.count(), 1)
        self.assertEqual(shared.wardrobe(user), {"top:hoodie"})


class OtherAppPiecesTests(TestCase):
    def setUp(self):
        self.user = make_member("carla")
        self.client.force_login(self.user)
        self.me = Player.objects.create(name="Carla", user=self.user)

    def test_quiz_pieces_only_show_once_owned(self):
        url = reverse("kicker:avatar_edit")
        self.assertNotContains(self.client.get(url), "Quizmaster-Sakko")
        shared.add_to_wardrobe(self.user, "top:quiz_jacket", "buzzinga_shop")
        self.assertContains(self.client.get(url), "Quizmaster-Sakko")
