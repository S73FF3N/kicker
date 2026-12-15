"""Rebuild all derived data (ratings first, then XP and badges)."""

from django.db import transaction

from .progress import recompute_progress
from .rating import recompute_ratings


@transaction.atomic
def recompute_all():
    from .wagers import settle

    ratings = recompute_ratings()
    settle(refresh_badges=False)  # a newly counted match can decide challenges, bounties and tips; before the
    # progress, because settled tips earn badges
    xp_entries, badges = recompute_progress()
    return {"ratings": ratings, "xp_entries": xp_entries, "badges": badges}
