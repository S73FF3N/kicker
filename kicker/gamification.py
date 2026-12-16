"""Catalogue of levels, shot skills and badges (pure data + small helpers)."""

from dataclasses import dataclass

from .constants import ROD_LABELS, SHOT_TYPES

# --------------------------------------------------------------------- XP
XP_MATCH = 20  # every finished match
XP_WIN = 10
XP_GOAL = 2  # per live-recorded goal (no own goals)
XP_FIRST_OF_DAY = 5
XP_SHUTOUT = 10

# --------------------------------------------------------------------- levels
MAX_LEVEL = 50

TITLES = [
    (1, "Bankwärmer"),
    (3, "Ballholer"),
    (5, "Kurbler"),
    (8, "Stangenakrobat"),
    (11, "Bandenkünstler"),
    (15, "Torjäger"),
    (20, "Kickerprofi"),
    (25, "Tischmeister"),
    (30, "Kurbel-Virtuose"),
    (40, "Kickerlegende"),
    (50, "Kickergott"),
]


def xp_for_level(level):
    """Total XP needed to reach ``level`` (level 1 = 0 XP).

    Calibrated for ~2 matches per player and week: about level 12-14 after
    one year, level 50 is a multi-year goal.
    """
    return 25 * (level - 1) * (level + 2)


def level_for_xp(xp):
    level = 1
    while level < MAX_LEVEL and xp >= xp_for_level(level + 1):
        level += 1
    return level


def title_for_level(level):
    title = TITLES[0][1]
    for min_level, name in TITLES:
        if level >= min_level:
            title = name
    return title


def level_info(xp):
    level = level_for_xp(xp)
    floor = xp_for_level(level)
    if level >= MAX_LEVEL:
        return {"level": level, "title": title_for_level(level), "xp": xp, "progress": 100,
                "into_level": xp - floor, "level_span": 0, "to_next": 0}
    ceil = xp_for_level(level + 1)
    return {
        "level": level,
        "title": title_for_level(level),
        "xp": xp,
        "into_level": xp - floor,
        "level_span": ceil - floor,
        "to_next": ceil - xp,
        "progress": round(100 * (xp - floor) / (ceil - floor)),
    }


# --------------------------------------------------------------------- skills
TIER_NAMES = ["–", "Bronze", "Silber", "Gold", "Meister"]

# shot type -> goals needed for Bronze, Silber, Gold, Meister
SKILL_THRESHOLDS = {
    "push": (10, 40, 100, 250),
    "pull": (10, 40, 100, 250),
    "bandino": (5, 20, 50, 100),
    "frontpin": (5, 25, 60, 150),
    "backpin": (5, 25, 60, 150),
    "snake": (5, 20, 50, 100),
    "block": (5, 20, 50, 100),
    "johnwayne": (5, 20, 50, 100),
    "dribbling": (5, 20, 50, 100),
    "slingshot": (5, 20, 50, 100),
}
SKILL_KEYS = list(SKILL_THRESHOLDS)
ALLROUNDER_KINDS = 5  # verschiedene Schussarten in einem Spiel für "Allrounder"

# rod -> goals needed for Bronze, Silber, Gold, Meister. Goals from the
# goalkeeper are rare, goals from the striker rod the most common.
ROD_THRESHOLDS = {
    "goalie": (3, 10, 25, 60),
    "defender": (10, 40, 100, 250),
    "midfield": (5, 20, 50, 120),
    "striker": (20, 80, 200, 500),
}
ROD_KEYS = list(ROD_THRESHOLDS)

CROWN_NAMES = {
    "push": "Push-Krone",
    "pull": "Pull-Krone",
    "bandino": "Banden-Krone",
    "frontpin": "Pin-Krone",
    "backpin": "Back-Pin-Krone",
    "snake": "Snake-Krone",
    "block": "Block-Krone",
    "johnwayne": "Wayne-Krone",
    "dribbling": "Dribbel-Krone",
    "slingshot": "Slingshot-Krone",
}
ROD_CROWN_NAMES = {
    "goalie": "Torwart-Krone",
    "defender": "Verteidiger-Krone",
    "midfield": "Mittelfeld-Krone",
    "striker": "Sturm-Krone",
}
CROWN_MIN_GOALS = 3


def rod_skill_info(key, count):
    info = _tier_info(ROD_THRESHOLDS[key], count)
    info.update(key=key, label=ROD_LABELS[key])
    return info


def skill_info(key, count):
    info = _tier_info(SKILL_THRESHOLDS[key], count)
    info.update(key=key, label=SHOT_TYPES[key][0])
    return info


def _tier_info(thresholds, count):
    tier = sum(1 for t in thresholds if count >= t)
    prev = thresholds[tier - 1] if tier else 0
    if tier < len(thresholds):
        nxt = thresholds[tier]
        fraction = (count - prev) / (nxt - prev)
    else:
        nxt = None
        fraction = 0.0
    return {
        "count": count,
        "tier": tier,
        "tier_name": TIER_NAMES[tier],
        "next": nxt,
        "progress": round(100 * fraction) if nxt else 100,
        "radar": round(tier + fraction, 2),  # 0 .. 4 for the radar chart
    }


# --------------------------------------------------------------------- badges
RARITY_XP = {"common": 25, "rare": 50, "epic": 100}
RARITY_LABELS = {"common": "Gewöhnlich", "rare": "Selten", "epic": "Episch"}

CATEGORIES = [
    ("milestone", "Meilensteine"),
    ("performance", "Leistung"),
    ("team", "Teamplay"),
    ("drama", "Drama"),
    ("shots", "Schüsse"),
    ("rods", "Stangen"),
    ("positions", "Hinten & Vorne"),
    ("fun", "Spaß"),
    ("care", "Tischpflege"),
    ("tips", "Tippspiel"),
    ("wagers", "Herausforderungen & Kopfgelder"),
]


@dataclass(frozen=True)
class Badge:
    key: str
    name: str
    description: str
    icon: str
    category: str
    rarity: str = "common"
    hidden: bool = False  # description hidden until unlocked
    private: bool = False  # only the owner sees it on the profile
    counter: str | None = None  # name of a progress counter (see progress.py)
    target: int | None = None

    @property
    def xp(self):
        return RARITY_XP[self.rarity]

    @property
    def repeatable(self):
        """Event badges can be earned again in later matches; milestones and
        "first time" badges only once."""
        return self.counter is None and self.key not in ONCE_ONLY


# Badges without a counter that still make sense only once.
ONCE_ONLY = {"bandino_debut", "block_debut", "number_one", "unlucky", "full_house"}


BADGES = [
    # Meilensteine
    Badge("first_match", "Anpfiff", "Dein erstes Spiel.", "🎬", "milestone", counter="matches", target=1),
    Badge("first_win", "Erster Sieg", "Dein erstes gewonnenes Spiel.", "🥇", "milestone", counter="wins", target=1),
    Badge("matches_10", "Stammgast", "10 Spiele gespielt.", "🪑", "milestone", counter="matches", target=10),
    Badge("matches_50", "Inventar", "50 Spiele gespielt.", "🗄️", "milestone", "rare", counter="matches", target=50),
    Badge("matches_100", "Tischbesitzer", "100 Spiele gespielt.", "🏠", "milestone", "epic", counter="matches", target=100),
    Badge("matches_250", "Urgestein", "250 Spiele gespielt.", "🗿", "milestone", "epic", counter="matches", target=250),
    # Leistung
    Badge("streak_3", "Lauf", "3 Siege in Folge.", "🔥", "performance", counter="streak", target=3),
    Badge("streak_5", "Unaufhaltsam", "5 Siege in Folge.", "🚂", "performance", "rare", counter="streak", target=5),
    Badge("streak_10", "Dynastie", "10 Siege in Folge.", "👑", "performance", "epic", counter="streak", target=10),
    Badge("shutout", "Weiße Weste", "Ein Spiel ohne Gegentor gewonnen.", "🧤", "performance", "rare"),
    Badge("rating_1200", "Aufsteiger", "Rating von 1200 erreicht.", "📈", "performance", counter="rating", target=1200),
    Badge("rating_1400", "Elite", "Rating von 1400 erreicht.", "💎", "performance", "epic", counter="rating", target=1400),
    Badge("number_one", "Thronfolger", "Platz 1 der Rangliste erreicht (sobald mindestens 4 Spieler nicht mehr vorläufig sind).", "🏆", "performance", "epic"),
    Badge("giant_killer", "Riesentöter", "Gegen ein Team gewonnen, das im Schnitt 100 Punkte besser war.", "🗡️", "performance", "rare", hidden=True),
    Badge("upset", "Favoritenschreck", "Gewonnen, obwohl die Prognose euch unter 30 % Siegchance gab.", "😈", "performance", "rare"),
    # Teamplay
    Badge("teamplayer", "Teamplayer", "Mit 5 verschiedenen Partnern gewonnen.", "🤝", "team", counter="partners_won", target=5),
    Badge("everyones_friend", "Jedermanns Freund", "Mit 8 verschiedenen Partnern gewonnen.", "🫂", "team", "rare", counter="partners_won", target=8),
    Badge("dream_team", "Dream Team", "10 Siege mit demselben Partner.", "💞", "team", "rare", counter="best_duo", target=10),
    Badge("first_contact", "Erstkontakt", "Zum ersten Mal mit einem neuen Partner gespielt.", "👋", "team"),
    Badge("full_house", "Kickerfamilie", "Mit allen aktiven Mitspielern mindestens einmal zusammen gespielt (mindestens 4).", "👨‍👩‍👧‍👦", "team", "epic"),
    # Drama (nur live erfasste Spiele)
    Badge("comeback", "Comeback", "Nach 5 Toren Rückstand noch gewonnen.", "🦸", "drama", "epic"),
    Badge("nerves", "Nervenstark", "Ein Spiel mit einem Tor Vorsprung gewonnen.", "😬", "drama"),
    Badge("nerve_wreck", "Nervenbündel", "5 Spiele mit einem Tor Vorsprung gewonnen.", "🫨", "drama", "rare", counter="close_wins", target=5),
    Badge("swap_master", "Wechselwirkung", "Nach einem vorzeitigen Wechsel noch gewonnen.", "🔄", "drama", "rare"),
    Badge("match_winner", "Matchwinner", "Das Siegtor geschossen.", "🎯", "drama"),
    Badge("dam_break", "Dammbruch", "Nach zwei Gegentoren in Folge fünf Tore in Folge für dein Team.", "🌊", "drama", "rare"),
    Badge("hattrick", "Hattrick", "3 Tore des Spiels hintereinander geschossen.", "🎩", "drama"),
    Badge("one_man_show", "Alleinunterhalter", "7 Tore in einem Spiel geschossen.", "🎤", "drama", "rare", hidden=True),
    # Schüsse
    Badge("bandino_debut", "Bandino-Debüt", "Dein erstes Bandino-Tor.", "🪃", "shots"),
    Badge("snake_charmer", "Schlangenbeschwörer", "3 Snake-Shots in einem Spiel.", "🐍", "shots", "rare"),
    Badge("allrounder", "Allrounder", f"{ALLROUNDER_KINDS} verschiedene Schussarten in einem Spiel.", "🎨", "shots", "rare"),
    Badge("collector_4", "Schussmix", "Mit 4 verschiedenen Schussarten getroffen.", "🧪", "shots", counter="shot_kinds", target=4),
    Badge("collector_6", "Werkzeugkasten", "Mit 6 verschiedenen Schussarten getroffen.", "🔧", "shots", counter="shot_kinds", target=6),
    Badge("collector", "Sammler", f"Mit jeder der {len(SKILL_KEYS)} Schussarten mindestens ein Tor.", "🧩", "shots", "rare", counter="shot_kinds", target=len(SKILL_KEYS)),
    Badge("specialist", "Spezialist", "3 Tore in Folge mit derselben Schussart.", "🔁", "shots", "rare"),
    Badge("pin_wall", "Pin-Wand", "5 Front-Pin-Tore an einem Tag.", "📌", "shots", "rare", hidden=True),
    Badge("block_debut", "Abgefangen", "Dein erstes Block-Tor.", "✋", "shots"),
    Badge("block_wall", "Mauer", "3 Block-Tore in einem Spiel.", "🧱", "shots", "rare"),
    # Stangen (nur Tore mit erfasster Stange)
    Badge("goalie_goal", "Vom eigenen Kasten", "Ein Tor mit dem Torwart geschossen.", "🥅", "rods", "rare"),
    Badge("goalie_double", "Torwart-Doppelpack", "2 Torwart-Tore in einem Spiel.", "🧤", "rods", "epic", hidden=True),
    Badge("goalie_10", "Weitschütze", "10 Tore mit dem Torwart.", "🔭", "rods", "epic", counter="goalie_goals", target=10),
    Badge("midfield_motor", "Mittelfeldmotor", "3 Tore aus dem Mittelfeld in einem Spiel.", "⚙️", "rods", "rare"),
    Badge("striker_5", "Knipser", "5 Tore mit der Sturmreihe in einem Spiel.", "⚡", "rods"),
    Badge("all_rods", "Rundumschlag", "Von jeder der 4 Stangen mindestens ein Tor.", "🧭", "rods", counter="rods_used", target=4),
    Badge("full_width", "Volle Stangenbreite", "In einem Spiel von allen 4 Stangen getroffen.", "🌈", "rods", "epic"),
    Badge("double_role", "Doppelrolle", "In einem Spiel hinten und vorne getroffen.", "🎭", "rods"),
    # Hinten & Vorne (nur live erfasste Spiele)
    Badge("bulwark", "Bollwerk", "Hinten gestanden, 5 Tore fürs eigene Team und kein Gegentor.", "🏰", "positions", "rare"),
    Badge("interceptor", "Abfangjäger", "10 Phasen vorne, in denen der gegnerische Verteidiger nicht getroffen hat.", "🛡️", "positions", counter="intercept_phases", target=10),
    Badge("turnaround", "Wechselbad", "Vor dem Wechsel hinten gelegen, nach dem Wechsel die Phase gewonnen.", "🔃", "positions", "rare"),
    # Spaß
    Badge("early_bird", "Frühaufsteher", "Ein Spiel vor 9 Uhr.", "🌅", "fun", hidden=True),
    Badge("after_work", "Feierabendkicker", "Ein Spiel am Freitag ab 16 Uhr.", "🍻", "fun", hidden=True),
    Badge("double_shift", "Doppelschicht", "3 Spiele an einem Tag.", "⏱️", "fun"),
    Badge("unlucky", "Pechvogel", "Das erste Eigentor. Passiert den Besten.", "🙈", "fun", hidden=True, private=True),
    Badge("care_first", "Hausmeister", "Zum ersten Mal Tischpflege gemacht.", "🧹", "care", counter="cares", target=1),
    Badge("care_5", "Platzwart", "5-mal Tischpflege gemacht.", "🧰", "care", "rare", counter="cares", target=5),
    Badge("care_20", "Tischflüsterer", "20-mal Tischpflege gemacht.", "🪄", "care", "epic", counter="cares", target=20),
    Badge("care_streak", "Dauerpfleger", "4 Wochen in Folge die Tischpflege übernommen.", "📅", "care", "rare", counter="care_streak", target=4),
    Badge("clean_win", "Saubere Sache", "Das erste eigene Spiel nach deiner Tischpflege gewonnen.", "✨", "care"),
    Badge("early_care", "Frühputz", "Tischpflege vor 9 Uhr.", "🌄", "care", hidden=True),
    Badge("care_after_loss", "Frust weggeputzt", "Am Tag einer Niederlage noch den Tisch gepflegt.", "🫧", "care", hidden=True),
    Badge("tip_first", "Erster Tipp", "Den ersten Tipp abgegeben und abgerechnet bekommen.", "🎟️", "tips", counter="bets", target=1),
    Badge("tip_win", "Richtig gelegen", "Den ersten Tipp gewonnen.", "✅", "tips", counter="bets_won", target=1),
    Badge("tips_25", "Stammtipper", "25 Tipps abgegeben.", "🗒️", "tips", "rare", counter="bets", target=25),
    Badge("tips_won_10", "Orakel", "10 Tipps gewonnen.", "🔮", "tips", "rare", counter="bets_won", target=10),
    Badge("tip_streak_3", "Hellseher", "3 Tipps in Folge richtig.", "👁️", "tips", "rare", counter="bet_streak", target=3),
    Badge("tip_streak_5", "Prophet", "5 Tipps in Folge richtig.", "📜", "tips", "epic", counter="bet_streak", target=5),
    Badge("tip_underdog", "Außenseiter-Riecher", "Auf ein Team mit weniger als 30 % Siegchance getippt und gewonnen.", "🐎", "tips", "rare"),
    Badge("tip_jackpot", "Großer Wurf", "Mit einem Tipp mindestens 150 Kickcoins gewonnen.", "💰", "tips", "epic", hidden=True),
    Badge("tip_bad_luck", "Wettpech", "5 Tipps in Folge daneben.", "🌧️", "tips", hidden=True, private=True),
    Badge("challenge_first", "Duellant", "Die erste Herausforderung ausgetragen.", "⚔️", "wagers", counter="challenges", target=1),
    Badge("challenge_won", "Ehrensache", "Eine Herausforderung gewonnen.", "🤺", "wagers"),
    Badge("challenge_won_5", "Gladiator", "5 Herausforderungen gewonnen.", "🏛️", "wagers", "rare", counter="challenges_won", target=5),
    Badge("challenges_issued_5", "Fehdehandschuh", "5 Herausforderungen ausgesprochen, die alle angenommen haben.", "🥊", "wagers", "rare", counter="challenges_issued", target=5),
    Badge("challenge_turned", "Spieß umgedreht", "Als herausgefordertes Team gewonnen.", "↩️", "wagers"),
    Badge("challenge_all_in", "Alles auf eine Karte", "Eine Herausforderung mit dem Höchsteinsatz gewonnen.", "🃏", "wagers", "epic", hidden=True),
    Badge("bounty_placed", "Steckbrief", "Das erste Kopfgeld ausgesetzt.", "🪧", "wagers", counter="bounties_placed", target=1),
    Badge("bounty_placed_5", "Auftraggeber", "5 Kopfgelder ausgesetzt.", "💼", "wagers", "rare", counter="bounties_placed", target=5),
    Badge("bounty_claimed", "Kopfgeldjäger", "Ein Kopfgeld kassiert.", "🎯", "wagers", counter="bounties_claimed", target=1),
    Badge("bounty_claimed_5", "Profi-Jäger", "5 Kopfgelder kassiert.", "🏹", "wagers", "rare", counter="bounties_claimed", target=5),
    Badge("most_wanted", "Meistgesucht", "Gleichzeitig mindestens 100 Kickcoins Kopfgeld auf dich.", "🚨", "wagers", "rare", hidden=True),
    Badge("bounty_survive_3", "Zäher Hund", "3 Spiele in Folge mit Kopfgeld auf dir nicht verloren.", "🐕", "wagers", counter="bounty_survive_streak", target=3),
    Badge("bounty_survive_5", "Unbezwingbar", "5 Spiele in Folge mit Kopfgeld auf dir nicht verloren.", "🛡️", "wagers", "epic", counter="bounty_survive_streak", target=5),
    Badge("bounty_survived_10", "Gejagter", "10 Spiele mit Kopfgeld auf dir überlebt.", "🦊", "wagers", "rare", counter="bounties_survived", target=10),
    Badge("bounty_survived_25", "Phantom", "25 Spiele mit Kopfgeld auf dir überlebt.", "👻", "wagers", "epic", counter="bounties_survived", target=25),
    Badge("bounty_escaped", "Entwischt", "Ein Kopfgeld auf dich ist abgelaufen, ohne dass dich jemand geschlagen hat.", "💨", "wagers", "rare"),
    Badge("under_the_table", "Unter den Tisch", "Ein Spiel ohne eigenes Tor verloren.", "🫣", "fun", hidden=True, private=True),
]
BADGES_BY_KEY = {b.key: b for b in BADGES}
