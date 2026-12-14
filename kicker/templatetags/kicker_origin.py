"""``{% origin_param "queue" pr %}``: signed marker for matches started from a matchmaker suggestion.

The new-match form only accepts it for exactly the suggested four players, so
the Kickcoin bonus cannot be claimed by editing the URL or the line-up.
"""

from django import template
from django.core import signing
from django.utils.http import urlencode

register = template.Library()
SALT = "kicker-match-origin"


def make_token(source, player_ids, proof_player_id=None):
    return signing.dumps({"s": source, "l": sorted(player_ids), "p": proof_player_id}, salt=SALT)


def read_token(token, player_ids):
    """(origin, proof_player_id) if the token is valid for these players, else ("", None)."""
    try:
        data = signing.loads(token, salt=SALT, max_age=60 * 60 * 24)
    except signing.BadSignature:
        return "", None
    if sorted(player_ids) != data.get("l") or data.get("s") not in ("proof", "queue"):
        return "", None
    proof = data.get("p")
    if data["s"] == "proof" and proof not in player_ids:
        return "", None
    return data["s"], proof if data["s"] == "proof" else None


@register.simple_tag
def origin_param(source, pr, proof_player=None):
    ids = [p.pk for p in list(pr.blue) + list(pr.red)]
    return "&" + urlencode({"quelle": make_token(source, ids, getattr(proof_player, "pk", None))})
