"""Access control: only users with the ``kicker.use_kicker`` permission."""

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import reverse_lazy

LOGIN_URL = reverse_lazy("kicker:login")


def has_access(user):
    return user.is_authenticated and user.is_active and user.has_perm("kicker.use_kicker")


def kicker_required(view):
    @login_required(login_url=LOGIN_URL)
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not has_access(request.user):
            return render(request, "kicker/no_access.html", status=403)
        return view(request, *args, **kwargs)

    return wrapper


def kicker_api_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({"error": "Nicht angemeldet."}, status=401)
        if not has_access(request.user):
            return JsonResponse({"error": "Kein Zugriff auf die Kickerliga."}, status=403)
        return view(request, *args, **kwargs)

    return wrapper


def current_player(user):
    return getattr(user, "kicker_player", None) if user.is_authenticated else None
