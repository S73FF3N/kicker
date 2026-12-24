"""Access control: members of an organisation that has the Kickerliga switched on.

The views run in the scope of that organisation (``kicker.tenancy``): they only see its players,
matches and seasons. ``request.kicker_player`` is the signed-in person's player there (``None`` if
they have none yet), ``request.kicker_admin`` whether they administer the organisation.
"""

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import reverse_lazy

from organizations.access import can_use_app
from organizations.current import current_org
from organizations.models import KICKER

from .tenancy import is_kicker_admin, org_scope

LOGIN_URL = reverse_lazy("kicker:login")


def kicker_org(request):
    """The current organisation if the person may use the Kickerliga there, else ``None``."""
    user = request.user
    if not (user.is_authenticated and user.is_active):
        return None
    org = current_org(request)
    return org if org is not None and can_use_app(user, org, KICKER) else None


def has_access(request):
    return kicker_org(request) is not None


def _run_in_scope(request, org, view, args, kwargs):
    from .models import Player

    with org_scope(org):
        request.kicker_org = org
        request.kicker_player = Player.objects.filter(user=request.user).first()
        request.kicker_admin = is_kicker_admin(request.user)
        return view(request, *args, **kwargs)


def kicker_required(view):
    @login_required(login_url=LOGIN_URL)
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        org = kicker_org(request)
        if org is None:
            return render(request, "kicker/no_access.html", {"org": current_org(request)}, status=403)
        return _run_in_scope(request, org, view, args, kwargs)

    return wrapper


def kicker_api_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({"error": "Nicht angemeldet."}, status=401)
        org = kicker_org(request)
        if org is None:
            return JsonResponse({"error": "Kein Zugriff auf die Kickerliga."}, status=403)
        return _run_in_scope(request, org, view, args, kwargs)

    return wrapper


def current_player(request):
    """The signed-in person's player in the current organisation (set by the decorators)."""
    return getattr(request, "kicker_player", None)
