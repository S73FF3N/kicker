"""Access control: members of an organisation that has the Kickerliga switched on.

The views run in the scope of that organisation (``kicker.tenancy``): they only see its players,
matches and seasons. ``request.kicker_player`` is the signed-in person's player there (``None`` if
they have none yet), ``request.kicker_admin`` whether they administer the organisation.

With competitions (phase 3) the views run in the competition the person looks at
(``request.kicker_competition``, chosen with the switcher of ``request.kicker_competitions``):
only its matches, seasons, match days and participating players. ``request.kicker_participant``
says whether the person takes part in it, ``request.kicker_lead`` whether they lead it (or are an
admin): they manage its seasons and its tournament.
"""

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import reverse_lazy

from organizations.access import can_use_app
from organizations.current import current_org
from organizations.models import KICKER

from .tenancy import competition_scope, is_kicker_admin, kicker_competitions, org_scope, organization_object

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
    from organizations.access import is_participant
    from organizations.current import current_competition
    from organizations.joining import can_lead

    from .models import Player

    with org_scope(org):
        request.kicker_org = org
        # the person's player in the organisation, whether or not they take part in the competition
        request.kicker_player = Player.objects.filter(user=request.user).first()
        request.kicker_admin = is_kicker_admin(request.user)
        competition = current_competition(request, KICKER)
        request.kicker_competition = competition
        request.kicker_competitions = _switchable(org, competition)
        request.kicker_participant = competition is None or is_participant(request.user, competition)
        request.kicker_lead = request.kicker_admin or (competition is not None and can_lead(request.user, competition))
    with competition_scope(competition) if competition else org_scope(org), organization_object(org):
        return view(request, *args, **kwargs)


def _switchable(org, competition):
    """Running competitions to switch between (the current one even if archived)."""
    competitions = list(kicker_competitions(org))
    if competition is not None and competition not in competitions:
        competitions.append(competition)
    return competitions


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


def org_wide(view):
    """For views about the whole organisation (a player's profile: rating, XP, badges are not per
    competition). Goes below ``kicker_required``."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        with org_scope(request.kicker_org):
            return view(request, *args, **kwargs)

    return wrapper
