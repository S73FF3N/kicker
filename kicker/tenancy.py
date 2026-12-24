"""The organisation the Kickerliga is working in (docs/ORGANISATIONEN_PLAN.md in buzzinga-website).

Every Kickerliga object belongs to one organisation: players, matches, seasons, match days and the
schedule directly, everything else through its player or match. Each person has one player per
organisation, so ratings, XP, badges and Kickcoins are separate per organisation by themselves.

While a scope is set (:func:`org_scope`), the default managers only return objects of that
organisation, and new objects without an organisation get it. The access decorators in
``kicker.access`` set the scope for the whole request (rendering included), the recompute and the
daily schedule run once per organisation. Without a scope (Django admin, migrations, shell)
everything is visible; new objects then go to :data:`DEFAULT_ORGANIZATION` (setting
``KICKER_DEFAULT_ORGANIZATION``).
"""

import contextvars
from contextlib import contextmanager

from django.conf import settings
from django.db import models

DEFAULT_ORGANIZATION = "noxt"

_current = contextvars.ContextVar("kicker_organization", default=None)


def current_org_id():
    """Id of the organisation in scope, or ``None`` outside a scope."""
    return _current.get()


@contextmanager
def org_scope(org):
    """Work in ``org`` (an organisation or its id) inside the ``with`` block."""
    token = _current.set(getattr(org, "pk", org))
    try:
        yield
    finally:
        _current.reset(token)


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


def for_each_org(func, *args, **kwargs):
    """Call ``func`` once per organisation with Kickerliga data, in its scope. Returns the results."""
    results = []
    for org in kicker_organizations():
        with org_scope(org):
            results.append(func(*args, **kwargs))
    return results


class OrgManager(models.Manager):
    """Default manager: only the scope's organisation. ``org_path`` leads from the model to it.

    The path is a class attribute (see :func:`org_manager`): Django builds the managers of reverse
    relations (``match.ratings``) from this class without calling ``__init__`` with arguments.
    """

    org_path = "organization"

    def get_queryset(self):
        qs = super().get_queryset()
        org_id = current_org_id()
        return qs if org_id is None else qs.filter(**{self.org_path: org_id})


def org_manager(path):
    """A scoped manager for a model that reaches its organisation through ``path``."""
    name = "OrgManager_" + path.replace("__", "_")
    return type(name, (OrgManager,), {"org_path": path, "__module__": __name__})()


def organization_field(**kwargs):
    """``organization`` of a model that belongs to an organisation directly; new objects get the
    scope's organisation (see :func:`default_organization_id`)."""
    return models.ForeignKey("organizations.Organization", on_delete=models.CASCADE, related_name="+",
                             default=default_organization_id, verbose_name="Organisation", **kwargs)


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
    """Decorator for work that must only see one organisation (recompute, settling, schedule).

    In a scope the function runs as is; without one (Django admin, management commands) it runs
    once per organisation and ``combine`` merges the results.
    """
    from functools import wraps

    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            if current_org_id() is not None:
                return func(*args, **kwargs)
            return combine(for_each_org(func, *args, **kwargs))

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
