"""Player names: the nickname with the real name below it."""

from django import template
from django.utils.html import format_html

register = template.Library()


@register.filter
def pname(player):
    """Nickname with the real name in small print below (just the name without a nickname)."""
    if player is None:
        return ""
    if not player.real_name:
        return player.display_name
    return format_html('<span class="k-pname"><span class="k-pname-nick">{}</span>'
                       '<span class="k-pname-real">{}</span></span>', player.display_name, player.real_name)


@register.filter
def pname_inline(player):
    """Nickname with the real name in brackets, for running text and hints."""
    if player is None:
        return ""
    if not player.real_name:
        return player.display_name
    return format_html('{} <span class="k-pname-inline">({})</span>', player.display_name, player.real_name)
