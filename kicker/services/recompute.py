"""Rebuild all derived data (ratings first, then XP and badges)."""

from django.db import transaction

from .progress import recompute_progress
from .rating import recompute_ratings


@transaction.atomic
def recompute_all():
    ratings = recompute_ratings()
    xp_entries, badges = recompute_progress()
    return {"ratings": ratings, "xp_entries": xp_entries, "badges": badges}
