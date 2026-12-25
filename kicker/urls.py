from datetime import date

from django.urls import path, re_path, register_converter

from . import api, pwa, views


class DateConverter:
    regex = r"\d{4}-\d{2}-\d{2}"

    def to_python(self, value):
        return date.fromisoformat(value)

    def to_url(self, value):
        return value.isoformat()


register_converter(DateConverter, "date")

app_name = "kicker"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("rangliste/", views.leaderboard, name="leaderboard"),
    path("rangliste/hinten-vorne/", views.role_rankings, name="roles"),
    path("rangliste/tipper/", views.tipper_rankings, name="tippers"),
    path("spiele/", views.match_list, name="matches"),
    path("spiel/neu/", views.new_match, name="new_match"),
    path("spiel/nachtragen/", views.manual_match, name="manual_match"),
    path("spiel/<int:pk>/", views.match_detail, name="match"),
    path("spiel/<int:pk>/live/", views.live, name="live"),
    path("spiel/<int:pk>/loeschen/", views.match_delete, name="match_delete"),
    path("spieler/<int:pk>/", views.player_detail, name="player"),
    path("ich/", views.claim_player, name="claim"),
    path("ich/avatar/", views.edit_avatar, name="avatar_edit"),
    path("ich/avatar/vorschau/", views.avatar_preview, name="avatar_preview"),
    path("ich/bearbeiten/", views.edit_profile, name="profile_edit"),
    path("anmelden/", views.KickerLoginView.as_view(), name="login"),
    path("manifest.webmanifest", pwa.manifest, name="manifest"),
    path("sw.js", pwa.service_worker, name="service_worker"),
    path("offline/", pwa.offline, name="offline"),
    path("abmelden/", views.KickerLogoutView.as_view(), name="logout"),
    path("spiel/<int:pk>/bestaetigen/", views.match_confirm, name="match_confirm"),
    path("spiel/<int:pk>/ablehnen/", views.match_dispute, name="match_dispute"),
    path("spiel/<int:pk>/zurueckziehen/", views.match_withdraw, name="match_withdraw"),
    path("badges/", views.badges, name="badges"),
    path("tischpflege/", views.table_care, name="care"),
    path("shop/", views.shop_view, name="shop"),
    path("spieltage/", views.calendar_view, name="calendar"),
    path("spieltage/neu-berechnen/", views.calendar_replan, name="calendar_replan"),
    path("spieltage/<date:day>/", views.match_day_view, name="match_day"),
    path("spieltage/<date:day>/bereit/", views.match_day_ready, name="match_day_ready"),
    path("spieltage/<date:day>/umstellen/", views.match_day_toggle, name="match_day_toggle"),
    path("spieltage/spiel/<int:pk>/antwort/", views.scheduled_answer, name="scheduled_answer"),
    path("spieltage/spiel/<int:pk>/loeschen/", views.scheduled_delete, name="scheduled_delete"),
    path("einsaetze/", views.wagers_view, name="wagers"),
    path("spiel/<int:pk>/tipp/", views.bet_view, name="bet"),
    path("teams/", views.team_generator, name="teams"),  # old address of the team generator
    path("rating/", views.rating_help, name="rating_help"),
    path("api/einsatz/", views.stakes_api, name="api_stakes"),
    path("matchmaker/", views.matchmaker_view, name="matchmaker"),
    path("prognosen/", views.forecasts, name="forecasts"),
    path("paarungen/", views.pairings, name="pairings"),
    path("saisons/", views.seasons, name="seasons"),
    path("saisons/verwalten/", views.season_admin, name="season_admin"),
    path("turnier/", views.tournament, name="tournament"),
    path("einstellungen/", views.competition_settings, name="competition_settings"),
    path("saisons/verwalten/neu/", views.season_edit, name="season_new"),
    path("saisons/verwalten/<int:pk>/", views.season_edit, name="season_edit"),
    path("export/", views.export_page, name="export"),
    re_path(r"^export/(?P<kind>spiele|tore|komplett)/$", views.export_file, name="export_file"),
    # JSON API for the live screen
    path("api/spiel/<int:pk>/", api.state, name="api_state"),
    path("api/spiel/<int:pk>/tor/", api.goal, name="api_goal"),
    path("api/spiel/<int:pk>/wechsel/", api.swap, name="api_swap"),
    path("api/spiel/<int:pk>/rueckgaengig/", api.undo, name="api_undo"),
    path("api/spiel/<int:pk>/beenden/", api.finish, name="api_finish"),
    path("api/spiel/<int:pk>/abbrechen/", api.abort, name="api_abort"),
]
