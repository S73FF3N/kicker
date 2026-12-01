from django.contrib import admin

from .models import Match, MatchEvent, Player, RatingSnapshot
from .services.rating import recompute_ratings


@admin.register(Player)
class PlayerAdmin(admin.ModelAdmin):
    list_display = ("name", "nickname", "user", "active", "created_at")
    list_filter = ("active",)
    search_fields = ("name", "nickname", "user__username", "user__email")
    autocomplete_fields = ("user",)


class MatchEventInline(admin.TabularInline):
    model = MatchEvent
    extra = 0
    fields = ("seq", "kind", "team", "scorer", "shot_type", "scorer_position")
    readonly_fields = ("scorer_position",)


@admin.register(Match)
class MatchAdmin(admin.ModelAdmin):
    list_display = ("__str__", "status", "mode", "started_at", "ended_at")
    list_filter = ("status", "mode")
    date_hierarchy = "started_at"
    inlines = [MatchEventInline]
    actions = ["recompute"]

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        recompute_ratings()

    def delete_model(self, request, obj):
        super().delete_model(request, obj)
        recompute_ratings()

    def delete_queryset(self, request, queryset):
        super().delete_queryset(request, queryset)
        recompute_ratings()

    @admin.action(description="Ratings komplett neu berechnen")
    def recompute(self, request, queryset):
        n = recompute_ratings()
        self.message_user(request, f"{n} Rating-Stände neu berechnet.")


@admin.register(RatingSnapshot)
class RatingSnapshotAdmin(admin.ModelAdmin):
    list_display = ("player", "match", "rating", "delta", "played_at")
    list_filter = ("player",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
