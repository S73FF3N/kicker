"""Rebuild all derived data (ratings first, then XP and badges), once per organisation."""

from django.db import transaction

from ..tenancy import for_each_org
from .progress import recompute_progress
from .rating import recompute_ratings


def _recompute_org():
    from .wagers import settle

    ratings = recompute_ratings()
    settle(refresh_badges=False)  # a newly counted match can decide challenges, bounties and tips; before the
    # progress, because settled tips earn badges
    xp_entries, badges = recompute_progress()
    from .tournaments import sync_all

    sync_all()  # a counted (or deleted) match can decide a tournament game
    return {"ratings": ratings, "xp_entries": xp_entries, "badges": badges}


@transaction.atomic
def recompute_all():
    """Every organisation in its own scope: ratings, crowns and badges only compare its players."""
    total = {"ratings": 0, "xp_entries": 0, "badges": 0}
    for result in for_each_org(_recompute_org):
        for key in total:
            total[key] += result[key]
    return total
