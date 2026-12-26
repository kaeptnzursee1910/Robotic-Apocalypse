"""Kartendaten fuer Robofight: sechs Etagen mit steigendem Schwierigkeitsgrad,
plus R25: zwei Zusatzetagen (7-8) fuer den NG+-Durchgang (Index 6-7 in KARTEN).
aus Segmenten/Raeumen gemeisselt (Garantie fuer Verbindung).

Zell-Typen: LEER, WAND, RAMMEN (Deko/Saeulen), TUER (geschlossen, oeffnet mit Schluessel),
HOCH/RUNTER (Treppen-Portale, fest bis beruehrt), GEHEIM (R6: getarnte Wand — bleibt
SOLID bis zur Beruehrung, geht dann auf und legt eine Bonus-Nische frei).
Hilfsfunktionen: BFS-Pfad, Linien-Sicht (LOS) auf dem Gitter.
Zeichen in den Baueinheiten: '=' setzt RAMMEN (Saeule). 'R' = Ruestungspack
(Doom-Stil; der Typ richtet sich beim Laden nach der Etage: Etage 1-3 gruen,
Etage 4-6 blau). 'Z' = Raser (R5: stuermt bei Sichtkontakt und detosiert im
Nahkampf — Werte in src/gegner.py). 'I' = Ionen-Kanone-Pickup (R7: selten, max. 1 pro Etage).
"""
import math
from collections import deque
from functools import cache

LEER, WAND, RAMMEN, TUER, HOCH, RUNTER, GEHEIM, SCHALTER, SCHALTER_AN, TUER_ROT, TUER_BLAU, TUER_FREI, GEHEIMAUSGANG, SCHUSSSCHALTER = range(14)
SOLID = {WAND, RAMMEN, TUER, HOCH, RUNTER, GEHEIM, SCHALTER, SCHALTER_AN, TUER_ROT, TUER_BLAU, TUER_FREI,
         GEHEIMAUSGANG, SCHUSSSCHALTER}
FARBTUER = {TUER_ROT: "rot", TUER_BLAU: "blau"}  # Schatzkammern abseits des Hauptwegs, dazu die Schluesselketten
STUFE_MAX = 0.26  # hoechste Stufe, die man hinaufkommt (Doom: 24 Einheiten)
WAND_FARBE = {WAND: (232, 235, 240), GEHEIM: (232, 235, 240), RAMMEN: (198, 214, 230),
              SCHALTER: (232, 235, 240), SCHALTER_AN: (232, 235, 240), SCHUSSSCHALTER: (232, 235, 240),
              TUER_ROT: (200, 60, 50), TUER_BLAU: (70, 110, 230),
              TUER: (96, 148, 205), TUER_FREI: (150, 130, 100), HOCH: (248, 214, 70), RUNTER: (226, 186, 60)}
KARTE_BREITE, KARTE_HOEHE = 56, 22  # so breit ist jedes Gitter; schmale Karten fuellt rechts massive Wand auf
SCHMAL = 30                         # Breite der urspruenglichen Karten, je Karte in feld["breite"]


def hoehe(gitter, x, y):
    """Bodenhoehe an einer Weltkoordinate; einfache Listen sind ueberall eben."""
    h = getattr(gitter, "hoehen", None)
    return h.get((int(x), int(y)), 0.0) if h else 0.0


def _meissel(g, segmente, raeume):
    """Meisselt Gänge (segmente: (x1,y1,x2,y2) achsparallele Linien) und Raeume (x0,y0,x1,y1)."""
    for x1, y1, x2, y2 in segmente:
        for x in range(min(x1, x2), max(x1, x2) + 1):
            for y in range(min(y1, y2), max(y1, y2) + 1):
                g[y][x] = LEER
    for x0, y0, x1, y1 in raeume:
        for x in range(x0, x1 + 1):
            for y in range(y0, y1 + 1):
                g[y][x] = LEER


class Gitter(list):
    """Zellgitter plus Bodenhoehen {(x, y): h}; fehlende Zellen liegen auf 0.
    -0.4 bis 0.6, unter Decken ab 1.75 und freiem Himmel auch 1.0: Der Spieler braucht 0.58 ueber sich."""

    def __init__(self, zeilen, hoehen=(), etage=None):
        super().__init__(list(z) for z in zeilen)
        self.etage = etage  # nur im Spiel gesetzt, fuer die Deckenhoehen
        self.hoehen = dict(hoehen)


def _etage(breite, hoehe, segmente, raeume, specials, geheim=(), gefahren=()):
    g = [[WAND] * breite for _ in range(hoehe)]
    _meissel(g, segmente, raeume)
    feld = {"gitter": g, "breite": SCHMAL, "start": None, "ankunft": None, "hoch": None, "runter": None,
            "schluessel_p": [], "heile": [], "muni": [], "waffen": [], "gegner": [],
            "ruestungen": [], "railgun_zellen": [], "geheim": [], "gefahren": [], "hinterhalt": [], "extras": [],
            "aufzuege": [], "schalter": [], "himmel": [], "fenster": [], "teleporter": [], "quetscher": [], "treppen": []}
    # R6 Geheimwaende: (wand_x, wand_y, niche_zellen, items) — die Wandzelle bleibt
    # optisch exakt wie eine normale Wand (Textur/Deko wie karte.WAND), ist aber
    # SOLID bis zur Beruehrung; dann geht sie in spiel.py auf LEER ueber (Doom-Secret).
    # Nischen muessen vollstaendig von WAND umschlossen sein und die Geheimwand eine
    # offene Zugangsseite haben — beides wird hier geprueft, damit Secrets nie die
    # Autopilot-Pfaende verstellen oder aus offenen Raumen sichtbar sind.
    for wx, wy, nischen, items in geheim:
        assert g[wy][wx] == WAND, f"Geheimwand ({wx},{wy}) ist keine Wandzelle"
        for ax, ay in nischen:
            assert g[ay][ax] == WAND, f"Geheimnische ({ax},{ay}) ist keine Wandzelle"
            for nx, ny in ((ax + 1, ay), (ax - 1, ay), (ax, ay + 1), (ax, ay - 1)):
                if (nx, ny) != (wx, wy):
                    assert g[ny][nx] == WAND, (
                        f"Geheimnische ({ax},{ay}) grenzt an offene Zelle ({nx},{ny})")
        zugang = sum(1 for nx, ny in ((wx + 1, wy), (wx - 1, wy), (wx, wy + 1), (wx, wy - 1))
                     if g[ny][nx] == LEER)
        assert zugang >= 1, f"Geheimwand ({wx},{wy}) hat keine offene Zugangsseite"
        g[wy][wx] = GEHEIM
        for ax, ay in nischen:
            g[ay][ax] = LEER
        for art, ax, ay in items:
            assert (ax, ay) in nischen, f"Secret-Item ({ax},{ay}) liegt nicht in der Nische"
            if art == "A":
                feld["muni"].append((ax, ay))
            elif art == "R":
                feld["ruestungen"].append((ax, ay))
            elif art == "W":
                feld["waffen"].append((ax, ay, "saege"))  # R17: Kettensaege in der Nische
            elif art == "G":
                feld["waffen"].append((ax, ay, "railgun"))  # R28: Railgun in der Nische
            elif art == "P":
                feld["railgun_zellen"].append((ax, ay))  # R28: Railgun-Zelle in der Nische
            else:
                raise AssertionError(f"Unbekanntes Secret-Item '{art}' bei ({ax},{ay})")
        feld["geheim"].append((wx, wy))
    for (x, y), zeichen in specials.items():
        assert g[y][x] == LEER, f"Special ({x},{y})='{zeichen}' liegt nicht auf freier Zelle"
        if zeichen == "S":
            feld["start"] = (x, y)
        elif zeichen == "K":
            feld["schluessel_p"].append((x, y))
        elif zeichen == "h":  # Heilpack (kleines h, damit 'H'-Checks frei bleiben)
            feld["heile"].append((x, y))
        elif zeichen == "H":
            feld["heile"].append((x, y))
        elif zeichen == "A":
            feld["muni"].append((x, y))
        elif zeichen == "I":  # R7: Ionen-Kanone (BFG-Analog) — selten: max. 1 pro Etage
            feld["waffen"].append((x, y, "ion"))
        elif zeichen == "W":  # R30: Kettensaege auf offener Zelle — Notausgang ohne Munition
            feld["waffen"].append((x, y, "saege"))
        elif zeichen in "msr":  # Waffen-Pickups (Step 20): m=MG, s=Schrot, r=Rakete
            feld["waffen"].append((x, y, {"m": "mg", "s": "schrot", "r": "rakete"}[zeichen]))
        elif zeichen in "eEB":
            feld["gegner"].append(((x + 0.5, y + 0.5), {"e": "leicht", "E": "schwer", "B": "boss"}[zeichen]))
        elif zeichen == "Z":  # Raser (R5): stuermt bei Sichtkontakt und detosiert im Nahkampf
            feld["gegner"].append(((x + 0.5, y + 0.5), "raser"))
        elif zeichen == "R":  # Ruestungspack (R1): Typ kommt beim Laden aus der Etagen-Nummer
            feld["ruestungen"].append((x, y))
        elif zeichen == "=":
            g[y][x] = RAMMEN
        elif zeichen == "U":
            g[y][x] = HOCH
            feld["hoch"] = (x, y)
        elif zeichen == "T":
            g[y][x] = RUNTER
            feld["runter"] = (x, y)
        elif zeichen == "D":
            g[y][x] = TUER
    # R8 Gefahren-Böden (Doom: Slime/Lava): begehbar — das Gitter bleibt unverändert,
    # damit Kollision, Autopilot-Pfade und Gegner-KI unberührt bleiben. Die Zellen werden
    # in spiel.py als Schaden-Zone und im Renderer als Boden-Decal behandelt.
    for gx, gy, art in gefahren:
        assert g[gy][gx] == LEER, f"Gefahr ({gx},{gy})='{art}' liegt nicht auf freier Zelle"
        assert art in ("saeure", "gluehend"), f"Unbekannte Gefahr '{art}' bei ({gx},{gy})"
        feld["gefahren"].append((gx, gy, art))
    return feld


# ---- R29 TUERMER: stationaere Geschuetze in ECKZELLEN mit Sichtlinie auf Korridore.
# Deterministisch (KEIN RNG): Ecken mit der besten Korridor-Abdeckung gewinnen
# (Gleichstand: oben links), maximal zwei pro Etage mit Mindestabstand. Nur
# Etagen 4-8 (Indizes 3-7) rufen das auf; jede Variante bekommt eigene Tuermern.
def _tuermer_platzieren(feld, max_anzahl=2):
    g = feld["gitter"]
    belegt = {(x, y) for (x, y, _art) in feld.get("gefahren", [])}
    belegt |= {(x, y) for (x, y) in feld.get("muni", [])}
    belegt |= {(x, y) for (x, y) in feld.get("heile", [])}
    belegt |= {(x, y, _w) and (x, y) for (x, y, _w) in feld.get("waffen", [])}
    belegt |= {(int(x), int(y)) for (x, y), _t in feld.get("gegner", [])}
    belegt |= {(x, y) for (x, y) in feld.get("railgun_zellen", [])}

    # Ankunftszone (Spawn) frei halten — kein Tuermer direkt am Einstieg.
    ank = feld.get("ankunft")
    if ank is not None:
        ax_, ay_ = int(ank[0]), int(ank[1])
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                belegt.add((ax_ + dx, ay_ + dy))

    def _wand(x, y):
        # Kartengrenze zaehlt als Wand — Ecken am Rand sind gueltige Tuermer-Positionen.
        if not (0 <= x < KARTE_BREITE and 0 <= y < KARTE_HOEHE):
            return True
        return g[y][x] != LEER

    ecken = []
    for y in range(KARTE_HOEHE):
        for x in range(KARTE_BREITE):
            if g[y][x] != LEER or (x, y) in belegt:
                continue
            horiz = _wand(x, y - 1) or _wand(x, y + 1)   # Wand nordlich/uedlich
            vert = _wand(x - 1, y) or _wand(x + 1, y)    # Wand westlich/oeastlich
            if horiz and vert:
                ecken.append((x, y))
    # Korridor-Abdeckung bewerten: Anzahl freier Zellen mit Sichtlinie in
    # Schussweite (Quadrat-Distanz — karte.py hat keinen math-Import noetig).
    # Die 2 Ecken mit der besten Abdeckung gewinnen — dadurch VARIIEREN die
    # Positionen pro Etage mit der Geometrie statt immer dieselbe Ecke.
    frei = [(x, y) for y in range(KARTE_HOEHE) for x in range(KARTE_BREITE)
            if g[y][x] == LEER]
    bewertung = []
    for (x, y) in ecken:
        cx, cy = x + 0.5, y + 0.5
        abdeckung = 0
        for (fx, fy) in frei:
            dx, dy = fx - x, fy - y
            d2 = dx * dx + dy * dy
            if d2 < 4 or d2 > 144:
                continue                                # zu nah oder ausserhalb Schussweite
            if linie_frei(g, (cx, cy), (fx + 0.5, fy + 0.5)):
                abdeckung += 1
        if abdeckung > 0:                              # ohne Sichtlinie ist eine Ecke nutzlos
            bewertung.append((abdeckung, x, y))
    bewertung.sort(key=lambda t: (-t[0], t[2], t[1]))   # Coverage, dann oben links
    gewaehlt = []
    for (_ab, x, y) in bewertung:
        if len(gewaehlt) >= max_anzahl:
            break
        if any(abs(x - gx) < 4 and abs(y - gy) < 4 for (gx, gy) in gewaehlt):
            continue                                    # Mindestabstand — nicht haeuften
        gewaehlt.append((x, y))
    for (x, y) in gewaehlt:
        feld["gegner"].append(((x + 0.5, y + 0.5), "tuermer"))
    return gewaehlt


# ---- Etage 1: Ringkorridor + Zwischenraum-Saeulenhalle, Schluessel im Nebenraum,
# Tuer gated die Treppe-Kammer unten rechts, Nebenraum links/unten, 3 leichte Roboter
_ETAGE1 = _etage(
    KARTE_BREITE, KARTE_HOEHE,
    segmente=[(1, 1, 28, 1), (1, 1, 1, 20), (28, 1, 28, 20), (1, 20, 28, 20),  # Ringkorridor
              (22, 1, 22, 16),   # Spule bis zur Tuer (rechts)
              (8, 1, 8, 19),     # Mittlere Senkrechte (Shortcut Oben<->Unten)
              (6, 15, 10, 15)],  # Querverbindung Raum C - Spule - Raum D
    raeume=[(3, 2, 6, 6),      # Schluesselraum A (oben links)
            (10, 2, 14, 7),    # Saeulenhalle B (oben Mitte)
            (23, 3, 27, 6),    # Nebenraum E (oben rechts)
            (2, 14, 6, 17),    # Nebenraum C (unten links)
            (10, 14, 14, 19),  # Halle D (unten Mitte)
            (23, 16, 26, 18)], # Treppen-Kammer (hinter der Tuer)
    specials={
        (1, 1): "S", (12, 5): "e", (25, 4): "e", (12, 17): "e",
        (4, 4): "K", (5, 16): "H", (12, 3): "A", (25, 17): "A", (22, 5): "A",
        (22, 16): "D", (24, 17): "U",
        (11, 3): "=", (13, 3): "=", (11, 6): "=", (13, 6): "=",
        (12, 4): "m",  # Maschinenpistole in der Saeulenhalle (erster Waff-Fund, Step 20)
        (3, 15): "R",  # Ruestungspack (R1) in Nebenraum C
    },
    geheim=(  # R6: Geheimwand oestlich der Saeulenhalle — Nische mit Muni + Panzer;
        # R17: Kettensaege auf der Panzer-Zelle gestapelt (zwei Items pro Zelle)
        (15, 4, ((16, 4), (17, 4)), (("A", 16, 4), ("R", 17, 4), ("W", 17, 4),
                                     ("P", 16, 4))),  # R28: Railgun-Zelle in der Nische
    ))

# ---- Etage 6: grosse Boss-Arena mit Saeulendeckung, ein schwerer + ein leichter Roboter,
# Zugang durch Gang von links, Umweggange unten
_ETAGE3 = _etage(
    KARTE_BREITE, KARTE_HOEHE,
    segmente=[(1, 11, 9, 11),   # Zugangsgang Treppe -> Arena
              (12, 18, 12, 20), (22, 18, 22, 20)],  # zwei Zugaenge Arena -> Waffenkammer
    raeume=[(10, 4, 24, 17),   # Boss-Arena
            (10, 19, 24, 20)],  # Waffenkammer im Sueden: Deckung vor dem Boss
    specials={
        (1, 11): "T", (17, 10): "B", (12, 6): "E", (22, 15): "e",
        (11, 4): "H", (20, 16): "H", (12, 16): "H", (24, 17): "A", (15, 20): "A", (10, 11): "A",
        (12, 7): "=", (15, 7): "=", (18, 7): "=", (21, 7): "=",
        (12, 14): "=", (15, 14): "=", (18, 14): "=", (21, 14): "=",
        (13, 12): "r",  # Rakete in der Boss-Arena vor dem Duell (Step 20)
        (14, 16): "R",  # Ruestungspack (R1) in der Boss-Arena vor dem Duell
        (23, 5): "Z",  # Raser (R5) in der fernen Ecke der Boss-Arena
        (19, 12): "I",  # Ionen-Kanone (R7) in der Boss-Arena (vor dem Duell)
        # R30: Kettensaege (unendlicher Pool) in der Boss-Arena — Notausgang fuer den
        # Autopiloten: Etage 6/8 sind Sackgassen (kein HOCH), und frisst der Gegnermix
        # (Tuermer/Hexer/Daemonen) die Munition auf, waere sonst kein Weg zum Boss.
        (17, 12): "W",
    },
    geheim=(  # R6: Geheimwand im Boss-Vorraum — Nische mit Muni + (blauem) Panzer
        (5, 10, ((5, 9), (4, 9)), (("A", 5, 9), ("R", 4, 9), ("P", 5, 9))),  # R28: Railgun-Zelle
    ))

# Ankunft nach Etagenwechsel: Etage 0 = Start; Etage 1..5 = genau eine Zelle neben der
# jeweiligen Treppe runter (TREPPEN_RADIUS 0.95 < 1.0 -> kein Sofort-Terueckswitch).
# R25: Index 6 = Werkstatt-Variante (T bei (25,19)) -> Ankunft wie Etage 3;
# Index 7 = Boss-Arena-Variante (T bei (1,11)) -> Ankunft wie Etage 6.
# (Definition steht vor den R25-Varianten, damit _variante die Erreichbarkeit
# ab der Ankunfts-Zelle pruefen kann.)
ANKUNFT = [(1, 1), (3, 18), (24, 18), (26, 20), (2, 20), (2, 11), (26, 20), (2, 11), (2, 10), (2, 19), (2, 12), (3, 2), (15, 18), (11, 19), (13, 20), (7, 20), (14, 20), (15, 20), (12, 20), (13, 20), (2, 16), (14, 20), (7, 20), (12, 19), (2, 1), (12, 20), (12, 20), (2, 20), (2, 20), (13, 20), (2, 19), (11, 20)]

# ---- Etagen 7-8 (Indices 6-7): Bonus-Episode, im NG+-Durchgang oder per B aus dem Menue.
ETAGEN_NG = 8          # mit Bonus-Episode; dahinter liegt nur noch die Geheimetage
GEHEIMETAGE = 8        # Index; erreichbar ueber den Geheimausgang von Etage 4, fuehrt auf Etage 5
GEHEIMETAGE2 = 20      # Geheimetage der Episode 2, Ausgang im Fallenhof
GEHEIMETAGE3 = 30      # Geheimetage der Episode 3, Ausgang in der Schmiede
SUPERGEHEIM = 31       # Ausgang in der Geheimetage der Episode 3
GEHEIM_VON = {GEHEIMETAGE: 3, GEHEIMETAGE2: 12, GEHEIMETAGE3: 23, SUPERGEHEIM: GEHEIMETAGE3}  # Geheimetage -> Etage mit dem Ausgang; zurueck geht es dahinter
ETAGEN_NORMAL = 6      # Etagen des Normalspiels (Indices 0-5)
NG_AUSGANG = (17, 10)  # Boss-Zelle von Etage 6 (Index 5): NG+-Portal erscheint dort


# Etagen 7 und 8 (Bonus-Episode): eigene Karten, Zeichen fuer Zeichen gebaut.
_ZEICHEN_GEGNER = {"e": "leicht", "E": "schwer", "Z": "raser", "S": "schuetze", "P": "beisser", "C": "kanonier",
                   "X": "raketer", "F": "brenner", "V": "heiler", "W": "schweber", "B": "boss",
                   "O": "spinne", "D": "brutschweber", "I": "ritter", "L": "baron"}
_ZEICHEN_EXTRA = {"+": "bonus_hp", "*": "bonus_panzer", "M": "seele", "U": "unverwundbar", "G": "rucksack",
                  "N": "berserk", "Y": "anzug", "q": "schluessel_rot", "u": "schluessel_blau"}
_ZEICHEN_WAFFE = {"m": "mg", "s": "schrot", "k": "rakete", "i": "ion", "g": "railgun"}
_ZEICHEN_ZELLE = {"#": WAND, "%": RAMMEN, "T": TUER, "H": HOCH, "R": RUNTER, "r": TUER_ROT, "b": TUER_BLAU,
                  "t": TUER_FREI}  # geht ohne Schluessel auf und faellt wieder zu


def _mit_ostfluegel(west, ost, *tueren):
    """Breite Karte aus zwei Plaenen; in der gemeinsamen Mauer (Spalte 29) oeffnen freie Tueren in den genannten Zeilen."""
    return [w[:-1] + ("t" if y in tueren else "#") + o for y, (w, o) in enumerate(zip(west, ost, strict=True))]


def _aus_zeichen(zeilen):
    """Karte aus Text. Ziffern = Bodenhoehe in Fuenfteln, '~' = Saeuregrube, Q = Presse, f = Fass, sonst siehe _ZEICHEN_*."""
    breite = len(zeilen[0])
    assert len(zeilen) == KARTE_HOEHE and breite <= KARTE_BREITE and all(len(z) == breite for z in zeilen), [len(z) for z in zeilen]
    zeilen = [z.ljust(KARTE_BREITE, "#") for z in zeilen]
    feld = _etage(KARTE_BREITE, KARTE_HOEHE, [], [], {})
    feld["breite"] = breite
    g, hoehen = Gitter([[LEER] * KARTE_BREITE for _ in zeilen], {}), {}
    feld["gitter"], g.hoehen = g, hoehen
    for y, zeile in enumerate(zeilen):
        for x, c in enumerate(zeile):
            if c in _ZEICHEN_ZELLE:
                g[y][x] = _ZEICHEN_ZELLE[c]
                if c in "HR":
                    feld["hoch" if c == "H" else "runter"] = (x, y)
            elif c == "o":
                hoehen[(x, y)] = 0.4
                feld["fenster"].append((x, y))
            elif c in "123":
                hoehen[(x, y)] = int(c) * 0.2
            elif c == "~":
                hoehen[(x, y)] = -0.2
                feld["gefahren"].append((x, y, "saeure"))
            elif c == "Q":
                feld["quetscher"].append((x, y))
            elif c == "f":
                feld.setdefault("faesser", []).append((x, y))
            elif c in _ZEICHEN_GEGNER:
                feld["gegner"].append(((x + 0.5, y + 0.5), _ZEICHEN_GEGNER[c]))
            elif c in _ZEICHEN_EXTRA:
                feld["extras"].append((x, y, _ZEICHEN_EXTRA[c]))
            elif c in _ZEICHEN_WAFFE:
                feld["waffen"].append((x, y, _ZEICHEN_WAFFE[c]))
            elif c in "hAKJ":
                feld[{"h": "heile", "A": "muni", "K": "schluessel_p", "J": "ruestungen"}[c]].append((x, y))
            else:
                assert c == ".", f"Zeichen {c!r} bei ({x},{y})"
    return feld


# Ost- und Suedseite des frueheren Rundgangs schliessen: Etage 1 fuehrt durch die Raeume statt um sie herum
for _x, _y in [(28, _y) for _y in range(8, 21)] + [(_x, 20) for _x in range(15, 28)]:
    _ETAGE1["gitter"][_y][_x] = WAND

# ---- Etage 2 (Maschinenraum): Maschinenhalle mit Saeurekanal und Bruecke, Pumpenraum mit Schluessel im
# Nordwesten, Hof unter freiem Himmel mit Rotschluessel im Nordosten, Tresor an der Ostwand der Halle.
_ETAGE2 = _aus_zeichen([
    "##############################",
    "#3.....#..........###.......q#",
    "#.K.s+.#.%......%.###........#",
    "#....S.o..........###...S....#",
    "#......#....e.....###..2222..#",
    "#.++...#...A......o....1111.h#",
    "###t########..######.....#####",
    "##.......e..~~............####",
    "##..%...%...~~...%...%....#MU#",
    "##..........~~......Z.....rC.#",
    "##.A................P.....#JA#",
    "##..%...%...~~...%...%....####",
    "##......E...~~....h.......####",
    "###t#########..######T########",
    "#......###.........##.......##",
    "#....h.###..S....%.##.i.....##",
    "#......###.........##...h...##",
    "#.A..J.###.m......h##...H...##",
    "#......###....S..A.##.......##",
    "#..R...###.........##..e....##",
    "##############################",
    "##############################",
])
_ETAGE2["gitter"][17][7] = GEHEIM  # Nische neben dem Ankunftsraum
for _y in (16, 17):
    _ETAGE2["gitter"][_y][8] = LEER
_ETAGE2["geheim"].append((7, 17))
_ETAGE2["muni"].append((8, 17))
_ETAGE2["ruestungen"].append((8, 16))
_ETAGE2["railgun_zellen"].append((8, 17))

# ---- Etage 3 (Werkstatt): Fertigungsstrasse mit Pressen, Galerie im Norden (dort der Rotschluessel),
# drei Hallen im Sueden: Schluessel, Lackierbecken, Ankunft. Die Treppe liegt hinter der Tuer im Nordwesten.
_WERKSTATT = _aus_zeichen([
    "##############################",
    "#H...#.......22222222......q##",
    "#....#..E....22%22%22....C..##",
    "#....T.......11111111.......##",
    "#..h.#..%..........E....%.mh##",
    "######.........A...........+##",
    "######o###..####..####.#######",
    "####...S..................####",
    "#.+......%..%..%..%..%.......#",
    "#.e...Z..QQ..........QQ...Z..#",
    "#.+...........QQ.........A...#",
    "####...........h.........##r##",
    "####.%..%..%..%..%......##XNU#",
    "######.#######t#######t#######",
    "#......##..e....##..........##",
    "#.K.S..##..~~~..##..%....P..##",
    "#......oo..~~~.Soo..........##",
    "#..A...##..~~~.+##..........##",
    "#..h...##.i..E.J##......+R..##",
    "#......##.h..A..##3....hA...##",
    "##############################",
    "##############################",
])
_WERKSTATT["gitter"][11][2] = GEHEIM  # Nische unter dem westlichen Ende der Strasse
for _x in (1, 2):
    _WERKSTATT["gitter"][12][_x] = LEER
_WERKSTATT["geheim"].append((2, 11))
_WERKSTATT["waffen"].append((2, 12, "railgun"))
_WERKSTATT["muni"].append((2, 12))
_WERKSTATT["ruestungen"].append((1, 12))
_WERKSTATT["railgun_zellen"].append((1, 12))

# ---- Etage 4 (Lager): offener Ladehof mit Verladerampe, im Norden zwei Hallen (Schluessel, Aussicht),
# im Sueden drei Lager: Pressen und Teleporter, Aufzug zum Rucksack, Ankunft. Treppe hinter der Tuer im Nordwesten.
_LAGER = _aus_zeichen([
    "##############################",
    "#H..##....K.......##..+++....#",
    "#...##......Z.....##....S..*.#",
    "#...T......E......o........*.#",
    "#.h.##..%%....%%..##..%..%.*.#",
    "#####.......A.....##...h.....#",
    "#######t####.#######...#######",
    "#.............Z..............#",
    "#..%%....................%%..#",
    "#....h...11111111....P.......#",
    "#..%%....12222221....h...%%..#",
    "#........12222221..........A.#",
    "#..%%.P..11111111...e....%%..#",
    "#..............h.............#",
    "####t#######t#########.#######",
    "#.......##..S......##...e....#",
    "#.QQQ...##..%..%...##..%..%..#",
    "#....h..oo...E.i...##.e......#",
    "#...W...##..%..%..3##..%..%..#",
    "#.......##..k.S....##......h.#",
    "#A..J...##..h...A..##..A...R.#",
    "##############################",
])
_LAGER["gegner"].append(((12.5, 11.5), "raketer"))

# ---- Etage 5 (Kernwerk): Gluehbecken um den Reaktorkern, Kontrollraum mit Schluessel im Nordwesten,
# Blauschluessel im Nordosten, Waffenlager und Tresor im Sueden, Treppe im Suedosten.
_KERNWERK = _aus_zeichen([
    "##############################",
    "#K...######.h......######.*.u#",
    "#....#####..%....%..#####....#",
    "#..S.o.....e........#####.P..#",
    "#....#####....h.....#####....#",
    "#..h.#####..........#####.+++#",
    "##t##########.##.########t####",
    "##.#####.....A..........#.####",
    "#....###......A.......O.#....#",
    "#....###..~~~~~~~~~~....#.Z..#",
    "#..e.###..~~~~##~~~~....#....#",
    "#...h........i##h.........h..#",
    "#..m.###..~~~~##~~~~....oS...#",
    "#.A..###..~~~~~~~~~~....#.A..#",
    "#....###Y...............#....#",
    "##.#####..h.e......J.h..##T###",
    "##.########.######b#####.....#",
    "#.....3###.s...#..U...##.....#",
    "#..J...###..h..#..J...##..H..#",
    "#......###A....#VA.Fh.##.....#",
    "#R.h...###k...*#......##.....#",
    "##############################",
])
_KERNWERK["gefahren"] = [(x, y, "gluehend") for x, y, _ in _KERNWERK["gefahren"]]
_KERNWERK["gitter"][3][20] = GEHEIM  # Nische oestlich der Nordhalle
for _x in (21, 22):
    _KERNWERK["gitter"][3][_x] = LEER
_KERNWERK["geheim"].append((20, 3))
_KERNWERK["muni"].append((21, 3))
_KERNWERK["ruestungen"].append((22, 3))
_KERNWERK["railgun_zellen"].append((21, 3))

# Fenster ('o') sind 0,4 hohe Zellen: durchschiessen geht, durchlaufen nicht.
_ETAGE7 = _aus_zeichen([
    "##############################",
    "#K......#######....++..#######",
    "#.S...S.#######.%....%.###.AG#",
    "#...~~..o.....o..E.....r.C.h.#",
    "#.h.~~..o..Z..o........###.UN#",
    "#...A...###.###....P...#######",
    "###.#######.###.%.A..%.#######",
    "#...#######.#######.##########",
    "#.#########.#######...h...####",
    "#.###..e..h..e..###.#####.####",
    "#.###.1222221.3.###.##q##.####",
    "#.....1222221..S........Q.Q..#",
    "#.###.1222221.3.#######.####.#",
    "#.###..E....e...#######.####.#",
    "#.########.############.####A#",
    "#.######.....V.########.####.#",
    "#.######.~~~~~.o.....h..####.#",
    "#..h....~~~~~..o..A....e####.#",
    "#.######.~~~...#######T#####.#",
    "#.######.......###H......###J#",
    "#...####.A.k...##########R.hA#",
    "##############################",
])
_ETAGE7["gegner"].append(((9.5, 11.5), "schweber"))
_ETAGE7["extras"].append((9, 10, "seele"))
# Waffen im sicheren Startgang: Nach einem Tod kommt man hier nur mit der Pistole an
_ETAGE7["waffen"] += [(27, 20, "schrot"), (28, 17, "mg")]
_ETAGE7["teleporter"].append(((2, 20), (12, 3), 0.0))

_ETAGE8 = _aus_zeichen([
    "##############################",
    "#...######.....AA...######...#",
    "#.A.#####............#####.A.#",
    "#...####..h...W....h..####...#",
    "#...###...3........3...###...#",
    "#...##......%....%......##...#",
    "#...oo..e............S..oo...#",
    "#.S.##....~~~~..~~~~....##.S.#",
    "#...##....~11111111~....##...#",
    "#.h.##..%.~12222221~.%..##.h.#",
    "#........h.12222221.h........#",
    "#R.........12222221......Y...#",
    "#...##..%.~12222221~.%..##...#",
    "#.J.##....~11111111~....##.h.#",
    "#.S.##....~~~~..~~~~....##.C.#",
    "#...oo..X............F..oo...#",
    "#...##..3...%....%...3..##...#",
    "#...###...h...QQ...h...###...#",
    "#...####......++......####...#",
    "#.A.#####............#####.A.#",
    "#hhk######..AA..AA..######GiJ#",
    "##############################",
])
_ETAGE8["gegner"] += [((15.5, 10.5), "boss"), ((10.5, 5.5), "heiler"), ((20.5, 17.5), "brutschweber"), ((9.5, 17.5), "schwer")]
_ETAGE8["railgun_zellen"].append((2, 1))
_ETAGE8["extras"].append((6, 11, "mega"))
_ETAGE8["waffen"].append((14, 12, "saege"))
_ETAGE8["teleporter"] += [((1, 1), (15, 19), -1.57), ((28, 1), (15, 2), 1.57)]

# Geheimetage (Doom 2: MAP31): Bunker mit Kammern links und rechts des Gangs. Gelber Schluessel in der
# dritten Kammer, Blauschluessel in der fuenften, dahinter die Schatzkammer; Endkampf in der Osthalle.
_BUNKER = _aus_zeichen([
    "##############################",
    "#+.+.*#..J...#.....P#........#",
    "#.....#.%..%.#......#.%....%.#",
    "#..S..#......#......#...C....#",
    "#.....#.S..S.#..K...#........#",
    "#+.s.*#......#......#..1111..#",
    "#.....#.%..%.#.%..%.#..1221..#",
    "#..A..#..h...#......#..1221..#",
    "###t#####t######t####..1221..#",
    "#........e..........#..1111..#",
    "#R..................t........#",
    "#........e..........#...X....#",
    "###t#####t######b####........#",
    "#.....#......#......#.%....%.#",
    "#..S..#.E....#.M..U.#........#",
    "#.....#....E.#......#..~~~~..#",
    "#.%.%.#......#.G..i.#..~~~~..#",
    "#.....#..u...#......#........#",
    "#h.A.k#.J..h.#.J..A.#####T####",
    "######################..h....#",
    "######################+...H.+#",
    "##############################",
])
_BUNKER["gegner"] += [((25.0, 7.0), "spinne"), ((24.5, 13.5), "brutschweber")]

# ---- Episode 2 (Aussenring): drei Karten unter freiem Himmel, per C aus dem Menue
EPISODE2 = 9           # erster Index
EPISODE3 = 21
# erster Index, Index hinter dem letzten, Name, Kuerzel in der Bestenliste
EPISODEN = ((EPISODE2, 20, "AUSSENRING", "A"), (EPISODE3, 30, "GLUTKERN", "G"))
_VORPLATZ = _aus_zeichen([
    "##############################",
    "#......#..........#..........#",
    "#.K.s..#..%....%..#....H.....#",
    "#......#..........#..........#",
    "#..SS..t....e.....#...C..C...#",
    "#......#..........#..........#",
    "###t####..1111....####T#######",
    "#.........1221...............#",
    "#..e......1221.......S.......#",
    "#.........1111...............#",
    "#.%..%.%...........%..%..%...#",
    "#............P...............#",
    "#..A.........................#",
    "#####t#####..~~~~..#####t#####",
    "#.........#..~~~~..#.........#",
    "#.h..m....#........#..E...+..#",
    "#.........o........o......+..#",
    "#....+....#..%..%..#..A...h..#",
    "#....+....t........t.........#",
    "#R........#........#..J...k..#",
    "##############################",
    "##############################",
])
_VORPLATZ["himmel"] = [(1, 7, 28, 12), (11, 13, 18, 19), (8, 1, 17, 5)]
_SCHLUCHT = _aus_zeichen(_mit_ostfluegel([
    "##############################",
    "#....#.........#....#....H...#",
    "#.q..#..e...e..#.J..#........#",
    "#....t.........t....#..X.....#",
    "#.S..#..%...%..#..h.#........#",
    "######.........######T########",
    "#....o....A....o.............#",
    "#.C..#.........#..%..%..%..%.#",
    "#....######t####.............#",
    "#....t......Z................#",
    "#.h..#..........P....111.....#",
    "######..%....%.......121..S..#",
    "#R...t...............111.....#",
    "#....#..........P............#",
    "#.k..#..%....%....%..%..%..%.#",
    "#mAhs#......Z................#",
    "##############t######t#####r##",
    "#......#..........#......#...#",
    "#.K....t..W.......t..S...#.MU#",
    "#...C..#.....~~~..#.....A#.G.#",
    "#.+++..#..+..~~~..#..h...#.J.#",
    "##############################",
], [  # Haeuserblock mit Innenhof
    "##########################",
    "......#..........#.......#",
    "......t..........t....h..#",
    "..%%..#..%%..%%..#..%%...#",
    "......#...S......#.......#",
    "###t######..######...#####",
    "..................Z......#",
    "..%..%..%..%..%..%..%..%.#",
    ".........................#",
    "......333333333..........#",
    "......333333333..A..P....#",
    "......333333333..........#",
    ".........................#",
    "..%..%..%..%..%..%..%..%.#",
    "....e...........e........#",
    "####t########t#####..#####",
    "........#.........#......#",
    "..h..A..#..%...%..#..A...#",
    "........t.........t......#",
    "...C....#..%.s.%..#...I..#",
    "........#.........#......#",
    "##########################",
], 9, 14))
_SCHLUCHT["himmel"] = [(6, 9, 28, 15), (16, 6, 28, 8), (30, 6, 54, 14)]
# Fasslager (nach der Idee von MAP23): ueberall Sprengfaesser, fuer beide Seiten gefaehrlich
_FASSLAGER = _aus_zeichen(_mit_ostfluegel([
    "##############################",
    "#.J.....f.....#.........f...##",
    "#.R...........t..e.......fC.##",
    "#..m....f..S..#.........f...##",
    "#.h.....f.....#..h..........##",
    "#######################tt#####",
    "#.....#..f....f....f.......A.#",
    "#.K...#....P.....E...........#",
    "#.....t..f....f....f.........#",
    "#.A.h.#....P............f..h.#",
    "#.....#..f....f....f.........#",
    "########T#####################",
    "#......f.......f......f......#",
    "#..J..........F......f.h..Z..#",
    "#...............f........X...#",
    "#%..f....%...f....%...f......#",
    "#####t##############t#########",
    "#.....h..#.......##..........#",
    "#..f.f...#.M.G...##..f..I.f..#",
    "#.s...k..#.......##.....H....#",
    "#.A.s....#.......##..f....f..#",
    "##############################",
], [  # Tanklager
    "##########################",
    ".........#...............#",
    "..f...f..#..%%..f..%%..h.#",
    ".........t..%%.....%%....#",
    "..f.S.f..#......C........#",
    ".........#..%%..f..%%....#",
    "####t#####..%%.....%%..f.#",
    "...........f.............#",
    "......e.........P........#",
    "...........f.........f...#",
    "#######t###########t######",
    ".............#...........#",
    "..~~~~..~~~~.#.333..333..#",
    "..~~~~..~~~~.t.333.f333h.#",
    ".............#...........#",
    "..~~~~f.~~~~.#.333..333..#",
    ".A...........#......X....#",
    "####t##########..#########",
    "........#................#",
    "..s.....t..f..f..f..f..A.#",
    "........#..........S.....#",
    "##########################",
], 7, 9))
_FASSLAGER["gitter"][19][9] = GEHEIM
_FASSLAGER["geheim"].append((9, 19))
_FASSLAGER["himmel"] = [(7, 6, 28, 10), (1, 12, 28, 15), (30, 7, 54, 9), (30, 11, 42, 16)]
# Fallenhof (nach der Idee von MAP08): ein Hof, sechs Tueren, hinter jeder eine andere Gemeinheit
_FALLENHOF = _aus_zeichen(_mit_ostfluegel([
    "##############################",
    "#........#..........#........#",
    "#.P..P...#...+..+...#..L.....#",
    "#......P.t..........t.....U..#",
    "#.P..P...#...%..%...#.....I..#",
    "#....M...#..........#........#",
    "##########.S........##########",
    "#.~~~~~~.#...1111...#........#",
    "#.~~~~~~.t...1221...o..S..C..#",
    "#q~~~~~~.#...1221...o........#",
    "#.~~~~~~.#...1111...t...h.i..#",
    "##########........e.##########",
    "#........#..........#........#",
    "#....h...t...%..%...r..J.G.A.#",
    "#....s...#..........#..k.*.*.#",
    "#..Y.....#..........#........#",
    "##########T####t##############",
    "#.......%..##......###########",
    "#.H.MX..I..##.h.A..###########",
    "#.......%..##..R...###########",
    "#..........##......###########",
    "##############################",
], [  # Hinterhof mit Zwinger; hier liegt der gelbe Schluessel
    "##########################",
    ".........#...............#",
    ".........t...............#",
    "..%%.%%..#..333..333..S..#",
    ".........#..333..333.....#",
    "..%%.%%..#...............#",
    ".......A.#...........h...#",
    "####t##########..#########",
    ".........................#",
    ".........................#",
    "..~~~~..~~~~..~~~~..e....#",
    "..~~~~..~~~~..~~~~.......#",
    ".........................#",
    "###t#########t############",
    "...........#.............#",
    "..%...%....#..%%.%%.%%...#",
    "......P....t.............#",
    "..%...%....#..%%.%%.%%.K.#",
    ".........h.#.............#",
    "####t##########..#########",
    "........A.........s......#",
    "##########################",
], 3, 9))
_FALLENHOF["himmel"] = [(10, 1, 19, 15), (30, 8, 54, 12)]
# Kreuzfeuer (nach der Idee von MAP07): erst fallen die Brenner, dann oeffnen sich die Aussenwaende
# und die Spinnen kommen, danach erst der Kern mit dem Ausgang.
_KREUZFEUER = _aus_zeichen([
    "##############################",
    "##############################",
    "##..........................##",
    "##...O..................O...##",
    "##...####################...##",
    "##...#..................#...##",
    "##...#..%............%..#...##",
    "##...#....F........F....#...##",
    "##...#..h............h..#...##",
    "##...#......######......#...##",
    "##.O.#......#H...#......#.O.##",
    "##...#......######......#...##",
    "##...#....h.....M..h....#...##",
    "##...#....F........F....#...##",
    "##...#..%............%..#...##",
    "##...#....%........%....#...##",
    "##...#########tt#########...##",
    "##.A.#####..........#####.A.##",
    "##.h.#####.s.hh.AA..#####.h.##",
    "##########R..m..J..k##########",
    "##############################",
    "##############################",
])
_KREUZFEUER["himmel"] = [(6, 5, 23, 15)]
_KREUZFEUER["tod_oeffnet"] = [
    ("brenner", [(_x, _y) for _x in (5, 24) for _y in range(8, 12)] + [(14, 4), (15, 4)]), ("spinne", [(17, 10)])]
_SENDEMAST = _aus_zeichen([
    "##############################",
    "#....#..................#....#",
    "#.A..t..................t..A.#",
    "#.h..#...%..........%...#..h.#",
    "#....#..................#....#",
    "######.......1111.......######",
    "#............1221............#",
    "#...%....%...1221...%....%...#",
    "#............1111............#",
    "#..F........................L#",
    "#........~~~......~~~........#",
    "#........~~~......~~~........#",
    "#...%....................%...#",
    "#.......%....o..o....%.......#",
    "#..S......................S..#",
    "######..................######",
    "#....#..%..............%#....#",
    "#.J..t..................t..s.#",
    "#.h..########tt##########..i.#",
    "#.A.k#######.h..s.#######..A.#",
    "############RJhAm.############",
    "##############################",
])
_SENDEMAST["gegner"] += [((15.0, 3.5), "boss"), ((9.5, 6.5), "spinne")]
_SENDEMAST["extras"].append((15, 11, "mega"))
_SENDEMAST["himmel"] = [(6, 1, 23, 17), (1, 6, 28, 14)]

# R33: Etagen-Schildaender — Sektor-Name pro Etage (Anzeige "ETAGE X: NAME").
# Geheimetage: ein Flur, zehn Stuben, hinter jeder Tuer steht jemand. Der Schluessel oeffnet den Exerziersaal.
_KASERNE = _aus_zeichen([
    "##############################",
    "#A..#...e#..K#+.+#..*#......##",
    "#...#.S..#.C.#...#.S.#.%..%.##",
    "#.e.#..h.#...#.S.#..k#...D..##",
    "##t###t####t###t###t##......##",
    "#h..................h#.%..%.##",
    "#.%...%...%...%...%..o......##",
    "#.........e.......S..T...L..##",
    "#.%...%...%...%...%..o......##",
    "#+.......+........A..#.%..%.##",
    "##t###t####t###t###t##......##",
    "#...#....#A..#.F.#.S.#.%..%.##",
    "#Js.#.e..#.E.#...#...#......##",
    "#...#..h.#..J#A.h#+Y+###t#####",
    "#...#+..+#+..#...#...#......##",
    "#.h.##########...#####.X....##",
    "#...##########...#####......##",
    "#R.A##########...#####.A..h.##",
    "##############.#.#####....H.##",
    "##############################",
    "##############################",
    "##############################",
])
_KASERNE["gitter"][15][5] = GEHEIM  # unter der zweiten Stube
for _x in (5, 6):
    _KASERNE["gitter"][16][_x] = LEER
_KASERNE["geheim"].append((5, 15))
_KASERNE["waffen"].append((5, 16, "railgun"))
_KASERNE["finster"] = "schluessel"
_KASERNE["extras"].append((20, 7, "visier"))
_KASERNE["extras"].append((6, 16, "seele"))

# ---- Episode 3 (Glutkern): unter dem Turm. Glut statt Saeure ("=" ist gluehend), rotes Gestein.
def _nische(feld, geheim, tasche, *beute):
    feld["gitter"][geheim[1]][geheim[0]], feld["gitter"][tasche[1]][tasche[0]] = GEHEIM, LEER
    feld["geheim"].append(geheim)
    feld["extras"] += [(*tasche, art) for art in beute]
    return feld


# Kistenhafen: Stapel als Deckung und Schuetzenstand; auf drei von ihnen fuehren Stufen.
_KISTENHAFEN = _nische(_aus_zeichen(_mit_ostfluegel([
    "##############################",
    "#............................#",
    "#.333...333...~~~~~~..333..h.#",
    "#.333...332...~~~~~~..333....#",
    "#.333.....1...~~~~~~..333....#",
    "#..h....+.....~~~~~~..+...h..#",
    "#...333...333.......333...33.#",
    "#...333...333.......333.S.33.#",
    "#...333...233.......233...33.#",
    "#.........1.........1........#",
    "#.333...333...333...333......#",
    "#.333.X.333...333.e.333..O...#",
    "#.333...333...333...333......#",
    "#......h............h........#",
    "####T########....########t####",
    "#......#~~~~~...e~~~~~#......#",
    "#..H...#~~~~~....~~~~~#.k..A.#",
    "#......#~~~~~....~~~~~#......#",
    "#..I...#~~~~~....~~~~~#..P...#",
    "########..............########",
    "########.A..R.s..J..h.########",
    "##############################",
], [  # Freihafen: Kai, Lagerhaus und Zollamt mit dem gelben Schluessel
    "##########################",
    "............~~~~~~~~~~~~~#",
    "..333..333..~~~~~~~~~~~~~#",
    "..333..333..~~~~~~~~~~~~~#",
    "............~~~~~~~~~~~~~#",
    ".....e...................#",
    "..333..333...........S..h#",
    "..333..333..333..333.....#",
    "............333..333.....#",
    "###t######...............#",
    ".........####t#####..#####",
    ".........#........#......#",
    "...%%....#..%%.%%.#......#",
    "...%%....t........t...S..#",
    ".........#..%%.%%.#......#",
    "..s..A...#........#..h...#",
    "#####t########t####..#####",
    ".............#...........#",
    "..333...e....t.......P...#",
    "..333........#..%%..%%.K.#",
    ".........A...#...........#",
    "##########################",
], 1, 5, 12)), (22, 20), (23, 20), "bonus_panzer", "mega")
_KISTENHAFEN["gegner"] += [((9.5, 2.5), "schuetze"), ((11.5, 6.5), "leicht")]
_KISTENHAFEN["himmel"] = [(1, 1, 28, 13), (8, 14, 21, 18), (30, 1, 54, 8)]
# Mietskaserne: Zimmer um Zimmer; der Schluessel liegt ganz oben rechts, der Ausgang links am Flur.
_MIETSKASERNE = _nische(_aus_zeichen(_mit_ostfluegel([
    "##############################",
    "#.......#....#......#.....##.#",
    "#..A....t.e..t..S...#..X...###",
    "#.......#....#......t........#",
    "#..%.%..#....#..%...#...%....#",
    "#.......#....#......#........#",
    "####t####....####t#####t######",
    "#............................#",
    "#h.%..e..%.......%...I..%..h.#",
    "#............................#",
    "####T####....#####t####t######",
    "#.......#....#........#......#",
    "#..H....#.%%.#.hV..s..#..S...#",
    "#.......#....#........t......#",
    "#....F..#....#...h....#..A.+.#",
    "#########....#################",
    "#....t..........t............#",
    "#.m..#....e.....#..S.....%...#",
    "#..h.#..........#........%.J.#",
    "#....######tt####............#",
    "######R.A...J.h.########..N.##",
    "##############################",
], [  # Nachbarhaus mit Lichthof
    "##########################",
    "........#.......#........#",
    "..%.....#..%....#..%..%..#",
    "........t.......t........#",
    "..A.....#....S..#.....h..#",
    "........#.......#........#",
    "####t######t######t#######",
    ".........................#",
    ".........................#",
    "..%...e...%......%...S...#",
    ".........................#",
    "###t######....#####t######",
    "........#......#.........#",
    "..%..%..#......#..%..%...#",
    "........t......t.........#",
    "..h.....#......#..D..K...#",
    "........#......#.........#",
    "####t######..#############",
    "...........e.....#.......#",
    ".................t..s.A..#",
    ".................#.......#",
    "##########################",
], 8, 18)), (28, 2), (28, 1), "seele")

# Marktplatz: Buden als Deckung, der Schluessel liegt im Haus im Suedwesten.
_MARKTPLATZ = _nische(_aus_zeichen(_mit_ostfluegel([
    "##############################",
    "#.......#............#.......#",
    "#..H....#..%......%..#..s..h.#",
    "#.......T............t.......#",
    "#.......#............#...e...#",
    "#########..333..333..#########",
    "#.........S..........h.......#",
    "#..%...333...333...333...%...#",
    "#......333...333...333.......#",
    "#....S..................S....#",
    "#......X.....%%.........C....#",
    "#..%...333...%%....333...%...#",
    "#......333..I......333.......#",
    "#..........................C.#",
    "####t######........######t####",
    "#.......###........###.......#",
    "#..P....###..h..A..###....E..#",
    "#..K....###........###..P..m.#",
    "#.......######tt######..A..h.#",
    "##############s.##############",
    "#############R.AJ#############",
    "##############################",
], [  # Ladenstrasse, Klaerbecken und Lagerhalle
    "##########################",
    ".......#..............S..#",
    "..h....#...222...222..A..#",
    "....e..t...222.e.222.....#",
    ".......#.................#",
    "###tt#####..#########tt###",
    ".....S......#..........C.#",
    "...%%...%%..#..~~~~~~~...#",
    "...%%...%%..#..~~~~~~~...#",
    "............t..~~~~~~~...#",
    "......P.....t............#",
    "...%%...%%..#...333......#",
    "...%%...%%..#...333.X.h..#",
    ".......s....#............#",
    "####tt###########..#######",
    ".........#...............#",
    "..%...%..#..333....333.S.#",
    "...e..A..#..333....333...#",
    ".........t......P.....h..#",
    "..%...%..#..333....333...#",
    ".........#.............A.#",
    "##########################",
], 3, 8, 10)), (8, 16), (9, 16), "mega")
_MARKTPLATZ["himmel"] = [(9, 1, 20, 5), (1, 6, 28, 13), (30, 6, 41, 13), (43, 6, 54, 13)]
_KANALISATION = _nische(_aus_zeichen(_mit_ostfluegel([
    "##############################",
    "#.....#..........#...........#",
    "#..H..#..~~~~~~..#..~~~~~..k.#",
    "#.....T..~~~~~~..t..~~~~~....#",
    "#..h..#..~~~~~~..#..~~~~~..A.#",
    "#.....#..........#...........#",
    "#########tt##########tt#######",
    "#............................#",
    "#..~~~~~~~..~~~~~~~..~~~~~~..#",
    "#..~~~~~~~..~~~~~~~..~~~~~~..#",
    "#......e...........S.........#",
    "###t#########..##########t####",
    "#.......#..........#.........#",
    "#..P....#..~~~~~~..#....W....#",
    "#.......#..~~~~~~..#..%...%..#",
    "#..~~~..#..~~~~~~..#.........#",
    "#..~~~..#..........#......h..#",
    "#..X....#....D.....#.........#",
    "#.m..h..#..........#####..####",
    "#####t#########tt#######..####",
    "#....A.....J..R.s.h.A.....####",
    "##############################",
], [  # Klaerwerk; hier liegt der gelbe Schluessel
    "##########################",
    "...........#.............#",
    "..~~~~~~~..#..%..%..%..h.#",
    "..~~~~~~~..t.............#",
    "..~~~~~~~..#..%..%..%....#",
    ".....S.....#......C......#",
    "####tt##########tt########",
    ".........................#",
    "..~~~~~~~~..~~~~~~~~~....#",
    "..~~~~~~~~..~~~~~~~~~..A.#",
    "..A...e..........P.......#",
    "######t#####..####t#######",
    "..........#.....#........#",
    "..~~~~~~..#.....#..~~~...#",
    "..~~~~~~..t..X..t..~~~...#",
    "..~~~~~~..#.....#..~~~.K.#",
    "..........#.....#........#",
    "####t##########t####t#####",
    ".............#...........#",
    "..h...A...s..t...S.....h.#",
    ".............#...........#",
    "##########################",
], 3, 10, 14)), (26, 20), (27, 20), "anzug", "bonus_panzer")
# Bahnhof: Zuege als Deckung zwischen zwei Bahnsteigen.
_BAHNHOF = _nische(_aus_zeichen(_mit_ostfluegel([
    "##############################",
    "#............................#",
    "#..%%%%%%%%..%%%%%%%%..%%%%..#",
    "#..%%%%%%%%..%%%%%%%%..%%%%..#",
    "#......S..............S......#",
    "#1111111111111111111111111111#",
    "#1111111111111111111111111111#",
    "#............................#",
    "#..%%%%%%..%%%%%%%%..%%%%%%..#",
    "#..%%%%%%..%%%%%%%%..%%%%%%..#",
    "#.....C..........E...........#",
    "#1111111111111111111111111111#",
    "#............................#",
    "#####t########..########T#####",
    "#.........#........#.........#",
    "#..%...%..#..%..%..#..H......#",
    "#....K....#....F...#.......s.#",
    "#..I......#........#....V....#",
    "#.A....h..####tt####..h....A.#",
    "##############..##############",
    "###########R.k...J.h##########",
    "##############################",
], [  # Abstellgleise, Gueterschuppen und Waschanlage
    "##########################",
    ".........................#",
    "..%%%%%%%%..%%%%%%%%%%...#",
    "..%%%%%%%%..%%%%%%%%%%...#",
    "....A.....S.......A...C..#",
    "1111111111111111111111111#",
    "1111111111111111111111111#",
    ".....e...................#",
    "####t##########t####..####",
    "...........#.............#",
    "..%%..%%...#..333..333...#",
    "..%%..%%.h.#..333..333.S.#",
    "...........t.............#",
    "..%%..%%...#..333..333...#",
    "..%%..%%...#..333..333.h.#",
    ".....P.....#.............#",
    "#####tt#########t#########",
    "............#............#",
    "..~~~~~~~~..#..%%..%%..s.#",
    "..~~~~~~~~..t..%%..%%....#",
    ".A..........#..A..X......#",
    "##########################",
], 4, 7, 10)), (20, 20), (21, 20), "seele")
_BAHNHOF["himmel"] = [(1, 1, 28, 12), (30, 1, 54, 7)]


def _glut(zeilen, geheim, tasche, *beute):
    feld = _aus_zeichen([z.replace("=", "~") for z in zeilen])
    feld["gefahren"] = [(x, y, "gluehend") for x, y, _ in feld["gefahren"]]
    return _nische(feld, geheim, tasche, *beute)


_GUSSGRABEN = _glut([
    "##############################",
    "#.......#====......====#.....#",
    "#.K...e.#====.%..%.====#.A.H.#",
    "#.......t..............T.....#",
    "#.A...e.#====.%..%.====#.h...#",
    "#.......#====......====#..S..#",
    "###..####====..F...====#######",
    "###..####====......====#..h..#",
    "###..####====.%..%.====#.S.A.#",
    "#.....###====..........t.....#",
    "#.P...t............====#..S..#",
    "#.....###====......====#.m...#",
    "#########====..%...====#######",
    "#########====.e..e.====#.....#",
    "#.....###======..======#.+.+.#",
    "#.A...t................t..J..#",
    "#..h..###======..======#.+.+.#",
    "#.....###======..======#######",
    "########.A....J......A.#######",
    "########......s.....h..#######",
    "########..h..R....A..h.#######",
    "##############################",
], (5, 7), (6, 7), "seele")
_SCHLACKEFELD = _glut(_mit_ostfluegel([
    "##############################",
    "#......................#...H.#",
    "#.%..........%%........#.....#",
    "#......====......====..###T###",
    "#.h....====..22..====..D..h..#",
    "#......====.1221.====........#",
    "#...........1221.............#",
    "#.%..L.......11..........%...#",
    "#............................#",
    "####t#####..======..#####t####",
    "#........#..======..#........#",
    "#.h..P...#..==..==..#...P..A.#",
    "#....s...#..======..#..k.....#",
    "#.A......#..======..#......h.#",
    "####t#####..........#####t####",
    "#............E..E............#",
    "#.F..%....%........%....%..h.#",
    "#...........+....+...........#",
    "############tt################",
    "######......h.A...h...########",
    "######R.+.s..m..A.J..h########",
    "##############################",
], [  # Halden hinter dem Zaun
    "##########################",
    ".........................#",
    "..====.............====..#",
    "..====....111111...====..#",
    "..====....122221...====..#",
    "..........122221.........#",
    "..........111111......h..#",
    ".........................#",
    ".....%......S.......%....#",
    ".........................#",
    "####t#########t####..#####",
    "...........#.............#",
    "...........#...====......#",
    "..%..A.....t...====....K.#",
    "...........#...====......#",
    ".........P.#.............#",
    "#######t######t###########",
    "..............#..........#",
    "..====..====..t....h.....#",
    "..====..====..#..A....s..#",
    "..............#..........#",
    "##########################",
], 7, 12, 15), (22, 20), (23, 20), "unverwundbar")
_SCHLACKEFELD["himmel"] = [(1, 1, 28, 8), (10, 9, 19, 14), (1, 15, 28, 17), (30, 1, 54, 9)]
_SCHMIEDE = _glut(_mit_ostfluegel([
    "##############################",
    "#.......#.........#..........#",
    "#....V..t..QQQQQ..t...S..S...#",
    "#.......#.........#..........#",
    "#.......#.%.....%.#..%....%..#",
    "#.......#....E....#..........#",
    "####t######.....########tt####",
    "#.....#...#.....#............#",
    "#..h..#.q.#QQQQQ#..====...C..#",
    "#.....t...#.....#..====..%...#",
    "#..Z..#...#.....#............#",
    "#.....##t##.....###r#####t####",
    "#..h......%....%..#.N.#......#",
    "#..............e..#.*.#.X....#",
    "#.%.......h.......#.M.#...h..#",
    "#.................#####......#",
    "####T####..A..###########t####",
    "#.......#.....###....#.......#",
    "#..A....#.s..J###.F..t....E..#",
    "#..H..h.#J.R.h###....#..A....#",
    "#.......#########.h..#.......#",
    "##############################",
], [  # Erzlager und Kuehlbecken
    "##########################",
    ".........#...............#",
    "..%%.%%..t..====..====...#",
    ".........#..====..====...#",
    "..%%.%%..#..====..====.h.#",
    "......S..#...............#",
    "####t########t############",
    ".........................#",
    ".........................#",
    "..333..333..333..333.....#",
    "..333..333..333..333..I..#",
    ".........................#",
    "####t######...############",
    ".........#...............#",
    ".........#..===..===.....#",
    ".........t..===..===.....#",
    "..h.A....#............C..#",
    "#####t#######t####t#######",
    "...........#...#.........#",
    "..%..%..s..#.A.#.......K.#",
    "...........#...#.........#",
    "##########################",
], 8, 14), (16, 19), (15, 19), "bonus_panzer")
_SCHMIEDE["gitter"][18][15] = GEHEIMAUSGANG
# Kettenwerk: eine Spirale. Die Ausgangstuer liegt auf halbem Weg, der Schluessel dahinter im Kern.
_KETTENWERK = _glut([
    "##############################",
    "#R.sJ.A......e..............h#",
    "#....%....%......%....%...e..#",
    "#..########################..#",
    "#..#.h..%.............%.h.#..#",
    "####....====..S..====.....#..#",
    "#..#....====.....====.....#..#",
    "#..#..##################..#..#",
    "#.At..#.A.#............#..#..#",
    "#..#..#...#.........X..#..#.%#",
    "#..#..T.H.#..==....==..t..#..#",
    "#P.#..#...#..==.KJ.==..#..#P.#",
    "#..#.P#.h.#...........##P.#..#",
    "#..#..#...#..I........##..#..#",
    "#..#..##################..#..#",
    "#..#....====.....====.....#..#",
    "#..#....====..F..====.....#..#",
    "#..#.m..%.............%.k.#..#",
    "#..########################..#",
    "#....%....%......%....%......#",
    "#.h.......Z.......C........A.#",
    "##############################",
], (21, 13), (22, 13), "seele")
# Knochenhof: kein Schluessel. Das Tor im Norden faellt, wenn beide Ritter liegen.
_KNOCHENHOF = _glut(_mit_ostfluegel([
    "##############################",
    "#.........#...H....#.........#",
    "#.A..I....#........#....S..h.#",
    "#.........#..%..%..#.........#",
    "#...====..#........#..====...#",
    "#...====..#...XX...#..====...#",
    "#...====..#........#..====...#",
    "#.........##########.........#",
    "#............................#",
    "#..%......1111111111......%..#",
    "#.........1222222221.........#",
    "#....O....1222222221...S.....#",
    "#.........1222222221.........#",
    "#..%......1111111111......%..#",
    "#............................#",
    "#.F..................P....h..#",
    "#.....====..........====.....#",
    "#.h...====..........====...A.#",
    "##############tt##############",
    "###########.s..+..h###########",
    "###########R.A..J.m###########",
    "##############################",
], [  # Beinhaus: hier wartet der zweite Ritter
    "##########################",
    ".........#...............#",
    "..%.%.%..t..====..====...#",
    "......S..#..====..====...#",
    "..%.%.%..#..====..====.h.#",
    ".........#...............#",
    "####t#########t###########",
    ".........................#",
    ".........................#",
    "..333...333...333...333..#",
    "..333...333...333...333..#",
    ".............e...........#",
    "..333...333...333...333..#",
    "..333...333...333...333..#",
    ".........................#",
    "#####t########t####..#####",
    "..........#..............#",
    "..====....#..1111111.....#",
    "..====.A..t..1222221..I..#",
    "..====....#..1111111.....#",
    "..........#............h.#",
    "##########################",
], 8, 14), (10, 19), (9, 19), "unsichtbar")
_KNOCHENHOF["extras"].append((14, 11, "seele"))  # als Zeichen laege sie in einem Loch im Podest
_KNOCHENHOF["himmel"] = [(1, 1, 9, 17), (20, 1, 28, 17), (10, 8, 19, 17), (30, 7, 54, 14)]
_KNOCHENHOF["tod_oeffnet"] = [("ritter", [(10, 2), (19, 2)])]
# Geheimetage: nichts als Beisser zwischen Saeulen, dazu ein Berserker. Die Faust reicht.
_BEISSERGRUBE = _glut([
    "##############################",
    "#.........P.................K#",
    "#.%%..%%..%%..%%..%%..%%..h..#",
    "#.%%..%%..%%..%%..%%..%%.....#",
    "#...............P.......P....#",
    "#............................#",
    "#.%%..%%..====..%%..%%..%%...#",
    "#.%%..%%..====..%%..%%..%%...#",
    "#...h.........P..............#",
    "#.+......................+...#",
    "#.%%..%%..%%..%%..====..%%...#",
    "#.%%..%%..%%..%%..====..%%...#",
    "#.................P.......h..#",
    "#............................#",
    "#.%%..%%..%%..%%..%%..%%..*..#",
    "#.%%..%%..%%..%%..%%..%%.....#",
    "#.....................P......#",
    "####t####################T####",
    "#.A.s.###############........#",
    "#R.Nh.###############..H..A..#",
    "#.J.Ah###############.I......#",
    "##############################",
], (6, 19), (7, 19), "mega")
_BEISSERGRUBE["finster"] = "immer"
_BEISSERGRUBE["gitter"][19][8] = GEHEIMAUSGANG
# Wie Karte 32 in Doom 2: nur aus der Geheimetage zu erreichen, viel Beute, schwere Bewachung.
_TROPHAEENHALLE = _glut([
    "##############################",
    "#############..H.#############",
    "#############....#############",
    "#############tt###############",
    "#............................#",
    "#..%%....%%........%%....%%..#",
    "#..%%....%%........%%....%%..#",
    "#.......L............L.......#",
    "#..====................====..#",
    "#..====................====..#",
    "#............................#",
    "#..%%....%%........%%....%%..#",
    "#..%%....%%........%%....%%..#",
    "#.h.....................h..A.#",
    "#......I.....X......I........#",
    "#..====................====..#",
    "#..====................====..#",
    "#............................#",
    "#############tt###############",
    "#..*.*.*.t........t.+.+.+.+..#",
    "#.g.i.A..#R.JshNh.#..h..A..k.#",
    "##############################",
], (17, 1), (18, 1), "unverwundbar")
# Glutsee: der Schluessel liegt auf der Insel, zwei Bruecken fuehren hinueber.
_GLUTSEE = _glut(_mit_ostfluegel([
    "##############################",
    "#......#..............#......#",
    "#..H...#.%....X.....%.#..k...#",
    "#......#..............t..A...#",
    "#......#..............#......#",
    "###T####..............########",
    "#............................#",
    "#..%...====......====...%....#",
    "#..==========..============..#",
    "#..==========..============..#",
    "#..====..........=====.......#",
    "#..====.....h.+..=====..e....#",
    "#..====..........=====.......#",
    "#..==========..============..#",
    "#..==========..============..#",
    "#............................#",
    "#..%..S......E.....S....%..h.#",
    "#............................#",
    "####t##########tt#########t###",
    "#......####....s...####......#",
    "#.s..A.####R.h..J..####..m.h.#",
    "##############################",
], [  # Basaltinseln; hier liegt der gelbe Schluessel
    "##########################",
    ".........#...............#",
    "..%...%..t...====.====...#",
    "....S....#...====.====...#",
    "..%...%..#........E......#",
    ".........#...====.====.h.#",
    "####t#####...====.====...#",
    ".........................#",
    "..=====..=====..=====....#",
    "..=====..=====..=====.C..#",
    "....e....................#",
    "..=====..=====..=====....#",
    ".........................#",
    "..=====..=====..=====....#",
    ".............O...........#",
    "######t#########t#########",
    "...........#.............#",
    "...........t...333.333...#",
    "..h..A..s..#...333.333.K.#",
    "...........#.......P.....#",
    "...........#.............#",
    "##########################",
], 12, 17), (7, 20), (8, 20), "mega")
_GLUTSEE["himmel"] = [(1, 6, 28, 17), (8, 1, 21, 5), (30, 7, 54, 14)]
# Zitadelle: eine Festung mitten im Hof, der Ausgang nur von aussen mit Schluessel.
_ZITADELLE = _glut(_mit_ostfluegel([
    "##############################",
    "#h............J.............h#",
    "#..e......%........%......e..#",
    "#....====............====....#",
    "#....====............====..h.#",
    "#.......##############.......#",
    "#.......#......#.....#.......#",
    "#..%....#..V...t..K..#....%..#",
    "#.......#......#.....#.......#",
    "#.......###t##########.......#",
    "#.S.....#........#...#.......#",
    "#.......t........#.H.#....W..#",
    "#.......#..%..%..#...T.......#",
    "#.......#...I....#...#.......#",
    "#..h....##############....h..#",
    "#....====............====....#",
    "#....====....F.......====....#",
    "#............................#",
    "#..%..h...%........%......%..#",
    "########t###########t#########",
    "#R.J.h..s..####...k.A.+..h...#",
    "##############################",
], [  # Vorburg: Glutgraeben, Wachstuben und Ruestkammer
    "##########################",
    ".........#...............#",
    "...====..#..%...%...%..S.#",
    "...====..t...............#",
    ".e.====..#..%...%...%....#",
    ".........#............h..#",
    "######t#####t####t########",
    ".......................s.#",
    "...====.....====.....==..#",
    "...====..I..====..C..==..#",
    ".........................#",
    "...====.....====.....==..#",
    "...====.....====.....==..#",
    "..........E..............#",
    "####t######..#####t#######",
    "........#.....#..........#",
    "..333...#.....#..333.....#",
    "..333...t..D..t..333..X..#",
    "......A.#.....#.......h..#",
    "..333...#..A..#..333.....#",
    "........#.....#........A.#",
    "##########################",
], 2, 10, 15), (14, 20), (13, 20), "seele")
_ZITADELLE["himmel"] = [(1, 1, 28, 4), (1, 5, 7, 14), (22, 5, 28, 14), (1, 15, 28, 18), (30, 1, 37, 5), (30, 7, 54, 13)]
_FINSTERWERK = _glut(_mit_ostfluegel([
    "##############################",
    "#......#........#............#",
    "#..H...#..QQQ...t.....S......#",
    "#......#........#..%....%....#",
    "#..h...#..%.....#............#",
    "###T######tt#####....====....#",
    "#........%........#..====..h.#",
    "#.................t..====....#",
    "#..====....====...#....P.....#",
    "#..====....====...#..........#",
    "#..====....====...#####t######",
    "#........E........#....h.....#",
    "#....%.........%..t...%..%...#",
    "##t#####..#########...E......#",
    "#......#..#.....###..........#",
    "#..X...#..t.....###..%..%....#",
    "#......#..#...V.###.......A..#",
    "#..A.s.#..#.....###..........#",
    "########..##################.#",
    "#..s.h..A....h.........h.....#",
    "#R..J.h.....e......Z.....m.h.#",
    "##############################",
], [  # Stollen und Pumpenhalle
    "##########################",
    ".......#.........#.......#",
    "..%....#..%...%..#...h...#",
    ".......t.........t.......#",
    "..A....#....S....#..%..%.#",
    ".......#.........#.......#",
    "###t#######t########t#####",
    ".........................#",
    "......e..................#",
    "..====...====...====.....#",
    "..====...====...====..P..#",
    ".........................#",
    "####t#######..######t#####",
    ".........#.......#.......#",
    ".........#..%.%..#.......#",
    ".........t.......t.......#",
    "..%..%...#..%.%..#..%.%..#",
    ".....h...#.......#.....K.#",
    "####t#####t####t##########",
    "..............#..........#",
    "...A......s...t....h.....#",
    "##########################",
], 7, 15), (16, 16), (17, 16), "visier", "bonus_panzer")
_FINSTERWERK["finster"] = "immer"
_HOCHOFEN = _glut([
    "##############################",
    "############......############",
    "############......############",
    "############......############",
    "############......############",
    "#....####################....#",
    "#....#..................#....#",
    "#.A..t..%..F......F..%..t..A.#",
    "#.h..#.L..............L.#..h.#",
    "#....#....====..====....#....#",
    "######....====..====....######",
    "#............................#",
    "#.........====..====.........#",
    "#..%......====..====......%..#",
    "#............................#",
    "#........%.######.%..........#",
    "######..................######",
    "#....#..%..........%....#....#",
    "#.J..t...h..........h...t..s.#",
    "#.i..########tt##########..k.#",
    "#.A.h#######R.sJAh#######M.A.#",
    "##############################",
], (2, 5), (2, 4), "mega")
_HOCHOFEN["gegner"].append(((15.0, 2.5), "mutter"))
_HOCHOFEN["himmel"] = [(6, 6, 23, 18)]
_HOCHOFEN["tod_oeffnet"] = [("baron", [(_x, 5) for _x in range(12, 18)])]

NAMEN = [
    "LANDUNGSHALLE",     # Etage 1
    "MASCHINENRAUM",     # Etage 2
    "WERKSTATT-SEKTOR",  # Etage 3 (Werkstatt-Karte)
    "LAGER-SEKTOR",      # Etage 4 (Lager-Karte)
    "KERNWERK-SEKTOR",   # Etage 5 (Kernwerk-Karte)
    "ROTSTICH-ARENA",    # Etage 6 (Mini-Boss-Arena, Rotstich-Theme)
    "ABSTURZSEKTOR",     # Etage 7 (NG+)
    "TURMKRONE",         # Etage 8 (NG+, Endboss)
    "VERGESSENER BUNKER",  # Geheimetage
    "VORPLATZ", "STRASSENSCHLUCHT", "FASSLAGER", "FALLENHOF", "KREUZFEUER", "KISTENHAFEN", "MIETSKASERNE", "MARKTPLATZ", "KANALISATION", "BAHNHOF", "SENDEMAST",  # Episode 2
    "ALTE KASERNE",      # Geheimetage der Episode 2
    "GUSSGRABEN", "SCHLACKEFELD", "SCHMIEDE", "KETTENWERK", "KNOCHENHOF", "GLUTSEE", "ZITADELLE", "FINSTERWERK", "HOCHOFEN",  # Episode 3
    "BEISSERGRUBE", "TROPHÄENHALLE",      # Geheimetage der Episode 3
]

KARTEN = [_ETAGE1, _ETAGE2, _WERKSTATT, _LAGER, _KERNWERK, _ETAGE3, _ETAGE7, _ETAGE8, _BUNKER,
          _VORPLATZ, _SCHLUCHT, _FASSLAGER, _FALLENHOF, _KREUZFEUER, _KISTENHAFEN, _MIETSKASERNE, _MARKTPLATZ, _KANALISATION, _BAHNHOF, _SENDEMAST, _KASERNE,
          _GUSSGRABEN, _SCHLACKEFELD, _SCHMIEDE, _KETTENWERK, _KNOCHENHOF, _GLUTSEE, _ZITADELLE, _FINSTERWERK, _HOCHOFEN,
          _BEISSERGRUBE, _TROPHAEENHALLE]
for _i, _f in enumerate(KARTEN):
    _f["ankunft"] = ANKUNFT[_i]

# ---- R31: Etagen-Themen (Farbschema + ambiente Deko pro Etage) ----
# Datenquelle fuer atmosphaere (Nebel-Farbton/Bildtoenung) und die R24-Deko-
# Lichter (engine._deko_farbe). 8 Einträge — Etage 7/8 (NG+) erhalten ein
# eigenes Violett/Stahl-Theme, statt (bisher via % 6) auf die Farben von
# Etage 1/2 zurueckzufallen. Zonen: 1-2 Industriegruen, 3-4 Werkstattorange,
# 5-6 Boss-Arena-Rotstich, 7-8 NG+ Violett/Stahl. "deko.kristall" ist die
# Glow-Farbe der Kristalle (additiv); Fackeln bleiben immer feuerorange.
# Nebel/Toenung der Boss-Etagen (Indizes 4/5) sind die Originalwerte aus
# Schritt 17 (Rotstich) — unverändert gelassen (Regression-Anker in Tests).
THEMEN = [
    {"name": "industriegruen",     "nebel": (12, 15, 12), "tonung": (246, 255, 246),
     "deko": {"fackel": (255, 168, 74), "kristall": (110, 235, 150)}},
    {"name": "industriegruen",     "nebel": (12, 14, 13), "tonung": (243, 253, 244),
     "deko": {"fackel": (255, 168, 74), "kristall": (110, 235, 150)}},
    {"name": "werkstattorange",    "nebel": (17, 13, 8),  "tonung": (255, 243, 224),
     "deko": {"fackel": (255, 168, 74), "kristall": (255, 175, 85)}},
    {"name": "werkstattorange",    "nebel": (18, 14, 9),  "tonung": (255, 240, 220),
     "deko": {"fackel": (255, 168, 74), "kristall": (255, 175, 85)}},
    {"name": "bossarena_rotstich", "nebel": (18, 11, 8),  "tonung": (255, 238, 227),
     "deko": {"fackel": (255, 168, 74), "kristall": (255, 115, 90)}},
    {"name": "bossarena_rotstich", "nebel": (17, 9, 8),   "tonung": (250, 225, 219),
     "deko": {"fackel": (255, 168, 74), "kristall": (255, 115, 90)}},
    {"name": "ng_violett",         "nebel": (15, 11, 18), "tonung": (247, 242, 255),
     "deko": {"fackel": (255, 168, 74), "kristall": (190, 130, 255)}},
    {"name": "ng_stahl",           "nebel": (12, 13, 17), "tonung": (242, 244, 252),
     "deko": {"fackel": (255, 168, 74), "kristall": (145, 180, 235)}},
]


def oberhalb(etage):
    """Etage, von der aus man in die Geheimetage(n) abgestiegen ist; sonst etage selbst."""
    while etage in GEHEIM_VON:
        etage = GEHEIM_VON[etage]
    return etage


@cache  # wird beim Zeichnen je Wandspalte gefragt
def episode(etage):
    """Eintrag aus EPISODEN; None im Turm. Geheimetagen gehoeren zur Episode ihres Eingangs."""
    etage = oberhalb(etage)
    return next((e for e in EPISODEN if e[0] <= etage < e[1]), None)


def etagen_titel(etage):
    """Anzeige eines Etagen-Index: die Geheimetage und Episode 2 zaehlen nicht im Turm mit."""
    if etage in GEHEIM_VON:
        return "GEHEIMETAGE"
    if episode(etage):
        return f"{episode(etage)[2]} {etage - episode(etage)[0] + 1}"
    return f"ETAGE {etage + 1}"


GLUT = {"name": "glutkern", "nebel": (34, 9, 4), "tonung": (255, 214, 192),
        "deko": {"fackel": (255, 168, 74), "kristall": (255, 90, 50)}}


def thema(etage):
    """R31: Theme-Daten eines Etagen-Index (0-basiert, % 8 — Etage 7/8 haben ein
    eigenes NG+-Theme). Deterministisch, keine Seiteneffekte."""
    return GLUT if etage >= EPISODE3 else THEMEN[etage % len(THEMEN)]


# ---- R32: Boss-Rush-Arena (Bonusrunde nach dem NG+-Sieg auf Etage 8) ----
# Offener Saal mit Randmauer + vier Pfeilern und festen Pickups. KEIN
# Gegner-Setup (Tueren/Treppen/Schluessel) — der Boss-Rush spawnt seine Bosse
# selbst (Reihenfolge fix, KEIN RNG). Wird von spiel._boss_rush_starten als
# Spiel-Kopie ueber das aktive Gitter gelegt (Muster _ng_weg_oeffnen: dieses
# Modul bleibt unangetastet, ein Neustart laedt die Original-Karten).
def _baue_arena_rush():
    g = [[WAND] * KARTE_BREITE for _ in range(KARTE_HOEHE)]
    for y in range(2, KARTE_HOEHE - 2):
        for x in range(2, SCHMAL - 2):
            g[y][x] = LEER
    # Vier symmetrische Pfeiler als Deckung
    for (px, py) in ((8, 7), (SCHMAL - 9, 7),
                     (8, KARTE_HOEHE - 8), (SCHMAL - 9, KARTE_HOEHE - 8)):
        g[py][px] = RAMMEN
    return g


ARENA_RUSH = {
    "gitter": _baue_arena_rush(),
    "start": (SCHMAL // 2, KARTE_HOEHE - 4),  # Spieler-Einstieg sueedlich
    "boss_spawn": (SCHMAL // 2, 4),           # fixer Boss-Spawn noerdlich
    "items": [  # feste Pickups (x, y, Item-Art) — Determinismus wie alle Karten
        (SCHMAL // 2, KARTE_HOEHE - 6, "waffe_saege"),  # Notausgang ohne Munition
        (4, 4, "heil"), (SCHMAL - 5, 4, "heil"),        # Heilpacks nahe am Spawn
        (4, KARTE_HOEHE - 5, "muni_z"), (SCHMAL - 5, KARTE_HOEHE - 5, "muni_z"),
        (4, 10, "muni_p"), (SCHMAL - 5, 10, "muni_r"),  # Plasma-/Railgun-Nachschub
    ],
}


# ---- Step 16: Props-Platzierung; welche davon fest sind, entscheidet spiel._deko_aufstellen
_PROPS_CACHE = {}


def props(etage):
    """Deko-Props pro Etage: deterministisch pro Zelle (gleicher Hash-Stil wie das
    Deko-Gitter im Renderer) auf freien Zellen, Daehe ~8 % der freien Zellen.
    Ausgenommen: Item-Zellen, Start-/Ankunftszona, Zellen + Nachbarn von Tueren und
    Treppen-Portalen (Lesbarkeit der Marker) sowie die Start-/Ankunftsnachbarn.
    Rueckgabe: [(welt_x, welt_y, art), ...] mit Zellmittelpunkten; Welt-Koordinaten
    haengen NICHT am live Gitter (geoeffnete Tueren aendern die Props nicht)."""
    cached = _PROPS_CACHE.get(etage)
    if cached is not None:
        return cached
    f = KARTEN[etage]
    g = f["gitter"]
    ausgen = set(f["schluessel_p"]) | set(f["heile"]) | set(f["muni"]) | set(f["ruestungen"]) | {p[:2] for p in f["waffen"]}
    fuer_start = [tuple(f["ankunft"])]
    if f["start"] is not None:  # nur Etage 0 hat eine Startzelle (Rest per Treppe erreicht)
        fuer_start.append(tuple(f["start"]))
    for (sx, sy) in fuer_start:  # Start-/Ankunftszona frei halten (3x3)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                ausgen.add((sx + dx, sy + dy))
    for y in range(KARTE_HOEHE):  # Tueren/Portale + 3x3-Umfeld ausnehmen
        for x in range(KARTE_BREITE):
            if g[y][x] in (TUER, HOCH, RUNTER):
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        ausgen.add((x + dx, y + dy))
    if etage >= EPISODE2:  # im Turm haengen die Plaetze der Sprengfaesser an den Props, dort bleibt alles
        ausgen |= {(x, y) for x, y, _ in f["extras"]}
        ausgen |= {(x + dx, y + dy) for (x, y), _ in f["schalter"] for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))}
    result = []
    for y in range(KARTE_HOEHE):
        for x in range(KARTE_BREITE):
            if g[y][x] != LEER or (x, y) in ausgen:
                continue
            h = (x * 73 + y * 151 + etage * 397) % 100
            if h >= 8:
                continue
            a = (x * 31 + y * 57 + etage * 113) % 100  # Art-Mischung (zweiter Hash)
            art = "kiste" if a < 38 else ("fass" if a < 66 else ("schutt" if a < 88 else "trommel"))
            if art == "schutt" and a >= 71:  # Schlachthaus statt Baustelle; am Haken haengt nur, wer eine Decke hat
                offen = any(x0 <= x <= x1 and y0 <= y <= y1 for x0, y0, x1, y1 in f["himmel"])
                art = "schaedel" if a < 76 else "haken" if a < 83 and not offen else "pfahl"
            result.append((x + 0.5, y + 0.5, art))
    _PROPS_CACHE[etage] = result
    return result


def bfs_pfad(gitter, start, ziel, durch_tueren=True, portale=True, vermeide=frozenset()):
    """Kuerzester Pfad (Liste von Zellen) von start nach ziel; None wenn unerreichbar.
    Tueren zaehlen als begehbar (durch_tueren). Portale (Treppen) nur wenn portale=True —
    sonst wird ein Pfad um die Treppe herum gesucht (sonst wuerde der Autopilot
    versehentlich eine Etage wechseln, wenn ein Portal auf dem Kuerzestweg liegt).
    Zellen in 'vermeide' werden nie betreten (auch nicht als Portal) — fuer Pfade
    zum Treppen-Ziel, bei denen andere Portale auf dem Weg liegen."""
    sx, sy = start
    if gitter[sy][sx] in SOLID:
        return None
    q = deque([(sx, sy)])
    parent = {start: None}
    hoehen = getattr(gitter, "hoehen", None)
    breite, hoch = len(gitter[0]), len(gitter)
    while q:
        x, y = q.popleft()
        if (x, y) == ziel:
            pfad = []
            while parent[(x, y)] is not None:
                pfad.append((x, y))
                x, y = parent[(x, y)]
            return pfad[::-1]
        for z in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            nx, ny = z
            if z not in parent and 0 <= nx < breite and 0 <= ny < hoch and z not in vermeide:
                zelle = gitter[ny][nx]
                if zelle in SOLID and not (zelle == TUER_FREI or (durch_tueren and zelle == TUER) or (portale and zelle in (HOCH, RUNTER))):
                    continue
                if hoehen and hoehen.get(z, 0.0) - hoehen.get((x, y), 0.0) > STUFE_MAX:
                    continue  # zu hoch zum Hinaufsteigen; herunterfallen geht immer
                parent[z] = (x, y)
                q.append(z)
    return None


def umgehbar(gitter, faesser, neu):
    """Bleiben alle Nachbarfelder der neuen Faesser auf kurzem Weg verbunden? Faesser sind fest und duerfen nichts zustellen."""
    def offen(x, y):
        return 0 <= x < len(gitter[0]) and 0 <= y < len(gitter) and (x, y) not in fest \
            and (gitter[y][x] not in SOLID or gitter[y][x] in (TUER, TUER_FREI, GEHEIM, HOCH, RUNTER, GEHEIMAUSGANG, *FARBTUER))
    fest = set(faesser) | set(neu)
    kreuz = ((1, 0), (-1, 0), (0, 1), (0, -1))
    rand = {(x + a, y + b) for x, y in neu for a, b in kreuz if offen(x + a, y + b)}
    if not rand:
        return False
    hoehen = getattr(gitter, "hoehen", None) or {}
    seen = {min(rand)}
    q = list(seen)
    while q:
        x, y = q.pop()
        for z in ((x + a, y + b) for a, b in kreuz):
            if z not in seen and offen(*z) and min(max(abs(z[0] - u), abs(z[1] - v)) for u, v in neu) <= 1 \
                    and abs(hoehen.get(z, 0.0) - hoehen.get((x, y), 0.0)) <= STUFE_MAX:
                seen.add(z)
                q.append(z)
    return rand <= seen


HALLEN = ((40, 1.3), (90, 1.5), (160, 1.75), (9999, 2.0))  # bis zu so vielen Zellen: Deckenhoehe; ueber 2 fehlt Wandtextur


HIMMEL_HOCH = 1.9  # Zellen unter freiem Himmel; keine Halle ist genau so hoch


def _hallenhoehen(zellen):
    """Doom 2: Je groesser der zusammenhaengende Raum, desto hoeher die Decke."""
    offen, hoehen = set(zellen), {}
    while offen:
        halle, rand = set(), [offen.pop()]
        while rand:
            x, y = rand.pop()
            halle.add((x, y))
            for z in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if z in offen:
                    offen.remove(z)
                    rand.append(z)
        hoehen.update(dict.fromkeys(halle, next(h for n, h in HALLEN if len(halle) <= n)))
    return hoehen


@cache
def hallen(etage):
    """Deckenhoehe aller Hallen (was in einem freien Feld von 5 x 5 Zellen unter Dach liegt) und offenen Zellen."""
    f = KARTEN[etage]
    offen = {(x, y) for y, zeile in enumerate(f["gitter"]) for x, z in enumerate(zeile) if z not in SOLID
             and not any(x0 <= x <= x1 and y0 <= y <= y1 for x0, y0, x1, y1 in f["himmel"])}
    offen -= {tuple(z[:2]) for z in f["quetscher"]}
    feld = [(i, j) for i in range(5) for j in range(5)]
    himmel = {(x, y): HIMMEL_HOCH for x0, y0, x1, y1 in f["himmel"] for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)
              if f["gitter"][y][x] not in SOLID}
    return himmel | _hallenhoehen({(x + i, y + j) for x, y in offen if all((x + i, y + j) in offen for i, j in feld) for i, j in feld})


@cache
def raeume(etage):
    """Raumnummer jeder Zelle, Waende eingeschlossen (die gehoeren zum naechsten Raum). Tueren, schmale Durchgaenge
    und der Wechsel zwischen Dach und Himmel trennen Raeume; Winkel unter 6 Zellen zaehlen nicht als eigener Raum."""
    f = KARTEN[etage]
    g, kreuz = f["gitter"], ((1, 0), (-1, 0), (0, 1), (0, -1))
    himmel = {z for z, h in hallen(etage).items() if h == HIMMEL_HOCH}
    offen = {(x, y) for y in range(1, KARTE_HOEHE - 1) for x in range(1, KARTE_BREITE - 1) if g[y][x] not in SOLID
             and not (g[y][x - 1] in SOLID and g[y][x + 1] in SOLID or g[y - 1][x] in SOLID and g[y + 1][x] in SOLID)}
    nummer, anzahl = {}, 0
    for start in sorted(offen):
        if start in nummer:
            continue
        raum, rand = {start}, [start]
        while rand:
            x, y = rand.pop()
            for z in ((x + a, y + b) for a, b in kreuz):
                if z in offen and z not in raum and (z in himmel) == (start in himmel):
                    raum.add(z)
                    rand.append(z)
        nummer.update(dict.fromkeys(raum, anzahl if len(raum) >= 6 else -1))
        anzahl += len(raum) >= 6
    nummer = {z: n for z, n in nummer.items() if n >= 0}
    rand = deque(sorted(nummer))
    while rand:
        x, y = rand.popleft()
        for z in ((x + a, y + b) for a, b in kreuz):
            if z not in nummer and 0 <= z[0] < KARTE_BREITE and 0 <= z[1] < KARTE_HOEHE:
                nummer[z] = nummer[x, y]
                rand.append(z)
    return nummer


def linie_frei(gitter, a, b):
    """Sichtlinie: ist die Strecke a->b (Weltkoordinaten) frei von soliden Zellen? (Auch Tueren/Portale blocken.)"""
    ax, ay = a
    bx, by = b
    steps = int(max(abs(bx - ax), abs(by - ay)) * 4) + 1
    hz = getattr(gitter, "hoehen", None)
    if hz:  # Augenhoehe an beiden Enden: Kanten dazwischen geben Deckung
        za, zb = hz.get((int(ax), int(ay)), 0.0) + 0.5, hz.get((int(bx), int(by)), 0.0) + 0.5
        # Von Hochstaenden aus verdeckt auch die Wand ueber niedrigeren Nachbarraeumen
        decke = hallen(gitter.etage) if max(za, zb) > 1.2 and gitter.etage is not None else None
    for i in range(steps + 1):
        t = i / steps
        x, y = ax + (bx - ax) * t, ay + (by - ay) * t
        if gitter[int(y)][int(x)] in SOLID or (hz and hz.get((int(x), int(y)), 0.0) > za + (zb - za) * t):
            return False
        if hz and decke and za + (zb - za) * t > decke.get((int(x), int(y)), 1.0):
            return False
    return True


# R29: Tuermern erst hier platzieren — linie_frei (Sichtlinie) wird erst weiter
# oben definiert. Nur Etagen 4-8 (Indizes 3-7). _ETAGE7/_ETAGE8 sind NG+-Varianten
# ihrer Basen; die Kopie passiert VOR dieser Platzierung, deshalb bekommt jede
# Variante hier explizit eigene Tuermern.
_tuermer_platzieren(_LAGER)
_KERNWERK["gegner"] += [((28.5, 8.5), "tuermer")]  # nicht vor der Ausgangstuer
_tuermer_platzieren(_ETAGE3)
_tuermer_platzieren(_ETAGE7)
_tuermer_platzieren(_ETAGE8)


# ---- R30 HEXER: ein Beschwörer pro Etage 5-8 (Indizes 4-7). Deterministisch
# (KEIN RNG): die freie Zelle mit der groessten Distanz zur Ankunftszone gewinnt
# (Gleichstand: oben links) und muss Sichtlinie auf mindestens eine freie Zelle
# in Radius 12 haben — sonst sitzt der Hexer in einer versteckten Nische.
def _hexer_platzieren(feld):
    g = feld["gitter"]
    belegt = {(x, y) for (x, y, _art) in feld.get("gefahren", [])}
    belegt |= {(x, y) for (x, y) in feld.get("muni", [])}
    belegt |= {(x, y) for (x, y) in feld.get("heile", [])}
    belegt |= {(x, y) for (x, y, _w) in feld.get("waffen", [])}
    belegt |= {(int(x), int(y)) for (x, y), _t in feld.get("gegner", [])}
    belegt |= {(x, y) for (x, y) in feld.get("railgun_zellen", [])}

    ank = feld.get("ankunft")
    if ank is None:
        return None
    ax_, ay_ = int(ank[0]), int(ank[1])
    # Ankunftszone frei halten — kein Hexer direkt am Einstieg.
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            belegt.add((ax_ + dx, ay_ + dy))

    frei = [(x, y) for y in range(KARTE_HOEHE) for x in range(KARTE_BREITE)
            if g[y][x] == LEER]
    beste = None            # (d2, y, x): groessere Distanz gewinnt, Gleichstand oben links
    for (x, y) in frei:
        if (x, y) in belegt:
            continue
        # Keine Nischen/Dead-Ends: mind. 3 nicht-solide Nachbarn — der Hexer soll
        # in einem begehbaren Bereich lauern, nicht in einer Sackgasse.
        nachbarn = sum(1 for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))
                       if 0 <= nx < KARTE_BREITE and 0 <= ny < KARTE_HOEHE
                       and g[ny][nx] not in SOLID)
        if nachbarn < 3:
            continue
        cx, cy = x + 0.5, y + 0.5
        d2 = (cx - (ax_ + 0.5)) ** 2 + (cy - (ay_ + 0.5)) ** 2
        # Sichtlinie auf mindestens eine freie Nachbarzelle (Radius 12, Early-Exit).
        sieht = False
        for (fx, fy) in frei:
            if fx == x and fy == y:
                continue
            dx, dy = fx - x, fy - y
            if dx * dx + dy * dy > 144:
                continue
            if linie_frei(g, (cx, cy), (fx + 0.5, fy + 0.5)):
                sieht = True
                break
        if not sieht:
            continue
        if beste is None or (d2, -y, -x) > (beste[0], -beste[1], -beste[2]):
            beste = (d2, y, x)
    if beste is None:
        return None
    _d2, by, bx = beste
    feld["gegner"].append(((bx + 0.5, by + 0.5), "hexer"))
    return (bx + 0.5, by + 0.5)


# R30: Hexern erst hier platzieren — linie_frei wird erst weiter oben definiert.
# Nur Etagen 5-8 (Indizes 4-7). _ETAGE7/_ETAGE8 sind NG+-Varianten ihrer Basen;
# die Kopie passiert VOR dieser Platzierung, deshalb bekommt jede Variante hier
# explizit einen eigenen Hexer.
_hexer_platzieren(_KERNWERK)   # Etage 5
_hexer_platzieren(_ETAGE3)     # Etage 6 (Boss)
_hexer_platzieren(_ETAGE7)     # Etage 7 (NG+)
_hexer_platzieren(_ETAGE8)     # Etage 8 (NG+)


# ---- Doom-Begegnungen: Gruppen, Nachschub und Hinterhalte. Steht bewusst am Ende,
# damit Tuermer-/Hexer-Plaetze und Mini-Boss-Auswahl unveraendert bleiben.
def _begegnung(feld, schuetzen=(), beisser=(), heile=(), muni=()):
    for typ, zellen in (("schuetze", schuetzen), ("beisser", beisser)):
        for x, y in zellen:
            assert feld["gitter"][y][x] == LEER, f"{typ} ({x},{y}) steht in der Wand"
            feld["gegner"].append(((x + 0.5, y + 0.5), typ))
    for liste, zellen in ((feld["heile"], heile), (feld["muni"], muni)):
        for x, y in zellen:
            assert feld["gitter"][y][x] == LEER, f"Item ({x},{y}) liegt in der Wand"
            liste.append((x, y))


def _hinterhalt(feld, ausloeser, zellen, typen):
    """Monsterkammer (Doom): Betritt der Spieler die Ausloeser-Zelle, verschwinden die
    Wandzellen und geben wache Gegner frei. Bis dahin sind es normale Waende."""
    g = feld["gitter"]
    assert g[ausloeser[1]][ausloeser[0]] == LEER and len(typen) <= len(zellen)
    assert all(g[y][x] == WAND for x, y in zellen), f"Hinterhalt {zellen}: keine Wand"
    assert any(g[y + dy][x + dx] == LEER for x, y in zellen
               for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))), "Hinterhalt ohne Zugang"
    feld["hinterhalt"].append((ausloeser, tuple(zellen), tuple(typen)))


_begegnung(_ETAGE1, schuetzen=((25, 5), (5, 17), (13, 15)), beisser=((22, 9),), heile=((26, 5), (12, 19)))
_begegnung(_ETAGE3, schuetzen=((13, 5), (15, 5), (22, 9)), beisser=((20, 9), (11, 13)),
           heile=((24, 9), (10, 14), (11, 19)), muni=((10, 4), (23, 12), (17, 17), (6, 11), (7, 11)))
# Ausloeser ist jeweils die Zelle des Schluessels.
_hinterhalt(_ETAGE2, (2, 2), ((4, 6), (5, 6)), ("beisser", "schuetze"))
_hinterhalt(_WERKSTATT, (2, 15), ((7, 17), (8, 17), (7, 18), (8, 18)), ("beisser", "schuetze"))
# Episode 2: beim Schluessel brechen Zwischenwaende auf; je eine Geheimnische auf der ersten und letzten Karte
_hinterhalt(_VORPLATZ, (2, 2), ((7, 1), (7, 2)), ("raser", "leicht"))
_hinterhalt(_SCHLUCHT, (2, 18), ((7, 19), (7, 20)), ("beisser", "leicht"))
_hinterhalt(_FASSLAGER, (2, 7), ((6, 9), (6, 10)), ("beisser", "leicht"))
_hinterhalt(_FALLENHOF, (53, 17), ((41, 15), (41, 17)), ("beisser", "schuetze"))
_hinterhalt(_KISTENHAFEN, (53, 19), ((47, 16), (48, 16)), ("beisser", "leicht"))
_hinterhalt(_MIETSKASERNE, (51, 15), ((45, 13), (45, 12)), ("beisser", "schuetze"))
_hinterhalt(_MARKTPLATZ, (3, 17), ((3, 19), (4, 19)), ("beisser", "schuetze"))
_hinterhalt(_KANALISATION, (53, 15), ((46, 12), (46, 13)), ("beisser", "beisser"))
_hinterhalt(_SCHLACKEFELD, (53, 13), ((41, 12), (41, 14)), ("beisser", "leicht"))  # von beiden Seiten
_hinterhalt(_SCHMIEDE, (53, 19), ((45, 18), (45, 19)), ("beisser", "leicht"))
_hinterhalt(_KETTENWERK, (16, 11), ((23, 9), (23, 11)), ("beisser", "schuetze"))
_hinterhalt(_GLUTSEE, (53, 18), ((49, 15), (50, 15)), ("beisser", "leicht"))
_hinterhalt(_ZITADELLE, (18, 7), ((17, 5), (18, 5)), ("schuetze", "leicht"))
_hinterhalt(_FINSTERWERK, (53, 17), ((47, 16), (47, 17)), ("beisser", "leicht"))
for _f, _wand, _zellen in ((_VORPLATZ, (9, 20), ((10, 20),)), (_SENDEMAST, (8, 18), ((7, 19), (8, 19)))):
    _f["gitter"][_wand[1]][_wand[0]] = GEHEIM
    _f["geheim"].append(_wand)
    for _x, _y in _zellen:
        _f["gitter"][_y][_x] = LEER
_VORPLATZ["extras"].append((10, 20, "seele"))
_SENDEMAST["waffen"].append((8, 19, "ion"))
_SENDEMAST["extras"].append((7, 19, "unverwundbar"))
_hinterhalt(_LAGER, (10, 1), ((18, 1), (19, 1), (18, 2), (19, 2)), ("beisser", "beisser"))
_hinterhalt(_KERNWERK, (1, 1), ((5, 1), (6, 1), (5, 2), (6, 2)), ("schuetze", "leicht"))
_hinterhalt(_ETAGE7, (1, 1), ((8, 1), (8, 2), (9, 1), (9, 2)), ("kanonier", "beisser", "schuetze"))
# Geheimnis hinter der Arena von Etage 7
_ETAGE7["gitter"][6][14], _ETAGE7["gitter"][6][13] = GEHEIM, LEER
_ETAGE7["geheim"].append((14, 6))
_ETAGE7["waffen"].append((13, 6, "railgun"))
_ETAGE7["railgun_zellen"].append((13, 6))


def _extras(feld, *eintraege):
    """Doom-Gegenstaende: Boni (auch in Reihen), Seelenkern, Power-ups, Rucksack."""
    belegt = set(feld["heile"]) | set(feld["muni"]) | set(feld["schluessel_p"]) | set(feld["ruestungen"])
    belegt |= {(x, y) for x, y, _ in feld["waffen"]} | {(x, y) for x, y, _ in feld["gefahren"]}
    for art, *zellen in eintraege:
        for x, y in zellen:
            assert feld["gitter"][y][x] == LEER and (x, y) not in belegt, f"{art} ({x},{y}) belegt"
            belegt.add((x, y))
            feld["extras"].append((x, y, art))


_extras(_ETAGE1, ("bonus_hp", (3, 1), (4, 1), (5, 1)), ("bonus_panzer", (10, 20), (11, 20), (12, 20)))
_extras(_ETAGE3, ("seele", (4, 11)), ("unverwundbar", (24, 20)), ("bonus_panzer", (17, 20), (18, 20), (19, 20)))


# ---- Hoehen: Podeste mit Stufen, Gruben, Aufzuege und Schalter (Doom-Sektoren je Zelle)
def _hoehen(feld, *rechtecke):
    """(x0, y0, x1, y1, h) — spaetere Rechtecke ueberschreiben fruehere; nur freie Zellen zaehlen."""
    g = feld["gitter"]
    h = {}
    for x0, y0, x1, y1, wert in rechtecke:
        assert -0.4 <= wert <= 0.6
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                if g[y][x] not in SOLID:
                    h[(x, y)] = wert
    feld["gitter"] = Gitter(g, h)


def _aufzug(feld, zelle, oben):
    """Steht oben; faehrt herunter, wenn man davorsteht, wartet und faehrt wieder hoch."""
    feld["gitter"].hoehen[zelle] = oben
    feld["aufzuege"].append((zelle, oben))


def _schalter(feld, wand, podest):
    """Wandschalter (Beruehrung): senkt das Podest dauerhaft auf 0."""
    g = feld["gitter"]
    assert g[wand[1]][wand[0]] == WAND and podest in g.hoehen
    g[wand[1]][wand[0]] = SCHALTER
    feld["schalter"].append((wand, podest))


_hoehen(_ETAGE1, (12, 14, 12, 18, 0.2), (13, 14, 14, 18, 0.4))
_schalter(_ETAGE2, (7, 4), (1, 1))
_extras(_ETAGE2, ("rucksack", (1, 1)))
_aufzug(_WERKSTATT, (19, 19), 0.6)
_extras(_WERKSTATT, ("seele", (18, 19)))
_aufzug(_LAGER, (18, 19), 0.6)
_extras(_LAGER, ("rucksack", (18, 18)))
_schalter(_KERNWERK, (7, 18), (6, 17))
# Episoden 2 und 3: Beute auf einem Podest, das erst ein Schalter am anderen Ende der Karte absenkt
for _f, _wand, _podest, _beute in (
        (_KISTENHAFEN, (29, 8), (8, 11), "rucksack"), (_MIETSKASERNE, (29, 13), (1, 9), "mega"),
        (_MARKTPLATZ, (29, 12), (7, 7), "mega"), (_KANALISATION, (0, 8), (28, 7), "berserk"),
        (_BAHNHOF, (29, 3), (1, 12), "unverwundbar"), (_SCHLACKEFELD, (0, 11), (28, 17), "rucksack"),
        (_SCHMIEDE, (0, 14), (28, 1), "seele"), (_KNOCHENHOF, (29, 3), (1, 1), "rucksack"),
        (_GLUTSEE, (0, 6), (28, 6), "unsichtbar"), (_ZITADELLE, (8, 7), (28, 17), "mega"),
        (_FINSTERWERK, (0, 15), (28, 1), "rucksack")):
    _f["gitter"].hoehen[_podest] = 0.6
    _schalter(_f, _wand, _podest)
    _extras(_f, (_beute, _podest))
_ZITADELLE["teleporter"].append(((1, 17), (10, 13), 0.0))
_extras(_KERNWERK, ("berserk", (6, 17)))
for _f in (_ETAGE3,):
    _hoehen(_f, (10, 7, 24, 7, 0.2), (10, 4, 24, 6, 0.4), (10, 15, 24, 15, 0.2), (10, 16, 24, 17, 0.4),
            (12, 18, 12, 18, 0.2), (22, 18, 22, 18, 0.2))  # Stufen: sonst kaeme man aus der Waffenkammer nicht zurueck


# ---- Farbige Tueren (Schatzkammern) und die schweren Doom-2-Rollen
def _tresor(feld, raum, tuer, farbe, schluessel, *beute):
    g = feld["gitter"]
    x0, y0, x1, y1 = raum
    for y in range(y0 - 1, y1 + 2):
        for x in range(x0 - 1, x1 + 2):
            assert g[y][x] in (WAND, SCHALTER), f"Tresor {raum}: ({x},{y}) ist nicht massiv"
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            g[y][x] = LEER
    g[tuer[1]][tuer[0]] = {"rot": TUER_ROT, "blau": TUER_BLAU}[farbe]
    _extras(feld, ("schluessel_" + farbe, schluessel), *beute)


def _schwere(feld, *eintraege):
    for typ, x, y in eintraege:
        assert feld["gitter"][y][x] == LEER, (typ, x, y)
        feld["gegner"].append(((x + 0.5, y + 0.5), typ))


_schwere(_ETAGE3, ("raketer", 17, 16), ("brenner", 22, 6))
# Geheimausgang der Episode 2: hinter der Suedwand der roten Kammer im Fallenhof
_FALLENHOF["gitter"][16][25], _FALLENHOF["gitter"][17][25], _FALLENHOF["gitter"][18][25] = GEHEIM, LEER, GEHEIMAUSGANG
_FALLENHOF["geheim"].append((25, 16))
# Geheimausgang in der Suedwestkammer von Etage 4
_LAGER["gitter"][19][7], _LAGER["gitter"][20][6], _LAGER["gitter"][20][7] = WAND, GEHEIM, GEHEIMAUSGANG
_LAGER["geheim"].append((6, 20))
_extras(_LAGER, ("unsichtbar", (3, 11)), ("karte", (6, 16)))
_extras(_KERNWERK, ("karte", (3, 19)))
_extras(_ETAGE8, ("unsichtbar", (14, 15)))
_extras(_BUNKER, ("visier", (3, 10)))
_extras(_SCHLUCHT, ("visier", (3, 12)))


# ---- Teleporter (Feld, Ziel, Blickwinkel) und Quetschpressen: Etage 4 fuehrt beide ein
_LAGER["teleporter"] += [((1, 19), (13, 11), 0.0)]
_extras(_LAGER, ("bonus_hp", (2, 16), (3, 16), (4, 16)))

# Offene Bereiche (x0, y0, x1, y1): dort ist statt der Decke der Himmel zu sehen
_ETAGE1["himmel"] += [(23, 2, 28, 7)]
_ETAGE2["himmel"] += [(19, 1, 28, 6)]
_LAGER["himmel"] += [(1, 7, 28, 13)]
_ETAGE3["himmel"] += [(10, 7, 24, 15)]
_ETAGE7["himmel"] += [(5, 9, 15, 13), (15, 1, 22, 6)]
_ETAGE8["himmel"] += [(6, 1, 23, 15)]


def _fenster(feld, *zellen):
    """Schiessscharte in einer eine Zelle dicken Wand: 0,4 hoch, also Blick und Schuss frei, Weg zu."""
    g = feld["gitter"]
    for x, y in zellen:
        assert g[y][x] == WAND and (g[y][x - 1] == g[y][x + 1] == LEER or g[y - 1][x] == g[y + 1][x] == LEER), (x, y)
        g[y][x] = LEER
        g.hoehen[(x, y)] = 0.4
        feld["fenster"].append((x, y))


_fenster(_ETAGE1, (2, 3), (9, 5))


def _flut(etage):
    """Schritte vom Eingang zu jeder Zelle, durch Tueren hindurch und ueber Stufen, aber nicht auf Podeste."""
    start, g = ANKUNFT[etage], KARTEN[etage]["gitter"]
    weg, hoehen = {start: 0}, g.hoehen
    rand = deque([start])
    while rand:
        x, y = rand.popleft()
        for z in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if z not in weg and g[z[1]][z[0]] in (LEER, TUER, TUER_FREI) \
                    and abs(hoehen.get(z, 0.0) - hoehen.get((x, y), 0.0)) <= STUFE_MAX:
                weg[z] = weg[(x, y)] + 1
                rand.append(z)
    return weg


def _abstaende(zellen, orte):
    """Quadrat des Abstands jeder Zelle zum naechsten Ort."""
    return {(a, b): min((a - x) ** 2 + (b - y) ** 2 for x, y in orte) for a, b in zellen}


def _neuer_ort(abstand, x, y):
    """Ein Ort kommt dazu: nur gegen ihn vergleichen statt gegen alle."""
    for (a, b), d in abstand.items():
        n = (a - x) ** 2 + (b - y) ** 2
        if n < d:
            abstand[a, b] = n


def _zweites_geheimnis(etage, beute):
    """Nische hinter einer massiven Wandstelle, so weit wie moeglich von Eingang und erstem Versteck."""
    f, weg = KARTEN[etage], _flut(etage)
    g, moeglich = f["gitter"], []
    tabu = {z for h in f["hinterhalt"] for z in h[1]} | {s[0] for s in f["schalter"]}
    for y in range(2, KARTE_HOEHE - 2):
        for x in range(2, f["breite"] - 2):
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                tx, ty = x + dx, y + dy  # Nische; davor die Wand (x, y), davor freier Boden
                davor = (x - dx, y - dy)
                rund = [(tx + a, ty + b) for a in (-1, 0, 1) for b in (-1, 0, 1) if (tx + a, ty + b) != davor]
                if davor in weg and g[davor[1]][davor[0]] == LEER and g.hoehen.get(davor, 0.0) == 0.0 \
                        and not tabu & {(x, y), (tx, ty)} and davor not in {t[0] for t in f["teleporter"]} \
                        and all(0 <= a < f["breite"] and 0 <= b < KARTE_HOEHE and g[b][a] == WAND
                                for a, b in rund if (a, b) not in ((davor[0] + dy, davor[1] + dx), (davor[0] - dy, davor[1] - dx))):
                    fern = min((x - a) ** 2 + (y - b) ** 2 for a, b in [*f["geheim"], ANKUNFT[etage]])
                    moeglich.append((fern, (x, y), (tx, ty)))
    if moeglich:
        _, wand, nische = max(moeglich)
        _nische(f, wand, nische, *beute)
    return bool(moeglich)


def _horde(etage, anzahl, tabu=()):
    """Doom 2 lebt von der Masse: Fussvolk weit weg vom Eingang und voneinander, dazu Nachschub.
    Fester Ablauf ohne Zufall: es kommt immer die Zelle dran, die von allen Gegnern am weitesten entfernt ist."""
    f, start, weg = KARTEN[etage], ANKUNFT[etage], _flut(etage)
    g = f["gitter"]
    belegt = {z for feld in ("schluessel_p", "heile", "muni", "ruestungen", "waffen", "extras", "gefahren") for z in (e[:2] for e in f[feld])}
    belegt |= {t[0] for t in f["teleporter"]} | set(f["quetscher"]) | {h[0] for h in f["hinterhalt"]} | set(f.get("faesser", ()))
    frei = sorted(z for z, d in weg.items() if d >= 9 and z not in belegt and z not in tabu and g[z[1]][z[0]] == LEER and g.hoehen.get(z, 0.0) == 0.0)
    abstand = _abstaende(frei, [(int(x), int(y)) for (x, y), _ in f["gegner"]] + [start])
    for i in range(anzahl):
        zelle = max(frei, key=abstand.get)
        _neuer_ort(abstand, *zelle)
        f["gegner"].append(((zelle[0] + 0.5, zelle[1] + 0.5), ("schuetze", "schuetze", "leicht", "schuetze", "beisser", "leicht")[i % (6 if anzahl > 8 else 3)]))
        nachbar = next((z for z in ((zelle[0] + 1, zelle[1]), (zelle[0] - 1, zelle[1]), (zelle[0], zelle[1] + 1)) if z in frei), None)
        if nachbar:
            frei.remove(nachbar)
            f[("heile", "muni", "heile")[i % 3]].append(nachbar)
        frei.remove(zelle)


def _eckaufzug(etage, beute):
    """Beute auf einem Podest in der Raumecke, davor ein Aufzug. Ecke so weit wie moeglich vom Eingang."""
    f, weg = KARTEN[etage], _flut(etage)
    g, moeglich = f["gitter"], []
    voll = {e[:2] for feld in ("schluessel_p", "heile", "muni", "ruestungen", "waffen", "extras", "gefahren", "schalter") for e in f[feld]}
    voll |= {(int(x), int(y)) for (x, y), _ in f["gegner"]} | {t[0] for t in f["teleporter"]} | {t[1] for t in f["teleporter"]}
    voll |= set(f["quetscher"]) | {h[0] for h in f["hinterhalt"]} | set(f.get("faesser", ())) | {s[0] for s in f["schalter"]}
    for x, y in weg:
        for dx, dy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):  # von der Ecke in den Raum
            block = [(x, y), (x + dx, y), (x, y + dy), (x + dx, y + dy)]
            rand = [(x + 2 * dx, y + i * dy) for i in range(3)] + [(x + i * dx, y + 2 * dy) for i in range(2)]  # bleibt Durchgang
            wand = [(x - dx, y + i * dy) for i in range(-1, 2)] + [(x + i * dx, y - dy) for i in range(2)]
            if all(z in weg and g[z[1]][z[0]] == LEER and g.hoehen.get(z, 0.0) == 0.0 for z in block + rand) \
                    and not voll & set(block) and all(g[b][a] == WAND for a, b in wand):
                moeglich.append((weg[(x, y)], block))
    if moeglich:
        ecke, a, b, lift = max(moeglich)[1]
        for z in (ecke, a, b):
            g.hoehen[z] = 0.6
        _aufzug(f, lift, 0.6)
        f["extras"].append((*ecke, beute))
    return bool(moeglich)


_KARG = ("STRASSENSCHLUCHT", "FASSLAGER", "MIETSKASERNE", "KANALISATION", "BAHNHOF", "GUSSGRABEN", "KNOCHENHOF", "GLUTSEE", "ZITADELLE", "FINSTERWERK")
_VOLL = ("KISTENHAFEN",)  # gemessen: mehr waere mit Pistolenstart kaum zu schaffen
for _etage in [*range(EPISODE2, GEHEIMETAGE2 - 1), *range(EPISODE3, GEHEIMETAGE3 - 1)]:  # ohne Endkampf und Geheimetagen
    _zweites_geheimnis(_etage, (("seele",), ("bonus_panzer", "bonus_hp"), ("mega",))[_etage % 3])
    _eckaufzug(_etage, ("ruestung_blau", "mega", "seele", "unsichtbar")[_etage % 4])
    _horde(_etage, 0 if NAMEN[_etage] in _VOLL else 4 if NAMEN[_etage] in _KARG else 8)

# Geschuetztuerme, Beschwoerer und Aufseher auch nach dem Turm: einzelne Gegner ausgetauscht, nicht mehr als vorher
for _name, _wo, _art in (
        ("VORPLATZ", (8, 1), "tuermer"), ("KANALISATION", (28, 1), "tuermer"), ("GUSSGRABEN", (5, 17), "tuermer"),
        ("SCHMIEDE", (17, 1), "tuermer"), ("KISTENHAFEN", (3, 18), "beisser"), ("ZITADELLE", (12, 13), "schwer"),
        ("KREUZFEUER", (14, 12), "hexer"), ("FINSTERWERK", (28, 20), "hexer"),
        ("FALLENHOF", (18, 11), "mini"), ("MARKTPLATZ", (26, 16), "mini"), ("SCHMIEDE", (26, 18), "spinne")):
    _liste = KARTEN[NAMEN.index(_name)]["gegner"]
    _i = min(range(len(_liste)), key=lambda i: math.dist(_liste[i][0], (_wo[0] + 0.5, _wo[1] + 0.5)))  # der naechste zur Stelle
    # Tuermer koennen nicht laufen und brauchen genau diese Ecke
    _liste[_i] = ((_wo[0] + 0.5, _wo[1] + 0.5) if _art == "tuermer" else _liste[_i][0], _art)

# Eroeffnungskarten sind im Vorbild leicht: keine schweren Brocken, gruene Panzerung und Verbandskasten am Eingang (Bot: 24 Laeufe)
for _name in ("VORPLATZ", "GUSSGRABEN"):
    _f, _weg = KARTEN[NAMEN.index(_name)], _flut(NAMEN.index(_name))
    _f["gegner"][:] = [(z, {"brenner": "schwer", "kanonier": "schuetze", "beisser": "leicht"}.get(t, t)) for z, t in _f["gegner"]]
    _voll = {z[:2] for feld in ("schluessel_p", "heile", "muni", "ruestungen", "waffen", "extras", "gefahren") for z in _f[feld]}
    _nah = sorted((d, z) for z, d in _weg.items() if d >= 2 and z not in _voll and _f["gitter"][z[1]][z[0]] == LEER)
    _f["extras"].append((*_nah[0][1], "ruestung_gruen"))
    _f["heile"].append(_nah[1][1])

# Zweite Karte des Glutkerns und der Fallenhof: die dicksten Brocken eine Nummer kleiner, sonst enden hier die meisten Laeufe
for _name in ("SCHLACKEFELD", "FALLENHOF"):
    _liste = KARTEN[NAMEN.index(_name)]["gegner"]
    _liste[:] = [(z, {"brenner": "schwer", "baron": "ritter", "brutschweber": "schweber", "schwer": "leicht"}.get(t, t)) for z, t in _liste]

# Im Fallenhof steht man sofort im Freien: Die Schuetzen in Sichtweite des Eingangs sind Fussvolk mit langsamen Kugeln
_e = NAMEN.index("FALLENHOF")
KARTEN[_e]["gegner"][:] = [(z, "leicht" if t == "schuetze" and math.dist(z, ANKUNFT[_e]) < 11 else t) for z, t in KARTEN[_e]["gegner"]]

# Leibwache der Mutterspinne: Die zwei Barone oeffnen mit ihrem Tod den Weg zu ihr, die Brenner daneben waren zu viel
_liste = KARTEN[NAMEN.index("HOCHOFEN")]["gegner"]
_liste[:] = [(z, {"brenner": "schwer"}.get(t, t)) for z, t in _liste]

# In der Strassenschlucht fielen zwei Beisser und zwei Raser gleichzeitig ueber einen her, bevor man eine Waffe hatte
_e = NAMEN.index("STRASSENSCHLUCHT")
KARTEN[_e]["gegner"][:] = [(z, "leicht" if t == "beisser" and math.dist(z, ANKUNFT[_e]) < 16 else t) for z, t in KARTEN[_e]["gegner"]]

# Die haertesten Karten: Ruestung und Verbandskasten beim Eingang, damit ein Pistolenstart zu schaffen ist
for _name in ("KISTENHAFEN", "MIETSKASERNE", "MARKTPLATZ", "KANALISATION", "BAHNHOF", "ZITADELLE", "SCHLACKEFELD", "HOCHOFEN", "FALLENHOF",
              "TURMKRONE", "VERGESSENER BUNKER", "FINSTERWERK"):
    _e = NAMEN.index(_name)
    _f, _weg = KARTEN[_e], _flut(_e)
    _voll = {z[:2] for feld in ("schluessel_p", "heile", "muni", "ruestungen", "waffen", "extras", "gefahren") for z in _f[feld]}
    _nah = sorted((d, z) for z, d in _weg.items() if d >= 2 and z not in _voll and _f["gitter"][z[1]][z[0]] == LEER)
    _f["extras"].append((*_nah[0][1], "mega" if _name in ("HOCHOFEN", "TURMKRONE", "VERGESSENER BUNKER") else "ruestung_blau"))  # vor dem Endgegner darf es mehr sein
    _f["heile"].append(_nah[1][1])
    if _name == "HOCHOFEN":
        _f["waffen"].append((*_nah[2][1], "plasma"))


# Einfall (Doom: Monster teleportieren herein): Wer die gelbe Tuer aufschliesst, bekommt Besuch im Ruecken.
# Nur auf Karten, die mit Pistolenstart Luft haben.
for _name, _arten in (
        ("VORPLATZ", ("leicht", "leicht")), ("FALLENHOF", ("beisser", "beisser")),
        ("MIETSKASERNE", ("schuetze", "schuetze", "kanonier")), ("MARKTPLATZ", ("raser", "raser", "raser")),
        ("KANALISATION", ("beisser", "beisser", "beisser")), ("GUSSGRABEN", ("leicht", "leicht")),
        ("SCHMIEDE", ("ritter",)), ("KETTENWERK", ("leicht", "leicht", "leicht")), ("GLUTSEE", ("raser", "raser", "raser"))):
    KARTEN[NAMEN.index(_name)]["einfall"] = _arten

# Koeder: Beute liegt offen da, und wer sie nimmt, bekommt ebenso Besuch (Feld, Arten)
for _name, _feld, _arten in (
        ("KREUZFEUER", (16, 12), ("leicht", "leicht", "schwer")), ("KNOCHENHOF", (14, 11), ("leicht", "leicht")),
        ("TROPHÄENHALLE", (27, 20), ("ritter",))):
    KARTEN[NAMEN.index(_name)]["koeder"] = ((_feld, _arten),)


def _scharten(etage, hoechstens=3):
    """Doom: Durchblicke zwischen Raeumen. Scharten nur dort, wo beide Seiten zu Fuss weit auseinander liegen."""
    k, weg = KARTEN[etage], _flut(etage)
    g = k["gitter"]
    tabu = {tuple(z) for h in k.get("hinterhalt", ()) for z in h[1]} | {tuple(z) for t in k.get("tod_oeffnet", ()) for z in t[1]}
    funde = []
    for y in range(1, KARTE_HOEHE - 1):
        for x in range(1, KARTE_BREITE - 1):
            if g[y][x] != WAND or (x, y) in tabu or x % 4 == 1 and y % 4 == 1:  # dort hinge eine Lampe
                continue
            for a, b in ((1, 0), (0, 1)):
                seiten = [(x + a, y + b), (x - a, y - b)]
                # Neben Podesten kaeme man hinueber, aus Gruben saehe man nicht hindurch, neben Verstecken und Schatzkammern saehe man hinein
                boden = all(z in weg and weg[z] >= 6 and g[z[1]][z[0]] == LEER and g.hoehen.get(z, 0.0) == 0.0 for z in seiten)
                if boden and g[y + a][x + b] == g[y - a][x - b] == WAND and abs(weg[seiten[0]] - weg[seiten[1]]) >= 8:
                    funde.append((-abs(weg[seiten[0]] - weg[seiten[1]]), x, y))
    gewaehlt = []
    for _, x, y in sorted(funde):
        if len(gewaehlt) < hoechstens and all(abs(x - u) + abs(y - v) >= 6 for u, v in gewaehlt):
            gewaehlt.append((x, y))
    _fenster(k, *gewaehlt)


for _etage in range(EPISODE2, len(KARTEN)):
    if not KARTEN[_etage]["fenster"]:
        _scharten(_etage)


def _nachruesten(etage, waffe=None, extra=()):
    """Zwei Kisten Plasmazellen und Extras, weit weg von allem anderen Fund; dazu eine Waffe beim gelben Schluessel."""
    f, weg = KARTEN[etage], _flut(etage)
    g = f["gitter"]
    funde = [tuple(e[:2]) for feld in ("schluessel_p", "heile", "muni", "ruestungen", "waffen", "extras") for e in f[feld]]
    voll = set(funde) | {e[:2] for e in f["gefahren"]} | {(int(x), int(y)) for (x, y), _ in f["gegner"]}
    voll |= {z for t in f["teleporter"] for z in t[:2]} | set(f["quetscher"]) | set(f.get("faesser", ())) | {ANKUNFT[etage]}
    frei = sorted(z for z in weg if z not in voll and g[z[1]][z[0]] == LEER and g.hoehen.get(z, 0.0) == 0.0)
    if waffe:
        sx, sy = f["schluessel_p"][0]
        nah = [z for z in frei if abs(weg[z] - weg[(sx, sy)]) <= 4]  # sonst laege sie hinter der Wand nebenan
        zelle = min(nah, key=lambda z: abs(z[0] - sx) + abs(z[1] - sy))
        f["waffen"].append((*zelle, waffe))
        funde.append(zelle)
        frei.remove(zelle)
    abstand = _abstaende(frei, funde)
    for art in ("muni_p", "muni_p", *extra):
        zelle = max(frei, key=abstand.get)
        f["extras"].append((*zelle, art))
        _neuer_ort(abstand, *zelle)
        frei.remove(zelle)


def _zielscheibe(etage, beute):
    """Doom: Schalter, die nur auf Beschuss reagieren. Beute auf einem Eckpodest, von dem aus man quer durch den Raum die Scheibe sieht."""
    f, weg = KARTEN[etage], _flut(etage)
    g, moeglich = f["gitter"], []
    voll = {tuple(e[:2]) for feld in ("schluessel_p", "heile", "muni", "ruestungen", "waffen", "extras", "gefahren") for e in f[feld]}
    voll |= {(int(x), int(y)) for (x, y), _ in f["gegner"]} | {z for t in f["teleporter"] for z in t[:2]} | set(f["quetscher"])
    voll |= {a[0] for a in f["aufzuege"]} | {h[0] for h in f["hinterhalt"]} | set(f.get("faesser", ())) | {ANKUNFT[etage]}
    tabu = {tuple(z) for h in f["hinterhalt"] for z in h[1]} | {tuple(z) for t in f.get("tod_oeffnet", ()) for z in t[1]}
    boden = {z for z in weg if g[z[1]][z[0]] == LEER and g.hoehen.get(z, 0.0) == 0.0}
    kreuz = ((1, 0), (-1, 0), (0, 1), (0, -1))
    ecken = [(x, y) for x, y in boden - voll for a in (-1, 1) for b in (-1, 1)
             if g[y][x + a] == g[y + b][x] == WAND and boden.issuperset(((x - a, y), (x, y - b), (x - a, y - b)))]
    for x, y in ecken:
        for u, v in boden:
            if 25 <= (x - u) ** 2 + (y - v) ** 2 <= 81 and linie_frei(g, (x + 0.5, y + 0.5), (u + 0.5, v + 0.5)):
                moeglich += [(weg[(x, y)], (x, y), (u + a, v + b)) for a, b in kreuz
                             if g[v + b][u + a] == WAND and (u + a, v + b) not in tabu and a * (u - x) + b * (v - y) >= 5]
    if moeglich:
        _, podest, wand = max(moeglich)
        g.hoehen[podest] = 0.6
        _schalter(f, wand, podest)
        g[wand[1]][wand[0]] = SCHUSSSCHALTER
        f["extras"].append((*podest, beute))
    return bool(moeglich)


def _stolperkammer(etage, typen):
    """Doom: Mitten auf dem Weg zum Schluessel geht seitlich oder hinter einem eine Wand auf. Ausgeloest an einer Engstelle,
    die niemand umgehen kann; die Kammer verbindet nichts, was vorher getrennt war."""
    f, weg = KARTEN[etage], _flut(etage)
    g, ziel, moeglich = f["gitter"], f["schluessel_p"][0], []
    kreuz = ((1, 0), (-1, 0), (0, 1), (0, -1))
    tabu = {tuple(z) for h in f["hinterhalt"] for z in h[1]}
    boden = {z for z in weg if g[z[1]][z[0]] == LEER and g.hoehen.get(z, 0.0) == 0.0}
    pfad = bfs_pfad(g, ANKUNFT[etage], ziel, False, False)
    engen = [z for z in pfad[4:-3] if z in boden and bfs_pfad(g, ANKUNFT[etage], ziel, False, False, {z}) is None]

    def kammer(x, y):
        """Innenwand, deren offene Nachbarn alle zum selben Raum gehoeren."""
        if not (1 <= x < f["breite"] - 1 and 1 <= y < KARTE_HOEHE - 1) or g[y][x] != WAND or (x, y) in tabu:
            return None
        rund = [(x + a, y + b) for a, b in kreuz]
        frei = [z for z in rund if g[z[1]][z[0]] != WAND]
        return frei if all(z in boden for z in frei) and all(z not in tabu for z in rund) else None
    paare = {}  # Bodenzelle -> Kammern nebenan; erst danach lohnt die teure Sichtlinie
    for x, y in boden:
        for a, b in kreuz:
            for paar in ((x + a, y + b), (x + 2 * a, y + 2 * b)), ((x + a, y + b), (x + a + b, y + b + a)):
                offen = [kammer(*z) for z in paar]
                if None in offen or not offen[0]:
                    continue
                nah = [weg[z] for z in offen[0] + offen[1]]
                if max(nah) - min(nah) <= 4:
                    paare.setdefault((x, y), []).append(paar)
    for ex, ey in engen:
        for (x, y), kammern in paare.items():
            if 2 <= max(abs(x - ex), abs(y - ey)) <= 7 and linie_frei(g, (ex + 0.5, ey + 0.5), (x + 0.5, y + 0.5)):
                # am liebsten im Ruecken: naeher am Eingang als die Engstelle, die Engstelle mitten auf dem Weg
                moeglich += [(weg[(x, y)] < weg[(ex, ey)], -abs(2 * weg[(ex, ey)] - weg[ziel]), (ex, ey), paar) for paar in kammern]
    if moeglich:
        _, _, enge, paar = max(moeglich)
        _hinterhalt(f, enge, paar, typen)
    return bool(moeglich)


def _startvorrat(etage):
    """Doom: Am Anfang jeder Karte liegt Munition auf dem Weg, wer leer ankommt, ist sonst verloren."""
    f, voll = KARTEN[etage], _belegt(etage)
    ziel = (f["schluessel_p"] or [max(_flut(etage).items(), key=lambda z: z[1])[0]])[0]
    pfad = bfs_pfad(f["gitter"], ANKUNFT[etage], ziel, False, False)
    frei = [z for z in pfad if z not in voll and f["gitter"][z[1]][z[0]] == LEER]
    f["muni"].append(frei[1])
    f["extras"].append((*frei[2], "muni_s"))


def _belegt(etage):
    """Zellen, auf denen schon etwas liegt, steht oder passiert."""
    f = KARTEN[etage]
    voll = {tuple(e[:2]) for feld in ("schluessel_p", "heile", "muni", "ruestungen", "waffen", "extras", "gefahren") for e in f[feld]}
    voll |= {(int(x), int(y)) for (x, y), _ in f["gegner"]} | {z for t in f["teleporter"] for z in t[:2]} | set(f["quetscher"])
    voll |= {a[0] for a in f["aufzuege"]} | {z for h in f["hinterhalt"] for z in (h[0], *h[1])} | set(f.get("faesser", ()))
    return voll | {ANKUNFT[etage]} | {tuple(k[0]) for k in f.get("koeder", ())}


def _rueckweg(etage, mindestens=18):
    """Doom: Ein Teleporter in einer Ecke beim gelben Schluessel spart den langen Rueckweg zur gelben Tuer."""
    f, voll = KARTEN[etage], _belegt(etage)
    g, (sx, sy) = f["gitter"], f["schluessel_p"][0]
    boden = {z for z in _flut(etage) if g[z[1]][z[0]] == LEER and g.hoehen.get(z, 0.0) == 0.0}
    kreuz = ((1, 0), (-1, 0), (0, 1), (0, -1))
    ziele = [((x + a, y + b), math.atan2(-b, -a)) for y in range(KARTE_HOEHE) for x in range(KARTE_BREITE) if g[y][x] == TUER for a, b in kreuz
             if (x + 2 * a, y + 2 * b) in boden and (x + a, y + b) in boden - voll
             and bfs_pfad(g, ANKUNFT[etage], (x + a, y + b), False, False)]
    ecken = [(x, y) for x, y in boden - voll for a in (-1, 1) for b in (-1, 1)
             if g[y][x + a] == g[y + b][x] == WAND and boden.issuperset(((x - a, y), (x, y - b), (x - a, y - b)))]
    moeglich = []
    wege = [(len(weg), ziel, winkel) for ziel, winkel in ziele if (weg := bfs_pfad(g, (sx, sy), ziel, False, False))]
    for ecke in ecken:
        if abs(ecke[0] - sx) + abs(ecke[1] - sy) > 8:
            continue  # der Weg dorthin ist mindestens so lang
        hin = bfs_pfad(g, (sx, sy), ecke, False, False)
        if hin is not None and 2 <= len(hin) <= 8:
            moeglich += [(weg - len(hin), ecke, ziel, winkel) for weg, ziel, winkel in wege]
    if not moeglich or max(moeglich)[0] < mindestens:
        return False
    f["teleporter"].append(max(moeglich)[1:])
    return True


def _pressfalle(etage, beute):
    """Doom: Lohn unter stampfenden Pressen. Drei Zellen an einer Wand, die Beute in der mittleren; davor bleibt Platz zum Vorbeigehen."""
    f, weg, voll = KARTEN[etage], _flut(etage), _belegt(etage)
    g, moeglich = f["gitter"], []
    boden = {z for z in weg if g[z[1]][z[0]] == LEER and g.hoehen.get(z, 0.0) == 0.0}
    for x, y in boden - voll:
        for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1)):  # zur Wand
            reihe = [(x + i * b, y + i * a) for i in (-1, 0, 1)]
            if all(g[v + b][u + a] == WAND for u, v in reihe) and not voll & set(reihe) \
                    and boden.issuperset(reihe + [(u - n * a, v - n * b) for u, v in reihe for n in (1, 2)]) and weg[(x, y)] >= 8:
                fern = min((x - u) ** 2 + (y - v) ** 2 for u, v in voll)
                moeglich.append((fern, reihe))
    if moeglich:
        reihe = max(moeglich)[1]
        f["quetscher"] += reihe
        f["extras"].append((*reihe[1], beute))
    return bool(moeglich)


def _bonusreihen(etage):
    """Doom: Reihen kleiner Boni fuehren durch Ecken, in denen sonst nichts liegt; am Rand davon ein kleines Heilpaket."""
    f, weg = KARTEN[etage], _flut(etage)
    g = f["gitter"]
    funde = [tuple(e[:2]) for feld in ("schluessel_p", "heile", "muni", "ruestungen", "waffen", "extras") for e in f[feld]]
    voll = set(funde) | {e[:2] for e in f["gefahren"]} | {z for t in f["teleporter"] for z in t[:2]} | set(f["quetscher"])
    voll |= {ANKUNFT[etage]} | set(f.get("faesser", ())) | {a[0] for a in f["aufzuege"]} | {z for h in f["hinterhalt"] for z in (h[0], *h[1])}
    frei = {z for z in weg if z not in voll and g[z[1]][z[0]] == LEER and g.hoehen.get(z, 0.0) == 0.0}
    abstand = _abstaende(frei, funde)
    for art in ("bonus_hp", "bonus_panzer"):
        reihen = [r for x, y in sorted(frei) for a, b in ((1, 0), (0, 1))
                  if frei.issuperset(r := [(x + i * a, y + i * b) for i in range(5)])]
        reihe = max(reihen, key=lambda r: min(map(abstand.get, r)))
        f["extras"] += [(*z, art) for z in reihe[:4]] + [(*reihe[4], "heil_klein")]
        for z in reihe:
            _neuer_ort(abstand, *z)
        frei.difference_update(reihe)


def _fasspaare(etage, anzahl=3):
    """Doom: Sprengfaesser stehen paarweise an der Wand, wo Gegner warten; nie beim Eingang, beim Schluessel oder im Gang."""
    f, weg = KARTEN[etage], _flut(etage)
    g = f["gitter"]
    voll = {tuple(e[:2]) for feld in ("schluessel_p", "heile", "muni", "ruestungen", "waffen", "extras", "gefahren") for e in f[feld]}
    voll |= {(int(x), int(y)) for x, y, _ in props(etage)} | {z for t in f["teleporter"] for z in t[:2]} | set(f["quetscher"])
    voll |= {a[0] for a in f["aufzuege"]} | {z for h in f["hinterhalt"] for z in (h[0], *h[1])}
    fern = [ANKUNFT[etage], *f["schluessel_p"]]

    def geeignet(x, y):
        if (x, y) not in weg:
            return False
        rund = [g[y + b][x + a] for a in (-1, 0, 1) for b in (-1, 0, 1) if a or b]
        return g[y][x] == LEER and (x, y) not in voll and g.hoehen.get((x, y), 0.0) == 0.0 \
            and all((x - a) ** 2 + (y - b) ** 2 > 20 for a, b in fern) and all((x + a, y + b) not in f["gefahren"] for a, b in ((1, 0), (0, 1))) \
            and WAND in rund and rund.count(LEER) >= 5
    paare = []
    for x, y in weg:
        for a, b in ((x + 1, y), (x, y + 1)):
            if geeignet(x, y) and geeignet(a, b) and umgehbar(g, (), ((x, y), (a, b))):
                nah = sum((ex - x - 0.5) ** 2 + (ey - y - 0.5) ** 2 < 9.0 for (ex, ey), _ in f["gegner"])
                paare.append((-nah, x, y, a, b))
    gewaehlt = []
    for _, x, y, a, b in sorted(paare):
        if len(gewaehlt) < 2 * anzahl and all(abs(x - u) + abs(y - v) >= 7 for u, v in gewaehlt):
            gewaehlt += [(x, y), (a, b)]
    f["faesser"] = gewaehlt


_BEIM_SCHLUESSEL = {"FASSLAGER": "saege", "KISTENHAFEN": "plasma", "MARKTPLATZ": "plasma", "KANALISATION": "saege", "BAHNHOF": "plasma",
                    "GUSSGRABEN": "saege", "SCHLACKEFELD": "plasma", "KETTENWERK": "plasma", "ZITADELLE": "plasma", "FINSTERWERK": "plasma",
                    "BEISSERGRUBE": "saege"}
_EXTRAS = {"KISTENHAFEN": ("anzug",), "GUSSGRABEN": ("anzug",), "SCHLACKEFELD": ("anzug",), "GLUTSEE": ("anzug",),
           "MARKTPLATZ": ("karte",), "MIETSKASERNE": ("karte",), "KETTENWERK": ("karte",), "FINSTERWERK": ("karte",)}
# Zweite Welle Fussvolk, wo der Bot mit Pistolenstart in mindestens 14 von 16 Laeufen gewann: lieber mehr als zaehere Gegner
_MENGE = {"FASSLAGER": 12, "SCHLACKEFELD": 14, "MARKTPLATZ": 6, "SCHMIEDE": 5, "KETTENWERK": 8, "GLUTSEE": 16, "ZITADELLE": 16, "FINSTERWERK": 16,
          "BEISSERGRUBE": 14, "GUSSGRABEN": 4, "STRASSENSCHLUCHT": 4, "FALLENHOF": 8, "KISTENHAFEN": 16, "MIETSKASERNE": 12,
          "KANALISATION": 8, "BAHNHOF": 14, "KNOCHENHOF": 8}
_STOLPER = {"FASSLAGER": ("schuetze", "leicht"), "MARKTPLATZ": ("leicht", "schuetze"),
            "BAHNHOF": ("beisser", "beisser"), "KETTENWERK": ("schuetze", "kanonier"), "ZITADELLE": ("schuetze", "schuetze")}
_PRESSEN = {"VORPLATZ": "ruestung_gruen", "FASSLAGER": "seele", "MIETSKASERNE": "rucksack", "KANALISATION": "ruestung_blau", "BAHNHOF": "rucksack",
            "GUSSGRABEN": "seele", "KETTENWERK": "berserk", "GLUTSEE": "ruestung_blau"}
_SCHEIBE = {"VORPLATZ": "rucksack", "STRASSENSCHLUCHT": "seele", "FASSLAGER": "rucksack", "FALLENHOF": "berserk", "ALTE KASERNE": "mega",
            "GUSSGRABEN": "rucksack", "KETTENWERK": "seele", "BEISSERGRUBE": "unverwundbar"}
for _etage in range(EPISODE2, len(KARTEN)):
    _startvorrat(_etage)
    _nachruesten(_etage, _BEIM_SCHLUESSEL.get(NAMEN[_etage]), _EXTRAS.get(NAMEN[_etage], ()))
    if NAMEN[_etage] in _STOLPER:
        assert _stolperkammer(_etage, _STOLPER[NAMEN[_etage]]), NAMEN[_etage]
    if NAMEN[_etage] in _PRESSEN:
        assert _pressfalle(_etage, _PRESSEN[NAMEN[_etage]]), NAMEN[_etage]
    if KARTEN[_etage]["schluessel_p"]:
        _rueckweg(_etage)
    if NAMEN[_etage] in _SCHEIBE:
        assert _zielscheibe(_etage, _SCHEIBE[NAMEN[_etage]]), NAMEN[_etage]
    _horde(_etage, _MENGE.get(NAMEN[_etage], 0), _belegt(_etage))  # nach den Einbauten, sonst nimmt sie ihnen den Platz
    _bonusreihen(_etage)
    if "faesser" not in KARTEN[_etage]:
        _fasspaare(_etage)


def _schluesselkette(etage, tuer, farbe):
    """Doom: Der gelbe Schluessel liegt hinter einer farbigen Tuer, deren Schluessel man erst am anderen Ende findet."""
    f = KARTEN[etage]
    g = f["gitter"]
    assert g[tuer[1]][tuer[0]] == TUER_FREI
    g[tuer[1]][tuer[0]] = {"rot": TUER_ROT, "blau": TUER_BLAU}[farbe]
    # Kammern, die erst der gelbe Schluessel selbst oeffnet, sind kein Umweg zu ihm
    offen = {tuple(z) for h in f["hinterhalt"] if h[0] != f["schluessel_p"][0] for z in h[1]} | {tuple(z) for z in f["geheim"]}
    sprung = {t[0]: t[1] for t in f["teleporter"]}

    def flut(umwege):
        """Ohne gelbe Tuer; mit Umwegen auch Herunterspringen, Teleporter, Verstecke und Monsterkammern."""
        weg, rand = {ANKUNFT[etage]: 0}, deque([ANKUNFT[etage]])
        while rand:
            x, y = rand.popleft()
            ziele = [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)] + ([sprung[(x, y)]] if umwege and (x, y) in sprung else [])
            for z in ziele:
                stufe = g.hoehen.get(z, 0.0) - g.hoehen.get((x, y), 0.0)
                if z not in weg and (g[z[1]][z[0]] in (LEER, TUER_FREI) or umwege and z in offen) \
                        and (umwege and stufe < 0.0 or z == sprung.get((x, y)) or abs(stufe) <= STUFE_MAX):
                    weg[z] = weg[(x, y)] + 1
                    rand.append(z)
        return weg
    assert f["schluessel_p"][0] not in flut(True), f"{NAMEN[etage]}: Farbtuer laesst sich umgehen"
    voll = {tuple(e[:2]) for feld in ("schluessel_p", "heile", "muni", "ruestungen", "waffen", "extras", "gefahren") for e in f[feld]}
    voll |= {(int(x), int(y)) for x, y, _ in props(etage)} | set(sprung) | set(sprung.values()) | set(f["quetscher"]) | set(f["faesser"])
    voll |= {a[0] for a in f["aufzuege"]} | {h[0] for h in f["hinterhalt"]}
    weg = flut(False)
    # weit vom Eingang und von der Tuer, aber kein endloser Marsch
    zelle = max((z for z in weg if z not in voll and g[z[1]][z[0]] == LEER and g.hoehen.get(z, 0.0) == 0.0),
                key=lambda z: (min(weg[z], 40) + min(abs(z[0] - tuer[0]) + abs(z[1] - tuer[1]), 20), z))
    f["extras"].append((*zelle, "schluessel_" + farbe))


for _name, _tuer, _farbe in (("FASSLAGER", (6, 8), "blau"), ("MARKTPLATZ", (4, 14), "rot"), ("BAHNHOF", (5, 13), "blau"),
                             ("STRASSENSCHLUCHT", (7, 18), "blau"), ("ZITADELLE", (15, 7), "blau")):
    _schluesselkette(NAMEN.index(_name), _tuer, _farbe)


def _raketenkisten(etage, anzahl):
    """Raketen haben einen eigenen, knappen Vorrat: Kisten dort, wo sonst nichts liegt, weit auseinander."""
    f, voll = KARTEN[etage], _belegt(etage) | {(int(x), int(y)) for x, y, _ in props(etage)}
    g = f["gitter"]
    frei = sorted(z for z in _flut(etage) if z not in voll and g[z[1]][z[0]] == LEER and g.hoehen.get(z, 0.0) == 0.0)
    funde = [tuple(e[:2]) for feld in ("schluessel_p", "heile", "muni", "ruestungen", "waffen", "extras") for e in f[feld]] + [ANKUNFT[etage]]
    abstand = _abstaende(frei, funde)
    for _ in range(anzahl):
        zelle = max(frei, key=abstand.get)
        f["extras"].append((*zelle, "muni_k"))
        _neuer_ort(abstand, *zelle)
        frei.remove(zelle)


for _etage in range(3, len(KARTEN)):  # der erste Werfer steht auf Etage 4
    _raketenkisten(_etage, 3 if _etage in (ETAGEN_NORMAL - 1, GEHEIMETAGE2 - 1, GEHEIMETAGE3 - 1) else 2)


def _schaltertreppe(etage):
    """Doom: Der Schalter senkt hier nicht das Podest, sondern laesst davor zwei Stufen aus dem Boden wachsen."""
    f, voll = KARTEN[etage], _belegt(etage) | {(int(x), int(y)) for x, y, _ in props(etage)}
    h, vorher = f["gitter"].hoehen, _flut(etage)
    for wand, podest in f["schalter"]:
        for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            stufen = [(podest[0] + 2 * a, podest[1] + 2 * b), (podest[0] + a, podest[1] + b)]
            if any(z not in vorher or z in voll or h.get(z, 0.0) != 0.0 or f["gitter"][z[1]][z[0]] != LEER for z in stufen):
                continue
            h[stufen[0]], h[stufen[1]] = 0.2, 0.4
            nachher = _flut(etage)
            h[stufen[0]] = h[stufen[1]] = 0.0
            if podest in nachher and set(vorher) <= set(nachher):  # die Treppe schneidet nichts ab
                f["treppen"] = [(podest, stufen)]
                return True
    return False


for _name in ("MIETSKASERNE", "SCHLACKEFELD", "SCHMIEDE", "GLUTSEE", "FINSTERWERK"):
    assert _schaltertreppe(NAMEN.index(_name)), _name


def _hochstand(etage, waechter, beute):
    """Doom 2: mitten in der Halle ein mannshoher Block mit Schuetze und Beute, hinauf geht es nur mit dem Aufzug."""
    f, voll = KARTEN[etage], _belegt(etage) | {(int(x), int(y)) for x, y, _ in props(etage)}
    h, vorher, hoch, moeglich = f["gitter"].hoehen, _flut(etage), hallen(etage), []
    voll |= {s[0] for s in f["schalter"]} | {z for _, stufen in f["treppen"] for z in stufen}
    for x, y in vorher:
        for a, b in ((1, 0), (0, 1)):  # Aufzug, dann zwei Zellen lang, zwei breit
            lift, block = (x, y), [(x + i * a + j * b, y + i * b + j * a) for i in (1, 2) for j in (0, 1)]
            bau = {lift, *block}
            if bau & voll or any(h.get(z, 0.0) for z in bau):
                continue
            rand = {(u + i, v + j) for u, v in bau for i in (-1, 0, 1) for j in (-1, 0, 1)}
            if not all(z in vorher and h.get(z, 0.0) <= 0.0 and hoch.get(z, 0.0) >= 1.75 for z in rand):
                continue
            moeglich.append((min((x - u) ** 2 + (y - v) ** 2 for u, v in {ANKUNFT[etage], *f["schluessel_p"]}), lift, block))
    if moeglich:
        _, lift, block = max(moeglich)
        h.update(dict.fromkeys(block, 1.0))
        _aufzug(f, lift, 1.0)
        f["gegner"].append(((block[2][0] + 0.5, block[2][1] + 0.5), waechter))
        f["extras"].append((*block[3], beute))
        f["hochstand"] = lift
    return bool(moeglich)


for _name, _waechter, _beute in (("LAGER-SEKTOR", "schuetze", "ruestung_blau"), ("TURMKRONE", "schuetze", "mega"),
                                 ("KREUZFEUER", "schuetze", "seele"), ("GUSSGRABEN", "leicht", "seele"), ("SCHMIEDE", "kanonier", "mega"),
                                 ("FINSTERWERK", "ritter", "mega"), ("TROPHÄENHALLE", "raketer", "seele"),
                                 ("STRASSENSCHLUCHT", "schuetze", "mega"), ("KISTENHAFEN", "leicht", "ruestung_blau"),
                                 ("MARKTPLATZ", "kanonier", "seele"),
                                 ("SCHLACKEFELD", "leicht", "ruestung_blau"), ("KNOCHENHOF", "raketer", "seele"),
                                 ("GLUTSEE", "kanonier", "mega"), ("ZITADELLE", "ritter", "seele")):
    assert _hochstand(NAMEN.index(_name), _waechter, _beute), _name


def _galerie(etage):
    """Doom 2: eine zwei Zellen breite Treppe fuehrt an der Wand entlang auf einen erhoehten Umgang mit zwei Schuetzen."""
    f = KARTEN[etage]
    # Gegner, Funde und Deko duerfen bleiben, sie stehen dann eben oben
    voll = _belegt(etage) - {tuple(e[:2]) for feld in ("heile", "muni", "ruestungen", "extras") for e in f[feld]} - {(int(x), int(y)) for (x, y), _ in f["gegner"]}
    voll |= set(f.get("faesser", ())) | set(f["quetscher"]) | {z for t in f["teleporter"] for z in t[:2]} | {tuple(e[:2]) for e in f["gefahren"]}
    g, vorher, hoch, moeglich = f["gitter"], _flut(etage), hallen(etage), []
    h = g.hoehen
    voll |= {s[0] for s in f["schalter"]} | {z for _, stufen in f["treppen"] for z in stufen}
    verstecke = {tuple(z) for z in f["geheim"]} | {tuple(z) for t in f.get("tod_oeffnet", ()) for z in t[1]} | voll
    platz = {z for z in vorher if z not in voll and not h.get(z, 0.0) and hoch.get(z, 0.0) >= 1.75}
    for x, y in vorher:
        for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1)):  # Laufrichtung der Treppe
            for u, v in ((b, a), (-b, -a)):  # von der Wand in den Raum
                bau = [(x + i * a + j * u, y + i * b + j * v) for i in range(8) for j in (0, 1)]
                if not platz.issuperset(bau):
                    continue
                wand = [(x + i * a - u, y + i * b - v) for i in range(8)]
                rand = {(p + c, q + d) for p, q in bau for c in (-1, 0, 1) for d in (-1, 0, 1)} - set(wand)
                if min((p - ANKUNFT[etage][0]) ** 2 + (q - ANKUNFT[etage][1]) ** 2 for p, q in bau) < 64:
                    continue  # die Schuetzen oben saehen sonst gleich den Eingang ein
                if any(g[q][p] != WAND or (p, q) in verstecke for p, q in wand) \
                        or any(z in vorher and (hoch.get(z, 0.0) < 1.75 or h.get(z, 0.0) > 0.0) for z in rand):
                    continue
                neu = {z: min(1.0, 0.25 * (i // 2 + 1)) for i, z in enumerate(bau)}
                h.update(neu)
                if set(vorher) <= set(_flut(etage)):  # schneidet nichts ab
                    start = ANKUNFT[etage]
                    moeglich.append((min((x - p) ** 2 + (y - q) ** 2 for p, q in {start, *f["schluessel_p"]}), bau))
                for z in neu:
                    del h[z]
    if moeglich:
        bau = max(moeglich)[1]
        h.update({z: min(1.0, 0.25 * (i // 2 + 1)) for i, z in enumerate(bau)})
        belegt = _belegt(etage) | {(int(x), int(y)) for x, y, _ in props(etage)}
        frei = [z for z in reversed(bau) if z not in belegt]
        f["gegner"] += [((x + 0.5, y + 0.5), typ) for (x, y), typ in zip(frei[::3], ("schuetze", "leicht"))]
        for feld, z in zip(("muni", "heile"), frei[1:3]):
            f[feld].append(z)
        f["galerie"] = bau
    return bool(moeglich)


# Der Maschinenraum haette auch Platz, dort verlor der Autopilot damit aber 4 von 44 Siegen im Hauptspiel.
for _name in ("FALLENHOF", "MARKTPLATZ", "SCHLACKEFELD", "KNOCHENHOF", "ZITADELLE"):
    assert _galerie(NAMEN.index(_name)), _name
