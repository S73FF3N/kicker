from django.test import TestCase
from django.urls import reverse

from kicker import avatar
from kicker.models import Player

from .test_api import make_member

FULL = {
    "hair": "afro", "hair_color": "pink", "skin": "s5", "headwear": "crown",
    "glasses": "sun", "face": ["beard", "freckles", "pierce_ear"], "eye_color": "green", "build": "belly",
}


class AvatarRenderTests(TestCase):
    def test_every_option_renders(self):
        for key, (_, opts) in avatar.OPTIONS.items():
            for value, _, _ in opts:
                svg = avatar.render({key: value})
                self.assertTrue(svg.startswith("<svg") and svg.endswith("</svg>"), (key, value))

    def test_unknown_values_fall_back_to_default(self):
        self.assertEqual(avatar.clean({"hair": "<script>", "skin": "s3", "evil": "x"}),
                         dict(avatar.DEFAULT, skin="s3"))
        self.assertEqual(avatar.clean({"face": ["teardrop", "<b>", "freckles", "freckles"]})["face"],
                         ["freckles", "teardrop"])
        self.assertEqual(avatar.clean({"face": "freckles"})["face"], [])

    def test_old_facial_hair_becomes_face(self):
        self.assertEqual(avatar.clean({"facial_hair": "goatee"})["face"], ["goatee"])
        self.assertEqual(avatar.clean({"facial_hair": "none"})["face"], [])

    def test_new_face_features_and_monocle(self):
        plain = avatar.render({})
        for feature in ("scar", "sunburn", "pimple_patch", "mask", "necklace"):
            self.assertNotEqual(avatar.render({"face": [feature]}), plain, feature)
        monocle = avatar.render({"glasses": "monocle"})
        self.assertIn("#c8a24a", monocle)
        self.assertNotIn("M48 46Q50 44.5 52 46", monocle)  # no bridge for a single lens

    def test_headwear_carries_logo(self):
        for hat in ("cap", "beanie", "headband", "turban", "cowboy", "crown"):
            self.assertIn("M18.8 3.6L25 11", avatar.render({"headwear": hat}), hat)
        self.assertNotIn("script", avatar.render({"hair": "<script>alert(1)</script>"}))

    def test_colours_are_used(self):
        svg = avatar.render(FULL)
        for key in ("hair_color", "skin", "eye_color"):
            self.assertIn(avatar.colour(key, FULL[key]), svg)


class AvatarBodyTests(TestCase):
    def test_standard_outfit(self):
        self.assertEqual({k: avatar.DEFAULT[k] for k in ("build", "top", "bottom", "shoes")},
                         {"build": "athletic", "top": "noxt_shirt", "bottom": "neon_shorts", "shoes": "barefoot"})
        figure = avatar.render({}, full=True)
        self.assertIn("k-figure-svg", figure)
        self.assertIn(avatar.NEON, figure)  # neon shirt and shorts
        self.assertEqual(figure.count("M18.8 3.6L25 11"), 2)  # noxt! on the shirt and on the shorts
        self.assertIn('r="1.15" fill="#f1c9a5"', figure)  # bare toes

    def test_portrait_wears_the_shirt(self):
        portrait = avatar.render({})
        self.assertIn(avatar.NEON, portrait)
        self.assertIn("M18.8 3.6L25 11", portrait)
        self.assertNotIn("k-figure-svg", portrait)

    def test_belly(self):
        self.assertNotEqual(avatar.render({"build": "belly"}, full=True), avatar.render({}, full=True))
        self.assertIn("32,123 68,123", avatar.render({"build": "belly"}, full=True))  # wider hips

    def test_every_option_renders_as_figure(self):
        for key, (_, opts) in avatar.OPTIONS.items():
            for value, _, _ in opts:
                svg = avatar.render({key: value}, full=True)
                self.assertTrue(svg.startswith("<svg") and svg.endswith("</svg>"), (key, value))

    def test_old_avatars_get_the_standard_outfit(self):
        old = {"hair": "afro", "skin": "s3"}  # saved before the body existed
        self.assertEqual(avatar.clean(old)["build"], "athletic")
        self.assertIn("k-figure-svg", avatar.render(old, full=True))


class AvatarEditTests(TestCase):
    def setUp(self):
        self.user = make_member()
        self.client.force_login(self.user)
        self.me = Player.objects.create(name="Anna", user=self.user)
        self.url = reverse("kicker:avatar_edit")

    def test_initials_until_built(self):
        resp = self.client.get(self.me.get_absolute_url())
        self.assertContains(resp, "Avatar bauen")
        self.assertNotContains(resp, "k-avatar-svg")

    def test_build_and_show_avatar(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)
        resp = self.client.post(self.url, FULL)
        self.assertRedirects(resp, self.me.get_absolute_url())
        self.me.refresh_from_db()
        self.assertEqual(self.me.avatar, avatar.clean(FULL))
        self.assertEqual(self.me.avatar["top"], "noxt_shirt")  # the standard outfit
        page = self.client.get(self.me.get_absolute_url())
        self.assertContains(page, "k-figure-svg")  # the profile shows the whole figure
        self.assertContains(page, "Avatar ändern")

    def test_face_is_multiple_choice(self):
        self.client.post(self.url, dict(FULL, face=["makeup", "warpaint"]))
        self.me.refresh_from_db()
        self.assertEqual(self.me.avatar["face"], ["makeup", "warpaint"])
        data = {k: v for k, v in FULL.items() if k != "face"}
        self.client.post(self.url, data)  # nothing ticked
        self.me.refresh_from_db()
        self.assertEqual(self.me.avatar["face"], [])

    def test_invalid_choice_is_rejected(self):
        resp = self.client.post(self.url, dict(FULL, hair="toupet"))
        self.assertEqual(resp.status_code, 200)
        self.me.refresh_from_db()
        self.assertEqual(self.me.avatar, {})

    def test_remove_avatar(self):
        self.me.avatar = FULL
        self.me.save()
        self.client.post(self.url, {"remove": "1"})
        self.me.refresh_from_db()
        self.assertEqual(self.me.avatar, {})
        self.assertEqual(self.me.avatar_svg, "")

    def test_preview(self):
        resp = self.client.get(reverse("kicker:avatar_preview") + "?hair=mohawk&hair_color=green&face=teardrop&face=pierce_lip")
        self.assertEqual(resp["Content-Type"], "image/svg+xml")
        self.assertContains(resp, avatar.colour("hair_color", "green"))
        self.assertContains(resp, "#1f2937")  # teardrop
        self.assertContains(resp, 'cx="53.2"')  # lip ring

    def test_preview_of_the_whole_figure(self):
        resp = self.client.get(reverse("kicker:avatar_preview") + "?view=full&build=belly")
        self.assertContains(resp, "k-figure-svg")

    def test_editor_shows_figure_build_and_locked_outfit(self):
        page = self.client.get(self.url)
        self.assertContains(page, "k-figure-svg")
        self.assertContains(page, 'name="build"')
        self.assertContains(page, 'value="hawaii" data-price="120"')
        self.assertNotContains(page, 'value="noxt_shirt" data-price')  # the standard piece is free
        self.assertContains(page, 'name="number"')

    def test_live_state_carries_avatar(self):
        from kicker.services import matches as svc

        self.me.avatar = FULL
        self.me.save()
        others = [Player.objects.create(name=n) for n in ("B", "C", "D")]
        m = svc.create_live_match(blue_defender=self.me, blue_attacker=others[0], red_defender=others[1],
                                  red_attacker=others[2], target_score=10, user=self.user)
        resp = self.client.get(reverse("kicker:api_state", args=[m.pk]))
        self.assertIn("<svg", resp.content.decode())


class OutfitTests(TestCase):
    def setUp(self):
        from kicker.models import CoinTransaction
        from kicker.services import wallet

        self.user = make_member()
        self.client.force_login(self.user)
        self.me = Player.objects.create(name="Anna", user=self.user)
        wallet.book(self.me, 1000, CoinTransaction.SHOP, "Startguthaben (Test)")
        self.url = reverse("kicker:avatar_edit")

    def balance(self):
        from kicker.services.coins import balance

        return balance(self.me)

    def test_catalogue_prices_every_piece_but_the_standard(self):
        from kicker import shop

        for slot in avatar.OUTFIT:
            values = [v for v, _, _ in avatar.OPTIONS[slot][1]]
            self.assertIsNone(shop.item(slot, values[0]))
            for v in values[1:]:
                special = (slot, v) in shop.FREE or (slot, v) in shop.EARNED or (slot, v) in shop.ELSEWHERE
                self.assertEqual(shop.item(slot, v) is None, special, (slot, v))
                self.assertTrue(special or shop.item(slot, v).price > 0)
        self.assertEqual(shop.item("top", "gold").price, 500)
        self.assertEqual(shop.item("shoes", "slides").name, "noxt!-Badelatschen mit Tennissocken")

    def test_every_piece_renders_for_both_builds(self):
        for slot in avatar.OUTFIT:
            for value, _, _ in avatar.OPTIONS[slot][1]:
                for build in ("athletic", "belly"):
                    figure = avatar.render({slot: value, "build": build}, full=True)
                    self.assertTrue(figure.endswith("</svg>"), (slot, value, build))
                self.assertTrue(avatar.render({slot: value}).endswith("</svg>"))

    def test_slides_and_socks_are_branded(self):
        figure = avatar.render({"shoes": "slides"}, full=True)
        self.assertEqual(figure.count("M18.8 3.6L25 11"), 2 + 4)  # shirt, shorts + two slides, two socks

    def test_jersey_number(self):
        self.assertEqual(avatar.clean({"number": "7"})["number"], 7)
        self.assertEqual(avatar.clean({"number": "120"})["number"], 10)
        self.assertEqual(avatar.clean({"number": "<b>"})["number"], 10)
        self.assertIn(">7</text>", avatar.render({"top": "jersey", "number": 7}, full=True))

    def test_locked_piece_cannot_be_saved(self):
        resp = self.client.post(self.url, dict(FULL, top="hawaii"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "erst kaufen")
        self.assertContains(resp, "#0891b2")  # but the preview shows the shirt (try-on)
        self.me.refresh_from_db()
        self.assertEqual(self.me.avatar, {})

    def test_buy_in_the_editor_keeps_the_selection(self):
        resp = self.client.post(self.url, dict(FULL, top="hawaii", buy="top:hawaii"))
        self.assertRedirects(resp, self.url)
        self.me.refresh_from_db()
        self.assertEqual(self.me.avatar["top"], "hawaii")
        self.assertEqual(self.me.avatar["hair"], "afro")
        self.assertEqual(self.balance(), 1000 - 120)
        # bought once, worn freely afterwards
        self.client.post(self.url, dict(FULL, top="noxt_shirt"))
        self.client.post(self.url, dict(FULL, top="hawaii"))
        self.me.refresh_from_db()
        self.assertEqual((self.me.avatar["top"], self.balance()), ("hawaii", 880))

    def test_buy_wear_and_take_off_in_the_shop(self):
        shop_url = reverse("kicker:shop")
        page = self.client.get(shop_url)
        self.assertContains(page, "Rollschuhe")
        self.client.post(shop_url, {"action": "buy", "slot": "shoes", "key": "rollerskates"})
        self.me.refresh_from_db()
        self.assertEqual(self.me.avatar["shoes"], "rollerskates")  # a bought piece is put on at once
        self.assertEqual(self.balance(), 750)
        self.client.post(shop_url, {"action": "wear", "slot": "shoes", "key": ""})
        self.me.refresh_from_db()
        self.assertEqual(self.me.avatar["shoes"], "barefoot")
        self.client.post(shop_url, {"action": "wear", "slot": "shoes", "key": "rollerskates"})
        self.client.post(shop_url, {"action": "wear", "slot": "top", "key": "tux"})  # not bought
        self.me.refresh_from_db()
        self.assertEqual((self.me.avatar["shoes"], self.me.avatar["top"]), ("rollerskates", "noxt_shirt"))
        self.assertEqual(self.balance(), 750)

    def test_cannot_afford(self):
        from kicker.models import CoinTransaction
        from kicker.services import wallet

        wallet.book(self.me, -900, CoinTransaction.SHOP, "Test")
        self.client.post(reverse("kicker:shop"), {"action": "buy", "slot": "top", "key": "gold"})
        self.me.refresh_from_db()
        self.assertEqual(self.me.avatar, {})
        self.assertEqual(self.balance(), 100)


class AccessoryTests(TestCase):
    def setUp(self):
        from django.core.cache import cache

        from kicker.models import CoinTransaction
        from kicker.services import wallet

        cache.clear()
        self.user = make_member()
        self.client.force_login(self.user)
        self.me = Player.objects.create(name="Anna", user=self.user)
        wallet.book(self.me, 1000, CoinTransaction.SHOP, "Startguthaben (Test)")
        self.url = reverse("kicker:avatar_edit")

    def test_every_accessory_renders(self):
        for slot in ("acc_hand", "acc_neck", "acc_body", "acc_pet"):
            plain = avatar.render({}, full=True)
            for value, _, _ in avatar.OPTIONS[slot][1][1:]:
                for build in ("athletic", "belly"):
                    figure = avatar.render({slot: value, "build": build}, full=True)
                    self.assertNotEqual(figure, avatar.render({"build": build}, full=True), (slot, value))
                self.assertTrue(avatar.render({slot: value}).endswith("</svg>"))
            self.assertTrue(plain)

    def test_necklace_moved_to_accessories(self):
        old = {"face": ["freckles", "necklace"]}
        self.assertEqual(avatar.clean(old)["face"], ["freckles"])
        self.assertEqual(avatar.clean(old)["acc_neck"], "necklace")
        self.assertIn("#f4c430", avatar.render(old))
        # free for everyone
        resp = self.client.post(self.url, dict(FULL, acc_neck="necklace"))
        self.assertRedirects(resp, self.me.get_absolute_url())

    def test_buy_accessory_in_the_shop(self):
        from kicker.services.coins import balance

        self.client.post(reverse("kicker:shop"), {"action": "buy", "slot": "acc_pet", "key": "dog"})
        self.me.refresh_from_db()
        self.assertEqual(self.me.avatar["acc_pet"], "dog")
        self.assertEqual(balance(self.me), 750)
        self.assertContains(self.client.get(reverse("kicker:shop")), "Nicht zu kaufen")

    def test_earned_pieces_cannot_be_bought(self):
        from kicker import shop

        self.assertIsNone(shop.item("acc_hand", "oilcan"))
        self.client.post(reverse("kicker:shop"), {"action": "buy", "slot": "acc_hand", "key": "oilcan"})
        self.me.refresh_from_db()
        self.assertEqual(self.me.avatar, {})

    def test_oil_can_needs_the_care_badge(self):
        from kicker.models import PlayerBadge

        resp = self.client.post(self.url, dict(FULL, acc_hand="oilcan"))
        self.assertContains(resp, "Noch nicht freigeschaltet")
        from django.utils import timezone

        PlayerBadge.objects.create(player=self.me, key="care_20", unlocked_at=timezone.now())
        self.assertRedirects(self.client.post(self.url, dict(FULL, acc_hand="oilcan")), self.me.get_absolute_url())
        self.me.refresh_from_db()
        self.assertEqual(self.me.avatar["acc_hand"], "oilcan")

    def test_scepter_from_level_20(self):
        from unittest import mock

        from kicker.services import unlocks

        self.assertNotIn("acc_hand:scepter", unlocks.earned(self.me))
        with mock.patch("kicker.services.stats.player_xp", return_value={self.me.pk: 10_450}):
            self.assertIn("acc_hand:scepter", unlocks.earned(self.me))

    def test_medal_only_while_first(self):
        from unittest import mock

        from kicker.services import unlocks

        with mock.patch.object(unlocks, "leader_id", return_value=self.me.pk):
            self.assertIn("acc_neck:medal", unlocks.earned(self.me))
            self.client.post(self.url, dict(FULL, acc_neck="medal"))
            self.me.refresh_from_db()
            self.assertEqual(self.me.avatar["acc_neck"], "medal")
            self.assertIn("#2563eb", self.me.avatar_svg)  # the ribbon
        with mock.patch.object(unlocks, "leader_id", return_value=None):
            self.assertNotIn("#2563eb", self.me.avatar_svg)  # off the top: medal hidden
            self.assertNotIn("#2563eb", self.me.avatar_figure)
            resp = self.client.post(self.url, dict(FULL, acc_neck="medal"))
            self.assertContains(resp, "Platz 1")

    def test_editor_marks_earned_pieces(self):
        page = self.client.get(self.url)
        self.assertContains(page, 'value="oilcan" data-requires=')
        self.assertContains(page, 'value="dog" data-price="250"')
        self.assertNotContains(page, 'value="necklace" data-')


class AnimalTests(TestCase):
    SPECIES = ("squirrel", "lizard", "panda", "snake", "giraffe")

    def setUp(self):
        from kicker.models import CoinTransaction
        from kicker.services import wallet

        self.user = make_member()
        self.client.force_login(self.user)
        self.me = Player.objects.create(name="Anna", user=self.user)
        wallet.book(self.me, 1000, CoinTransaction.SHOP, "Startguthaben (Test)")
        self.url = reverse("kicker:avatar_edit")

    def test_every_animal_renders(self):
        from avatars import animals as avatar_animals

        human_full, human = avatar.render({}, full=True), avatar.render({})
        for sp in self.SPECIES:
            full, portrait = avatar.render({"species": sp}, full=True), avatar.render({"species": sp})
            self.assertNotEqual(full, human_full)
            self.assertNotEqual(portrait, human)
            self.assertIn(avatar_animals.LIMBS[sp], full)  # fur on arms and legs
            self.assertTrue(full.endswith("</svg>") and portrait.endswith("</svg>"))

    def test_human_features_are_ignored_but_hat_and_glasses_stay(self):
        for sp in self.SPECIES:
            self.assertEqual(avatar.render({"species": sp, "hair": "afro", "face": ["beard"], "skin": "s6"}),
                             avatar.render({"species": sp}))
            self.assertIn("M18.8 3.6L25 11", avatar.render({"species": sp, "headwear": "cap", "top": "shirtless"}))
        self.assertIn("scale(0.78)", avatar.render({"species": "giraffe", "glasses": "sun"}))  # head on a long neck

    def test_tails(self):
        self.assertIn("#fdba74", avatar.render({"species": "squirrel"}, full=True))
        self.assertNotIn("C86 144", avatar.render({"species": "squirrel"}))  # no tail in the portrait

    def test_buy_animal_and_switch_back(self):
        from kicker.services.coins import balance

        self.me.avatar = avatar.clean(FULL)
        self.me.save()
        page = self.client.get(self.url)
        self.assertContains(page, 'value="giraffe" data-price="1000"')
        self.assertContains(self.client.get(reverse("kicker:shop")), "Tier-Avatare")
        self.client.post(reverse("kicker:shop"), {"action": "buy", "slot": "species", "key": "squirrel"})
        self.me.refresh_from_db()
        self.assertEqual((self.me.avatar["species"], balance(self.me)), ("squirrel", 400))
        self.assertEqual(self.me.avatar["hair"], "afro")  # kept for later
        self.client.post(self.url, dict(FULL, species="human"))
        self.client.post(self.url, dict(FULL, species="squirrel"))
        self.me.refresh_from_db()
        self.assertEqual((self.me.avatar["species"], balance(self.me)), ("squirrel", 400))
        resp = self.client.post(self.url, dict(FULL, species="panda"))  # not bought
        self.assertContains(resp, "erst kaufen")
