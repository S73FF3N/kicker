"""The organisation and the competition the Kickerliga is working in (docs/ORGANISATIONEN_PLAN.md in
buzzinga-website).

Organisation: every Kickerliga object belongs to one; players, matches, seasons, match days and the
schedule directly, everything else through its player or match. Each person has one player per
organisation, so ratings, XP, badges and Kickcoins are separate per organisation by themselves.

Competition (phase 3): matches, seasons, match days, availabilities, scheduled matches and schedule
runs belong to a competition of the organisation. Its participants are user accounts; a player
takes part if their account does. An organisation without competitions uses the Kickerliga as a
whole (fresh installations, tests): its objects have no competition.

While a scope is set (:func:`org_scope`, :func:`competition_scope`), the default managers only
return objects of that organisation and competition (players: only those taking part), and new
objects get them. The access decorators in ``kicker.access`` set the scope for the whole request
(rendering included). Work for the whole organisation (recompute, settling stakes) always runs
without a competition (:func:`per_org`), the daily schedule once per competition
(:func:`per_competition`). Without a scope (Django admin, migrations, shell) everything is visible;
new objects then go to :data:`DEFAULT_ORGANIZATION` (setting ``KICKER_DEFAULT_ORGANIZATION``).
"""

import contextvars
from contextlib import contextmanager
from functools import wraps

from django.conf import settings
from django.db import models

DEFAULT_ORGANIZATION = "noxt"

_current = contextvars.ContextVar("kicker_organization", default=None)
_competition = contextvars.ContextVar("kicker_competition", default=None)
_org_object = contextvars.ContextVar("kicker_organization_object", default=None)


def current_org_id():
    """Id of the organisation in scope, or ``None`` outside a scope."""
    return _current.get()


def current_competition_id():
    """Id of the competition in scope, or ``None`` (no scope, or the whole organisation)."""
    return _competition.get()


@contextmanager
def org_scope(org):
    """Work in ``org`` (an organisation or its id), across all its competitions."""
    token = _current.set(getattr(org, "pk", org))
    competition_token = _competition.set(None)
    try:
        yield
    finally:
        _competition.reset(competition_token)
        _current.reset(token)


@contextmanager
def competition_scope(competition):
    """Work in ``competition`` (and its organisation); ``None``: the whole organisation in scope."""
    if competition is None:
        with org_scope(current_org_id()):
            yield
        return
    token = _current.set(competition.organization_id)
    competition_token = _competition.set(competition.pk)
    try:
        yield
    finally:
        _competition.reset(competition_token)
        _current.reset(token)


@contextmanager
def organization_object(org):
    """Keep the organisation object at hand during a request (its branding for every avatar)."""
    token = _org_object.set(org)
    try:
        yield
    finally:
        _org_object.reset(token)


def brand_organization(org_id):
    """The organisation whose colour and short name the standard shirt shows (one query at most)."""
    org = _org_object.get()
    if org is not None and org.pk == org_id:
        return org
    from organizations.models import Organization

    return Organization.objects.filter(pk=org_id).only("primary_color", "short_name").first()


def default_organization_id():
    """The organisation for a new object: the one in scope, else the default (created if missing)."""
    org_id = current_org_id()
    if org_id is not None:
        return org_id
    from organizations.models import Organization

    slug = getattr(settings, "KICKER_DEFAULT_ORGANIZATION", DEFAULT_ORGANIZATION)
    org, _ = Organization.objects.get_or_create(slug=slug, defaults={"name": "noxt!" if slug == "noxt" else slug})
    return org.pk


def kicker_organizations():
    """Organisations with Kickerliga data (players), for the recompute and the schedule."""
    from organizations.models import Organization

    from .models import Player

    ids = Player.all_objects.values_list("organization_id", flat=True).distinct()
    return list(Organization.objects.filter(pk__in=ids).order_by("pk"))


def kicker_competitions(org, include_archived=False):
    """The organisation's Kickerliga competitions."""
    from organizations.access import competitions
    from organizations.models import KICKER

    return competitions(org, KICKER, include_archived).order_by("name")


def for_each_org(func, *args, **kwargs):
    """Call ``func`` once per organisation with Kickerliga data, in its scope. Returns the results."""
    results = []
    for org in kicker_organizations():
        with org_scope(org):
            results.append(func(*args, **kwargs))
    return results


class OrgManager(models.Manager):
    """Default manager: only the scope's organisation and competition.

    ``org_path`` leads from the model to its organisation, ``competition_path`` to its competition
    (``None``: the model does not belong to a competition). Both are class attributes (see
    :func:`org_manager`): Django builds the managers of reverse relations (``match.ratings``) from
    this class without calling ``__init__`` with arguments.
    """

    org_path = "organization"
    competition_path = None

    def get_queryset(self):
        qs = super().get_queryset()
        org_id = current_org_id()
        if org_id is None:
            return qs
        qs = qs.filter(**{self.org_path: org_id})
        competition_id = current_competition_id()
        if competition_id is not None and self.competition_path:
            qs = qs.filter(**{self.competition_path: competition_id})
        return qs


class CompetitionManager(OrgManager):
    """For objects of a competition (matches, seasons, match days …)."""

    competition_path = "competition"


class PlayerManager(OrgManager):
    """Players; in a competition only those whose account takes part in it."""

    def get_queryset(self):
        qs = super().get_queryset()
        competition_id = current_competition_id()
        if competition_id is None:
            return qs
        from organizations.models import CompetitionMember

        entries = CompetitionMember.objects.current().filter(competition=competition_id).values("user")
        return qs.filter(user__in=entries)


def org_manager(path):
    """A scoped manager for a model that reaches its organisation through ``path``."""
    name = "OrgManager_" + path.replace("__", "_")
    return type(name, (OrgManager,), {"org_path": path, "__module__": __name__})()


def competition_manager(path):
    """A scoped manager for a competition's objects that reach their organisation through ``path``."""
    name = "CompetitionManager_" + path.replace("__", "_")
    return type(name, (CompetitionManager,), {"org_path": path, "__module__": __name__})()


def scoped_manager(org_path, competition_path):
    """A scoped manager for objects reaching organisation and competition through other paths."""
    name = "ScopedManager_" + competition_path.replace("__", "_")
    return type(name, (OrgManager,), {"org_path": org_path, "competition_path": competition_path,
                                      "__module__": __name__})()


def organization_field(**kwargs):
    """``organization`` of a model that belongs to an organisation directly; new objects get the
    scope's organisation (see :func:`default_organization_id`)."""
    return models.ForeignKey("organizations.Organization", on_delete=models.CASCADE, related_name="+",
                             default=default_organization_id, verbose_name="Organisation", **kwargs)


def competition_field(**kwargs):
    """``competition`` of a model that belongs to a competition; new objects get the scope's one
    (none in an organisation without competitions)."""
    return models.ForeignKey("organizations.Competition", on_delete=models.PROTECT, related_name="+",
                             null=True, blank=True, default=current_competition_id, verbose_name="Wettbewerb",
                             **kwargs)


def is_kicker_admin(user, org=None):
    """Admin of ``org`` (default: the one in scope) or site admin: may correct results, set match days …"""
    from organizations.access import can_manage
    from organizations.models import Organization

    if not (user and user.is_authenticated):
        return False
    org_id = getattr(org, "pk", org) or current_org_id()
    if org_id is None:
        return user.is_superuser
    return can_manage(user, Organization(pk=org_id))


def per_org(combine):
    """Decorator for work on a whole organisation (recompute, settling stakes).

    In a scope the function runs for its organisation, across all competitions; without one
    (Django admin, management commands) once per organisation, and ``combine`` merges the results.
    """

    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            org_id = current_org_id()
            if org_id is not None:
                with org_scope(org_id):
                    return func(*args, **kwargs)
            return combine(for_each_org(func, *args, **kwargs))

        return wrapper

    return decorator


def per_competition(combine):
    """Decorator for work on one competition (the daily schedule).

    In a competition scope it runs for it; otherwise once per running competition of the
    organisation in scope (or of every organisation), or once for an organisation without any.
    """

    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            if current_competition_id() is not None:
                return func(*args, **kwargs)
            org_ids = [current_org_id()] if current_org_id() is not None else [o.pk for o in kicker_organizations()]
            results = []
            for org_id in org_ids:
                with org_scope(org_id):
                    competitions = list(kicker_competitions(org_id))
                    if not competitions:
                        results.append(func(*args, **kwargs))
                    for competition in competitions:
                        with competition_scope(competition):
                            results.append(func(*args, **kwargs))
            return combine(results)

        return wrapper

    return decorator


def sum_results(results):
    """Numbers and tuples of numbers added up; ``None`` (nothing done) only if every result was."""
    done = [r for r in results if r is not None]
    if not done:
        return None
    if isinstance(done[0], tuple):
        return tuple(sum(parts) for parts in zip(*done))
    return sum(done)


def organization_of_players(players):
    """The organisation shared by ``players`` (ids taken from the objects). Raises ValueError if
    they belong to different ones: players of two organisations never meet."""
    ids = {p.organization_id for p in players if p is not None}
    if len(ids) > 1:
        raise ValueError("Spieler aus verschiedenen Organisationen können nicht zusammen spielen.")
    return next(iter(ids), None)
