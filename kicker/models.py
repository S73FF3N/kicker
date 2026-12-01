from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from .constants import (
    BLUE,
    DEFAULT_TARGET_SCORE,
    POSITION_LABELS,
    RED,
    SHOT_TYPE_CHOICES,
    SHOT_TYPES,
    TEAM_LABELS,
)

TEAM_CHOICES = list(TEAM_LABELS.items())
POSITION_CHOICES = list(POSITION_LABELS.items())


class Player(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="kicker_player",
        verbose_name="Benutzer",
    )
    name = models.CharField("Name", max_length=60, unique=True)
    nickname = models.CharField("Spitzname", max_length=40, blank=True)
    active = models.BooleanField("Aktiv", default=True)
    created_at = models.DateTimeField("Angelegt", auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Spieler"
        verbose_name_plural = "Spieler"
        permissions = [("use_kicker", "Darf die Kickerliga nutzen")]

    def __str__(self):
        return self.display_name

    @property
    def display_name(self):
        return self.nickname or self.name

    @property
    def initials(self):
        parts = self.display_name.split()
        return "".join(p[0] for p in parts[:2]).upper() or "?"

    def get_absolute_url(self):
        return reverse("kicker:player", args=[self.pk])


class Match(models.Model):
    LIVE = "live"
    FINISHED = "finished"
    STATUS_CHOICES = [(LIVE, "Läuft"), (FINISHED, "Beendet")]

    MODE_LIVE = "live"
    MODE_MANUAL = "manual"
    MODE_CHOICES = [(MODE_LIVE, "Live erfasst"), (MODE_MANUAL, "Nachgetragen")]

    status = models.CharField("Status", max_length=10, choices=STATUS_CHOICES, default=LIVE)
    mode = models.CharField("Erfassung", max_length=10, choices=MODE_CHOICES, default=MODE_LIVE)
    # Starting lineup. For manually entered matches the positions carry no meaning.
    blue_defender = models.ForeignKey(
        Player, on_delete=models.PROTECT, related_name="+", verbose_name="Blau hinten (Start)"
    )
    blue_attacker = models.ForeignKey(
        Player, on_delete=models.PROTECT, related_name="+", verbose_name="Blau vorne (Start)"
    )
    red_defender = models.ForeignKey(
        Player, on_delete=models.PROTECT, related_name="+", verbose_name="Rot hinten (Start)"
    )
    red_attacker = models.ForeignKey(
        Player, on_delete=models.PROTECT, related_name="+", verbose_name="Rot vorne (Start)"
    )
    target_score = models.PositiveSmallIntegerField("Torziel", default=DEFAULT_TARGET_SCORE)
    score_blue = models.PositiveSmallIntegerField("Tore Blau", default=0)
    score_red = models.PositiveSmallIntegerField("Tore Rot", default=0)
    started_at = models.DateTimeField("Begonnen", default=timezone.now)
    ended_at = models.DateTimeField("Beendet", null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="Erfasst von",
    )

    class Meta:
        ordering = ["-started_at", "-id"]
        verbose_name = "Spiel"
        verbose_name_plural = "Spiele"

    def __str__(self):
        blue = " & ".join(p.display_name for p in self.blue_players)
        red = " & ".join(p.display_name for p in self.red_players)
        return f"{blue} {self.score_blue}:{self.score_red} {red}"

    def get_absolute_url(self):
        if self.status == self.LIVE:
            return reverse("kicker:live", args=[self.pk])
        return reverse("kicker:match", args=[self.pk])

    @property
    def lineup(self):
        return (
            self.blue_defender_id,
            self.blue_attacker_id,
            self.red_defender_id,
            self.red_attacker_id,
        )

    @property
    def blue_players(self):
        return [self.blue_defender, self.blue_attacker]

    @property
    def red_players(self):
        return [self.red_defender, self.red_attacker]

    @property
    def players(self):
        return self.blue_players + self.red_players

    def team_of(self, player):
        pid = getattr(player, "pk", player)
        if pid in (self.blue_defender_id, self.blue_attacker_id):
            return BLUE
        if pid in (self.red_defender_id, self.red_attacker_id):
            return RED
        return None

    @property
    def winner(self):
        if self.score_blue == self.score_red:
            return None
        return BLUE if self.score_blue > self.score_red else RED

    @property
    def is_rated(self):
        """Only finished matches with a winner count for the rating."""
        return self.status == self.FINISHED and self.winner is not None

    @property
    def is_shortened(self):
        return max(self.score_blue, self.score_red) < self.target_score


class MatchEvent(models.Model):
    GOAL = "goal"
    SWAP = "swap"
    KIND_CHOICES = [(GOAL, "Tor"), (SWAP, "Wechsel")]

    match = models.ForeignKey(Match, on_delete=models.CASCADE, related_name="events")
    seq = models.PositiveIntegerField("Nr.")
    kind = models.CharField("Art", max_length=10, choices=KIND_CHOICES)
    # GOAL: team the goal counts for. SWAP: team that swaps voluntarily.
    team = models.CharField("Team", max_length=10, choices=TEAM_CHOICES)
    scorer = models.ForeignKey(
        Player,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="goal_events",
        verbose_name="Schütze",
    )
    shot_type = models.CharField("Schussart", max_length=20, choices=SHOT_TYPE_CHOICES, blank=True)
    scorer_position = models.CharField(
        "Position des Schützen", max_length=10, choices=POSITION_CHOICES, blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["match", "seq"]
        constraints = [
            models.UniqueConstraint(fields=["match", "seq"], name="kicker_unique_event_seq")
        ]
        verbose_name = "Spielereignis"
        verbose_name_plural = "Spielereignisse"

    def __str__(self):
        if self.kind == self.SWAP:
            return f"#{self.seq} Wechsel {TEAM_LABELS.get(self.team, self.team)}"
        return f"#{self.seq} Tor {TEAM_LABELS.get(self.team, self.team)} ({self.shot_label})"

    @property
    def shot_label(self):
        return SHOT_TYPES.get(self.shot_type, ("", ()))[0]


class RatingSnapshot(models.Model):
    """Rating of a player after a rated match. Fully derived; rebuilt on demand."""

    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="ratings")
    match = models.ForeignKey(Match, on_delete=models.CASCADE, related_name="ratings")
    mu = models.FloatField()
    sigma = models.FloatField()
    rating = models.IntegerField("Rating")
    delta = models.IntegerField("Veränderung")
    played_at = models.DateTimeField()

    class Meta:
        ordering = ["played_at", "id"]
        constraints = [
            models.UniqueConstraint(fields=["player", "match"], name="kicker_unique_rating")
        ]
        verbose_name = "Rating-Stand"
        verbose_name_plural = "Rating-Stände"

    def __str__(self):
        return f"{self.player} {self.rating} ({self.delta:+d})"


class PlayerBadge(models.Model):
    """An unlocked badge. Fully derived from the match history; rebuilt on demand."""

    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="badges")
    key = models.CharField("Badge", max_length=40)
    match = models.ForeignKey(
        Match, on_delete=models.CASCADE, null=True, blank=True, related_name="badges"
    )
    unlocked_at = models.DateTimeField("Freigeschaltet")

    class Meta:
        ordering = ["unlocked_at", "id"]
        constraints = [
            models.UniqueConstraint(fields=["player", "key"], name="kicker_unique_badge")
        ]
        verbose_name = "Badge"
        verbose_name_plural = "Badges"

    def __str__(self):
        return f"{self.player}: {self.key}"


class XPEntry(models.Model):
    """XP a player earned in one match. Fully derived; rebuilt on demand."""

    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="xp_entries")
    match = models.ForeignKey(Match, on_delete=models.CASCADE, related_name="xp_entries")
    xp = models.PositiveIntegerField("XP")
    breakdown = models.JSONField("Aufschlüsselung", default=list)
    level_before = models.PositiveSmallIntegerField(default=1)
    level_after = models.PositiveSmallIntegerField(default=1)
    earned_at = models.DateTimeField()

    class Meta:
        ordering = ["earned_at", "id"]
        constraints = [
            models.UniqueConstraint(fields=["player", "match"], name="kicker_unique_xp")
        ]
        verbose_name = "XP-Eintrag"
        verbose_name_plural = "XP-Einträge"

    def __str__(self):
        return f"{self.player} +{self.xp} XP"
