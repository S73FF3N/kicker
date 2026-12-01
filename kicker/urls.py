from django.urls import path

from . import api, views

app_name = "kicker"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("rangliste/", views.leaderboard, name="leaderboard"),
    path("spiele/", views.match_list, name="matches"),
    path("spiel/neu/", views.new_match, name="new_match"),
    path("spiel/nachtragen/", views.manual_match, name="manual_match"),
    path("spiel/<int:pk>/", views.match_detail, name="match"),
    path("spiel/<int:pk>/live/", views.live, name="live"),
    path("spiel/<int:pk>/loeschen/", views.match_delete, name="match_delete"),
    path("spieler/<int:pk>/", views.player_detail, name="player"),
    path("ich/", views.claim_player, name="claim"),
    path("badges/", views.badges, name="badges"),
    # JSON API for the live screen
    path("api/spiel/<int:pk>/", api.state, name="api_state"),
    path("api/spiel/<int:pk>/tor/", api.goal, name="api_goal"),
    path("api/spiel/<int:pk>/wechsel/", api.swap, name="api_swap"),
    path("api/spiel/<int:pk>/rueckgaengig/", api.undo, name="api_undo"),
    path("api/spiel/<int:pk>/beenden/", api.finish, name="api_finish"),
    path("api/spiel/<int:pk>/abbrechen/", api.abort, name="api_abort"),
]
