from datetime import datetime, time, timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.functional import cached_property
from django.urls import reverse
from django.utils import timezone

from .tenancy import (CompetitionManager, OrgManager, PlayerManager, competition_field, competition_manager,
                      org_manager, organization_field, organization_of_players, scoped_manager)
from .constants import (
    BLUE,
    DEFAULT_TARGET_SCORE,
    POSITION_LABELS,
    RED,
    ROD_CHOICES,
    SHOT_TYPE_CHOICES,
    SHOT_TYPES,
    TEAM_LABELS,
)

TEAM_CHOICES = list(TEAM_LABELS.items())
POSITION_CHOICES = list(POSITION_LABELS.items())


class Player(models.Model):
    organization = organization_field()
    objects = PlayerManager()
    all_objects = models.Manager()  # every organisation, e.g. to find the organisations

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="kicker_players",
        verbose_name="Benutzer",
        help_text="Ein Spieler pro Person und Organisation.",
    )
    name = models.CharField("Name", max_length=60)
    nickname = models.CharField("Spitzname", max_length=40, blank=True)
    avatar = models.JSONField("Avatar", default=dict, blank=True)
    cosmetics = models.JSONField(
        "Shop-Auswahl", default=dict, blank=True,
        help_text="Aus dem Kickcoin-Shop: frame, background, name_color, motto.",
    )
    active = models.BooleanField("Aktiv", default=True)
    created_at = models.DateTimeField("Angelegt", auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Spieler"
        verbose_name_plural = "Spieler"
        permissions = [("use_kicker", "Darf die Kickerliga nutzen")]  # no longer checked (organisations)
        constraints = [
            models.UniqueConstraint(fields=["organization", "name"], name="kicker_player_name_per_org"),
            models.UniqueConstraint(fields=["organization", "user"], name="kicker_one_player_per_org"),
        ]

    def __str__(self):
        return self.display_name

    @property
    def display_name(self):
        return self.nickname or self.name

    @property
    def real_name(self):
        """The name below the nickname; empty without a (different) nickname."""
        return self.name if self.nickname and self.nickname != self.name else ""

    @property
    def full_label(self):
        """One-line form for drop-downs and tooltips: "Nickname (Name)"."""
        return f"{self.nickname} ({self.name})" if self.real_name else self.display_name

    @property
    def initials(self):
        parts = self.display_name.split()
        return "".join(p[0] for p in parts[:2]).upper() or "?"

    @cached_property
    def avatar_config(self):
        """What is drawn: the Kickerliga outfit (``avatar``) with the look on top.

        The look (face, hair, build, animal …) is the one shared with the other noxt! apps, or the
        Kickerliga's own if the player chose one (``avatars.services``); players without a login
        keep everything in ``avatar``. Empty dict: no avatar, the initials are shown.
        """
        from avatars.services import look_by_user_id

        from .avatar import AVATAR_CONTEXT

        look = look_by_user_id(self.user_id, AVATAR_CONTEXT) if self.user_id else None
        if look is None:
            return dict(self.avatar or {})
        return {**(self.avatar or {}), **look}

    @property
    def has_avatar(self):
        return bool(self.avatar_config)

    @property
    def avatar_svg(self):
        """The avatar as SVG, or "" if the player has not built one."""
        from .avatar import render

        from .services.unlocks import shown

        return render(self._branded(shown(self))) if self.has_avatar else ""

    def _branded(self, config):
        """The standard shirt in the colour and short name of the player's organisation."""
        from avatars.drawing import with_brand

        from .tenancy import brand_organization

        return with_brand(config, brand_organization(self.organization_id))

    @property
    def avatar_figure(self):
        """The whole figure as SVG, or "" if the player has not built an avatar."""
        from .avatar import render

        from .services.unlocks import shown

        return render(self._branded(shown(self)), full=True) if self.has_avatar else ""

    def get_absolute_url(self):
        return reverse("kicker:player", args=[self.pk])

    @property
    def avatar_classes(self):
        """CSS classes for the frame and background bought in the shop."""
        from .shop import avatar_classes

        return avatar_classes(self.cosmetics)

    @property
    def name_class(self):
        from .shop import name_class

        return name_class(self.cosmetics)

    @property
    def motto(self):
        return (self.cosmetics or {}).get("motto", "")


class MatchQuerySet(models.QuerySet):
    def counted(self):
        """Matches that count for ratings, XP, badges and statistics."""
        return self.filter(status=Match.FINISHED, confirmation=Match.CONFIRMED)

    def involving(self, player):
        pid = getattr(player, "pk", player)
        return self.filter(
            models.Q(blue_defender=pid)
            | models.Q(blue_attacker=pid)
            | models.Q(red_defender=pid)
            | models.Q(red_attacker=pid)
        )


class Match(models.Model):
    organization = organization_field()
    objects = CompetitionManager.from_queryset(MatchQuerySet)()
    competition = competition_field()

    LIVE = "live"
    FINISHED = "finished"
    STATUS_CHOICES = [(LIVE, "Läuft"), (FINISHED, "Beendet")]

    MODE_LIVE = "live"
    MODE_MANUAL = "manual"
    MODE_CHOICES = [(MODE_LIVE, "Live erfasst"), (MODE_MANUAL, "Nachgetragen")]

    # Manually entered results need a confirmation by the opposing team.
    CONFIRMED = "confirmed"
    PENDING = "pending"
    DISPUTED = "disputed"
    CONFIRMATION_CHOICES = [
        (CONFIRMED, "Bestätigt"),
        (PENDING, "Wartet auf Bestätigung"),
        (DISPUTED, "Abgelehnt"),
    ]

    status = models.CharField("Status", max_length=10, choices=STATUS_CHOICES, default=LIVE)
    mode = models.CharField("Erfassung", max_length=10, choices=MODE_CHOICES, default=MODE_LIVE)
    # Starting lineup. For manually entered matches the positions carry no meaning.
    blue_defender = models.ForeignKey(
        Player, on_delete=models.PROTECT, related_name="+", verbose_name="Weiß hinten (Start)"
    )
    blue_attacker = models.ForeignKey(
        Player, on_delete=models.PROTECT, related_name="+", verbose_name="Weiß vorne (Start)"
    )
    red_defender = models.ForeignKey(
        Player, on_delete=models.PROTECT, related_name="+", verbose_name="Schwarz hinten (Start)"
    )
    red_attacker = models.ForeignKey(
        Player, on_delete=models.PROTECT, related_name="+", verbose_name="Schwarz vorne (Start)"
    )
    target_score = models.PositiveSmallIntegerField("Torziel", default=DEFAULT_TARGET_SCORE)
    score_blue = models.PositiveSmallIntegerField("Tore Weiß", default=0)
    score_red = models.PositiveSmallIntegerField("Tore Schwarz", default=0)
    # Head start ("Vorgabe") for a clearly weaker team: the match starts at e.g. 2:0.
    # Such matches count for XP and badges, but not for the rating.
    head_start_blue = models.PositiveSmallIntegerField("Vorgabe Weiß", default=0)
    head_start_red = models.PositiveSmallIntegerField("Vorgabe Schwarz", default=0)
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
    confirmation = models.CharField(
        "Bestätigung", max_length=10, choices=CONFIRMATION_CHOICES, default=CONFIRMED
    )
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="Bestätigt/abgelehnt von",
    )
    confirmed_at = models.DateTimeField("Bestätigt/abgelehnt am", null=True, blank=True)
    dispute_reason = models.CharField("Grund der Ablehnung", max_length=200, blank=True)
    # Started from a matchmaker suggestion (earns Kickcoins).
    ORIGIN_PROOF = "proof"
    ORIGIN_QUEUE = "queue"
    ORIGIN_CHOICES = [("", "–"), (ORIGIN_PROOF, "Bewährungsprobe"), (ORIGIN_QUEUE, "Matchmaker-Spielplan")]
    origin = models.CharField("Herkunft", max_length=10, choices=ORIGIN_CHOICES, blank=True, default="")
    proof_player = models.ForeignKey(
        Player, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
        verbose_name="Bewährungsprobe für",
    )


    class Meta:
        ordering = ["-started_at", "-id"]
        verbose_name = "Spiel"
        verbose_name_plural = "Spiele"

    def save(self, *args, **kwargs):
        """The organisation is the one of the four players (never two)."""
        if self.blue_defender_id:
            self.organization_id = organization_of_players(
                [self.blue_defender, self.blue_attacker, self.red_defender, self.red_attacker])
        if self.competition_id and self.competition.organization_id != self.organization_id:
            raise ValueError("Der Wettbewerb gehört zu einer anderen Organisation.")
        super().save(*args, **kwargs)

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
        """Only finished, confirmed matches with a winner count for the rating."""
        return self.is_counted and self.winner is not None

    @property
    def is_counted(self):
        return self.status == self.FINISHED and self.confirmation == self.CONFIRMED

    @property
    def has_head_start(self):
        return bool(self.head_start_blue or self.head_start_red)

    @property
    def head_start(self):
        return (self.head_start_blue, self.head_start_red)

    @property
    def is_shortened(self):
        return max(self.score_blue, self.score_red) < self.target_score


class MatchEvent(models.Model):
    objects = org_manager("match__organization")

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
    scorer_rod = models.CharField(
        "Stange", max_length=10, choices=ROD_CHOICES, blank=True,
        help_text="Stange, von der das Tor geschossen wurde (leer bei älteren Toren).",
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


class Season(models.Model):
    """A period with its own leaderboard, in which everyone starts at the default rating.

    Seasons only group the match history of their competition; the all-time rating is unaffected.
    """
    organization = organization_field()
    objects = CompetitionManager()
    competition = competition_field()

    name = models.CharField("Name", max_length=60)
    start_date = models.DateField("Erster Tag")
    end_date = models.DateField("Letzter Tag")
    min_matches = models.PositiveSmallIntegerField(
        "Spiele bis zur Wertung",
        default=8,
        help_text="Wer weniger gewertete Spiele in der Saison hat, gilt als vorläufig und wird nicht platziert.",
    )

    class Meta:
        ordering = ["-start_date"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "competition", "name"], name="kicker_season_name"),
            models.UniqueConstraint(fields=["organization", "name"], condition=models.Q(competition__isnull=True),
                                    name="kicker_season_name_without_competition"),
        ]
        verbose_name = "Saison"
        verbose_name_plural = "Saisons"

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("kicker:leaderboard") + f"?saison={self.pk}"

    def clean(self):
        if self.start_date and self.end_date:
            if self.end_date < self.start_date:
                raise ValidationError("Der letzte Tag liegt vor dem ersten.")
            overlapping = Season.objects.filter(
                organization=self.organization_id, competition=self.competition_id,
                start_date__lte=self.end_date, end_date__gte=self.start_date,
            ).exclude(pk=self.pk)
            if overlapping.exists():
                raise ValidationError(f"Überschneidet sich mit der Saison „{overlapping.first()}“.")

    @property
    def starts_at(self):
        return timezone.make_aware(datetime.combine(self.start_date, time.min))

    @property
    def ends_before(self):
        """Start of the first day after the season (exclusive upper bound)."""
        return timezone.make_aware(datetime.combine(self.end_date + timedelta(days=1), time.min))

    @property
    def is_running(self):
        return self.start_date <= timezone.localdate() <= self.end_date

    @property
    def is_over(self):
        return self.end_date < timezone.localdate()

    def matches(self, qs=None):
        qs = Match.objects.all() if qs is None else qs
        return qs.filter(organization=self.organization_id, competition=self.competition_id,
                         ended_at__gte=self.starts_at, ended_at__lt=self.ends_before)

    @classmethod
    def current(cls):
        today = timezone.localdate()
        return cls.objects.filter(start_date__lte=today, end_date__gte=today).first()


class RatingSnapshot(models.Model):
    """Rating of a player after a rated match. Fully derived; rebuilt on demand."""
    objects = org_manager("player__organization")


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


class RatingOrigin(models.Model):
    """The rating change of a player in a match as it was first computed.

    Unlike :class:`RatingSnapshot` this is not rebuilt, so the match page can
    point out when a later correction changed the numbers."""
    objects = org_manager("player__organization")


    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="rating_origins")
    match = models.ForeignKey(Match, on_delete=models.CASCADE, related_name="rating_origins")
    rating = models.IntegerField("Rating")
    delta = models.IntegerField("Veränderung")
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["player", "match"], name="kicker_unique_rating_origin")
        ]
        verbose_name = "Ursprüngliche Ratingänderung"
        verbose_name_plural = "Ursprüngliche Ratingänderungen"


class TableCare(models.Model):
    """A player looked after the table: cleaned the surface, oiled the rods,
    levelled the table and cleaned the balls. Once per calendar week for the
    whole table; source data (not derived), XP, badges and Kickcoins follow
    from it in :func:`progress.recompute_progress`."""
    organization = organization_field()
    objects = OrgManager()

    TASKS = [
        ("surface", "Fläche gereinigt", "🧽"),
        ("rods", "Stangen geölt", "🛢️"),
        ("level", "Tisch in Waage gebracht", "📐"),
        ("balls", "Bälle gereinigt", "⚽"),
    ]

    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="table_cares", verbose_name="Spieler")
    done_at = models.DateTimeField("Erledigt am", default=timezone.now)
    week_start = models.DateField("Woche (Montag)", editable=False)
    note = models.CharField("Notiz", max_length=200, blank=True)

    class Meta:
        ordering = ["done_at", "id"]
        constraints = [models.UniqueConstraint(fields=["organization", "week_start"], name="kicker_one_care_per_week")]
        verbose_name = "Tischpflege"
        verbose_name_plural = "Tischpflegen"

    def __str__(self):
        return f"Tischpflege {self.week_label} von {self.player}"

    @staticmethod
    def week_of(moment):
        day = timezone.localtime(moment).date()
        return day - timedelta(days=day.weekday())

    @property
    def week_label(self):
        year, week, _ = self.week_start.isocalendar()
        return f"KW {week}/{year}"

    def save(self, *args, **kwargs):
        self.week_start = self.week_of(self.done_at)
        if self.player_id:
            self.organization_id = self.player.organization_id  # the table of the player's organisation
        super().save(*args, **kwargs)


class PlayerBadge(models.Model):
    """An unlocked badge (one row per player and badge, ``count`` for repeats).

    Fully derived from the match history; rebuilt on demand."""
    objects = org_manager("player__organization")


    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="badges")
    key = models.CharField("Badge", max_length=40)
    match = models.ForeignKey(
        Match, on_delete=models.CASCADE, null=True, blank=True, related_name="badges"
    )
    care = models.ForeignKey(
        TableCare, on_delete=models.CASCADE, null=True, blank=True, related_name="badges"
    )
    unlocked_at = models.DateTimeField("Freigeschaltet")
    count = models.PositiveIntegerField("Anzahl", default=1, help_text="Wie oft das Badge verdient wurde.")
    last_earned_at = models.DateTimeField("Zuletzt verdient", null=True, blank=True)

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
    objects = org_manager("player__organization")


    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="xp_entries")
    match = models.ForeignKey(Match, on_delete=models.CASCADE, null=True, blank=True, related_name="xp_entries")
    care = models.ForeignKey(TableCare, on_delete=models.CASCADE, null=True, blank=True, related_name="xp_entries")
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


class CoinEntry(models.Model):
    """Kickcoins a player earned (one row per reason). Fully derived; rebuilt on demand."""
    objects = org_manager("player__organization")


    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="coin_entries")
    match = models.ForeignKey(Match, on_delete=models.CASCADE, related_name="coin_entries", null=True, blank=True)
    care = models.ForeignKey("TableCare", on_delete=models.CASCADE, related_name="coin_entries", null=True, blank=True)
    kind = models.CharField("Art", max_length=20)
    reason = models.CharField("Grund", max_length=120)
    amount = models.IntegerField("Kickcoins")
    earned_at = models.DateTimeField()

    class Meta:
        ordering = ["earned_at", "id"]
        verbose_name = "Kickcoin-Buchung"
        verbose_name_plural = "Kickcoin-Buchungen"

    def __str__(self):
        return f"{self.player} {self.amount:+d} ({self.reason})"


class Forecast(models.Model):
    """Pre-match forecast of a rated match (derived; rebuilt with the ratings)."""
    objects = org_manager("match__organization")


    match = models.OneToOneField(Match, on_delete=models.CASCADE, related_name="forecast")
    p_blue = models.FloatField("Siegchance Weiß")
    expected_blue = models.FloatField("Erwartete Tore Weiß")
    expected_red = models.FloatField("Erwartete Tore Schwarz")

    class Meta:
        verbose_name = "Prognose"
        verbose_name_plural = "Prognosen"

    def __str__(self):
        return f"{self.match_id}: {self.p_blue:.0%}"

    @property
    def p_winner(self):
        """Pre-match chance of the team that actually won (None for a draw)."""
        m = self.match
        if m.score_blue == m.score_red:
            return None
        return self.p_blue if m.score_blue > m.score_red else 1 - self.p_blue

    @property
    def expected_text(self):
        return f"{round(self.expected_blue)}:{round(self.expected_red)}"


class CoinTransaction(models.Model):
    """A Kickcoin booking that is *not* derived: purchases, stakes, winnings and
    refunds. The balance is the derived :class:`CoinEntry` sum plus these."""
    objects = org_manager("player__organization")


    SHOP, MOTTO, CHALLENGE, BOUNTY, BET = "shop", "motto", "challenge", "bounty", "bet"
    KIND_CHOICES = [(SHOP, "Shop"), (MOTTO, "Profil-Spruch"), (CHALLENGE, "Herausforderung"),
                    (BOUNTY, "Kopfgeld"), (BET, "Tipp")]

    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="coin_transactions")
    amount = models.IntegerField("Kickcoins", help_text="Negativ: ausgegeben, positiv: gewonnen/erstattet.")
    kind = models.CharField("Art", max_length=20, choices=KIND_CHOICES)
    item = models.CharField("Artikel", max_length=40, blank=True)
    reason = models.CharField("Grund", max_length=160)
    match = models.ForeignKey(Match, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField("Gebucht", default=timezone.now)

    class Meta:
        ordering = ["created_at", "id"]
        verbose_name = "Kickcoin-Ausgabe/-Gewinn"
        verbose_name_plural = "Kickcoin-Ausgaben und -Gewinne"

    def __str__(self):
        return f"{self.player} {self.amount:+d} ({self.reason})"


class Challenge(models.Model):
    """Team challenge with a stake: every player pays ``stake`` when accepting,
    the winning team shares the pot. Settled in :mod:`services.wagers`."""
    objects = org_manager("created_by__organization")


    OPEN, ACTIVE, WON, DECLINED, EXPIRED, CANCELLED = "open", "active", "won", "declined", "expired", "cancelled"
    STATUS_CHOICES = [(OPEN, "Wartet auf Zusagen"), (ACTIVE, "Angenommen"), (WON, "Entschieden"),
                      (DECLINED, "Abgelehnt"), (EXPIRED, "Abgelaufen"), (CANCELLED, "Zurückgezogen")]

    created_by = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="+", verbose_name="Herausforderer")
    partner = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="+", verbose_name="Partner")
    opponent_1 = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="+", verbose_name="Gegner 1")
    opponent_2 = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="+", verbose_name="Gegner 2")
    stake = models.PositiveIntegerField("Einsatz pro Spieler")
    accepted = models.JSONField("Zugesagt (Spieler-IDs)", default=list)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=OPEN)
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField("Spielen bis")
    match = models.ForeignKey(Match, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    winners = models.JSONField("Sieger (Spieler-IDs)", default=list, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "Herausforderung"
        verbose_name_plural = "Herausforderungen"

    def __str__(self):
        return f"{self.created_by} & {self.partner} vs. {self.opponent_1} & {self.opponent_2} ({self.stake})"

    @property
    def team_ids(self):
        return [self.created_by_id, self.partner_id]

    @property
    def opponent_ids(self):
        return [self.opponent_1_id, self.opponent_2_id]

    @property
    def player_ids(self):
        return self.team_ids + self.opponent_ids

    @property
    def players(self):
        return [self.created_by, self.partner, self.opponent_1, self.opponent_2]

    @property
    def pot(self):
        return 4 * self.stake

    @property
    def is_open(self):
        return self.status in (self.OPEN, self.ACTIVE)


class Bounty(models.Model):
    """Kickcoins put on a player: whoever beats them first shares it."""
    objects = org_manager("target__organization")


    OPEN, CLAIMED, EXPIRED = "open", "claimed", "expired"
    STATUS_CHOICES = [(OPEN, "Offen"), (CLAIMED, "Kassiert"), (EXPIRED, "Abgelaufen")]

    placed_by = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="+", verbose_name="Ausgesetzt von")
    target = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="bounties", verbose_name="Auf")
    amount = models.PositiveIntegerField("Kickcoins")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=OPEN)
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField("Gültig bis")
    match = models.ForeignKey(Match, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    winners = models.JSONField("Kassiert von (Spieler-IDs)", default=list, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "Kopfgeld"
        verbose_name_plural = "Kopfgelder"

    def __str__(self):
        return f"{self.amount} auf {self.target}"


class Bet(models.Model):
    """A spectator's tip on a live match, with odds from the pre-match forecast."""
    objects = org_manager("player__organization")


    OPEN, WON, LOST, REFUNDED = "open", "won", "lost", "refunded"
    STATUS_CHOICES = [(OPEN, "Offen"), (WON, "Gewonnen"), (LOST, "Verloren"), (REFUNDED, "Erstattet")]

    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="bets")
    match = models.ForeignKey(Match, on_delete=models.SET_NULL, null=True, blank=True, related_name="bets")
    match_label = models.CharField("Spiel", max_length=160)
    team = models.CharField("Tipp", max_length=4, choices=TEAM_CHOICES)
    stake = models.PositiveIntegerField("Einsatz")
    chance = models.FloatField("Siegchance des Tipps")
    payout = models.PositiveIntegerField("Auszahlung bei Treffer")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=OPEN)
    created_at = models.DateTimeField(default=timezone.now)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [models.UniqueConstraint(fields=["player", "match"], name="kicker_one_bet_per_match")]
        verbose_name = "Tipp"
        verbose_name_plural = "Tipps"

    def __str__(self):
        return f"{self.player}: {self.stake} auf {self.team}"


# --------------------------------------------------------------------- Spieltagskalender
class MatchDay(models.Model):
    """Admin override of the default calendar (Mon–Fri are match days, Sat/Sun not).

    Only deviations are stored: a public holiday on a weekday, or an extra match day on a weekend."""
    organization = organization_field()
    objects = CompetitionManager()
    competition = competition_field()

    date = models.DateField("Tag")
    is_match_day = models.BooleanField("Spieltag", default=False)
    note = models.CharField("Hinweis", max_length=80, blank=True, help_text="z. B. „Feiertag“ oder „Sommerfest“.")

    class Meta:
        ordering = ["date"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "competition", "date"], name="kicker_one_match_day_entry"),
            models.UniqueConstraint(fields=["organization", "date"], condition=models.Q(competition__isnull=True),
                                    name="kicker_one_match_day_entry_without_competition"),
        ]
        verbose_name = "Abweichender Spieltag"
        verbose_name_plural = "Abweichende Spieltage"

    def __str__(self):
        return f"{self.date:%d.%m.%Y}: {'Spieltag' if self.is_match_day else 'kein Spieltag'}"


class Availability(models.Model):
    """A player is ready to play on a match day."""
    objects = competition_manager("player__organization")
    competition = competition_field()


    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="availabilities", verbose_name="Spieler")
    date = models.DateField("Tag")
    created_at = models.DateTimeField("Eingetragen", auto_now_add=True)

    class Meta:
        ordering = ["date", "player__name"]
        constraints = [
            models.UniqueConstraint(fields=["player", "competition", "date"], name="kicker_one_availability_per_day"),
            models.UniqueConstraint(fields=["player", "date"], condition=models.Q(competition__isnull=True),
                                    name="kicker_one_availability_per_day_without_competition"),
        ]
        verbose_name = "Bereitschaft"
        verbose_name_plural = "Bereitschaften"

    def __str__(self):
        return f"{self.player} am {self.date:%d.%m.%Y}"


class ScheduledMatch(models.Model):
    """A match planned for a match day. Provisional until all four players confirmed on the day."""
    organization = organization_field()
    objects = CompetitionManager()
    competition = competition_field()

    PROVISIONAL, CONFIRMED, DECLINED = "provisional", "confirmed", "declined"
    STATUS_CHOICES = [(PROVISIONAL, "Vorläufig"), (CONFIRMED, "Bestätigt"), (DECLINED, "Abgesagt")]
    AUTO, INDIVIDUAL = "auto", "individual"
    KIND_CHOICES = [(AUTO, "Berechnet"), (INDIVIDUAL, "Individuell angesetzt")]

    date = models.DateField("Spieltag")
    slot = models.PositiveSmallIntegerField("Nr.", default=1)
    kind = models.CharField("Art", max_length=12, choices=KIND_CHOICES, default=AUTO)
    status = models.CharField("Status", max_length=12, choices=STATUS_CHOICES, default=PROVISIONAL)
    blue_defender = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="+", verbose_name="Weiß hinten")
    blue_attacker = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="+", verbose_name="Weiß vorne")
    red_defender = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="+", verbose_name="Schwarz hinten")
    red_attacker = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="+", verbose_name="Schwarz vorne")
    p_blue = models.FloatField("Siegchance Weiß", default=0.5)
    reasons = models.JSONField("Begründung", default=list, blank=True)
    confirmed = models.JSONField("Bestätigt von (Spieler-IDs)", default=list, blank=True)
    declined_by = models.ForeignKey(Player, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                                    verbose_name="Abgesagt von")
    decline_reason = models.CharField("Grund der Absage", max_length=200, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+", verbose_name="Angesetzt von")
    challenge = models.ForeignKey("Challenge", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                                  verbose_name="Herausforderung", help_text="Beim Bestätigen mit Einsatz angelegt.")
    created_at = models.DateTimeField("Angelegt", default=timezone.now)
    decided_at = models.DateTimeField("Bestätigt/abgesagt am", null=True, blank=True)

    class Meta:
        ordering = ["date", "slot", "id"]
        verbose_name = "Angesetztes Spiel"
        verbose_name_plural = "Angesetzte Spiele"

    def save(self, *args, **kwargs):
        """The organisation is the one of the four players (never two)."""
        if self.blue_defender_id:
            self.organization_id = organization_of_players(
                [self.blue_defender, self.blue_attacker, self.red_defender, self.red_attacker])
        if self.competition_id and self.competition.organization_id != self.organization_id:
            raise ValueError("Der Wettbewerb gehört zu einer anderen Organisation.")
        super().save(*args, **kwargs)

    def __str__(self):
        blue = " & ".join(p.display_name for p in self.blue_players)
        red = " & ".join(p.display_name for p in self.red_players)
        return f"{self.date:%d.%m.} Spiel {self.slot}: {blue} vs. {red}"

    @property
    def lineup(self):
        return (self.blue_defender_id, self.blue_attacker_id, self.red_defender_id, self.red_attacker_id)

    @property
    def blue_players(self):
        return [self.blue_defender, self.blue_attacker]

    @property
    def red_players(self):
        return [self.red_defender, self.red_attacker]

    @property
    def players(self):
        return self.blue_players + self.red_players

    @property
    def blue(self):  # for the start link partial
        return tuple(self.blue_players)

    @property
    def red(self):
        return tuple(self.red_players)

    @property
    def is_provisional(self):
        return self.status == self.PROVISIONAL

    @property
    def blue_percent(self):
        return round(100 * self.p_blue)

    @property
    def red_percent(self):
        return 100 - self.blue_percent


class ScheduleRun(models.Model):
    """The daily planning ran on this day (so the 10 o'clock job runs once per day)."""
    organization = organization_field()
    objects = CompetitionManager()
    competition = competition_field()

    date = models.DateField("Tag")
    ran_at = models.DateTimeField("Gelaufen um", default=timezone.now)
    planned = models.PositiveIntegerField("Berechnete Spiele", default=0)

    class Meta:
        ordering = ["-date"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "competition", "date"], name="kicker_one_schedule_run"),
            models.UniqueConstraint(fields=["organization", "date"], condition=models.Q(competition__isnull=True),
                                    name="kicker_one_schedule_run_without_competition"),
        ]
        verbose_name = "Spielplan-Berechnung"
        verbose_name_plural = "Spielplan-Berechnungen"

    def __str__(self):
        return f"{self.date:%d.%m.%Y}: {self.planned} Spiele"


# ------------------------------------------------------------------------------------ tournaments
class Tournament(models.Model):
    """The tournament of a competition of kind "Turnier": fixed teams of two, knock-out, optionally
    after a group stage. Its games are ordinary matches of the competition (they count for ratings,
    XP and badges); :mod:`kicker.services.tournaments` links them to the fixtures."""

    KO, GROUPS = "ko", "groups"
    FORMAT_CHOICES = [(KO, "K.-o.-System"), (GROUPS, "Gruppenphase, dann K.-o.")]
    SETUP, RUNNING, FINISHED = "setup", "running", "finished"
    STATUS_CHOICES = [(SETUP, "Anmeldung"), (RUNNING, "Läuft"), (FINISHED, "Beendet")]

    objects = scoped_manager("competition__organization", "competition")

    competition = models.OneToOneField("organizations.Competition", on_delete=models.CASCADE,
                                       related_name="kicker_tournament", verbose_name="Wettbewerb")
    format = models.CharField("Modus", max_length=10, choices=FORMAT_CHOICES, default=KO)
    groups = models.PositiveSmallIntegerField("Gruppen", default=2, help_text="Nur mit Gruppenphase.")
    advance = models.PositiveSmallIntegerField("Weiter pro Gruppe", default=2, help_text="Nur mit Gruppenphase.")
    status = models.CharField("Status", max_length=10, choices=STATUS_CHOICES, default=SETUP)
    started_at = models.DateTimeField("Ausgelost", null=True, blank=True)
    winner = models.ForeignKey("TournamentTeam", on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="+", verbose_name="Sieger")

    class Meta:
        verbose_name = "Turnier"
        verbose_name_plural = "Turniere"

    def __str__(self):
        return str(self.competition)


class TournamentTeam(models.Model):
    objects = scoped_manager("tournament__competition__organization", "tournament__competition")

    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE, related_name="teams")
    name = models.CharField("Teamname", max_length=40)
    player_1 = models.ForeignKey(Player, on_delete=models.PROTECT, related_name="+", verbose_name="Spieler 1")
    player_2 = models.ForeignKey(Player, on_delete=models.PROTECT, related_name="+", verbose_name="Spieler 2")
    seed = models.PositiveSmallIntegerField("Setzplatz", null=True, blank=True)
    group = models.PositiveSmallIntegerField("Gruppe", null=True, blank=True)

    class Meta:
        ordering = ["seed", "name", "id"]
        verbose_name = "Turnierteam"
        verbose_name_plural = "Turnierteams"

    def __str__(self):
        return self.name

    @property
    def players(self):
        return (self.player_1, self.player_2)

    @property
    def player_ids(self):
        return frozenset((self.player_1_id, self.player_2_id))


class Fixture(models.Model):
    """One game of the tournament: in a group, or a knock-out round (round 1 = first round)."""

    GROUP, KO = "group", "ko"
    objects = scoped_manager("tournament__competition__organization", "tournament__competition")

    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE, related_name="fixtures")
    stage = models.CharField("Phase", max_length=8, choices=[(GROUP, "Gruppe"), (KO, "K.-o.")])
    group = models.PositiveSmallIntegerField("Gruppe", null=True, blank=True)
    round = models.PositiveSmallIntegerField("Runde", default=1)
    slot = models.PositiveSmallIntegerField("Platz", default=0)
    team_a = models.ForeignKey(TournamentTeam, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    team_b = models.ForeignKey(TournamentTeam, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    match = models.OneToOneField(Match, on_delete=models.SET_NULL, null=True, blank=True, related_name="fixture")
    winner = models.ForeignKey(TournamentTeam, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["stage", "group", "round", "slot", "id"]
        verbose_name = "Turnierspiel"
        verbose_name_plural = "Turnierspiele"

    def __str__(self):
        return f"{self.team_a or '?'} – {self.team_b or '?'}"

    @property
    def is_bye(self):
        return self.stage == self.KO and (self.team_a_id is None) != (self.team_b_id is None) and self.winner_id


class CompetitionSettings(models.Model):
    """Kickerliga settings of one competition (leads and organisation admins, ``/kicker/einstellungen/``)."""

    competition = models.OneToOneField("organizations.Competition", on_delete=models.CASCADE,
                                       related_name="kicker_settings", verbose_name="Wettbewerb")
    games_per_day = models.PositiveSmallIntegerField(
        "Spiele pro Spieltag", default=2,
        help_text="So viele Spiele berechnet der automatische Spielplan höchstens pro Spieltag (0: keine). "
                  "Individuell angesetzte Spiele zählen mit.")
    track_shots = models.BooleanField(
        "Schussarten erfassen", default=True,
        help_text="Aus: Beim Tor wird nur „Tor“ oder „Eigentor“ erfasst; Schuss-Skills, Skill-Kronen und "
                  "Schuss-Badges entfallen.")

    class Meta:
        verbose_name = "Einstellungen eines Wettbewerbs"
        verbose_name_plural = "Einstellungen der Wettbewerbe"

    def __str__(self):
        return f"Einstellungen {self.competition}"
