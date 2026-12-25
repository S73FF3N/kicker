from django.contrib import admin

from django.utils import timezone

from .models import (
    Availability, Bet, Bounty, Challenge, CoinTransaction, Match, MatchDay, MatchEvent, Player, PlayerBadge,
    RatingSnapshot, ScheduledMatch, ScheduleRun, Season, TableCare, Fixture, Tournament, TournamentTeam, XPEntry,
)
from .services import schedule
from .services.progress import recompute_progress
from .services.recompute import recompute_all


@admin.register(Player)
class PlayerAdmin(admin.ModelAdmin):
    list_display = ("name", "nickname", "user", "organization", "active", "created_at")
    list_filter = ("organization", "active")
    search_fields = ("name", "nickname", "user__username", "user__email")
    autocomplete_fields = ("user",)


class MatchEventInline(admin.TabularInline):
    model = MatchEvent
    extra = 0
    fields = ("seq", "kind", "team", "scorer", "shot_type", "scorer_rod", "scorer_position")
    readonly_fields = ("scorer_position",)


@admin.register(Match)
class MatchAdmin(admin.ModelAdmin):
    list_display = ("__str__", "organization", "status", "mode", "confirmation", "started_at", "ended_at")
    list_filter = ("organization", "status", "mode", "confirmation")
    date_hierarchy = "started_at"
    inlines = [MatchEventInline]
    actions = ["confirm", "recompute"]

    @admin.action(description="Ergebnisse bestätigen")
    def confirm(self, request, queryset):
        count = queryset.exclude(confirmation=Match.CONFIRMED).update(
            confirmation=Match.CONFIRMED, confirmed_by=request.user, confirmed_at=timezone.now()
        )
        recompute_all()
        self.message_user(request, f"{count} Ergebnis(se) bestätigt, Ratings neu berechnet.")

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        recompute_all()

    def delete_model(self, request, obj):
        super().delete_model(request, obj)
        recompute_all()

    def delete_queryset(self, request, queryset):
        super().delete_queryset(request, queryset)
        recompute_all()

    @admin.action(description="Ratings, XP und Badges komplett neu berechnen")
    def recompute(self, request, queryset):
        r = recompute_all()
        self.message_user(
            request,
            f"Neu berechnet: {r['ratings']} Rating-Stände, {r['xp_entries']} XP-Einträge, {r['badges']} Badges.",
        )


@admin.register(TableCare)
class TableCareAdmin(admin.ModelAdmin):
    """Source data: changes rebuild XP, badges and Kickcoins."""

    list_display = ("__str__", "player", "done_at", "note")
    list_filter = ("player",)
    date_hierarchy = "done_at"

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        recompute_progress()

    def delete_model(self, request, obj):
        super().delete_model(request, obj)
        recompute_progress()

    def delete_queryset(self, request, queryset):
        super().delete_queryset(request, queryset)
        recompute_progress()


@admin.register(Season)
class SeasonAdmin(admin.ModelAdmin):
    list_display = ("name", "organization", "start_date", "end_date", "min_matches")
    list_filter = ("organization",)


@admin.register(RatingSnapshot)
class RatingSnapshotAdmin(admin.ModelAdmin):
    list_display = ("player", "match", "rating", "delta", "played_at")
    list_filter = ("player",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class _DerivedAdmin(admin.ModelAdmin):
    """Derived data is rebuilt automatically and must not be edited by hand."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(PlayerBadge)
class PlayerBadgeAdmin(_DerivedAdmin):
    list_display = ("player", "key", "count", "unlocked_at", "last_earned_at", "match")
    list_filter = ("key", "player")


@admin.register(XPEntry)
class XPEntryAdmin(_DerivedAdmin):
    list_display = ("player", "match", "xp", "level_after", "earned_at")
    list_filter = ("player",)


@admin.register(CoinTransaction)
class CoinTransactionAdmin(admin.ModelAdmin):
    """Purchases, stakes and payouts. Staff may add a correction booking."""

    list_display = ("player", "amount", "kind", "reason", "created_at")
    list_filter = ("kind", "player")
    date_hierarchy = "created_at"


@admin.register(Challenge)
class ChallengeAdmin(admin.ModelAdmin):
    list_display = ("__str__", "status", "stake", "created_at", "expires_at")
    list_filter = ("status",)


@admin.register(Bounty)
class BountyAdmin(admin.ModelAdmin):
    list_display = ("__str__", "placed_by", "status", "created_at", "expires_at")
    list_filter = ("status",)


@admin.register(Bet)
class BetAdmin(admin.ModelAdmin):
    list_display = ("player", "match_label", "team", "stake", "payout", "status", "created_at")
    list_filter = ("status",)


# --------------------------------------------------------------------- Spieltagskalender
@admin.register(MatchDay)
class MatchDayAdmin(admin.ModelAdmin):
    """Deviations from the default calendar (Mon–Fri match days, Sat/Sun not)."""

    list_display = ("date", "weekday", "is_match_day", "note")
    list_filter = ("organization", "is_match_day")
    date_hierarchy = "date"

    @admin.display(description="Wochentag")
    def weekday(self, obj):
        return ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"][obj.date.weekday()]

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not obj.is_match_day:
            schedule.remove(ScheduledMatch.objects.filter(organization=obj.organization_id, date=obj.date),
                            "Erstattung: Spieltag abgesagt")


@admin.register(Availability)
class AvailabilityAdmin(admin.ModelAdmin):
    list_display = ("date", "player", "created_at")
    list_filter = ("player",)
    date_hierarchy = "date"


@admin.register(ScheduledMatch)
class ScheduledMatchAdmin(admin.ModelAdmin):
    list_display = ("__str__", "organization", "date", "slot", "kind", "status", "declined_by")
    list_filter = ("organization", "status", "kind")
    date_hierarchy = "date"
    actions = ["replan"]

    @admin.action(description="Spielplan jetzt neu berechnen (Auswahl egal)")
    def replan(self, request, queryset):
        n = schedule.run(force=True)
        self.message_user(request, f"Spielplan neu berechnet: {n} vorläufige Spiele.")


@admin.register(ScheduleRun)
class ScheduleRunAdmin(_DerivedAdmin):
    list_display = ("date", "ran_at", "planned")


class TournamentTeamInline(admin.TabularInline):
    model = TournamentTeam
    extra = 0
    fields = ("name", "player_1", "player_2", "seed", "group")


@admin.register(Tournament)
class TournamentAdmin(admin.ModelAdmin):
    list_display = ("competition", "format", "status", "winner")
    list_filter = ("status",)
    inlines = [TournamentTeamInline]


@admin.register(Fixture)
class FixtureAdmin(admin.ModelAdmin):
    list_display = ("__str__", "tournament", "stage", "group", "round", "slot", "winner", "match")
    list_filter = ("tournament", "stage")
    raw_id_fields = ("match",)
