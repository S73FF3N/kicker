"""``{% kicker_static %}``: static file URLs that change when the file changes.

The website serves static files under fixed names, so browsers keep using a
cached stylesheet or script after an update. Appending a hash of the file's
content to the URL makes them load the new version.
"""

import hashlib
from functools import lru_cache
from pathlib import Path

from django import template
from django.contrib.staticfiles import finders
from django.templatetags.static import static

register = template.Library()


@lru_cache(maxsize=None)
def _version(path):
    found = finders.find(path)
    if not found:
        return ""
    return hashlib.md5(Path(found).read_bytes()).hexdigest()[:10]


@register.simple_tag
def kicker_static(path):
    version = _version(path)
    url = static(path)
    return f"{url}?v={version}" if version else url
