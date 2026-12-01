# Kickerliga

Django-App, mit der wir unsere Tischfußball-Spiele (2 gegen 2, wechselnde Teams) erfassen.
Sie erstellt eine Rangliste und soll später Gamification bekommen (Skills, Badges, XP).
Die App läuft als Teil von [buzzinga-website](https://github.com/S73FF3N/buzzinga-website) unter `/kicker/`.

## Funktionen (Phase 1)

- **Live-Spiel:** Mit zwei Taps pro Tor erfasst man Schütze und Schussart: Push, Pull, Bandino, Front-Pin, Snake, Sonstiges oder Eigentor.
  - Die App kennt immer die aktuellen Positionen und zeigt nur Schussarten an, die von dort möglich sind.
  - Nach 5 eigenen Toren wechselt ein Team automatisch. Das zurückliegende Team darf früher wechseln, sobald der Gegner 5 Tore hat. Pro Spiel wechselt jedes Team einmal.
  - Eigentore zählen für den Gegner, aber nicht für dessen 5 Tore bis zum Wechsel.
  - Es gibt „Rückgängig“ und „vorzeitig beenden“ (verkürzte Spiele). Mehrere Handys sehen dasselbe Spiel, die App fragt alle 2 s nach Änderungen.
- **Nachtragen:** Ein Endergebnis kann man auch ohne Live-Erfassung eintragen. Es zählt dann fürs Rating, aber nicht für die Schuss-Statistik.
- **Rating:** [OpenSkill](https://github.com/vivekjoshy/openskill.py) (Weng-Lin / Plackett-Luce), angezeigt als `1000 + 40·(μ − 3σ)`. Mit `τ = 0,3` bleiben auch etablierte Ratings beweglich (rund ±12 pro Spiel).
  - Die Tordifferenz relativ zum Siegerergebnis skaliert die Änderung: 10:9 → ×0,8, 10:5 → ×1,0, 10:0 → ×1,25.
  - Unentschieden (nur beim vorzeitigen Beenden möglich) werden nicht gewertet.
  - Ratings werden bei jeder Änderung komplett aus der Historie neu berechnet.
- **Rangliste** mit 7-Tage-Trend. Wer weniger als 8 Spiele hat, gilt als „vorläufig“.
- **Spielhistorie** mit Filter nach Spieler und Spielverlauf je Spiel.
- **Spielerprofil:** Rating-Verlauf, Siegquote, Serie, Schuss-Statistik, beste Partner. Den „Angstgegner“ sieht nur man selbst.

## Gamification (Phase 2)

Alles wird wie die Ratings aus der Spielhistorie abgeleitet und bei jeder Änderung neu berechnet.
Korrekturen im Admin wirken sich also automatisch auch auf XP und Badges aus.

- **XP und Level 1–50:**
  - XP pro Spiel: +20 fürs Spiel, +10 für einen Sieg, +2 pro live erfasstem Tor, +5 fürs erste Spiel des Tages, +10 für einen Zu-Null-Sieg, dazu der Bonus für neue Badges.
  - Titel von *Bankwärmer* bis *Kickergott*. Nach etwa einem Jahr mit 2 Spielen pro Woche liegt man ungefähr bei Level 12–14.
- **Schuss-Skills:** Push, Pull, Bandino, Front-Pin und Snake haben je die Stufen Bronze, Silber, Gold und Meister. Das Profil zeigt sie als Radar-Diagramm.
- **Skill-Kronen:** Wer die meisten Tore einer Schussart hat (mindestens 3), trägt die Krone. Bei Gleichstand behält sie, wer den Wert zuerst erreicht hat.
- **35 Badges** in sechs Kategorien: Meilensteine, Leistung, Teamplay, Drama, Schüsse, Spaß.
  - Es gibt drei Seltenheitsstufen. Gewöhnliche bringen +25 XP, seltene +50 XP, epische +100 XP.
  - **Geheime Badges** zeigen ihre Bedingung erst nach dem Freischalten.
  - **Private Badges** (*Pechvogel*, *Unter den Tisch*) sieht nur ihr Besitzer.
  - „Drama“-Badges (Comeback, Hattrick, Matchwinner …) gibt es nur bei live erfassten Spielen.
- **Spielertyp:** Nervenstärke (Siegquote in knappen Spielen) und Teamplay (Anzahl der Partner, mit denen man gewonnen hat).
- **Ergebnisseite:** zeigt die XP pro Spieler, Level-Aufstiege und neue Badges mit einer Konfetti-Animation.

Katalog und Schwellen stehen in `kicker/gamification.py`, die Vergabelogik in `kicker/services/progress.py`.

## Einbau in buzzinga-website (PythonAnywhere)

1. **Repo klonen** (z. B. neben `mealplanner/`):
   ```bash
   cd ~/buzzinga-website
   git clone https://github.com/S73FF3N/kicker.git kicker-app
   ```
2. **Abhängigkeit installieren** (im virtualenv der Web-App):
   ```bash
   pip install "openskill>=6.2,<7"
   ```
3. **`buzzinga_website/settings.py`** (nicht im Repo) ergänzen:
   ```python
   import sys
   sys.path.append(str(BASE_DIR / "kicker-app"))

   INSTALLED_APPS += ["kicker"]
   ```
4. **`buzzinga_website/urls.py`** ergänzen:
   ```python
   path('kicker/', include('kicker.urls')),
   ```
5. **Datenbank und statische Dateien:**
   ```bash
   python manage.py migrate kicker
   python manage.py collectstatic --noinput
   ```
   Danach im PythonAnywhere-Dashboard die Web-App mit **Reload** neu laden.
6. **Zugriff freischalten:** Im Django-Admin unter Gruppen eine Gruppe „Kicker“ anlegen. Ihr die Berechtigung *Kickerliga | Spieler | Darf die Kickerliga nutzen* geben und die Kollegen hinzufügen. Superuser haben automatisch Zugriff. Wer die Berechtigung nicht hat, bekommt eine 403-Seite.
7. **Optional: Link in der Navigation** (`gameFiles/templates/index.html`):
   ```django
   {% if perms.kicker.use_kicker %}
     <li class="nav-item"><a class="nav-link" href="{% url 'kicker:dashboard' %}">Kicker</a></li>
   {% endif %}
   ```

Die Templates erweitern das `index.html` der Website (Blöcke `title`, `head`, `content`, `scripts`) und passen sich damit automatisch an deren Layout an.

**Updates:**
```bash
cd ~/buzzinga-website/kicker-app && git pull
cd .. && python manage.py migrate kicker && python manage.py collectstatic --noinput
python manage.py kicker_recompute
```
Danach die Web-App neu laden. `kicker_recompute` ist nach einem Update nötig, wenn sich Regeln geändert haben oder neue abgeleitete Daten dazukommen, etwa XP und Badges für bestehende Spiele beim Update auf Phase 2.

### Spieler anlegen

Jeder Kollege legt beim ersten Besuch unter `/kicker/ich/` sein Spielerprofil an oder verknüpft sich mit einem bestehenden.
Spieler ohne eigenen Login legt der Admin im Django-Admin an.

### Korrekturen

Spiele lassen sich im Django-Admin bearbeiten oder löschen (inkl. einzelner Tore), danach werden alle Ratings neu berechnet.
Staff-User haben außerdem einen „Löschen“-Button auf der Spielseite.
Manuell neu berechnen (Ratings, XP, Badges): `python manage.py kicker_recompute`.

## Lokale Entwicklung

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```
Das `devsite/`-Projekt enthält ein Stand-in für das `index.html` der Website. Erreichbar ist die App dann unter http://127.0.0.1:8000/kicker/.

Tests:
```bash
python manage.py test kicker
```

## Aufbau

```
kicker/
  constants.py         Teams, Positionen, Schussarten, Regeln
  models.py            Player, Match, MatchEvent (Tore & freiwillige Wechsel), RatingSnapshot
  services/lineup.py   reine Spiellogik: Spielstand, Positionen, Wechselregeln (ohne Django)
  services/matches.py  Datenbank-Operationen für Live-Spiele (mit Zeilen-Lock gegen Doppel-Taps)
  services/rating.py   OpenSkill-Rating, komplette Neuberechnung aus der Historie
  services/progress.py XP, Level und Badges durch Abspielen der Historie
  gamification.py      Katalog: Level, Titel, Skill-Stufen, Badges
  services/stats.py    Rangliste und Profilstatistiken
  api.py               JSON-Endpunkte für den Live-Bildschirm
  static/kicker/       live.js (Live-Spiel), profile.js (Chart), kicker.css
```

Erzwungene Wechsel werden nicht gespeichert, sondern beim Abspielen der Tore abgeleitet. Gespeichert werden nur Tore und freiwillige Wechsel.
Dadurch nimmt „Rückgängig“ beim 5. Tor auch den automatischen Wechsel korrekt zurück.

## Roadmap

- ~~Phase 2: Schuss-Skills, Skill-Kronen, XP und Level, Badges, Ergebnis-Animation~~ ✔
- **Phase 3:** fairer Team-Generator, Saisons, Datenexport, Bestätigung durch das Gegnerteam
