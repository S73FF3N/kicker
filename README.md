# Kickerliga

Django-App, mit der wir unsere Tischfußball-Spiele (2 gegen 2, wechselnde Teams) erfassen.
Sie erstellt eine Rangliste mit Saisons, hat Gamification (Skills, Badges, XP) und lost faire Teams aus.
Die App läuft als Teil von [buzzinga-website](https://github.com/S73FF3N/buzzinga-website) unter `/kicker/`.

## Funktionen (Phase 1)

- **Teams:** Weiß und Schwarz. Intern heißen sie weiterhin `blue` und `red`, so stehen sie in der Datenbank, der API und den CSS-Klassen.
- **Live-Spiel:** Mit zwei Taps pro Tor erfasst man Schütze und Schussart: Push, Pull, Bandino, Front-Pin, Back-Pin, Snake, Block, John Wayne, Dribbling, Slingshot, Sonstiges oder Eigentor.
  - Die App kennt immer die aktuellen Positionen und zeigt nur Schussarten an, die von dort möglich sind.
  - Sobald ein Team 5 Tore auf dem Spielstand hat, wechselt es automatisch. Das zurückliegende Team darf früher wechseln, sobald der Gegner 5 Tore hat. Pro Spiel wechselt jedes Team einmal.
  - Maßgeblich ist der Spielstand: Eigentore zählen für den Gegner, auch beim Wechsel.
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
- **Schuss-Skills:** Push, Pull, Bandino, Front-Pin, Back-Pin, Snake, Block, John Wayne, Dribbling und Slingshot haben je die Stufen Bronze, Silber, Gold und Meister. Das Profil zeigt sie als Radar-Diagramm.
- **Skill-Kronen:** Wer die meisten Tore einer Schussart hat (mindestens 3), trägt die Krone. Bei Gleichstand behält sie, wer den Wert zuerst erreicht hat.
- **86 Badges** in elf Kategorien: Meilensteine, Leistung, Teamplay, Drama, Schüsse, Stangen, Hinten & Vorne, Spaß, Tischpflege, Tippspiel sowie Herausforderungen & Kopfgelder.
  - Sammler-Stufen: Schussmix (4 verschiedene Schussarten), Werkzeugkasten (6) und Sammler (alle 10, selten).
  - Allrounder: 5 verschiedene Schussarten in einem einzigen Spiel (selten).
  - Es gibt drei Seltenheitsstufen. Gewöhnliche bringen +25 XP, seltene +50 XP, epische +100 XP.
  - **Mehrfach-Badges:** Badges für ein Ereignis im Spiel (z. B. Matchwinner, Hattrick, Weiße Weste) kann man immer wieder verdienen. Die Ergebnisseite zeigt nach jedem Spiel alle verdienten Badges („zum 3. Mal“), Profil und Badge-Seite zeigen, wie oft man ein Badge hat. Bonus-XP gibt es nur beim ersten Mal.
  - Einmalig bleiben Meilensteine mit Zähler (Spiele, Siege, Serien, Rating …) sowie Bandino-/Block-Debüt, Pechvogel und Thronfolger (`ONCE_ONLY` in `kicker/gamification.py`).
  - Auf der Badge-Seite zeigt ein Hover (oder Antippen), wer ein Mehrfach-Badge am häufigsten hat. Bei privaten Badges wird das nicht verraten.
  - **Geheime Badges** zeigen ihre Bedingung erst nach dem Freischalten.
  - **Private Badges** (*Pechvogel*, *Unter den Tisch*) sieht nur ihr Besitzer.
  - „Drama“-Badges (Comeback, Hattrick, Matchwinner …) gibt es nur bei live erfassten Spielen.
- **Spielertyp:** Nervenstärke (Siegquote in knappen Spielen) und Teamplay (Anzahl der Partner, mit denen man gewonnen hat).
- **Ergebnisseite:** zeigt die XP pro Spieler, Level-Aufstiege und neue Badges mit einer Konfetti-Animation.

Katalog und Schwellen stehen in `kicker/gamification.py`, die Vergabelogik in `kicker/services/progress.py`.

## Phase 3: Teams, Saisons, Export, Bestätigung

- **Fairer Team-Generator:** abgelöst durch den Matchmaker (siehe unten). `/kicker/teams/` leitet dorthin weiter.
- **Saisons:** Ein Admin legt sie im Django-Admin an (Name, erster und letzter Tag, Mindestspiele für die Wertung). Saisons dürfen sich nicht überschneiden.
  - In jeder Saison starten alle bei 1000. Die Saisonwertung rechnet nur die Spiele der Saison neu durch. Das Gesamt-Rating, XP und Badges laufen unabhängig weiter.
  - Rangliste und Top 5 zeigen die laufende Saison, wenn es eine gibt. Über die Auswahl kommt man zu früheren Saisons und zur ewigen Tabelle.
  - `/kicker/saisons/` zeigt das Podest jeder beendeten Saison. Der Saisonsieger bekommt im Profil den Titel „Meister <Saison>“.
- **Datenexport** (`/kicker/export/`, verlinkt unter der Rangliste):
  - Spiele, Tore und Rangliste als CSV (Semikolon, UTF-8 mit BOM, öffnet direkt in Excel), wahlweise für eine Saison.
  - Dazu ein Komplett-Export als JSON zur Sicherung: Spieler, Saisons, Spiele, Tore. Ratings, XP und Badges sind nicht enthalten, weil sie abgeleitet sind.
- **Bestätigung durch das Gegnerteam:** Nachgetragene Ergebnisse zählen erst, wenn jemand aus dem gegnerischen Team sie bestätigt.
  - Wer nicht selbst mitgespielt hat, braucht die Bestätigung eines beliebigen Mitspielers. Ausnahme: Ergebnisse, die ein Admin für andere einträgt, zählen sofort.
  - Die Betroffenen sehen offene Ergebnisse auf der Startseite und können sie mit „Stimmt“ bestätigen oder auf der Spielseite mit Begründung ablehnen.
  - Abgelehnte Ergebnisse kann nur ein Admin bestätigen (Spielseite oder Admin-Aktion „Ergebnisse bestätigen“) oder löschen. Wer ein unbestätigtes Ergebnis eingetragen hat, kann es zurückziehen.
  - Hat niemand aus dem Gegnerteam einen Login, zählt das Ergebnis sofort.
  - Live erfasste Spiele brauchen keine Bestätigung, weil alle am Tisch den Spielstand mitverfolgen.
  - Ein spät bestätigtes Spiel wird chronologisch nach seinem Spieldatum einsortiert. Ratings, XP und Badges werden dabei neu berechnet.

## Matchmaker

`/kicker/matchmaker/` (Startseite: „Matchmaker“). Man hakt an, wer da ist, und wählt einen Schwerpunkt (`kicker/services/matchmaker.py`):

- **Fair** (Standard): Siegchancen möglichst 50 : 50. Paarungen, die heute schon zusammen gespielt haben, werden möglichst vermieden.
- **Bewährung:** Spieler, deren Platz von starken Partnern getragen sein könnte, spielen in neuer Konstellation, meist mit einem schwächeren Partner als sonst, in einem trotzdem ausgeglichenen Spiel.
  - Grundlage ist der **Rückenwind**: wie viel stärker die Partner im Schnitt waren als die Gegner (neuere Spiele zählen mehr), dazu der Anteil der Spiele mit dem häufigsten Partner. Gut platzierte Spieler mit viel Rückenwind haben hohen Prüfbedarf.
  - Den Rückenwind-Wert sieht nur der Spieler selbst (Profil). Öffentlich steht nur, dass jemand sich beweisen soll, und mit wem er sonst meist spielt.
  - Die Startseite zeigt eine „Bewährungsprobe“ mit Vorschlag.
- **Abwechslung:** seltene und noch nie gespielte Paarungen zuerst.

**Genau 4 Spieler:** Analyse aller drei Teamaufteilungen, die beste zuerst als Empfehlung mit Begründung.
- Siegchance und erwarteter Endstand (z. B. 10:7). Aus der Siegchance wird die Chance pro Tor zurückgerechnet (`kicker/services/forecast.py`).
- Empfohlene Startpositionen aus den Hinten-&-Vorne-Statistiken.
- Auswirkungen auf die Rangliste (gesamt und laufende Saison): Ratingänderung und neuer Platz bei knappem und klarem Sieg jedes Teams.
- Badges, die nur in dieser Aufstellung möglich sind: Erstkontakt, Kickerfamilie, Teamplayer, Jedermanns Freund, Dream Team, Riesentöter, Favoritenschreck, Aufsteiger/Elite, Thronfolger. Dazu jeweils die Siegchance.
- „Mit dieser Aufstellung starten“ füllt das Formular für ein neues Spiel vor.

**Mehr als 4 Spieler:** Spielplan für die nächsten 3 Spiele. Zuerst spielt, wer heute am wenigsten gespielt hat. Jedes Spiel lässt sich einzeln analysieren und starten.

**Vorgabe (Handicap):** Ist eine Aufteilung klar unausgeglichen (Favorit ab 70 %), schlägt der Matchmaker eine Vorgabe von 1–4 Toren vor, die das Spiel möglichst auf 50 : 50 bringt, z. B. „Team Schwarz startet mit 0:2“.
- Die Vorgabe steht von Anfang an auf dem Spielstand und zählt fürs Torziel und für den Wechsel bei 5 Toren.
- Spiele mit Vorgabe zählen für XP und Badges, aber nicht fürs Rating und nicht für die Prognosen.
- Eine Vorgabe lässt sich auch beim Anlegen eines Spiels von Hand setzen („Vorgabe (Handicap)“).

**Prognosen** (`/kicker/prognosen/`): Für jedes gewertete Spiel wird aus den Ratings vor dem Spiel eine Prognose gespeichert (abgeleitet, wird mit `kicker_recompute` neu berechnet).
- Die Ergebnisseite zeigt den **Prognose-Check**: erwartet vs. tatsächlich, mit „Überraschung“ (Sieger unter 30 %) und „Überraschung des Monats“ (größter Außenseitersieg des Monats).
- Die Prognose-Seite zeigt, wie gut der Matchmaker liegt: Trefferquote des Favoriten, Ø Abweichung der Tordifferenz, Brier-Score, Kalibrierung nach Siegchance, Überraschungen des Monats.
- Badge **Favoritenschreck**: Sieg mit unter 30 % Siegchance (mehrfach möglich).

**Paarungs-Matrix** (`/kicker/paarungen/`): wer mit wem wie oft im Team gespielt hat (mit Siegquote), dazu alle noch nie gespielten Paarungen.
- Badge **Erstkontakt**: erstes Spiel mit einem neuen Partner (mehrfach möglich, zählt also die verschiedenen Partner).
- Sammel-Challenge **Kickerfamilie** (episch): mit allen aktiven Mitspielern mindestens einmal zusammen gespielt, mindestens 4. Den Fortschritt zeigt die Matrix-Seite.

## Spieltagskalender

Unter `/kicker/spieltage/` (Button „Spieltage“ auf der Startseite) steht der Kalender der nächsten drei Wochen (`kicker/services/schedule.py`).

- **Spieltage:** Montag bis Freitag sind Spieltage, Samstag und Sonntag nicht.
  - Admins stellen einzelne Tage um: im Django-Admin unter „Abweichende Spieltage“ (mit Hinweis wie „Feiertag“) oder direkt im Kalender über „Admin“ am jeweiligen Tag.
  - Wird ein Tag abgesagt, verschwinden seine angesetzten Spiele.
- **Bereit zum Spielen:** Jeder trägt sich pro Spieltag mit „Ich bin bereit“ ein und kann sich wieder abmelden. Wer sich am Spieltag selbst abmeldet, sagt damit seine angesetzten Spiele des Tages ab.
- **Tägliche Berechnung um 10 Uhr:** Für die nächsten 5 Spieltage (ab morgen) werden je 2 Spiele berechnet, nur mit den Spielern, die für den Tag bereit sind.
  - Vorläufig berechnete Spiele der kommenden Tage werden dabei überschrieben. Individuell angesetzte Spiele bleiben stehen und belegen einen der beiden Plätze.
  - Der heutige Tag wird nur geplant, wenn für ihn noch nichts angesetzt ist. So gehen Bestätigungen nie verloren, und ein abgesagtes Spiel wird nicht automatisch ersetzt.
  - Bei genau 4 Bereiten spielen dieselben vier zweimal, mit gemischten Teams. Unter 4 Bereiten gibt es kein Spiel.
- **Wer spielt:** Wer in der Saison des Spieltags weniger gewertete Spiele hat, kommt zuerst dran (ohne Saison zählen alle Spiele). Spiele, die in derselben Berechnung schon geplant sind, zählen doppelt mit, damit sich die Einsätze über die Tage verteilen. Niemand spielt zweimal am Tag, solange genug andere bereit sind.
- **Mit wem:** Unter diesen gewinnt die Aufstellung mit der besten Mischung aus
  - Fairness: Siegchance möglichst nahe 50 : 50, über 75 % nur ohne Alternative,
  - Belastbarkeit der Rangliste: unsichere Ratings (Neue), neue oder seltene Paarungen und Gegnerpaare, keine Wiederholung einer Paarung im Plan, und die Bewährungsprobe (Spieler mit viel Rückenwind ohne ihren üblichen Partner, siehe Matchmaker).
  - Die Startpositionen kommen wie beim Matchmaker aus Hinten & Vorne. Jedes Spiel zeigt auf der Tagesseite, warum es so angesetzt ist.
  - Gewichte stehen oben in `kicker/services/schedule.py`.
- **Bestätigen am Spieltag:** Alle Spiele sind vorläufig. Am Spieltag selbst bestätigen die vier Spieler („Ich bin dabei“) auf der Startseite oder im Kalender.
  - Haben alle vier bestätigt, ist das Spiel nicht mehr vorläufig, und „Starten“ füllt das Formular für ein neues Spiel vor (mit dem Kickcoin-Bonus für Matchmaker-Spielpläne).
  - Sagt einer ab (mit optionalem Grund), wird das Spiel als „abgesagt“ entfernt. Auf der Tagesseite kann man dann ein Spiel **individuell ansetzen**; auch das ist vorläufig, bis alle vier bestätigt haben.
  - Admins können für Spieler ohne Login bestätigen. Individuelle Spiele entfernt, wer sie angesetzt hat, oder ein Admin.
- **Herausforderung beim Bestätigen:** Wer bestätigt, kann über „⚔️ Mit Einsatz …“ 5–100 Kickcoins setzen und damit das andere Team herausfordern (eine normale Herausforderung, siehe Einsätze; der Partner im angesetzten Spiel ist automatisch dabei).
  - Wartet schon eine Herausforderung, gibt es zwei Wege: „Dabei & annehmen“ (Einsatz wird abgebucht) oder „Nur bestätigen“. Nur bestätigen lehnt die Herausforderung ab, alle bekommen ihren Einsatz zurück. Danach kann jemand, der noch nicht bestätigt hat, einen neuen Einsatz setzen.
  - Wer schon vor dem Einsatz bestätigt hat, nimmt die Herausforderung nachträglich an oder lehnt sie ab.
  - Reicht der Kontostand nicht, wird auch nicht bestätigt.
  - Haben alle vier angenommen, entscheidet wie gewohnt das erste gewertete Spiel genau dieser Teams innerhalb von 7 Tagen.
  - Wird das Spiel abgesagt, entfernt oder der Spieltag gestrichen, gehen alle Einsätze zurück.
  - Ein Einsatz geht nur, wenn alle vier ein Konto haben. Admins, die für andere bestätigen, beantworten keine Herausforderung.

**Job einrichten (PythonAnywhere):** Unter „Tasks“ einen täglichen Task anlegen, der

```bash
cd ~/buzzinga-website && python manage.py kicker_schedule
```

ausführt, z. B. um 09:05 UTC. Der Befehl rechnet nur, wenn es nach 10 Uhr Ortszeit (`TIME_ZONE`) ist und heute noch nicht gerechnet wurde; er kann also auch stündlich laufen, und die Sommerzeit spielt keine Rolle. Als Rückfall rechnet die App beim ersten Aufruf der Startseite oder des Kalenders nach 10 Uhr. `kicker_schedule --force` (oder „Jetzt neu berechnen“ im Kalender für Admins) rechnet sofort neu.

## Hinten & Vorne

Statistiken, wie gut jemand in der Verteidigung und im Angriff spielt. Grundlage sind nur live erfasste Spiele (`kicker/services/roles.py`).

- **Phasen:** Ein Spiel zerfällt für jeden Spieler in Abschnitte, in denen er hinten bzw. vorne steht (meist einer vor und einer nach dem Wechsel). Das Tor, das den Wechsel auslöst, gehört noch zur Phase davor.
- **Je 10 Tore:** Phasen sind unterschiedlich lang, deshalb werden die Werte auf 10 Tore hochgerechnet. Eigentore zählen wie auf dem Spielstand.
- **Profilkarte „Hinten & Vorne“:**
  - Ø Stand hinten und vorne je 10 Tore, dazu die Bilanz (+/−).
  - Hinten: Gegentore je 10, davon vom gegnerischen Sturm, weiße Phasen (kein Gegentor, mindestens ein eigenes Tor).
  - Vorne: eigene Tore je 10, Anteil an den Teamtoren, Durchlass (Tore des gegnerischen Verteidigers, während man vorne steht).
  - Lieblingsrolle (ab 10 Toren je Rolle), beste Rollenverteilung mit Partnern (ab 10 Toren) und die härtesten gegnerischen Stürmer (nur für einen selbst sichtbar).
- **Rangliste „Hinten & Vorne“** (`/kicker/rangliste/hinten-vorne/`, Reiter auf der Ranglistenseite): „Beste Abwehr“ nach den wenigsten Gegentoren je 10, „Bester Sturm“ nach den meisten Toren fürs Team je 10. Gewertet wird ab 30 Toren in der jeweiligen Rolle, wahlweise pro Saison.
- **Badges:** Bollwerk (hinten 5 Tore fürs Team ohne Gegentor), Abfangjäger (10 Phasen vorne ohne Tor des gegnerischen Verteidigers, ab 3 Toren je Phase), Wechselbad (vor dem Wechsel hinten gelegen, danach die Phase gewonnen).
- Schwellen stehen oben in `kicker/services/roles.py`.

## Eigenes Profil

- Auf dem eigenen Profil führt „Profil bearbeiten“ (`/kicker/ich/bearbeiten/`) zu einem Formular für Name und Spitzname.
- Der Spitzname wird überall statt des Namens angezeigt; darunter steht klein der echte Name, damit man die Leute zuordnen kann (Filter `pname` in `templatetags/kicker_names.py`). In Fließtext steht der Name in Klammern dahinter (`pname_inline`), in Auswahllisten und Tooltips als „Spitzname (Name)“ (`Player.full_label`). Ist der Spitzname leer oder gleich dem Namen, erscheint nur der Name.
- Name und Spitzname dürfen nicht mit dem Namen oder Spitznamen eines anderen Spielers übereinstimmen (Groß-/Kleinschreibung egal).
- **Avatar:** Über „Avatar bauen“ (`/kicker/ich/avatar/`) stellt man Frisur, Haarfarbe, Hautfarbe, Statur, Kopfbedeckung, Brille, Gesicht und Augenfarbe ein, mit Live-Vorschau (Porträt und ganze Figur) und Zufalls-Button.
  - „Gesicht“ erlaubt Mehrfachauswahl: Bärte, Sommersprossen, Make-up, Kriegsbemalung, Tränentattoo, Lifting, Falten, Piercings (Lippe, Nase, Augenbraue, Ohr), Narbe, Sonnenbrand, Pickel-Patch, FFP2-Maske und Halskette. Bei der Brille gibt es außerdem ein Monokel.
  - Die Kopfbedeckungen tragen das noxt!-Logo (außer dem Haarreif mit Schleife).
  - Ganzkörper: Im Profil und im Editor steht die ganze Figur, überall sonst das runde Porträt. Standard-Outfit für alle: neongrünes T-Shirt mit noxt!-Schriftzug, neongrüne kurze Hose, barfuß. Die Statur (sportlich oder Bierbauch) ist frei wählbar und wirkt auf jedes Oberteil.
  - Der Avatar erscheint im Profil, im Live-Spiel, in der Rangliste, in den Top 5 der Startseite und auf der Ergebnisseite. Ohne Avatar stehen dort wie bisher die Initialen; „Avatar entfernen“ stellt das wieder her.
  - Die Avatare sind SVG-Zeichnungen aus festen Bausteinen. Sie liegen in der gemeinsamen App `avatars` ([noxt-avatars](https://github.com/S73FF3N/noxt-avatars)), weil auch das Buzzinga-Quiz sie nutzt; `kicker/avatar.py` leitet nur weiter. Weitere Optionen kommen dort in `drawing.OPTIONS` und in die Zeichenfunktionen.
  - **Gemeinsam mit dem Quiz:** Das Aussehen (Frisur, Haar-, Haut- und Augenfarbe, Statur, Kopfbedeckung, Brille, Gesicht, Tier-Avatar) ist standardmäßig mit dem Quiz geteilt (`AvatarProfile`). Mit dem Schalter „Aussehen mit dem Buzzinga-Quiz teilen“ im Avatar-Editor bekommt die Kickerliga ein eigenes Aussehen (`AvatarStyle.look`, Kontext `"kicker"`, ab noxt-avatars 1.4.0); dann können sich alle Eigenschaften unterscheiden. Das Outfit (Kleidung, Accessoires, Begleiter, Trikotnummer) bleibt pro App getrennt; die Kickerliga speichert es wie bisher in `Player.avatar`. Spieler ohne Login behalten ihren ganzen Avatar in `Player.avatar`.
  - **Kleiderschrank:** Im Kickcoin-Shop gekaufte Outfit-Teile landen zusätzlich im gemeinsamen Kleiderschrank und lassen sich auch im Quiz anziehen; umgekehrt gelten Teile aus dem Quiz-Shop hier als gekauft. Verdiente Teile (Ölkännchen, Zepter, Steckbrief, Goldmedaille) bleiben der Kickerliga vorbehalten.
  - „Avatar entfernen“ entfernt den Avatar nur in der Kickerliga; das Quiz bleibt unberührt.

## Rating verstehen

- **Erklärseite** `/kicker/rating/` (verlinkt aus der Rangliste): die Regeln in Alltagssprache, ein durchgerechnetes Beispiel, die Torabstand-Faktoren und ein Rechner („Was wäre, wenn …?“) mit den aktuellen Ratings.
- **Aufschlüsselung pro Spiel:** Auf der Ergebnisseite zeigt „Wie kam die Ratingänderung zustande?“ je Spieler Siegchance vorher, Ergebnis, Torabstand und Sicherheit. Die drei Teile ergeben exakt die angezeigte Änderung (`kicker/services/explain.py`).
- **Profil:** „So setzt sich dein Rating zusammen“ (geschätzte Stärke − Sicherheitsabschlag = Rating, mit Sicherheitsbalken), der Abschlag als Fläche im Rating-Verlauf und eine Liste aller gewerteten Spiele mit Grund und Aufteilung.
- **Vor dem Spiel:** Beim Anlegen eines Spiels und im Live-Spiel steht für jeden Spieler, was ein Sieg bzw. eine Niederlage bringen würde.
- **Korrekturen:** Die erste berechnete Änderung jedes Spiels wird gespeichert (`RatingOrigin`). Ändert sie sich später durch eine Korrektur, nennt die Ergebnisseite den ursprünglichen Wert.

## Kickcoins

Die Ingame-Währung. Wie XP wird sie aus der Spielhistorie abgeleitet (`CoinEntry`, `kicker/services/coins.py`) und von `kicker_recompute` neu aufgebaut. Ausgeben kann man sie noch nicht.

- **Spielen:** gewertetes Spiel 3, Sieg +2, erstes Spiel des Tages +2. Das gilt nur für die ersten 5 Spiele pro Tag. Jeder Level-Aufstieg bringt 10 × das neue Level.
- **Badges:** Ein neues Badge bringt 10 / 25 / 50 (gewöhnlich / selten / episch), eine Wiederholung 2 / 5 / 10.
- **Für die Liga:**
  - Spiel live erfasst: +2 für den Account, der das Spiel angelegt hat.
  - Ergebnis eines anderen bestätigt: +1.
  - Neue Paarung: +3.
  - Bewährungsprobe des Matchmakers: +10 für den geforderten Spieler, +2 für die anderen drei.
  - Spiel aus dem Matchmaker-Spielplan: +2 für alle.
- **Herkunft:** Die „Starten“-Links des Matchmakers tragen ein signiertes Token (`quelle`), das einen Tag gilt. Den Bonus gibt es nur, wenn genau diese vier Spieler antreten.
- **Nur bestätigte Spiele:** Kickcoins gibt es nur für Spiele, die bestätigt sind und zählen.
- **Anzeige:** Der Kontostand steht in der Level-Zeile auf der Startseite und im Profil. Die Ergebnisseite zeigt `+N 🪙` je Spieler. Im eigenen Profil gibt es das „Kickcoin-Konto“ mit allen Buchungen und den Regeln.

## Kickcoins ausgeben

Ausgaben, Einsätze und Gewinne sind feste Buchungen (`CoinTransaction`), die `kicker_recompute` nicht anfasst. Der Kontostand ist „verdient (abgeleitet) + Buchungen“. Fällt er durch eine nachträgliche Korrektur unter null, wird nichts zurückgenommen, aber bis zum Ausgleich ist kein Kauf möglich. Staff kann im Admin Korrekturbuchungen anlegen.

**Shop** (`/kicker/shop/`, `kicker/shop.py`, `kicker/services/wallet.py`): nur Optik, kein Einfluss auf Rating, XP oder Badges.

- **Outfit** (Kleidung für die ganze Figur; Standard: noxt!-Shirt, neongrüne Shorts, barfuß gratis). Einmal kaufen, danach frei an- und ausziehen, im Shop oder im Avatar-Editor. Dort lässt sich alles vorher anprobieren; Gekauftes wird sofort angezogen.
  - **Oberteile:** Oberkörperfrei 30, Bikini 60, Ringelshirt 60, Hemd mit Krawatte 100, Hawaiihemd 120, Kickerliga-Trikot mit eigener Nummer (1–99) 150, noxt!-Hoodie 150, Torwartpulli 150, Weihnachtspulli 150, Lederjacke 200, Smoking 300, Goldenes Meistertrikot 500.
  - **Hosen:** Jeans 60, Jogginghose 60, Bikinihose 60, Badeshorts mit Palmen 80, Anzughose 100, Schottenrock 120, Karierte Golfhose 150, Lederhose mit Hosenträgern 200.
  - **Schuhe:** noxt!-Badelatschen mit noxt!-Tennissocken 50, Sneaker 80, Gummistiefel 80, Plüsch-Hausschuhe 100, Fußballschuhe 120, Lackschuhe 150, Cowboystiefel 150, Rollschuhe 250.
  - **Accessoires** (je eins pro Stelle): in der Hand Kickerball 50, noxt!-Kaffeetasse 50, Schaumstoffhand „#1“ 150, Mikrofon 150, Pokal 400; an Hals & Schulter Halskette (gratis), noxt!-Fanschal 80, Schiri-Pfeife 80, Kapitänsbinde 100, Superhelden-Umhang 300; am Körper Schweißbänder 40, Bauchtasche 60, Schienbeinschoner 60, Rucksack 80; als Begleiter Gummiente 100, Katze 250, Hund 250.
  - **Nur zu verdienen:** Ölkännchen (Badge „Tischflüsterer“), Kickerstangen-Zepter (Level 20), Kopfgeld-Steckbrief (Badge „Meistgesucht“), Goldmedaille (Platz 1 der Rangliste; sie verschwindet automatisch, sobald man nicht mehr vorne steht). Regeln in `kicker/services/unlocks.py`.
  - **Tier-Avatare** im Maskottchen-Stil (Tierkopf, Fell an Armen und Beinen, teils Schwanz; Kleidung, Kopfbedeckung, Brille und Accessoires bleiben): Eichhörnchen 600, Eidechse 600, Panda 800, Schlange 800 (Kopf auf geschwungenem Hals), Giraffe 1000 (langer Hals). Frisur, Haut, Gesicht und Augenfarbe bleiben gespeichert und kommen beim Zurückwechseln wieder.
  - Gezeichnet in `kicker/avatar_body.py`, `kicker/avatar_accessories.py` und `kicker/avatar_animals.py`, Preise in `OUTFIT_PRICES` (`kicker/shop.py`).
- **Avatar-Rahmen:** Bronze 100, Silber 200, noxt!-Neon 250, Gold 350, Regenbogen 400, Flammen 500 (animiert).
- **Hintergründe:** acht Farben für je 50, dazu Sonnenuntergang 200, Stadion, Nachthimmel und noxt!-Streifen für je 250.
- Gekaufte Rahmen und Hintergründe kann man jederzeit an- und ablegen. Sie erscheinen überall, wo der Avatar zu sehen ist.
- **Profil-Spruch:** Freischalten 50 (inklusive des ersten Spruchs), jede Änderung 20, Entfernen ist kostenlos. Höchstens 60 Zeichen.
- **Namensfarbe:** einmal 150, danach ist die Farbe frei wählbar. Sie wirkt in Rangliste, Startseite, Profil und auf der Ergebnisseite.

**Einsätze** (`/kicker/einsaetze/`, `kicker/services/wagers.py`):

- **Herausforderung:** Ein Spieler wählt Partner, zwei Gegner und einen Einsatz von 5–100 pro Spieler. Jeder zahlt beim Zusagen, die vier brauchen ein Konto.
  - Entschieden wird durch das erste gewertete Spiel genau dieser beiden Teams (Farbe egal) innerhalb von 7 Tagen. Das Siegerteam teilt sich den Topf, jeder Sieger bekommt also den doppelten Einsatz.
  - Lehnt jemand ab, zieht der Herausforderer zurück oder läuft die Frist ab, gibt es alles zurück.
- **Kopfgeld:** 10–200 auf einen Spieler. Das Team, das ihn als Erstes schlägt, teilt es sich. Nach 30 Tagen ohne Niederlage geht es zurück. Ein offenes Kopfgeld zeigt 🎯 in der Rangliste und im Profil.
- **Tippspiel:** Zuschauer tippen bis zum ersten Tor auf ein laufendes Spiel, mit 5–100 Kickcoins und einmal pro Spiel.
  - Auszahlung: Einsatz × 0,9 ÷ Siegchance aus den aktuellen Ratings, mindestens Einsatz + 1 und höchstens das Fünffache.
  - Wird das Spiel abgebrochen, gibt es den Einsatz zurück.
- **Tipp-Badges** (Kategorie „Tippspiel“):
  - Erster Tipp, Richtig gelegen (erster Treffer)
  - Stammtipper (25 Tipps), Orakel (10 Treffer)
  - Hellseher (3 Treffer in Folge), Prophet (5 in Folge)
  - Außenseiter-Riecher (Treffer bei unter 30 % Siegchance)
  - geheim: Großer Wurf (Auszahlung ab 150), Wettpech (5 Fehltipps in Folge, nur für einen selbst sichtbar)
  - Die abgerechneten Tipps werden beim Neuberechnen nach ihrem Spiel abgespielt. XP und Kickcoins der Badges hängen am Spiel, die Ergebnisseite zeigt sie als „· Tipp“.
- **Badges für Herausforderungen und Kopfgelder** (Kategorie „Herausforderungen & Kopfgelder“):
  - Duellant (erste ausgetragene Herausforderung), Ehrensache (gewonnen), Gladiator (5 gewonnen)
  - Fehdehandschuh (5 eigene Herausforderungen, die alle angenommen haben), Spieß umgedreht (als geforderte Seite gewonnen)
  - geheim: Alles auf eine Karte (mit dem Höchsteinsatz von 100 gewonnen)
  - Steckbrief (erstes Kopfgeld ausgesetzt), Auftraggeber (5 ausgesetzt), Kopfgeldjäger (eins kassiert), Profi-Jäger (5 kassiert)
  - Entwischt (ein Kopfgeld auf dich ist abgelaufen)
  - Überleben mit Kopfgeld auf dir: Zäher Hund (3 Spiele in Folge nicht verloren), Unbezwingbar (5 in Folge), Gejagter (10 Spiele insgesamt), Phantom (25 insgesamt). Es zählen gewertete Spiele ohne Vorgabe, die man spielt, solange ein Kopfgeld offen ist; eine Niederlage oder ein Spiel ohne Kopfgeld beendet die Serie.
  - geheim: Meistgesucht (gleichzeitig mindestens 100 Kopfgeld auf dich)
  - Sie werden wie die Tipp-Badges beim Neuberechnen abgespielt. Wird eine Herausforderung angenommen, ein Kopfgeld ausgesetzt oder etwas abgerechnet, startet die Neuberechnung sofort.
- **Abrechnung:** `wagers.settle()` läuft nach jeder Neuberechnung (also nach jedem gewerteten Spiel) und beim Öffnen der Startseite oder der Einsätze-Seite, damit Abgelaufenes erstattet wird.
- **Rangliste „Tipper“** (dritter Reiter der Rangliste, `rangliste/tipper/`): sortiert nach der Bilanz aus Reingewinn richtiger Tipps (Auszahlung minus Einsatz) minus Einsätzen falscher Tipps. Unter dem Namen stehen die Zahl der Tipps und der richtigen Tipps mit Trefferquote. Gleichstand: mehr richtige, dann weniger Tipps. Erstattete und offene Tipps zählen nicht; mit Saisonfilter zählen die in der Saison abgerechneten Tipps.
- **Auf der Spielseite** zeigt die Karte „Einsätze in diesem Spiel“, was an dem Spiel hing: die entschiedene Herausforderung (wer wen gefordert hat, Einsatz, Topf, Gewinn je Sieger), kassierte Kopfgelder (auf wen, von wem, wer teilt) und alle Tipps (Spieler, getipptes Team, Einsatz, Siegchance, Auszahlung, Ergebnis).
- Spiele mit Vorgabe entscheiden keinen Einsatz. Eine spätere Korrektur eines entscheidenden Spiels macht eine Auszahlung nicht rückgängig.

## Tischpflege

Unter `/kicker/tischpflege/` (Kachel auf der Startseite) trägt man ein, dass man den Tisch gepflegt hat: Fläche reinigen, Stangen ölen, Tisch in Waage bringen, Bälle reinigen.

- Alle vier Aufgaben gehören dazu.
- Das bringt **+20 Kickcoins**.
- Die Tischpflege gibt es **einmal pro Kalenderwoche für den ganzen Tisch**. Wer zuerst einträgt, bekommt sie.
- Wer eingetragen hat, kann es in derselben Woche zurücknehmen; die Admins der Organisation jederzeit, auch im Django-Admin unter „Tischpflegen“.
- Die Tischpflege ist Quelldaten (`TableCare`). Kickcoins, Badges und XP werden daraus wie bei Spielen neu berechnet.
- Badges:
  - Hausmeister (1×), Platzwart (5×), Tischflüsterer (20×)
  - Dauerpfleger: 4 Wochen in Folge
  - Saubere Sache: das erste eigene Spiel nach der Tischpflege gewonnen
  - geheim: Frühputz (vor 9 Uhr) und Frust weggeputzt (am Tag einer Niederlage)

## Stangen und Block

Jeder Spieler bedient zwei Stangen: hinten Torwart und Verteidiger, vorne Mittelfeld und Sturm.

- **Erfassung:** Im Tor-Dialog wählt man zuerst die Stange, dann die Torart. Vorausgewählt ist die Stange, die der Spieler zuletzt benutzt hat (anfangs Verteidiger bzw. Sturm). Ein Tor bleibt so bei zwei Taps.
- **Block:** neue Torart für die Angriffsreihe (Mittelfeld oder Sturm).
- **Welche Torart von welcher Stange geht**, steht in `SHOT_RODS` in `kicker/constants.py` und lässt sich dort anpassen:
  - Push, Pull, Front-Pin, Snake: Torwart, Verteidiger, Sturm
  - Bandino: Torwart, Verteidiger
  - Back-Pin: Verteidiger, Mittelfeld, Sturm
  - Block: Mittelfeld, Sturm
  - John Wayne, Dribbling, Slingshot: Sturm
  - Sonstiges, Eigentor: alle Stangen
- **Alte Tore** haben keine Stange. Die Migration ergänzt sie, wo Torart und Position nur eine Stange zulassen (z. B. Snake von vorne → Sturm).
- **Stangen-Skills** mit Bronze bis Meister (Torwart-Tore sind seltener, daher niedrigere Schwellen), **Stangen-Kronen** und eine Stangenkarte im Profil mit der Lieblingsstange.
- **Neue Badges:** Abgefangen, Mauer, Vom eigenen Kasten, Torwart-Doppelpack (geheim), Weitschütze, Mittelfeldmotor, Knipser, Rundumschlag, Volle Stangenbreite, Doppelrolle.

## Organisationen

Die Kickerliga gehört zu Organisationen (Paket [noxt-orgs](https://github.com/S73FF3N/noxt-orgs), Plan: `docs/ORGANISATIONEN_PLAN.md` in buzzinga-website).

- Sie steht den Mitgliedern einer Organisation zur Verfügung, für die der Seiten-Admin sie freigeschaltet hat. Wer mehreren angehört, wechselt auf der Website die aktive Organisation.
- Spieler, Spiele, Saisons, Spieltage, angesetzte Spiele und die Tischpflege gehören zu einer Organisation, alles andere über Spieler oder Spiel. Eine Person hat pro Organisation einen eigenen Spieler; Rating, XP, Badges, Kronen und Kickcoins sind damit pro Organisation getrennt. Spieler zweier Organisationen spielen nie zusammen, ein Spiel gehört zur Organisation seiner Spieler.
- Rangliste, Statistiken, Matchmaker, Kalender und Export zeigen nur die aktive Organisation; Seiten zu Spielern oder Spielen anderer Organisationen ergeben 404.
- Admin-Rechte in der App (Ergebnisse korrigieren oder löschen, Spieltage umstellen, für andere bestätigen) haben die Admins der Organisation und der Seiten-Admin, nicht mehr alle Staff-Nutzer.
- **Wettbewerbe** (Phase 3): Spiele, Saisons, Spieltage, Bereitschaften und der Spielplan gehören zu einem Wettbewerb der Organisation. Teilnehmer sind Konten; ein Spieler nimmt teil, wenn sein Konto teilnimmt (Gäste ohne Login nicht). Rangliste, Spielliste, Matchmaker, Kalender und die Auswahl beim Eintragen zeigen den gewählten Wettbewerb (Auswahl unter der Navigation, wenn es mehrere gibt). Rating, XP, Badges, Kickcoins und das Spielerprofil gelten für die ganze Organisation. Archivierte Wettbewerbe nehmen keine Spiele mehr an. Wettbewerbe und Teilnehmer verwalten die Admins der Organisation auf der Website (`/organisation/verwaltung/`), die Saisons unter `/kicker/saisons/verwalten/`. Eine Organisation ohne Wettbewerb nutzt die Kickerliga als Ganzes.
- **Turniere:** Ein Wettbewerb der Art „Turnier“ hat statt Saisons ein Turnier (`/kicker/turnier/`, Menüpunkt „Turnier“): feste Zweierteams, K.-o.-System oder Gruppenphase mit anschließendem K.-o. Die Wettbewerbsleitung meldet Teams an, wählt den Modus und lost aus; gesetzt wird nach der Summe der Ratings beider Spieler, die Besten bekommen die Freilose. Gespielt wird mit ganz normalen Spielen des Wettbewerbs („Starten“ bzw. „Nachtragen“ füllen die Aufstellung vor); jedes gewertete Spiel zwischen den beiden Teams einer offenen Partie wird ihr nach jeder Neuberechnung zugeordnet, Sieger rücken weiter. Gruppentabelle: 2 Punkte pro Sieg, dann Tordifferenz, dann Tore (`kicker/services/tournaments.py`).
- **Wettbewerbsleitung:** verwaltet die Saisons und das Turnier ihres Wettbewerbs; Teilnehmer und Anfragen auf der Website.
- **Einstellungen pro Wettbewerb** (`/kicker/einstellungen/`, Leitung und Org-Admins):
  - *Spiele pro Spieltag* (Standard 2, höchstens 8, 0 = keine): so viele Spiele berechnet der automatische Spielplan höchstens pro Spieltag; individuell angesetzte Spiele zählen mit.
  - *Schussarten erfassen* (Standard an). Aus: Die Live-Erfassung fragt beim Tor nur „Tor“ oder „Eigentor“ (die Stange bleibt), andere Schussarten lehnt der Server ab. Auf den Seiten des Wettbewerbs entfallen die Skill-Kronen; Schuss-Skills und die Badge-Kategorie „Schüsse“ verschwinden aus Profil und Badge-Seite, sobald kein laufender Wettbewerb der Organisation mehr Schussarten erfasst. Neu verdienen lassen sie sich ohne Schussarten ohnehin nicht.
- **Darstellung:** Logo und Kurzname der Organisation stehen über der Navigation; das Standard-Shirt der Avatare trägt ihre Hauptfarbe und ihren Kurznamen.
- **Protokoll:** Gelöschte Spiele, von Admins bestätigte abgelehnte Ergebnisse, umgestellte Spieltage, Saisons und Auslosungen landen im Protokoll der Organisation.
- Technik (`kicker/tenancy.py`): Die Zugangsprüfung setzt für die ganze Anfrage einen Organisations-Bereich; darin liefern die Standard-Manager nur Objekte dieser Organisation, und neue Objekte bekommen sie. `kicker_recompute`, `kicker_schedule` und die Admin-Aktionen rechnen jede Organisation einzeln. Ohne Bereich (Django-Admin, Shell) sieht man alles, neue Objekte gehen an `KICKER_DEFAULT_ORGANIZATION` (Standard: noxt!).

## Einbau in buzzinga-website (PythonAnywhere)

1. **Repo klonen** (z. B. neben `mealplanner/`):
   ```bash
   cd ~/buzzinga-website
   git clone https://github.com/S73FF3N/kicker.git kicker-app
   ```
2. **Abhängigkeiten installieren und die gemeinsamen Avatare klonen** (im virtualenv der Web-App):
   ```bash
   pip install "openskill>=6.2,<7"
   cd ~/buzzinga-website && git clone https://github.com/S73FF3N/noxt-avatars.git avatars-app
   ```
3. **`buzzinga_website/settings.py`** (nicht im Repo) ergänzen:
   ```python
   import sys
   sys.path.append(str(BASE_DIR / "kicker-app"))
   sys.path.append(str(BASE_DIR / "avatars-app"))

   INSTALLED_APPS += ["avatars", "kicker"]
   ```
4. **`buzzinga_website/urls.py`** ergänzen:
   ```python
   path('kicker/', include('kicker.urls')),
   ```
5. **Datenbank und statische Dateien:**
   ```bash
   python manage.py migrate avatars
   python manage.py migrate kicker
   python manage.py collectstatic --noinput
   ```
   Danach im PythonAnywhere-Dashboard die Web-App mit **Reload** neu laden.
6. **Zugriff:** Die Kickerliga nutzen die Mitglieder einer Organisation, für die sie freigeschaltet ist (siehe „Organisationen“). Wer keine solche Organisation hat, bekommt eine 403-Seite. Die frühere Berechtigung `kicker.use_kicker` wird nicht mehr geprüft.
7. **Optional: Link in der Navigation** (`gameFiles/templates/index.html`):
   ```django
   {% if "kicker" in org_apps %}
     <li class="nav-item"><a class="nav-link" href="{% url 'kicker:dashboard' %}">Kicker</a></li>
   {% endif %}
   ```

Die Kickerliga hat ein eigenes Seitenlayout ohne die Navbar der Website, im selben dunklen Look. Die einzige Navigation ist die Leiste der Kickerliga (auf dem Handy unten).
- **Login:** Die Kickerliga hat eine eigene Anmeldeseite unter `/kicker/anmelden/` und nutzt die Benutzerkonten der Website.
- Wer nicht angemeldet ist, landet dort, und der „Ich“-Button heißt dann „Anmelden“.
- Angemeldet führt „Ich“ zum eigenen Profil, ohne Spielerprofil zur Seite „Profil anlegen“. Dort gibt es auch „Abmelden“.
- Gibt es auf der Website die URL `accounts:password_reset`, verlinkt die Anmeldeseite „Passwort vergessen?“.
- **Mit Google anmelden:** Ist auf der Website die Google-Anmeldung über django-allauth eingerichtet, zeigt die Anmeldeseite zusätzlich „Mit Google anmelden“ (zurück nach `/kicker/`). Ohne allauth fehlt der Knopf einfach. Neue Konten, die so entstehen, brauchen für die Kickerliga trotzdem eine Organisation mit Kickerliga.

**Updates:**
```bash
cd ~/buzzinga-website/kicker-app && git pull
cd ~/buzzinga-website/avatars-app && git pull
cd .. && python manage.py migrate && python manage.py collectstatic --noinput
python manage.py kicker_recompute
```
Danach die Web-App neu laden. `collectstatic` darf dabei nicht fehlen, sonst liefert der Server weiter das alte Design aus. Die Kickerliga hängt an CSS- und JS-URLs einen Hash des Dateiinhalts an (`?v=…`), damit Browser nach einem Update nicht die alte Version aus dem Cache nehmen. Beim Update auf Phase 3 gelten alle bestehenden Spiele als bestätigt. `kicker_recompute` ist nach einem Update nötig, wenn sich Regeln geändert haben oder neue abgeleitete Daten dazukommen, etwa XP und Badges für bestehende Spiele beim Update auf Phase 2.

### Spieler anlegen

Jeder Kollege legt beim ersten Besuch unter `/kicker/ich/` sein Spielerprofil an oder verknüpft sich mit einem bestehenden.
Spieler ohne eigenen Login legt der Admin im Django-Admin an.

### Korrekturen

Spiele lassen sich im Django-Admin bearbeiten oder löschen (inkl. einzelner Tore), danach werden alle Ratings neu berechnet.
Admins der Organisation haben außerdem einen „Löschen“-Button auf der Spielseite.
Manuell neu berechnen (Ratings, XP, Badges): `python manage.py kicker_recompute`.

## Bestätigungsdialoge

Rückfragen laufen über ein eigenes Modal (`kicker/static/kicker/confirm.js`, in `base.html` geladen), nicht über das `confirm()` des Browsers.

- **In Templates:** `data-confirm="Frage?"` an ein `<form>` oder an einen Submit-Button schreiben. Optional sind `data-confirm-title`, `data-confirm-ok` (Beschriftung des OK-Buttons) und `data-confirm-danger` (roter Button). Name und Wert des geklickten Buttons bleiben erhalten.
- **In JavaScript:** `if (await kickerConfirm({ title, text, ok, cancel, danger })) …`
- **Wo nachgefragt wird:** überall, wo Kickcoins abgebucht werden, und bei allem, was löscht oder zurücknimmt.
- **Test:** Er schlägt fehl, sobald irgendwo wieder ein natives `confirm(` auftaucht.

## Lokale Entwicklung

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```
Erreichbar ist die App dann unter http://127.0.0.1:8000/kicker/.

Tests:
```bash
python manage.py test kicker
```

## Aufbau

```
kicker/
  constants.py         Teams, Positionen, Schussarten, Regeln
  models.py            Player, Match, MatchEvent (Tore & freiwillige Wechsel), Season, RatingSnapshot
  services/lineup.py   reine Spiellogik: Spielstand, Positionen, Wechselregeln (ohne Django)
  services/matches.py  Datenbank-Operationen für Live-Spiele (mit Zeilen-Lock gegen Doppel-Taps)
  services/rating.py   OpenSkill-Rating, komplette Neuberechnung aus der Historie
  services/progress.py XP, Level und Badges durch Abspielen der Historie
  gamification.py      Katalog: Level, Titel, Skill-Stufen, Badges
  services/stats.py    Rangliste, Saisonwertung und Profilstatistiken
  services/teams.py    Siegchance (Modell)
  services/matchmaker.py Matchmaker: Modi, Rückenwind, Analyse, Spielplan, Paarungen
  services/schedule.py Spieltagskalender: Spieltage, Bereitschaft, tägliche Planung, Bestätigung
  services/forecast.py erwarteter Spielstand, Vorgabe, Prognose-Statistik
  services/roles.py    Hinten & Vorne (Phasen)
  services/export.py   CSV- und JSON-Export
  api.py               JSON-Endpunkte für den Live-Bildschirm
  static/kicker/       live.js (Live-Spiel), profile.js (Chart), kicker.css
```

Erzwungene Wechsel werden nicht gespeichert, sondern beim Abspielen der Tore abgeleitet. Gespeichert werden nur Tore und freiwillige Wechsel.
Dadurch nimmt „Rückgängig“ beim 5. Tor auch den automatischen Wechsel korrekt zurück.

## Roadmap

- ~~Phase 2: Schuss-Skills, Skill-Kronen, XP und Level, Badges, Ergebnis-Animation~~ ✔
- ~~Phase 3: fairer Team-Generator, Saisons, Datenexport, Bestätigung durch das Gegnerteam~~ ✔
- ~~Stangen (Torwart, Verteidiger, Mittelfeld, Sturm), Torart Block, Stangen-Skills und -Badges~~ ✔
- ~~Statistiken und Ranglisten für Hinten & Vorne~~ ✔
- ~~Mehrfach-Badges~~ ✔
- ~~Matchmaker mit Bewährungsprobe, Prognosen, Paarungs-Matrix, Spielplan und Vorgabe~~ ✔
- ~~Spieltagskalender mit Bereitschaft, täglicher Planung und Bestätigung~~ ✔
- ~~Gemeinsame Avatare mit dem Buzzinga-Quiz (noxt-avatars)~~ ✔

## Als App (PWA)

Die Kickerliga lässt sich als App auf dem Handy installieren (nur `/kicker/`, nicht die übrige Website):

- **Android (Chrome, Edge):** Auf der Startseite der Kickerliga erscheint „Kickerliga als App – Installieren“ (oder Menü → „App installieren“).
- **iPhone/iPad (Safari):** Teilen → „Zum Home-Bildschirm“; die Seite zeigt dazu einen Hinweis.
- Die App startet in `/kicker/` im Vollbild mit eigenem Symbol; lange Druck auf das Symbol bietet „Neues Spiel“ und „Rangliste“ (Android).
- `kicker/pwa.py`: Manifest (`/kicker/manifest.webmanifest`), Service Worker (`/kicker/sw.js`, Gültigkeitsbereich `/kicker/`) und Offline-Seite (`/kicker/offline/`). Seiten und API kommen immer frisch vom Server; nur Stylesheets und Skripte (versionierte URLs) werden zwischengespeichert. Ohne Netz erscheint „Keine Verbindung“.
- Symbole: `kicker/static/kicker/icons/` (192, 512, maskierbar 512, Apple 180).
- Voraussetzung: HTTPS (auf PythonAnywhere gegeben) und `collectstatic` nach dem Einspielen.
