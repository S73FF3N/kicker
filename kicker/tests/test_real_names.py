from django.test import TestCase
from django.urls import reverse

from kicker.forms import MatchmakerForm
from kicker.models import Player
from kicker.templatetags.kicker_names import pname, pname_inline

from .test_shop_wagers import Base


class NameFilterTests(TestCase):
    def test_filters(self):
        nick = Player(name="Anna", nickname="Die Wand")
        plain = Player(name="Ben")
        same = Player(name="Cem", nickname="Cem")
        self.assertEqual(str(pname(nick)), '<span class="k-pname"><span class="k-pname-nick">Die Wand</span>'
                                           '<span class="k-pname-real">Anna</span></span>')
        self.assertEqual(pname(plain), "Ben")
        self.assertEqual(pname(same), "Cem")  # identical nickname: no second line
        self.assertIn("(Anna)", str(pname_inline(nick)))
        self.assertEqual((nick.full_label, plain.full_label), ("Die Wand (Anna)", "Ben"))
        self.assertEqual(pname(Player(name="<b>", nickname="<i>")).count("&lt;"), 2)  # escaped


class RealNamePagesTests(Base):
    def setUp(self):
        super().setUp()
        Player.objects.filter(pk=self.a.pk).update(nickname="Die Wand")
        self.a.refresh_from_db()

    def test_pages_show_real_name(self):
        m = self.manual([self.a, self.b], [self.c, self.d])
        self.client.force_login(self.users["eva"])
        real = '<span class="k-pname-real">Anna</span>'
        for url in (reverse("kicker:leaderboard") + "?saison=gesamt", reverse("kicker:matches"),
                    reverse("kicker:match", args=[m.pk])):
            self.assertContains(self.client.get(url), real, msg_prefix=url)
        self.assertContains(self.client.get(reverse("kicker:new_match")), "Die Wand (Anna)")
        profile = self.client.get(reverse("kicker:player", args=[self.a.pk]))
        self.assertContains(profile, '<div class="k-muted">Anna</div>', count=1)

    def test_matchmaker_checkboxes(self):
        labels = [str(c.choice_label) for c in MatchmakerForm()["players"]]
        self.assertIn(str(pname(self.a)), labels)
