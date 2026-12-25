from django import forms
from django.utils import timezone

from . import avatar
from .constants import DEFAULT_TARGET_SCORE
from .models import CompetitionSettings, Player, Season, Tournament


class PlayerChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return obj.full_label


class PlayerCheckboxField(forms.ModelMultipleChoiceField):
    """Check boxes with the nickname and the real name below it."""

    def label_from_instance(self, obj):
        from .templatetags.kicker_names import pname

        return pname(obj)


def _player_field(label):
    return PlayerChoiceField(
        queryset=Player.objects.filter(active=True),
        label=label,
        empty_label="– Spieler wählen –",
    )


def scope_choices(form):
    """Limit the choice fields to the organisation in scope. Querysets written on the form class are
    built at import time, outside any scope (see ``kicker.tenancy``)."""
    from .tenancy import OrgManager, current_org_id

    if current_org_id() is None:
        return
    for field in form.fields.values():
        queryset = getattr(field, "queryset", None)
        manager = getattr(getattr(queryset, "model", None), "_default_manager", None)
        if isinstance(manager, OrgManager):  # the scope's filters (players: only participants)
            field.queryset = queryset.filter(pk__in=manager.get_queryset().values("pk"))


def _archived_competition():
    from organizations.models import Competition

    from .tenancy import current_competition_id

    competition_id = current_competition_id()
    return bool(competition_id) and Competition.objects.filter(pk=competition_id, archived=True).exists()


class _StyledMixin:
    """Add Bootstrap classes to all widgets; choices only from the organisation in scope."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        scope_choices(self)
        for field in self.fields.values():
            css = "form-select" if isinstance(field.widget, forms.Select) else "form-control"
            field.widget.attrs.setdefault("class", css)


class _LineupMixin(_StyledMixin):
    lineup_fields = ()
    records = True  # creates matches or plans them: not in an archived competition

    def clean(self):
        cleaned = super().clean()
        if self.records and _archived_competition():
            raise forms.ValidationError("Dieser Wettbewerb ist archiviert und nimmt keine Spiele mehr an.")
        chosen = [cleaned.get(f) for f in self.lineup_fields if cleaned.get(f)]
        if len(chosen) == len(self.lineup_fields) and len({p.pk for p in chosen}) != len(chosen):
            raise forms.ValidationError("Jeder Spieler darf nur einmal ausgewählt werden.")
        return cleaned


class NewMatchForm(_LineupMixin, forms.Form):
    lineup_fields = ("blue_defender", "blue_attacker", "red_defender", "red_attacker")

    blue_defender = _player_field("Weiß – startet hinten")
    blue_attacker = _player_field("Weiß – startet vorne")
    red_defender = _player_field("Schwarz – startet hinten")
    red_attacker = _player_field("Schwarz – startet vorne")
    target_score = forms.IntegerField(
        label="Gespielt bis", min_value=1, max_value=20, initial=DEFAULT_TARGET_SCORE
    )
    head_start_blue = forms.IntegerField(label="Vorgabe Weiß", min_value=0, max_value=4, initial=0, required=False)
    head_start_red = forms.IntegerField(label="Vorgabe Schwarz", min_value=0, max_value=4, initial=0, required=False)
    quelle = forms.CharField(required=False, widget=forms.HiddenInput)  # signed matchmaker origin

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("head_start_blue") and cleaned.get("head_start_red"):
            raise forms.ValidationError("Nur ein Team kann eine Vorgabe bekommen.")
        return cleaned


class ManualMatchForm(_LineupMixin, forms.Form):
    lineup_fields = ("blue_1", "blue_2", "red_1", "red_2")

    blue_1 = _player_field("Weiß – Spieler 1")
    blue_2 = _player_field("Weiß – Spieler 2")
    red_1 = _player_field("Schwarz – Spieler 1")
    red_2 = _player_field("Schwarz – Spieler 2")
    score_blue = forms.IntegerField(label="Tore Weiß", min_value=0, max_value=30)
    score_red = forms.IntegerField(label="Tore Schwarz", min_value=0, max_value=30)
    played_at = forms.DateTimeField(
        label="Gespielt am",
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
        input_formats=["%Y-%m-%dT%H:%M"],
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["played_at"].initial = timezone.localtime().strftime("%Y-%m-%dT%H:%M")

    def clean_played_at(self):
        value = self.cleaned_data["played_at"]
        if value > timezone.now():
            raise forms.ValidationError("Das Spiel kann nicht in der Zukunft liegen.")
        return value

    def clean(self):
        cleaned = super().clean()
        blue, red = cleaned.get("score_blue"), cleaned.get("score_red")
        if blue is not None and red is not None:
            if blue == red:
                raise forms.ValidationError("Unentschieden werden nicht gewertet – bitte den Endstand prüfen.")
        return cleaned


class ClaimPlayerForm(_StyledMixin, forms.Form):
    existing = PlayerChoiceField(
        queryset=Player.objects.filter(user__isnull=True, active=True),
        required=False,
        label="Ich bin schon als Spieler angelegt",
        empty_label="– nein –",
    )
    name = forms.CharField(label="Oder neu anlegen: Name", max_length=60, required=False)
    nickname = forms.CharField(label="Spitzname (optional)", max_length=40, required=False)

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("existing") and not cleaned.get("name"):
            raise forms.ValidationError("Wähle einen bestehenden Spieler oder gib einen Namen ein.")
        name = cleaned.get("name")
        if not cleaned.get("existing") and name and Player.objects.filter(name__iexact=name).exists():
            raise forms.ValidationError("Diesen Namen gibt es schon.")
        return cleaned


class ProfileForm(_StyledMixin, forms.ModelForm):
    """Own profile: name and nickname. Both must not clash with other players."""

    class Meta:
        model = Player
        fields = ["name", "nickname"]
        help_texts = {
            "name": "Dein richtiger Name, z. B. Vor- und Nachname.",
            "nickname": "Wird überall statt deines Namens angezeigt. Leer lassen, um den Namen zu zeigen.",
        }

    def _others(self):
        return Player.objects.exclude(pk=self.instance.pk)

    def _clashes(self, value):
        others = self._others()
        return others.filter(name__iexact=value).exists() or others.filter(nickname__iexact=value).exists()

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if self._clashes(name):
            raise forms.ValidationError("Diesen Namen verwendet schon jemand anderes.")
        return name

    def clean_nickname(self):
        nickname = self.cleaned_data["nickname"].strip()
        if nickname and self._clashes(nickname):
            raise forms.ValidationError("Diesen Spitznamen verwendet schon jemand anderes.")
        return nickname


class MatchmakerForm(forms.Form):
    players = PlayerCheckboxField(
        queryset=Player.objects.filter(active=True),
        widget=forms.CheckboxSelectMultiple,
        label="Wer ist da?",
    )
    mode = forms.ChoiceField(label="Schwerpunkt", required=False, widget=forms.RadioSelect)
    target = forms.IntegerField(
        label="Gespielt bis", min_value=3, max_value=20, required=False, initial=DEFAULT_TARGET_SCORE,
        widget=forms.NumberInput(attrs={"class": "form-control", "placeholder": str(DEFAULT_TARGET_SCORE)}),
    )

    def __init__(self, *args, **kwargs):
        from .services.matchmaker import DEFAULT_MODE, MODES

        super().__init__(*args, **kwargs)
        scope_choices(self)
        self.fields["mode"].choices = MODES
        self.fields["mode"].initial = DEFAULT_MODE

    def clean_mode(self):
        from .services.matchmaker import DEFAULT_MODE

        return self.cleaned_data.get("mode") or DEFAULT_MODE

    def clean_target(self):
        return self.cleaned_data.get("target") or DEFAULT_TARGET_SCORE

    def clean_players(self):
        from .services.teams import MAX_PLAYERS

        players = self.cleaned_data["players"]
        if len(players) < 4:
            raise forms.ValidationError("Wähle mindestens vier Spieler.")
        if len(players) > MAX_PLAYERS:
            raise forms.ValidationError(f"Höchstens {MAX_PLAYERS} Spieler.")
        return players


class DisputeForm(_StyledMixin, forms.Form):
    reason = forms.CharField(
        label="Was stimmt nicht?", max_length=200, required=False,
        widget=forms.TextInput(attrs={"placeholder": "z. B. Es stand 10:8, nicht 10:4"}),
    )


class AvatarForm(forms.Form):
    """One radio group per avatar option. Options with a single choice (the
    standard outfit, until more pieces are for sale) need no field."""

    def __init__(self, *args, initial_avatar=None, owned=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.owned = set(owned)
        start = avatar.clean(initial_avatar or avatar.DEFAULT)
        for key, (label, opts) in avatar.OPTIONS.items():
            if len(opts) < 2:
                continue
            if key in avatar.MULTI:
                self.fields[key] = forms.MultipleChoiceField(
                    label=label, choices=avatar.choices(key), initial=start[key], required=False,
                    widget=forms.CheckboxSelectMultiple,
                )
            else:
                self.fields[key] = forms.ChoiceField(  # outfit left out: the standard piece
                    label=label, choices=[(v, l) for v, l in avatar.choices(key) if self._offered(key, v)],
                    initial=start[key], widget=forms.RadioSelect, required=key not in avatar.OUTFIT,
                )
        self.fields["number"] = forms.IntegerField(
            label="Trikotnummer", min_value=1, max_value=99, initial=start["number"], required=False,
            widget=forms.NumberInput(attrs={"class": "form-control k-avatar-number", "inputmode": "numeric"}),
        )

    def clean(self):
        from .shop import outfit_allowed

        data = super().clean()
        for slot in avatar.OUTFIT:
            key = data.get(slot)
            if key and not outfit_allowed(self.owned, slot, key):
                from .shop import EARNED

                self.add_error(slot, f"Noch nicht freigeschaltet: {EARNED[(slot, key)]}." if (slot, key) in EARNED
                               else "Dieses Teil musst du erst kaufen.")
        return data

    def groups(self):
        """For the template: each option with its choices and swatch colours."""
        for key, (label, opts) in avatar.OPTIONS.items():
            if key not in self.fields:
                continue
            field = self[key]
            multi = key in avatar.MULTI
            current = field.value() or []
            yield {
                "key": key, "label": label, "field": field, "multi": multi,
                "number": self["number"] if key == "top" else None,
                "choices": [{"value": v, "label": l, "colour": c, "checked": v in current if multi else v == current,
                             "price": self._price(key, v), "requires": self._requires(key, v)} for v, l, c in opts
                            if self._offered(key, v)],
            }

    def _offered(self, key, value):
        """Outfit pieces of other noxt! apps (e.g. the quiz shop) only show up once owned."""
        from .shop import EARNED, item, outfit_allowed

        return (key not in avatar.OUTFIT or outfit_allowed(self.owned, key, value) or item(key, value) is not None
                or (key, value) in EARNED)

    def _price(self, key, value):
        """Kickcoin price of an outfit piece the player has not bought yet, else None."""
        from .shop import item, outfit_allowed

        if key not in avatar.OUTFIT or outfit_allowed(self.owned, key, value):
            return None
        it = item(key, value)
        return it.price if it else None

    def _requires(self, key, value):
        """How to earn a piece that is not for sale, if the player has not earned it yet."""
        from .shop import EARNED, outfit_allowed

        if (key, value) not in EARNED or outfit_allowed(self.owned, key, value):
            return None
        return EARNED[(key, value)]

    def config(self):
        return avatar.clean(self.cleaned_data)


class RatingCalcForm(_LineupMixin, forms.Form):
    """What-if calculator on the rating explanation page."""

    records = False  # only a calculator

    lineup_fields = ("blue_1", "blue_2", "red_1", "red_2")

    blue_1 = _player_field("Weiß – Spieler 1")
    blue_2 = _player_field("Weiß – Spieler 2")
    red_1 = _player_field("Schwarz – Spieler 1")
    red_2 = _player_field("Schwarz – Spieler 2")
    score_blue = forms.IntegerField(label="Tore Weiß", min_value=0, max_value=30, initial=10)
    score_red = forms.IntegerField(label="Tore Schwarz", min_value=0, max_value=30, initial=6)

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("score_blue") is not None and cleaned.get("score_blue") == cleaned.get("score_red"):
            raise forms.ValidationError("Unentschieden zählen nicht fürs Rating.")
        return cleaned


class ChallengeForm(_LineupMixin, forms.Form):
    """Challenge with a stake; the challenger is the current player."""

    lineup_fields = ("partner", "opponent_1", "opponent_2")

    partner = _player_field("Dein Partner")
    opponent_1 = _player_field("Gegner 1")
    opponent_2 = _player_field("Gegner 2")
    stake = forms.IntegerField(label="Einsatz pro Spieler", min_value=5, max_value=100, initial=10)

    def __init__(self, *args, me=None, **kwargs):
        super().__init__(*args, **kwargs)
        accounts = Player.objects.filter(active=True).exclude(user=None)
        if me is not None:
            accounts = accounts.exclude(pk=me.pk)
        for name in self.lineup_fields:
            self.fields[name].queryset = accounts


class BountyForm(_StyledMixin, forms.Form):
    target = _player_field("Auf wen?")
    amount = forms.IntegerField(label="Kopfgeld", min_value=10, max_value=200, initial=20)

    def __init__(self, *args, me=None, **kwargs):
        super().__init__(*args, **kwargs)
        if me is not None:
            self.fields["target"].queryset = Player.objects.filter(active=True).exclude(pk=me.pk)


class ScheduleMatchForm(_LineupMixin, forms.Form):
    """Spieltagskalender: set up a match individually."""

    lineup_fields = ("blue_defender", "blue_attacker", "red_defender", "red_attacker")

    blue_defender = _player_field("Weiß – hinten")
    blue_attacker = _player_field("Weiß – vorne")
    red_defender = _player_field("Schwarz – hinten")
    red_attacker = _player_field("Schwarz – vorne")


class SeasonForm(_StyledMixin, forms.ModelForm):
    """A season of the competition in scope (organisation admins)."""

    class Meta:
        model = Season
        fields = ["name", "start_date", "end_date", "min_matches"]
        widgets = {"start_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
                   "end_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if Season.objects.filter(name__iexact=name).exclude(pk=self.instance.pk).exists():  # in this competition
            raise forms.ValidationError("Eine Saison mit diesem Namen gibt es schon.")
        return name


class TournamentTeamForm(_StyledMixin, forms.Form):
    """A team of two players who take part in the competition."""

    name = forms.CharField(label="Teamname", max_length=40, required=False,
                           widget=forms.TextInput(attrs={"placeholder": "optional"}))
    player_1 = PlayerChoiceField(queryset=Player.objects.filter(active=True), label="Spieler 1",
                                 empty_label="– Spieler wählen –")
    player_2 = PlayerChoiceField(queryset=Player.objects.filter(active=True), label="Spieler 2",
                                 empty_label="– Spieler wählen –")


class TournamentSettingsForm(_StyledMixin, forms.ModelForm):
    class Meta:
        model = Tournament
        fields = ["format", "groups", "advance"]
        widgets = {"groups": forms.NumberInput(attrs={"min": 1, "max": 8}),
                   "advance": forms.NumberInput(attrs={"min": 1, "max": 4})}

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("format") == Tournament.GROUPS and (cleaned.get("groups") or 0) < 1:
            self.add_error("groups", "Mindestens eine Gruppe.")
        return cleaned


class CompetitionSettingsForm(_StyledMixin, forms.ModelForm):
    class Meta:
        model = CompetitionSettings
        fields = ["games_per_day", "track_shots"]
        widgets = {"games_per_day": forms.NumberInput(attrs={"min": 0, "max": 8})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["track_shots"].widget.attrs["class"] = "form-check-input"

    def clean_games_per_day(self):
        from .services.settings import MAX_GAMES_PER_DAY

        value = self.cleaned_data["games_per_day"]
        if value > MAX_GAMES_PER_DAY:
            raise forms.ValidationError(f"Höchstens {MAX_GAMES_PER_DAY} Spiele pro Spieltag.")
        return value
