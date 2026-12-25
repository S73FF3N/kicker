"""The Kickerliga as an installable web app (PWA), only for /kicker/.

- ``manifest.webmanifest``: name, icons, colours; starts in /kicker/ and stays in /kicker/.
- ``sw.js``: the service worker (scope /kicker/). Pages and the API always come from the server
  (live data); when the network is gone, a page shows "Keine Verbindung". Static files (versioned
  URLs) are cached for a fast start.
- ``offline/``: that page, cached when the app is installed.

No login needed for these three: the browser loads them before anyone signs in.
"""

import hashlib
import json

from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import render
from django.templatetags.static import static
from django.urls import reverse
from django.views.decorators.cache import cache_control

THEME = "#2b2b2b"
ACCENT = "#f4c430"


def manifest(request):
    start = reverse("kicker:dashboard")
    icons = [
        {"src": static("kicker/icons/icon-192.png"), "sizes": "192x192", "type": "image/png"},
        {"src": static("kicker/icons/icon-512.png"), "sizes": "512x512", "type": "image/png"},
        {"src": static("kicker/icons/maskable-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
    ]
    data = {
        "id": start, "name": "Kickerliga", "short_name": "Kicker", "lang": "de",
        "description": "Tischkicker: Spiele live erfassen, Rangliste, Spieltage und Turniere.",
        "start_url": start, "scope": start, "display": "standalone", "orientation": "portrait",
        "background_color": THEME, "theme_color": THEME, "icons": icons,
        "shortcuts": [
            {"name": "Neues Spiel", "url": reverse("kicker:new_match"),
             "icons": [{"src": static("kicker/icons/icon-192.png"), "sizes": "192x192"}]},
            {"name": "Rangliste", "url": reverse("kicker:leaderboard"),
             "icons": [{"src": static("kicker/icons/icon-192.png"), "sizes": "192x192"}]},
        ],
    }
    return HttpResponse(json.dumps(data, ensure_ascii=False), content_type="application/manifest+json")


SERVICE_WORKER = """// Kickerliga service worker (scope %(scope)s). Version %(version)s.
const CACHE = "kickerliga-%(version)s";
const OFFLINE = "%(offline)s";
const STATIC = "%(static)s";

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.add(new Request(OFFLINE, { cache: "reload" }))));
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith("kickerliga-") && k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (request.mode === "navigate") {
    // Pages always from the server (live data); without a network the offline page.
    event.respondWith(fetch(request).catch(() => caches.match(OFFLINE)));
    return;
  }
  if (url.pathname.startsWith(STATIC)) {
    // Static files carry their version in the URL: cached copy first, refreshed in the background.
    event.respondWith(
      caches.open(CACHE).then((cache) =>
        cache.match(request).then((cached) => {
          const fresh = fetch(request).then((response) => {
            if (response.ok) cache.put(request, response.clone());
            return response;
          }).catch(() => cached);
          return cached || fresh;
        })
      )
    );
  }
  // Everything else (API, uploads): straight to the network.
});
"""


@cache_control(no_cache=True)
def service_worker(request):
    values = {"scope": reverse("kicker:dashboard"), "offline": reverse("kicker:offline"),
              "static": settings.STATIC_URL}
    values["version"] = hashlib.md5(json.dumps(values, sort_keys=True).encode()
                                    + SERVICE_WORKER.encode()).hexdigest()[:10]
    return HttpResponse(SERVICE_WORKER % values, content_type="application/javascript")


def offline(request):
    return render(request, "kicker/offline.html", {"theme": THEME, "accent": ACCENT})
