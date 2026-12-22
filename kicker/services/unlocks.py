"""Avatar pieces that are earned instead of bought (see ``shop.EARNED``).

Badges and levels unlock for good; the gold medal only stays visible while
its owner leads the ranking, so it is checked again whenever the avatar is drawn.
"""

from django.core.cache import cache

LEADER_CACHE_KEY = "kicker:avatar:leader"
LEADER_CACHE_SECONDS = 60
SCEPTER_LEVEL = 20
NUMBER_ONE_MIN_FIELD = 4  # as for the "Thronfolger" badge


def leader_id():
    """Id of the player on top of the ranking (None while fewer than four are established)."""

    def compute():
        from .stats import leaderboard

        established = [r for r in leaderboard() if not r["provisional"]]
        return established[0]["player"].pk if len(established) >= NUMBER_ONE_MIN_FIELD else 0

    return cache.get_or_set(LEADER_CACHE_KEY, compute, LEADER_CACHE_SECONDS) or None


def earned(player):
    """``"slot:key"`` codes of the earned pieces this player may wear now."""
    from ..gamification import level_for_xp
    from ..models import PlayerBadge
    from .stats import player_xp

    if player is None or player.pk is None:
        return set()
    out = set()
    badges = set(PlayerBadge.objects.filter(player=player, key__in=("care_20", "most_wanted"))
                 .values_list("key", flat=True))
    if "care_20" in badges:
        out.add("acc_hand:oilcan")
    if "most_wanted" in badges:
        out.add("acc_hand:wanted")
    if level_for_xp(player_xp([player.pk]).get(player.pk, 0)) >= SCEPTER_LEVEL:
        out.add("acc_hand:scepter")
    if leader_id() == player.pk:
        out.add("acc_neck:medal")
    return out


def unlocked(player):
    """Everything the player may wear: bought and earned pieces, and the shared wardrobe
    (pieces bought in another noxt! app, see ``avatars``)."""
    from avatars.services import wardrobe

    from .wallet import owned

    return owned(player) | earned(player) | (wardrobe(player.user) if player and player.user_id else set())


def shown(player):
    """The avatar as it is drawn: the medal comes off once its owner is no longer first."""
    config = player.avatar_config
    if config.get("acc_neck") == "medal" and leader_id() != player.pk:
        config = {**config, "acc_neck": "none"}
    return config
