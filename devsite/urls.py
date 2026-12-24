from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path
from django.views.generic import RedirectView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("login/", auth_views.LoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("kicker/", include("kicker.urls")),
    path("organisation/", include("organizations.urls")),
    path("", RedirectView.as_view(url="/kicker/"), name="home"),
]
